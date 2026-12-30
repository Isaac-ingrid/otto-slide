"""Read style hints only. Never unpack a reference, copy its content or follow links."""
from collections import Counter
from colorsys import rgb_to_hsv
from pathlib import Path
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from _brief import CATALOG, STYLES, NAMES, route
from _motion_preferences import playback_request, playback_settings
from _quick_profile import mix
from verify_contrast import contrast_ratio

BASES = tuple(row[0] for row in STYLES) + tuple(CATALOG)
ALIASES = {NAMES[k]: k for k in BASES}
ALIASES.update({"薄荷玻璃":"mint-glass","兰紫":"orchid","玫瑰铜":"rose","极光丝绸":"aurora-silk",
                "琥珀":"amber","钴蓝":"cobalt","无印":"linen","苹果":"keynote","瑞士":"swiss",
                "政企":"blue","咨询":"consult","金融":"finance","极光":"deep-aurora"})
COLORS = {"墨绿":"#075944","松绿":"#176454","深绿":"#105442","橄榄绿":"#636D36","薄荷绿":"#299E87",
          "雾蓝":"#547B9A","藏蓝":"#163D61","深蓝":"#15446A","海军蓝":"#193758","钴蓝":"#1C52C8",
          "酒红":"#8B2943","朱红":"#BD3828","砖红":"#A23F28","橙色":"#DA6226",
          "紫色":"#7454BB","金色":"#B68C42","蓝色":"#205BB6","绿色":"#1B7154","红色":"#C13028"}
PAPERS = {"暖白":"#FAF7EF","米白":"#F8F4EA","纯白":"#FFFFFF","浅灰":"#F3F5F6",
          "黑底":"#101216","深色背景":"#121A26","白底":"#FFFFFF"}


def theme_id(value):
    value = ALIASES.get(value,value)
    if value not in BASES:
        raise ValueError("请选择六套商务或九套视觉主题，收到 "+str(value))
    return value


def describe(text, defaults=None):
    """Interpret design instructions, never the material to be presented."""
    requested = playback_request(text)
    playback = playback_settings(text, defaults or {})
    text = re.sub(r"(?:不要|不喜欢|避免|不用)(?!任何|动画|动效|转场)[^，。；,\n]*", "", text)
    out = {}
    named = sorted([*ALIASES,*BASES],key=len,reverse=True)
    match = next((k for k in named if k in text),None)
    if match:
        out["theme"] = theme_id(match)
    elif re.search("极简|简约|留白",text):
        out["theme"] = "swiss"
    elif re.search("商务|工作汇报",text):
        out["theme"] = "consult"
    if re.search("简短|精简|少字|详细|标准密度",text):
        out["density"] = route(text)["density"]
    out.update({k:playback[k] for k in requested})
    for field,mapping in (("background",PAPERS),("accent",COLORS)):
        for keyword,color in mapping.items():
            if keyword in text:
                out[field] = color
                break
    if m:=re.search(r"#[A-Fa-f0-9]{6}(?![A-Fa-f0-9])",text):
        out["accent"] = m[0]
    if "左图" in text or "图片靠左" in text:
        out["photo"] = "left"
    if "右图" in text or "图片靠右" in text:
        out["photo"] = "right"
    for word,face in (("宋体","SimSun"),("微软雅黑","Microsoft YaHei"),("黑体","SimHei")):
        if word in text:
            out["font"] = face
            break
    return out


def _palette(bg, accent=None, ink=None):
    dark = contrast_ratio(bg,"#FFFFFF") > contrast_ratio(bg,"#161616")
    hint = "deep-aurora" if dark else "consult"
    if accent:
        r,g,b = (int(accent[i:i+2],16) for i in (1,3,5))
        h,s,_ = rgb_to_hsv(r,g,b)
        if s<.14:
            hint = "titanium" if dark else "keynote"
        elif h<.12 or h>.94:
            hint = "amber" if dark else "linen" if g>b+15 else "swiss"
        elif h<.5:
            hint = "deep-aurora" if dark else "finance"
        elif h<.72:
            hint = "cobalt" if dark else "blue"
        else:
            hint = "deep-aurora" if dark else "orchid"
    result = dict(theme=hint,background=bg)
    if accent:
        result["accent"] = accent
    if ink and contrast_ratio(ink,bg)>=4.5:
        result["ink"] = ink
    return result


