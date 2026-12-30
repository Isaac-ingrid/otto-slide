"""Portable, versioned personal styles. No material, file paths or executable fields."""
import base64
import json
from pathlib import Path
import re
import struct
import zlib
from tempfile import NamedTemporaryFile

from _brief import MOTIONS, TRANSITIONS, DENSITIES
from _quick_profile import profile_path, validate_brand
from _template_styles import BASES

ROLES = ("cover","metric","chart","table","process","closing","picture")
ROLE = dict(cover="cover",metric="metric",trend="chart",comparison="chart",bridge="chart",
            photo="picture",table="table",ledger="process",process="process",timeline="closing")
OPTIONS = {"theme":BASES, **{k:BASES for k in ROLES}, "motion":MOTIONS, "transition":TRANSITIONS, "density":DENSITIES,
           "photo":("auto","left","right")}
VERSION="otto-slide/template-1"


def location(name):
    if (not isinstance(name,str) or not re.fullmatch(r"[\w -]{1,48}",name)
            or name!=name.strip() or re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM\d|LPT\d)",name)):
        raise ValueError("模板名限 1–48 个汉字、字母、数字、空格、下划线或短横线")
    return profile_path().parent/"templates"/(name+".json")


def logo_bytes(data):
    raw=base64.b64decode(data,validate=True)
    if len(raw)>5_000_000 or not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("模板标志必须为不超过 5 MB 的 PNG")
    return raw


def validate(spec):
    if not isinstance(spec,dict) or spec.get("schema")!=VERSION:
        raise ValueError("请使用 otto-slide 模板文件")
    location(spec.get("name"))
    if not all(isinstance(v,str) for v in spec.values()):
        raise ValueError("模板字段必须是文本")
    if not all(k in spec for k in ("theme","motion","density")):
        raise ValueError("模板缺少主题、动效或密度")
    for key,val in spec.items():
        if key in OPTIONS:
            if val not in OPTIONS[key]:
                raise ValueError("无效模板选项 "+key)
        elif key in ("accent","background","ink"):
            if not re.fullmatch("#[0-9a-fA-F]{6}",val):
                raise ValueError("颜色须为 #RRGGBB")
        elif key in ("font","company","footer"):
            validate_brand({"name" if key=="company" else key:val})
        elif key=="logo_png":
            logo_bytes(val)
        elif key not in ("schema","name"):
            raise ValueError("未知模板字段 "+key)
    return spec


def read_file(path):
    path=Path(path)
    if path.stat().st_size>7_000_000:
        raise ValueError("模板文件过大")
    return validate(json.loads(path.read_text("utf-8-sig")))


def load(name):
    if name.lower().endswith(".json"):
        return read_file(name)
    path=location(name)
    if not path.is_file():
        raise ValueError("未找到模板 "+name+"，可运行 templates.py list")
    return read_file(path)


def write(spec, path=None, replace=False):
    import os
    validate(spec)
    path=Path(path) if path else location(spec["name"])
    if path.suffix.lower()!=".json":
        raise ValueError("模板请导出为 .json")
    path.parent.mkdir(parents=True,exist_ok=True)
    payload = json.dumps(spec,ensure_ascii=False,indent=2,allow_nan=False).encode("utf8")
    tmp = None
    try:
        with NamedTemporaryFile(mode="wb",dir=path.parent,delete=False) as f:
            tmp=Path(f.name)
            f.write(payload)
            f.flush()
        if replace:
            tmp.replace(path)
        else:
            try:
                path.hardlink_to(tmp)
            except FileExistsError:
                raise ValueError("模板已存在，另取名称或明确使用 --replace") from None
            except OSError:
                # FAT32/exFAT/SMB/OneDrive volumes may disallow hardlinks; fall back to O_EXCL create.
                try:
                    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
                except FileExistsError:
                    raise ValueError("模板已存在，另取名称或明确使用 --replace") from None
                with os.fdopen(fd, "wb") as out:
                    out.write(payload)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    return path


IDENTITY = ("company","footer","logo_png")


def unbranded(spec):
    return {k:v for k,v in spec.items() if k not in IDENTITY}


