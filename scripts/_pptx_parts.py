#!/usr/bin/env python3
"""Shared OOXML (.pptx) units, CSS color/rule parsers, media registry, font schemes, and XML parts."""
from __future__ import annotations

import base64
import hashlib
import io
from pathlib import Path
import re
from typing import Any
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile

SAFE_ZIP_COMPRESS = frozenset({zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED})


def safe_zip_check(zf: zipfile.ZipFile, *, max_entries: int = 5000, max_total_bytes: int = 100_000_000) -> None:
    infos = zf.infolist()
    if len(infos) > max_entries:
        raise ValueError("压缩包内文件过多，请拆分后再导入。")
    total = 0
    for info in infos:
        if info.compress_type not in SAFE_ZIP_COMPRESS:
            raise ValueError(f"不支持的压缩方式 ({info.compress_type})，请重新保存标准 ZIP。")
        total += max(0, info.file_size)
        if total > max_total_bytes:
            raise ValueError("文档解压后过大，请按章节拆分。")


def safe_zip_read(zf: zipfile.ZipFile, name: str, *, part_limit: int, total_state: list[int] | None = None, total_limit: int | None = None) -> bytes:
    info = zf.getinfo(name)
    if info.compress_type not in SAFE_ZIP_COMPRESS:
        raise ValueError(f"不支持的压缩方式 ({info.compress_type})，请重新保存标准 ZIP。")
    if info.file_size > part_limit:
        raise ValueError(f"文件 {name} 超过大小限制。")
    chunks, read_len = [], 0
    prior = total_state[0] if total_state is not None else 0
    with zf.open(info, "r") as fp:
        while buf := fp.read(65536):
            read_len += len(buf)
            if read_len > part_limit:
                raise ValueError(f"文件 {name} 实际解压大小超过限制。")
            if total_limit is not None and prior + read_len > total_limit:
                raise ValueError("文档解压后总大小超过限制，请按章节拆分。")
            chunks.append(buf)
    if total_state is not None:
        total_state[0] = prior + read_len
    return b"".join(chunks)