def _image(file):
    try:
        from PIL import Image, ImageOps
    except ImportError as e:
        raise ValueError("从截图提取样式需要 Pillow") from e
    try:
        with Image.open(file) as im:
            if im.format not in ("PNG","JPEG","WEBP") or im.width*im.height>32_000_000:
                raise ValueError("仅支持不超过 3200 万像素的 PNG、JPEG、WebP")
            thumb = ImageOps.exif_transpose(im).convert("RGBA")
            thumb.thumbnail((240,160))
            base = Image.new("RGB",thumb.size,"white")
            base.paste(thumb,mask=thumb.getchannel("A"))
    except (OSError, Image.DecompressionBombError) as e:
        raise ValueError("参考图无法读取或超过 3200 万像素") from e
    sample = base.quantize(colors=12).convert("RGB")
    w,h = sample.size
    colors = sorted(sample.getcolors(),reverse=True)
    def hex_of(c):
        return "#%02X%02X%02X"%c
    bg = hex_of(colors[0][1])
    vivid = [(n**.45*(max(c)-min(c))*min(4,contrast_ratio(hex_of(c),bg)),hex_of(c))
             for n,c in colors[1:] if max(c)-min(c)>28 and contrast_ratio(hex_of(c),bg)>1.28]
    ink = max((hex_of(c) for n,c in colors),key=lambda c:contrast_ratio(c,bg))
    result = _palette(bg,max(vivid)[1] if vivid else None,ink)
    # A busier half suggests a suitable position for new photos.
    if w>2:
        def activity(x):
            return sum(sample.getpixel((i,j))!=colors[0][1] for j in range(h) for i in range(x,x+w//2))
        left,right = activity(0),activity(w-w//2)
        if abs(left-right)>w*h*.09:
            result["photo"] = "left" if left>right else "right"
    return result


def _pptx(file):
    from _edition_timing import NS
    from _pptx_parts import safe_zip_read
    backgrounds,marks,fonts,texts,aligns,photos = (Counter() for _ in range(6))
    with ZipFile(file) as z:
        names = z.namelist()
        if len(names)>16000:
            raise ValueError("参考文件过大")
        total_state = [0]
        def xml(name):
            raw = safe_zip_read(z, name, part_limit=4_000_000, total_state=total_state, total_limit=64_000_000)
            if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper() or b"\0" in raw:
                raise ValueError("不支持此 XML 格式")
            return ET.fromstring(raw)
        slides = [n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml",n)]
        if not slides:
            raise ValueError("没有找到可读幻灯片")
        scheme = {}
        if "ppt/theme/theme1.xml" in names:
            theme = xml("ppt/theme/theme1.xml")
            for node in theme.findall(".//a:clrScheme/*",NS):
                if len(node):
                    v = node[0].get("lastClr",node[0].get("val",""))
                    if re.fullmatch("[0-9a-fA-F]{6}",v):
                        scheme[node.tag.split("}")[-1]] = "#"+v.upper()
            for face in theme.findall(".//a:minorFont/a:font[@script='Hans']",NS):
                fonts[face.get("typeface","")] += 1
        def solid(node):
            for entry in node:
                v = entry.get("val","")
                if entry.tag.endswith("}srgbClr") and re.fullmatch("[0-9a-fA-F]{6}",v):
                    return "#"+v.upper()
                if entry.tag.endswith("}schemeClr"):
                    return scheme.get({"bg1":"lt1","tx1":"dk1"}.get(v,v))
        for n in sorted(slides,key=lambda s:int(re.search(r"(\d+)\.xml",s)[1]))[:16]:
            page = xml(n)
            for fill in page.findall(".//p:bg//a:solidFill",NS):
                if color:=solid(fill):
                    backgrounds[color] += 1
            for fill in page.findall(".//a:solidFill",NS):
                if (color:=solid(fill)) and max(bytes.fromhex(color[1:]))-min(bytes.fromhex(color[1:]))>46:
                    marks[color] += 1
            for run in page.findall(".//a:rPr",NS):
                for face in run.findall("a:ea",NS) or run.findall("a:latin",NS):
                    name = (face.get("typeface","") or "").strip()
                    if name and re.fullmatch(r"[\w .-]{1,46}",name):
                        fonts[name] += 1
                for fill in run.findall("a:solidFill",NS):
                    if color:=solid(fill):
                        texts[color] += 1
            aligns.update(x.get("algn","l") for x in page.findall(".//a:pPr",NS))
            for x in page.findall(".//p:pic/p:spPr/a:xfrm",NS):
                off,ext=x.find("a:off",NS),x.find("a:ext",NS)
                if off is not None and ext is not None:
                    try:
                        cx_v, x_v = int(ext.get("cx",0)), int(off.get("x",0))
                    except ValueError:
                        continue
                    if 1500000<cx_v<9500000:
                        photos["right" if x_v>4000000 else "left"]+=1
    def common(c,default=None):
        return c.most_common(1)[0][0] if c else default
    bg = common(backgrounds,scheme.get("lt1","#FFFFFF"))
    marks.pop(bg,None)
    marks.pop(common(texts),None)
    result = _palette(bg,common(marks,scheme.get("accent1")),common(texts))
    if sum(aligns.values()) and aligns["ctr"]>.56*sum(aligns.values()):
        result["theme"]="keynote"
    if common(photos):
        result["photo"]=common(photos)
    top_font = (common(fonts) or "").strip()
    if top_font and re.fullmatch(r"[\w .-]{1,46}",top_font):
        result["font"]=top_font
    return result


def reference(file):
    file=Path(file)
    if not file.is_file() or file.stat().st_size>80_000_000:
        raise ValueError("请选择不超过 80 MB 的参考文件")
    if file.suffix.lower() in (".pptx",".potx"):
        return _pptx(file)
    if file.suffix.lower() in (".jpg",".jpeg",".png",".webp"):
        return _image(file)
    raise ValueError("请使用 PPTX、POTX 或 PNG、JPEG、WebP 参考图")


def body_palette(theme, spec):
    if not (spec.get("background") or spec.get("ink")):
        return
    bg = spec.get("background",theme["bg"])
    ink = spec.get("ink",theme["ink"])
    if contrast_ratio(ink,bg)<4.5:
        ink = max(("#111111","#FFFFFF","#000000"),key=lambda c:contrast_ratio(bg,c))
    theme.update(bg=bg,ink=ink,polarity="dark" if contrast_ratio(bg,"#FFFFFF")>4.5 else "light")
    theme["ink_muted"] = next(mix(bg,ink,i/20) for i in range(12,21) if contrast_ratio(bg,mix(bg,ink,i/20))>=4.5)
