#!/usr/bin/env python3
"""Shared OOXML (.pptx) units, CSS color/rule parsers, media registry, font schemes, and XML parts."""
from __future__ import annotations

import hashlib
import io
from pathlib import Path
import re
from typing import Any
import urllib.parse

try:
    from PIL import Image
    HAS_PILLOW = True
except ImportError:
    Image = None  # type: ignore[assignment]
    HAS_PILLOW = False

EMU_PER_PX = 6350.0
PT_PER_PX = 0.5
RATIO_CANVAS_PX: dict[str, tuple[int, int]] = {
    "16:9": (1920, 1080), "3:4": (1080, 1440), "9:16": (1080, 1920), "1:1": (1440, 1440),
    "1920x1080": (1920, 1080), "1080x1440": (1080, 1440), "1080x1920": (1080, 1920), "1440x1440": (1440, 1440),
}
HEX_COLOR_RE = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
RGB_COLOR_RE = re.compile(r"rgba?\(\s*(\d{1,3})\s*[,\s]\s*(\d{1,3})\s*[,\s]\s*(\d{1,3})(?:\s*[,/]\s*([0-9.]+))?\s*\)", re.I)
VAR_RE = re.compile(r"var\(\s*(--[a-zA-Z0-9_-]+)\s*(?:,\s*([^)]+))?\)")
URL_BG_RE = re.compile(r"url\(\s*['\"]?([^'\")]+)['\"]?\s*\)", re.I)
ROOT_VARS_RE = re.compile(r":root\s*\{([^}]+)\}", re.S)
CSS_PROP_RE = re.compile(r"([a-zA-Z-]+|--[a-zA-Z0-9_-]+)\s*:\s*([^;]+)")

FONT_STYLE_PPTX_MAP: dict[str, tuple[str, str, str, str, str]] = {
    "sans": ("Plus Jakarta Sans", "Microsoft YaHei", "Segoe UI", "Microsoft YaHei", "Consolas"),
    "tech": ("Space Grotesk", "Microsoft YaHei", "Segoe UI", "Microsoft YaHei", "JetBrains Mono"),
    "serif": ("Fraunces", "SimSun", "Segoe UI", "Microsoft YaHei", "Consolas"),
    "editorial": ("Georgia", "Songti SC", "Segoe UI", "Microsoft YaHei", "Consolas"),
    "poster": ("Arial Black", "Microsoft YaHei", "Segoe UI", "Microsoft YaHei", "Consolas"),
    "kinetic": ("Space Grotesk", "Microsoft YaHei", "Segoe UI", "Microsoft YaHei", "Consolas"),
    "wenkai": ("Georgia", "KaiTi", "Segoe UI", "KaiTi", "Consolas"),
}
_DATA_FONT_STYLE_RE = re.compile(r'\bdata-font-style\s*=\s*["\']([a-zA-Z0-9_-]+)["\']', re.I)


def px_emu(px: float) -> int:
    return max(0, round(float(px) * EMU_PER_PX))


def px_sz_hundredths(px: float) -> int:
    return round(max(6.0, min(220.0, float(px) * PT_PER_PX)) * 100.0)