import _color_oklch as okc
from _deck_css import _split_css_top_level, iter_screen_css_rules, resolve_css_vars
from _visual_styles import is_otto_style_plate_url
from _asset_root import ASSETS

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
_XML10_ILLEGAL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
_PARA_SPLIT_RE = re.compile(r"\r\n|\r|\n|\u2029")
_LINE_BR_SPLIT_RE = re.compile(r"[\x0b\x0c\u2028]")
_FORBIDDEN_XML_DECL_RE = re.compile(rb"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)

DEFAULT_MAX_XML_PART_BYTES = 16 * 1024 * 1024
DEFAULT_MAX_MEDIA_PART_BYTES = 64 * 1024 * 1024
DEFAULT_MAX_TOTAL_BYTES = 256 * 1024 * 1024
DEFAULT_MAX_MEDIA_PARTS = 500


class BoundedOpcReader:
    """Shared budgeted OPC ZIP reader blocking oversize decompression, DTD/entities, and malformed XML."""

    def __init__(
        self, zf: zipfile.ZipFile, *, max_xml_part_bytes: int = DEFAULT_MAX_XML_PART_BYTES,
        max_media_part_bytes: int = DEFAULT_MAX_MEDIA_PART_BYTES,
        max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES, max_media_parts: int = DEFAULT_MAX_MEDIA_PARTS,
    ) -> None:
        self.zf, self.names = zf, set(zf.namelist())
        self.max_xml_part_bytes, self.max_media_part_bytes = max_xml_part_bytes, max_media_part_bytes
        self.max_total_bytes, self.max_media_parts = max_total_bytes, max_media_parts
        self.total_read = self.media_parts_read = 0

    def read_bytes(self, part_name: str, *, part_limit: int, is_media: bool = False) -> bytes:
        info = self.zf.getinfo(part_name)
        if info.compress_type not in SAFE_ZIP_COMPRESS:
            raise ValueError(f"PPTX part {part_name!r} uses unsupported compression type {info.compress_type}")
        if info.file_size > part_limit:
            raise ValueError(f"PPTX part {part_name!r} uncompressed size ({info.file_size} B) exceeds budget ({part_limit} B)")
        if self.total_read + info.file_size > self.max_total_bytes:
            raise ValueError(f"PPTX cumulative uncompressed read exceeds budget ({self.max_total_bytes} B) at {part_name!r}")
        if is_media:
            if self.media_parts_read + 1 > self.max_media_parts:
                raise ValueError(f"PPTX embedded media part count exceeds budget ({self.max_media_parts})")
            self.media_parts_read += 1
        chunks, part_read = [], 0
        with self.zf.open(info, "r") as fp:
            while buf := fp.read(65536):
                part_read += len(buf)
                if part_read > part_limit:
                    raise ValueError(f"PPTX part {part_name!r} actual stream exceeds budget ({part_limit} B)")
                if self.total_read + part_read > self.max_total_bytes:
                    raise ValueError(f"PPTX cumulative uncompressed stream exceeds budget ({self.max_total_bytes} B)")
                chunks.append(buf)
        self.total_read += part_read
        return b"".join(chunks)

    def read_xml_bytes_and_tree(self, part_name: str) -> tuple[bytes, ET.Element]:
        raw = self.read_bytes(part_name, part_limit=self.max_xml_part_bytes, is_media=False)
        if _FORBIDDEN_XML_DECL_RE.search(raw[:8192]):
            raise ValueError(f"Forbidden XML DTD/ENTITY declaration in {part_name!r}")
        try:
            return raw, ET.fromstring(raw)
        except ET.ParseError as exc:
            raise ValueError(f"Malformed XML in {part_name}: {exc}") from exc

    def read_xml(self, part_name: str) -> ET.Element:
        return self.read_xml_bytes_and_tree(part_name)[1]


def px_emu(px: float) -> int:
    return max(0, round(float(px) * EMU_PER_PX))


def px_sz_hundredths(px: float) -> int:
    return round(max(6.0, min(220.0, float(px) * PT_PER_PX)) * 100.0)


def sanitize_xml10_text(val: Any, *, collapse_controls_to_space: bool = False) -> str:
    s = "" if val is None else str(val)
    if collapse_controls_to_space:
        s = re.sub(r"[\r\n\t\x0b\x0c\u2028\u2029]+", " ", s)
    return _XML10_ILLEGAL_RE.sub("", s)


def _xml_esc(val: Any) -> str:
    clean = sanitize_xml10_text(val, collapse_controls_to_space=True)
    return clean.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _xml_text_esc(val: str) -> str:
    clean = _XML10_ILLEGAL_RE.sub("", val)
    return clean.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_txbody_paras_xml(raw_text: Any, *, rpr_xml: str, ppr_xml: str = "") -> str:
    """Serialize text into DrawingML `<a:p>`/`<a:r>`/`<a:br>` while stripping illegal XML 1.0 chars."""
    s = "" if raw_text is None else str(raw_text)
    paras = _PARA_SPLIT_RE.split(s) or [""]
    p_xml_list: list[str] = []
    for para in paras:
        segs = _LINE_BR_SPLIT_RE.split(para)
        runs_xml: list[str] = []
        for idx, seg in enumerate(segs):
            if idx > 0:
                runs_xml.append(f"<a:br>{rpr_xml}</a:br>")
            clean_seg = _XML10_ILLEGAL_RE.sub("", seg)
            if clean_seg or len(segs) == 1:
                sp_attr = ' xml:space="preserve"' if (clean_seg[:1].isspace() or clean_seg[-1:].isspace()) else ""
                runs_xml.append(f"<a:r>{rpr_xml}<a:t{sp_attr}>{_xml_text_esc(clean_seg)}</a:t></a:r>")
        if not runs_xml:
            runs_xml.append(f"<a:r>{rpr_xml}<a:t/></a:r>")
        p_xml_list.append(f"<a:p>{ppr_xml}{''.join(runs_xml)}</a:p>")
    return "".join(p_xml_list)


def _parse_num(val: str | None, default: float = 0.0, tokens: dict[str, str] | None = None) -> float:
    if not val:
        return default
    expanded = resolve_css_vars(str(val), tokens)
    m = re.search(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", expanded)
    return float(m.group(0)) if m else default


def _parse_inline_style(raw: str | None) -> dict[str, str]:
    return {k.strip().lower(): v.strip() for k, v in CSS_PROP_RE.findall(raw)} if raw else {}


def resolve_css_paint(raw: str | None, tokens: dict[str, str], bg_hex: str = "FFFFFF") -> tuple[str, str | None]:
    """Resolve CSS paint into `('color'|'none'|'transparent'|'unset'|'invalid', uppercase_hex6_or_none)`."""
    if raw is None:
        return "unset", None
    s = re.sub(r"\s*!important\s*$", "", resolve_css_vars(raw, tokens).strip(), flags=re.IGNORECASE).strip()
    if s.lower() == "currentcolor":
        ink_raw = tokens.get("--ink")
        return resolve_css_paint(ink_raw, tokens, bg_hex) if ink_raw else ("color", "1E293B")
    kind, rgba = okc.parse_css_color_rgba(s, allow_embedded_hex=False)
    if kind != "color" or rgba is None:
        return kind, None
    r, g, b, a = rgba
    bg_clean = (bg_hex or "FFFFFF").strip().lstrip("#")
    if len(bg_clean) == 3:
        bg_clean = "".join(c * 2 for c in bg_clean)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", bg_clean):
        bg_clean = "FFFFFF"
    if a < 0.999:
        br, bg_g, bb = int(bg_clean[0:2], 16), int(bg_clean[2:4], 16), int(bg_clean[4:6], 16)
        r = round(r * a + br * (1.0 - a))
        g = round(g * a + bg_g * (1.0 - a))
        b = round(b * a + bb * (1.0 - a))
    return "color", f"{max(0, min(255, r)):02X}{max(0, min(255, g)):02X}{max(0, min(255, b)):02X}"


def resolve_color_hex(raw: str | None, tokens: dict[str, str], bg_hex: str = "FFFFFF", default: str | None = None) -> str | None:
    kind, hex6 = resolve_css_paint(raw, tokens, bg_hex)
    if kind == "color":
        return hex6
    if kind in ("none", "transparent"):
        return None
    return default


def parse_css_tokens_and_rules(html_text: str) -> tuple[dict[str, str], dict[tuple[int | None, str], dict[str, str]]]:
    tokens: dict[str, str] = {}
    rules: dict[tuple[int | None, str], dict[str, str]] = {}
    full_css = "\n".join(re.findall(r"<style\b[^>]*>(.*?)</style>", html_text, re.I | re.S))
    for prelude, body in iter_screen_css_rules(full_css):
        props: dict[str, str] = {}
        for decl in _split_css_top_level(body, ";"):
            if ":" not in decl:
                continue
            k, v = decl.split(":", 1)
            kl, vs = k.strip().lower(), v.strip()
            if kl and vs:
                props[kl] = vs
        if not props:
            continue
        for sel in _split_css_top_level(prelude, ","):
            s = sel.strip()
            if not s:
                continue
            if s == ":root":
                for k, v in props.items():
                    if k.startswith("--"):
                        tokens[k] = v
                continue
            if m_self := re.fullmatch(r'(?:section)?\.slide\[data-slide="(\d+)"\]', s):
                rules.setdefault((int(m_self.group(1)), ":slide"), {}).update(props)
                continue
            m_scoped = re.match(r'(?:section)?\.slide\[data-slide="(\d+)"\]\s+(.+)$', s)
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

    def _register_data_uri(self, raw_uri: str, slide_num: int) -> dict[str, Any] | None:
        if ";base64," not in raw_uri:
            self.dropped.append({"slide": slide_num, "src": raw_uri[:64]})
            return None
        head, b64_data = raw_uri.split(";base64,", 1)
        mime = head[5:].split(";", 1)[0].strip().lower()
        ext = {"image/png": "png", "image/jpeg": "jpg", "image/jpg": "jpg", "image/gif": "gif", "image/webp": "webp"}.get(mime)
        if not ext:
            self.dropped.append({"slide": slide_num, "src": raw_uri[:64]})
            return None
        try:
            blob = base64.b64decode("".join(b64_data.split()), validate=True)
        except Exception:
            self.dropped.append({"slide": slide_num, "src": raw_uri[:64]})
            return None
        if ext == "webp":
            if not (HAS_PILLOW and Image is not None and len(blob) >= 12 and blob.startswith(b"RIFF") and blob[8:12] == b"WEBP"):
                self.dropped.append({"slide": slide_num, "src": raw_uri[:64]})
                return None
            with Image.open(io.BytesIO(blob)) as im:
                buf = io.BytesIO()
                im.convert("RGBA").save(buf, format="PNG")
                blob, ext = buf.getvalue(), "png"
        valid_magic = (
            (ext == "png" and blob.startswith(b"\x89PNG\r\n\x1a\n"))
            or (ext == "jpg" and blob.startswith(b"\xff\xd8\xff"))
            or (ext == "gif" and blob.startswith((b"GIF87a", b"GIF89a")))
        )
        if not valid_magic:
            self.dropped.append({"slide": slide_num, "src": raw_uri[:64]})
            return None
        return self.register_blob(blob, ext)

    def register(self, raw_src: str, slide_num: int) -> dict[str, Any] | None:
        raw_strip = (raw_src or "").strip()
        if raw_strip.lower().startswith("data:"):
            return self._register_data_uri(raw_strip, slide_num)
        clean_src = urllib.parse.unquote(raw_strip.split("?", 1)[0].split("#", 1)[0]).strip()
        if not clean_src or clean_src.startswith(("http://", "https://")):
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
        return self.register_blob(blob, ext)

    def register_blob(self, blob: bytes, ext: str = "png") -> dict[str, Any]:
        clean_ext = "jpg" if ext.lower().lstrip(".") == "jpeg" else (ext.lower().lstrip(".") or "png")
        digest = hashlib.sha256(blob).hexdigest()
        if digest in self.by_hash:
            return self.by_hash[digest]
        idx = len(self.items) + 1
        rec = {
            "index": idx, "name": f"image{idx}.{clean_ext}", "ext": clean_ext,
            "mime": "image/jpeg" if clean_ext == "jpg" else f"image/{clean_ext}",
            "blob": blob, "sha256": digest,
        }
        self.by_hash[digest] = rec
        self.items.append(rec)
        return rec


def bind_slide_media(slides: list[dict[str, Any]], assets_root: Path) -> _MediaRegistry:
    """Resolve the exact embeddable media and per-slide background provenance."""
    registry = _MediaRegistry(assets_root)
    # Browser playback uses a live canvas. Only its exact bundled poster can
    # be exchanged for the matching Office loop. Respect picture replacements.
    trails = {}
    for number, slide in enumerate(slides, 1):
        baked = slide.get("_baked_bg_bytes")
        if isinstance(baked, (bytes, bytearray)) and baked:
            baked_ext = str(slide.get("_baked_bg_ext") or "jpg")
            rec = registry.register_blob(bytes(baked), baked_ext)
            slide["_bg_media_rec"] = rec
            slide["_bg_source"] = "baked"
            slide["_bg_sha256"] = rec["sha256"]
        elif slide.get("bg_image"):
            rec = registry.register(slide["bg_image"], number)
            slide["_bg_media_rec"] = rec
            slide["_bg_source"] = ("static_plate" if is_otto_style_plate_url(slide["bg_image"]) else "user_bg") if rec else "solid"
            slide["_bg_sha256"] = rec["sha256"] if rec else ""
        else:
            slide["_bg_media_rec"] = None
            slide["_bg_source"] = "solid"
            slide["_bg_sha256"] = ""
        for element in slide["elements"]:
            if element.get("kind") == "image":
                src = element.get("src", "")
                trail = element.get("light_trail")
                if trail in ("knot", "wave", "sky", "city", "stack"):
                    if trail not in trails:
                        root = ASSETS / "themes/creative"
                        poster, loop = root / (trail+".png"), root / (trail+".gif")
                        if poster.is_file() and loop.is_file():
                            expected = "data:image/png;base64," + base64.b64encode(
                                poster.read_bytes()).decode("ascii")
                            if src == expected:
                                trails[trail] = (expected, registry.register_blob(loop.read_bytes(), "gif"))
                    if trail in trails and src == trails[trail][0]:
                        element["_media_rec"] = trails[trail][1]
                        continue
                element["_media_rec"] = registry.register(src, number)
    return registry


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