def attach_brand(spec,brand):
    # An explicit brand document replaces the previous identity as a whole.
    for key in IDENTITY:
        spec.pop(key,None)
    for k,v in brand.items():
        if k=="logo":
            spec["logo_png"]=base64.b64encode(Path(v).read_bytes()).decode("ascii")
        else:
            spec["company" if k=="name" else k]=v


def brand_of(spec):
    return {"name" if k=="company" else k:v for k,v in spec.items() if k in ("company","footer","accent","font")}


def role_theme(spec,role):
    """Single source of truth for preview, mixing and export."""
    if role=="closing":
        return spec.get("closing",spec.get("cover",spec["theme"]))
    return spec.get(role,spec["theme"])


def presentation(spec, plan, brand=None):
    """Specify per-page layout families after pagination, without retaining company assets in plan.json."""
    plan["template"]=unbranded(spec)
    for page in plan["pages"]:
        role=ROLE.get(page["layout"])
        if role:
            page["template_theme"]=role_theme(spec,role)
        if page["layout"]=="photo" and spec.get("photo","auto")!="auto":
            page["reverse"]=spec["photo"]=="right"
    if brand is None:
        return brand_of(spec)
    return {**brand_of(unbranded(spec)),**brand}


def _exif_swaps_axes(data):
    """Read only the IFD0 Orientation SHORT, ignoring malformed optional EXIF."""
    if not data.startswith(b"Exif\0\0") or data[6:8] not in (b"II", b"MM"):
        return False
    tiff = data[6:]
    order = "little" if tiff[:2] == b"II" else "big"
    def number(offset, size=2):
        return int.from_bytes(tiff[offset:offset+size], order)
    start = number(4, 4)
    if number(2) != 42 or not 8 <= start <= len(tiff)-2:
        return False
    for pos in range(start+2, min(start+2+12*number(start), len(tiff)-11), 12):
        if number(pos) == 0x112 and number(pos+2) == 3 and number(pos+4, 4) == 1:
            return number(pos+8) in (5, 6, 7, 8)
    return False


def _header_size(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR") and len(data) >= 45:
        if (zlib.crc32(data[12:29]) == int.from_bytes(data[29:33], "big")
                and b"IDAT" in data[33:] and b"IEND\xaeB\x60\x82" in data[33:]):
            return "PNG", *struct.unpack_from(">II", data, 16)
    if data.startswith(b"\xff\xd8") and data.rfind(b"\xff\xd9") > 2:
        pos, size, swap = 2, None, False
        while pos+4 <= len(data) and data[pos] == 255:
            while pos < len(data) and data[pos] == 255:
                pos += 1
            if pos+3 > len(data):
                break
            marker, length = struct.unpack_from(">BH", data, pos)
            pos += 1
            if marker in range(0xd0, 0xd8) or marker == 1:
                continue
            if length < 2 or pos+length > len(data):
                break
            if marker == 0xe1:
                swap |= _exif_swaps_axes(data[pos+2:pos+length])
            elif 0xc0 <= marker <= 0xcf and marker not in (0xc4, 0xc8, 0xcc) and length >= 8:
                height, width = struct.unpack_from(">HH", data, pos+3)
                size = (width, height)
            elif marker == 0xda:
                if size and pos+length < data.rfind(b"\xff\xd9"):
                    return "JPEG", *(size[::-1] if swap else size)
                break
            pos += length
    raise ValueError("无法识别完整的 PNG 或 JPEG 文件头")


def probe_image(path, prefix="配图"):
    """Validate a local PNG/JPEG directly (handles parentheses in filenames and EXIF rotation)."""
    path = Path(path)
    if not path.is_file():
        raise ValueError(prefix+"不存在，请检查相对路径及扩展名。")
    if path.stat().st_size > 20_000_000:
        raise ValueError(prefix+"超过 20 MB，请压缩图片。")
    try:
        from PIL import Image, ImageOps
    except ImportError:
        fmt, width, height = _header_size(path.read_bytes())
        if not width or not height or width * height > 32_000_000:
            raise ValueError(prefix+"尺寸无效或超过 3200 万像素。")
        return dict(ratio=width/height, format=fmt, ext=".png" if fmt=="PNG" else ".jpg")
    try:
        with Image.open(path) as im:
            fmt = im.format
            if fmt not in ("PNG", "JPEG") or im.width * im.height > 32_000_000:
                raise ValueError("图片格式或分辨率不支持")
            im.verify()
        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im)
            ratio = im.width / im.height
            ext = ".png" if fmt == "PNG" else ".jpg"
            return dict(ratio=ratio, format=fmt, ext=ext)
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError(prefix+"无法读取，请换用有效的 PNG 或 JPEG，最多 3200 万像素。") from exc