def _xml_esc(val: Any) -> str:
    return str(val).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _parse_num(val: str | None, default: float = 0.0) -> float:
    m = re.search(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", str(val)) if val else None
    return float(m.group(0)) if m else default


def _parse_inline_style(raw: str | None) -> dict[str, str]:
    return {k.strip().lower(): v.strip() for k, v in CSS_PROP_RE.findall(raw)} if raw else {}


def resolve_color_hex(raw: str | None, tokens: dict[str, str], bg_hex: str = "FFFFFF", default: str | None = None) -> str | None:
    if not raw:
        return default
    s = raw.strip()
    for _ in range(4):
        if not (m_var := VAR_RE.search(s)):
            break
        s = tokens.get(m_var.group(1).strip().lower()) or (m_var.group(2) or "").strip()
    s_low = s.strip().lower()
    if not s_low or s_low in ("none", "transparent", "inherit", "initial"):
        return default
    if s_low == "currentcolor":
        return resolve_color_hex(tokens.get("--ink"), tokens, bg_hex, default or "1E293B")
    if m_hex := HEX_COLOR_RE.search(s):
        h = m_hex.group(1)
        return ("".join(c * 2 for c in h) if len(h) == 3 else h).upper()
    if m_rgb := RGB_COLOR_RE.search(s):
        r, g, b = (max(0, min(255, int(m_rgb.group(i)))) for i in (1, 2, 3))
        if m_rgb.group(4) is not None:
            a = max(0.0, min(1.0, float(m_rgb.group(4))))
            if a <= 0.02:
                return None
            if a < 0.99 and len(bg_hex) == 6:
                br, bg_g, bb = int(bg_hex[0:2], 16), int(bg_hex[2:4], 16), int(bg_hex[4:6], 16)
                r, g, b = round(r * a + br * (1.0 - a)), round(g * a + bg_g * (1.0 - a)), round(b * a + bb * (1.0 - a))
        return f"{r:02X}{g:02X}{b:02X}"
    return {"white": "FFFFFF", "black": "000000"}.get(s_low, default)


def parse_css_tokens_and_rules(html_text: str) -> tuple[dict[str, str], dict[tuple[int | None, str], dict[str, str]]]:
    tokens: dict[str, str] = {}
    for m in ROOT_VARS_RE.finditer(html_text):
        for k, v in CSS_PROP_RE.findall(m.group(1)):
            if k.startswith("--"):
                tokens[k.strip().lower()] = v.strip()
    rules: dict[tuple[int | None, str], dict[str, str]] = {}
    full_css = re.sub(r"/\*.*?\*/", "", "\n".join(re.findall(r"<style\b[^>]*>(.*?)</style>", html_text, re.I | re.S)), flags=re.S)
    for m_rule in re.finditer(r"([^{}@]+)\{([^{}]+)\}", full_css):
        props = {k.strip().lower(): v.strip() for k, v in CSS_PROP_RE.findall(m_rule.group(2))}
        if not props:
            continue
        for sel in m_rule.group(1).strip().split(","):
            s = sel.strip()
            if m_self := re.fullmatch(r'\.slide\[data-slide="(\d+)"\]', s):
                rules.setdefault((int(m_self.group(1)), ":slide"), {}).update(props)
                continue
            m_scoped = re.match(r'\.slide\[data-slide="(\d+)"\]\s+(.+)$', s)
            rules.setdefault((int(m_scoped.group(1)) if m_scoped else None, m_scoped.group(2).strip() if m_scoped else s), {}).update(props)
    return tokens, rules


def detect_canvas_size(html_text: str, ratio: str | None = None, width: int | None = None, height: int | None = None) -> tuple[int, int]:
    if width and height and width > 0 and height > 0:
        return int(width), int(height)
    if ratio:
        tok = ratio.strip().lower().replace("×", "x").replace("/", ":")
        if tok in RATIO_CANVAS_PX:
            return RATIO_CANVAS_PX[tok]
        if m := re.fullmatch(r"(\d+)x(\d+)", tok):
            return int(m.group(1)), int(m.group(2))
        raise ValueError(f"Unsupported ratio {ratio!r}")
    if m_dc := re.search(r'\bdata-canvas\s*=\s*["\'](\d+)x(\d+)["\']', html_text, re.I):
        return int(m_dc.group(1)), int(m_dc.group(2))
    m_dr = re.search(r'\bdata-ratio\s*=\s*["\']([^"\']+)["\']', html_text, re.I)
    return RATIO_CANVAS_PX[m_dr.group(1).strip().lower()] if (m_dr and m_dr.group(1).strip().lower() in RATIO_CANVAS_PX) else (1920, 1080)


class _MediaRegistry:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir
        self.by_hash: dict[str, dict[str, Any]] = {}
        self.items: list[dict[str, Any]] = []
        self.dropped: list[dict[str, Any]] = []

    def register(self, raw_src: str, slide_num: int) -> dict[str, Any] | None:
        clean_src = urllib.parse.unquote(raw_src.split("?", 1)[0].split("#", 1)[0]).strip()
        if not clean_src or clean_src.startswith(("http://", "https://", "data:")):
            return None
        cand = (self.base_dir / clean_src).resolve()
        if not cand.is_file():
            self.dropped.append({"slide": slide_num, "src": raw_src})
            return None
        blob = cand.read_bytes()
        ext = cand.suffix.lower().lstrip(".") or "png"
        if ext == "jpeg":
            ext = "jpg"
        if ext == "webp" and HAS_PILLOW and Image is not None:
            with Image.open(io.BytesIO(blob)) as im:
                buf = io.BytesIO()
                im.convert("RGBA").save(buf, format="PNG")
                blob, ext = buf.getvalue(), "png"
        if ext not in ("png", "jpg", "gif"):
            self.dropped.append({"slide": slide_num, "src": raw_src})
            return None
        digest = hashlib.sha256(blob).hexdigest()
        if digest in self.by_hash:
            return self.by_hash[digest]
        idx = len(self.items) + 1
        rec = {"index": idx, "name": f"image{idx}.{ext}", "ext": ext, "mime": "image/jpeg" if ext == "jpg" else f"image/{ext}", "blob": blob, "sha256": digest}
        self.by_hash[digest] = rec
        self.items.append(rec)
        return rec


def resolve_pptx_font_scheme(font_style: str | None) -> dict[str, str]:
    key = (font_style or "sans").strip().lower()
    maj_lat, maj_ea, min_lat, min_ea, mono_lat = FONT_STYLE_PPTX_MAP.get(key, FONT_STYLE_PPTX_MAP["sans"])
    return {
        "style": key if key in FONT_STYLE_PPTX_MAP else "sans",
        "major_latin": maj_lat, "major_ea": maj_ea, "minor_latin": min_lat, "minor_ea": min_ea, "mono_latin": mono_lat,
    }


def detect_font_style_from_html(html_text: str, tokens: dict[str, str]) -> str:
    if m := _DATA_FONT_STYLE_RE.search(html_text):
        if (cand := m.group(1).strip().lower()) in FONT_STYLE_PPTX_MAP:
            return cand
    disp = (tokens.get("--font-display") or "").lower()
    for needle, style in (("instrument serif", "editorial"), ("zhuque", "editorial"), ("wenkai", "wenkai"), ("kaiti", "wenkai"), ("fraunces", "serif"), ("source han serif", "serif"), ("syne", "poster"), ("shuhei", "poster"), ("smiley", "kinetic"), ("space grotesk", "tech")):
        if needle in disp:
            return style
    return "sans"


def build_theme_xml(font_scheme: dict[str, str], accent_hex: str = "1D4ED8") -> str:
    acc = (accent_hex or "1D4ED8").lstrip("#").upper()
    acc = acc if len(acc) == 6 else "1D4ED8"
    maj_l, maj_ea, min_l, min_ea = font_scheme["major_latin"], font_scheme["major_ea"], font_scheme["minor_latin"], font_scheme["minor_ea"]
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
        '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="OttoSlideTheme">'
        '<a:themeElements><a:clrScheme name="Otto">'
        '<a:dk1><a:sysClr val="windowText" lastClr="000000"/></a:dk1><a:lt1><a:sysClr val="window" lastClr="FFFFFF"/></a:lt1>'
        '<a:dk2><a:srgbClr val="1E293B"/></a:dk2><a:lt2><a:srgbClr val="F4F6F9"/></a:lt2>'
        f'<a:accent1><a:srgbClr val="{acc}"/></a:accent1>'
        '<a:accent2><a:srgbClr val="0F766E"/></a:accent2><a:accent3><a:srgbClr val="B45309"/></a:accent3>'
        '<a:accent4><a:srgbClr val="BE2C2C"/></a:accent4><a:accent5><a:srgbClr val="6C3DB5"/></a:accent5>'
        '<a:accent6><a:srgbClr val="237435"/></a:accent6>'
        f'<a:hlink><a:srgbClr val="{acc}"/></a:hlink><a:folHlink><a:srgbClr val="6C3DB5"/></a:folHlink></a:clrScheme>'
        f'<a:fontScheme name="OttoFonts"><a:majorFont><a:latin typeface="{maj_l}"/><a:ea typeface="{maj_ea}"/><a:cs typeface=""/></a:majorFont>'
        f'<a:minorFont><a:latin typeface="{min_l}"/><a:ea typeface="{min_ea}"/><a:cs typeface=""/></a:minorFont></a:fontScheme>'
        '<a:fmtScheme name="OttoFmt"><a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>'
        '<a:lnStyleLst><a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>'
        '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
        '<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>'
    )


ROOT_RELS_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/><Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/></Relationships>'
PRES_PROPS_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:presProps xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"/>'
VIEW_PROPS_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:viewProps xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"/>'
TABLE_STYLES_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><a:tblStyleLst xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" def="{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}"/>'
SLIDE_MASTER_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:sldMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:cSld><p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/></p:bgRef></p:bg><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr></p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/><p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rIdLayout1"/></p:sldLayoutIdLst></p:sldMaster>'
SLIDE_MASTER_RELS_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rIdLayout1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/><Relationship Id="rIdTheme1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/></Relationships>'
SLIDE_LAYOUT_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" type="blank" preserve="1"><p:cSld name="Blank"><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr></p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'
SLIDE_LAYOUT_RELS_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rIdMaster1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/></Relationships>'