def images(content,parent):
    """Markdown images are explicit, local and relative to the user's outline."""
    sources={}
    records={}
    root=parent.resolve()
    for number,raw in enumerate(content.splitlines(),1):
        token=raw.strip()
        if "![" not in token or token in records:
            continue
        match=re.fullmatch(r"!\[[^\]]*\]\(([^()\r\n]+)\)",token)
        prefix=f"大纲第 {number} 行配图"
        if not match:
            raise ValueError(prefix+"请单独写一行，例如 ![说明](images/photo.png)")
        name=match[1].strip().replace("\\","/")
        if (not name or name.startswith("/") or ":" in name or ".." in name.split("/")
                or "\0" in name or Path(name).suffix.lower() not in (".png",".jpg",".jpeg")):
            raise ValueError(prefix+"请使用大纲目录内的相对路径，只支持本地 PNG 或 JPEG。")
        try:
            path=(root/name).resolve()
            if not path.is_relative_to(root):
                raise ValueError(prefix+"超出大纲目录，请将图片复制到同目录或子目录。")
        except (OSError, RuntimeError) as exc:
            raise ValueError(prefix+"无法访问，请检查相对路径和文件权限。") from exc
        info = probe_image(path, prefix)
        filename="figure-"+str(len(sources)+1)+info["ext"]
        records[token]=dict(file=filename,ratio=info["ratio"])
        sources[filename]=path
    return records,sources


def photo_layout(page,key,picture,label,rect):
    """Short captions admit three different compositions. Longer text uses measured flow."""
    from _brief import units
    from _visual_report import fit
    from _theme_direction import DIRECTIONS
    title,lines=page["title"],page["lines"]
    image=page["image"]
    if (page.get("compact") or page.get("alternate") or page.get("note") or units(title)>17
            or len(lines)>2 or any(units(s)>27 for s in lines) or image["ratio"]>1.32):
        return False
    right=page.get("reverse",False)
    centered=DIRECTIONS[key].sequence=="center" or key in ("deep-aurora","titanium")
    quiet=key in ("linen","rose","orchid","ice-fog","amber")
    x=128 if right else 920
    frame=1104 if right else 128
    image_h=795 if centered else 735 if quiet else 620
    w=min(688,round(image_h*image["ratio"]))
    h=round(w/image["ratio"])
    top=(550 if centered or quiet else 619)-h//2
    left=frame+(688-w)//2
    if quiet:
        rect(frame-8,182,704,732,"tint")
    picture(image,left,top,w,h,"visual")
    if centered:
        label(title,x,351 if lines else 414,872,fit(title,872,101,2),bold=True,align="center",tag="h2",group="heading")
        for i,line in enumerate(lines):
            label(line,x,648+i*102,872,fit(line,872,39,2),"ink_muted",align="center",group=f"part-{i}")
    elif quiet:
        rect(x,233,102,4,"accent",group="heading")
        label(title,x,288,872,fit(title,872,79,2),tag="h2",group="heading")
        for i,line in enumerate(lines):
            label(line,x,614+i*127,857,fit(line,857,43,2),"ink_muted" if i else "ink",group=f"part-{i}")
    else:
        label(title,128,153,1664,fit(title,1664,75),bold=True,tag="h2",group="heading")
        rect(128,272,1664,4,"accent",group="heading")
        for i,line in enumerate(lines):
            y=(406 if len(lines)==2 else 520)+i*249
            if i:
                rect(x,y-44,862,2,"rule",group=f"part-{i}")
            label(line,x,y,866,fit(line,866,56 if not i else 44,3),"ink" if not i else "ink_muted",
                  bold=not i,group=f"part-{i}")
    return True
