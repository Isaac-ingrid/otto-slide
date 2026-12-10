#!/usr/bin/env python3
"""Universal HTML / SVG / Manifest to Native Editable OOXML (.pptx) Compiler for otto-slide.

Compiles multi-slide HTML decks (`web/index.html`, across `16:9`, `3:4`, `9:16`, `1:1`)
or pre-extracted JSON manifests (`--from-manifest`) into 100% natively editable `.pptx`
presentations with:
  - Zero rasterized text: headings, paragraphs, KPI numbers, headers, and SVG `<text>`
    nodes become editable DrawingML text shapes (`<p:sp>`) with CJK + Latin font mapping
    and `spc="0"` tracking safety.
  - Native inline `<svg viewBox="...">` vector primitive compilation: `<rect>`, `<circle>`,
    `<ellipse>`, `<line>`, straight `<path>`, `<polygon>`, and `<text>` compile directly
    into crisp PowerPoint vector shapes (`roundRect`, `ellipse`, `line`, `custGeom`).
  - Native editable tables (`<p:graphicFrame><a:tbl>`) for Swiss ledger `<table>` elements.
  - Locked `<p:bg>` background color or SHA-256 deduplicated backdrop plate (`bg_image`),
    deduplicated `<p:pic>` media images, speaker notes (`notesSlideN.xml`), and Keynote /
    PowerPoint Morph transitions (`!!<id>` + `<p159:morph option="byObject"/>`).
  - Progressive DOM geometry: uses Playwright headless Chromium (`Range.getClientRects()`)
    when installed, and falls back seamlessly to a built-in deterministic HTML/CSS/SVG
    layout compiler (`--no-browser` or bare Python stdlib + optional Pillow) with zero
    dependency on `python-pptx`.

Usage:
  python scripts/html_to_pptx.py --html web/index.html --out dist/deck.pptx --audit [--no-browser] [--json]
  python scripts/html_to_pptx.py --from-manifest deck-manifest.json --out dist/deck.pptx --audit [--json]
"""
from __future__ import annotations

import argparse
import hashlib
import html as html_lib
from html.parser import HTMLParser
import io
import json
import math
import posixpath
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
from _pptx_dom import EXTRACT_JS
import _layout_guards as lg
import _runtime_utils as ru

try:
    from PIL import Image
    HAS_PILLOW = True
except ImportError:
    HAS_PILLOW = False

try:
    import playwright.sync_api as pw_sync
    HAS_PLAYWRIGHT = True
except ImportError:
    HAS_PLAYWRIGHT = False

EMU_PER_PX = 6350.0  # 914,400 EMU/in / 144 px/in (1920px -> 13.333 in, 1080px -> 7.5 in)
PT_PER_PX = 0.5      # 2 HTML px = 1 PowerPoint pt

RATIO_CANVAS_PX: dict[str, tuple[int, int]] = {
    "16:9": (1920, 1080),
    "3:4": (1080, 1440),
    "9:16": (1080, 1920),
    "1:1": (1440, 1440),
    "1920x1080": (1920, 1080),
    "1080x1440": (1080, 1440),
    "1080x1920": (1080, 1920),
    "1440x1440": (1440, 1440),
}

HEX_COLOR_RE = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
RGB_COLOR_RE = re.compile(
    r"rgba?\(\s*(\d{1,3})\s*[,\s]\s*(\d{1,3})\s*[,\s]\s*(\d{1,3})(?:\s*[,/]\s*([0-9.]+))?\s*\)",
    re.IGNORECASE,
)
VAR_RE = re.compile(r"var\(\s*(--[a-zA-Z0-9_-]+)\s*(?:,\s*([^)]+))?\)")
URL_BG_RE = re.compile(r"url\(\s*['\"]?([^'\")]+)['\"]?\s*\)", re.IGNORECASE)
ROOT_VARS_RE = re.compile(r":root\s*\{([^}]+)\}", re.DOTALL)
CSS_PROP_RE = re.compile(r"([a-zA-Z-]+|--[a-zA-Z0-9_-]+)\s*:\s*([^;]+)")


def px_emu(px: float) -> int:
    return max(0, round(float(px) * EMU_PER_PX))


def px_sz_hundredths(px: float) -> int:
    """Convert HTML font-size px to OOXML `sz` (hundredths of a point; 2px = 1pt = 100)."""
    pt = max(6.0, min(220.0, float(px) * PT_PER_PX))
    return round(pt * 100.0)


def _xml_esc(val: Any) -> str:
    return (
        str(val)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def resolve_color_hex(raw: str | None, tokens: dict[str, str], bg_hex: str = "FFFFFF", default: str | None = None) -> str | None:
    """Resolve CSS hex, rgb/rgba (alpha-blended over bg_hex), or var(--token) to a 6-char uppercase RGB hex without '#'."""
    if not raw:
        return default
    s = raw.strip()
    for _ in range(4):
        m_var = VAR_RE.search(s)
        if not m_var:
            break
        t_name = m_var.group(1).strip().lower()
        fallback = (m_var.group(2) or "").strip()
        s = tokens.get(t_name) or fallback
    s_low = s.strip().lower()
    if not s_low or s_low in ("none", "transparent", "inherit", "initial"):
        return default
    if s_low == "currentcolor":
        return resolve_color_hex(tokens.get("--ink"), tokens, bg_hex, default or "1E293B")

    m_hex = HEX_COLOR_RE.search(s)
    if m_hex:
        h = m_hex.group(1)
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return h.upper()

    m_rgb = RGB_COLOR_RE.search(s)
    if m_rgb:
        r = max(0, min(255, int(m_rgb.group(1))))
        g = max(0, min(255, int(m_rgb.group(2))))
        b = max(0, min(255, int(m_rgb.group(3))))
        alpha_s = m_rgb.group(4)
        if alpha_s is not None:
            a = max(0.0, min(1.0, float(alpha_s)))
            if a <= 0.02:
                return None
            if a < 0.99 and len(bg_hex) == 6:
                br, bg_g, bb = int(bg_hex[0:2], 16), int(bg_hex[2:4], 16), int(bg_hex[4:6], 16)
                r = round(r * a + br * (1.0 - a))
                g = round(g * a + bg_g * (1.0 - a))
                b = round(b * a + bb * (1.0 - a))
        return f"{r:02X}{g:02X}{b:02X}"

    named = {"white": "FFFFFF", "black": "000000"}
    return named.get(s_low, default)


def parse_css_tokens_and_rules(html_text: str) -> tuple[dict[str, str], dict[tuple[int | None, str], dict[str, str]]]:
    """Extract `:root` custom properties and simple `.class` / `.slide[data-slide="N"] .class` declarations."""
    tokens: dict[str, str] = {}
    for m in ROOT_VARS_RE.finditer(html_text):
        for k, v in CSS_PROP_RE.findall(m.group(1)):
            if k.startswith("--"):
                tokens[k.strip().lower()] = v.strip()

    rules: dict[tuple[int | None, str], dict[str, str]] = {}
    style_blocks = re.findall(r"<style\b[^>]*>(.*?)</style>", html_text, re.I | re.S)
    full_css = "\n".join(style_blocks)
    full_css = re.sub(r"/\*.*?\*/", "", full_css, flags=re.S)
    for m_rule in re.finditer(r"([^{}@]+)\{([^{}]+)\}", full_css):
        sel_raw = m_rule.group(1).strip()
        props = {k.strip().lower(): v.strip() for k, v in CSS_PROP_RE.findall(m_rule.group(2))}
        if not props:
            continue
        for sel in sel_raw.split(","):
            s = sel.strip()
            m_scoped = re.match(r'\.slide\[data-slide="(\d+)"\]\s+(.+)$', s)
            slide_scope = int(m_scoped.group(1)) if m_scoped else None
            rest = m_scoped.group(2).strip() if m_scoped else s
            key = (slide_scope, rest)
            rules.setdefault(key, {}).update(props)
    return tokens, rules


def detect_canvas_size(html_text: str, ratio: str | None = None, width: int | None = None, height: int | None = None) -> tuple[int, int]:
    if width and height and width > 0 and height > 0:
        return int(width), int(height)
    if ratio:
        tok = ratio.strip().lower().replace("×", "x").replace("/", ":")
        if tok in RATIO_CANVAS_PX:
            return RATIO_CANVAS_PX[tok]
        m = re.fullmatch(r"(\d+)x(\d+)", tok)
        if m:
            return int(m.group(1)), int(m.group(2))
        raise ValueError(f"Unsupported ratio {ratio!r}")
    m_dc = re.search(r'\bdata-canvas\s*=\s*["\'](\d+)x(\d+)["\']', html_text, re.I)
    if m_dc:
        return int(m_dc.group(1)), int(m_dc.group(2))
    m_dr = re.search(r'\bdata-ratio\s*=\s*["\']([^"\']+)["\']', html_text, re.I)
    if m_dr and m_dr.group(1).strip().lower() in RATIO_CANVAS_PX:
        return RATIO_CANVAS_PX[m_dr.group(1).strip().lower()]
    return (1920, 1080)


# ---------------------------------------------------------------------------
# Static HTML + Inline SVG Slide Extractor (works 100% browser-free)
# ---------------------------------------------------------------------------
def _parse_num(val: str | None, default: float = 0.0) -> float:
    if not val:
        return default
    m = re.search(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", str(val))
    return float(m.group(0)) if m else default


def _parse_inline_style(raw: str | None) -> dict[str, str]:
    if not raw:
        return {}
    return {k.strip().lower(): v.strip() for k, v in CSS_PROP_RE.findall(raw)}


class _StaticDeckParser(HTMLParser):
    """Parse assembled `web/index.html` into normalized slide IR dictionaries."""

    TEXT_BLOCK_TAGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6", "p", "li"})

    def __init__(self, tokens: dict[str, str], rules: dict[tuple[int | None, str], dict[str, str]], canvas_w: int, canvas_h: int) -> None:
        super().__init__(convert_charrefs=True)
        self.tokens = tokens
        self.rules = rules
        self.canvas_w = canvas_w
        self.canvas_h = canvas_h
        self.doc_title = "Presentation"
        self._in_doc_title = False
        self._skip_overview = 0
        self._skip_tag = 0

        self.slides: list[dict[str, Any]] = []
        self.cur_slide: dict[str, Any] | None = None
        self.in_header = 0
        self.header_brand: list[str] = []
        self.header_page: list[str] = []
        self._header_role: str | None = None

        self.in_table = False
        self.cur_table_rows: list[list[dict[str, Any]]] = []
        self.cur_row: list[dict[str, Any]] | None = None
        self.cur_cell: dict[str, Any] | None = None

        self.svg_stack: list[dict[str, Any]] = []
        self.cur_svg: dict[str, Any] | None = None
        self.cur_svg_text: dict[str, Any] | None = None

        self.cur_text_block: dict[str, Any] | None = None
        self.div_stack: list[dict[str, Any]] = []

    def _lookup_props(self, slide_num: int, tag: str, classes: list[str], inline_style: str) -> dict[str, str]:
        merged: dict[str, str] = {}
        for scope in (None, slide_num):
            if (scope, tag) in self.rules:
                merged.update(self.rules[(scope, tag)])
            for cls in classes:
                if (scope, f".{cls}") in self.rules:
                    merged.update(self.rules[(scope, f".{cls}")])
                for parent in self.div_stack:
                    for pcls in parent["classes"]:
                        if (scope, f".{pcls} {tag}") in self.rules:
                            merged.update(self.rules[(scope, f".{pcls} {tag}")])
                        if (scope, f".{pcls} .{cls}") in self.rules:
                            merged.update(self.rules[(scope, f".{pcls} .{cls}")])
        merged.update(_parse_inline_style(inline_style))
        return merged

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        amap = {k.lower(): (v or "") for k, v in attrs}
        classes = [c for c in amap.get("class", "").split() if c]

        if tag_l == "title" and self.cur_slide is None and not self.svg_stack:
            self._in_doc_title = True
            return

        if "deck-overview" in classes or amap.get("id") in ("deck-overview", "deck-controls", "deck-notes-hud"):
            self._skip_overview += 1
            return
        if self._skip_overview > 0:
            if tag_l in ("div", "nav", "aside", "section"):
                self._skip_overview += 1
            return

        if tag_l in ("style", "script"):
            self._skip_tag += 1
            return
        if self._skip_tag > 0:
            return

        if tag_l == "section" and ("slide" in classes or "data-slide" in amap):
            s_num = int(amap.get("data-slide") or (len(self.slides) + 1))
            bg_attr = amap.get("data-bg") or "#FFFFFF"
            bg_hex = resolve_color_hex(bg_attr, self.tokens, "FFFFFF", "FFFFFF") or "FFFFFF"
            st_raw = amap.get("style", "")
            m_url = URL_BG_RE.search(st_raw)
            bg_image = m_url.group(1).strip() if m_url else ""
            self.cur_slide = {
                "slide_number": s_num,
                "bg_hex": bg_hex,
                "bg_image": bg_image,
                "polarity": amap.get("data-polarity") or "light",
                "notes": amap.get("data-notes", "").strip(),
                "transition": amap.get("data-transition", "auto"),
                "elements": [],
                "_cursor_y": 136.0,
                "_stat_cursor_y": 420.0,
                "_has_split": False,
            }
            return

        if self.cur_slide is None:
            return

        s_num = self.cur_slide["slide_number"]
        bg_hex = self.cur_slide["bg_hex"]

        # Header handling
        if tag_l == "header" or "slide-header" in classes:
            self.in_header += 1
            self.header_brand = []
            self.header_page = []
            return
        if self.in_header > 0:
            if "brand-name" in classes:
                self._header_role = "brand"
            elif "page-num" in classes:
                self._header_role = "page"
            elif tag_l == "img" and amap.get("src"):
                self.cur_slide["elements"].append(
                    {"kind": "image", "src": amap["src"], "x": 112.0, "y": 54.0, "w": 120.0, "h": 42.0}
                )
            return

        # SVG handling
        if tag_l == "svg":
            vb_raw = amap.get("viewbox") or "0 0 800 480"
            vb_nums = [float(t) for t in re.split(r"[\s,]+", vb_raw.strip()) if t]
            if len(vb_nums) != 4 or vb_nums[2] <= 0 or vb_nums[3] <= 0:
                vb_nums = [0.0, 0.0, 800.0, 480.0]
            is_hidden = amap.get("aria-hidden", "").lower() == "true"
            svg_obj = {
                "kind": "svg",
                "hidden": is_hidden,
                "vb": vb_nums,
                "primitives": [],
                "morph_id": amap.get("data-morph-id", "").strip(),
            }
            self.svg_stack.append(svg_obj)
            if len(self.svg_stack) == 1:
                self.cur_svg = svg_obj
            return

        if self.cur_svg is not None:
            if tag_l in ("title", "desc", "defs", "symbol"):
                self._skip_tag += 1
                return
            if self.cur_svg["hidden"]:
                return
            st_props = _parse_inline_style(amap.get("style"))
            fill_raw = amap.get("fill") or st_props.get("fill")
            stroke_raw = amap.get("stroke") or st_props.get("stroke")
            sw = _parse_num(amap.get("stroke-width") or st_props.get("stroke-width"), 1.5 if stroke_raw else 0.0)
            dash = bool(amap.get("stroke-dasharray") or st_props.get("stroke-dasharray"))
            if tag_l == "rect":
                self.cur_svg["primitives"].append({
                    "p": "rect",
                    "x": _parse_num(amap.get("x")),
                    "y": _parse_num(amap.get("y")),
                    "w": _parse_num(amap.get("width")),
                    "h": _parse_num(amap.get("height")),
                    "rx": _parse_num(amap.get("rx")),
                    "fill": resolve_color_hex(fill_raw, self.tokens, bg_hex, resolve_color_hex("var(--ink)", self.tokens, bg_hex, "1E293B") if fill_raw is None else None),
                    "stroke": resolve_color_hex(stroke_raw, self.tokens, bg_hex, None),
                    "sw": sw,
                    "dash": dash,
                })
            elif tag_l in ("circle", "ellipse"):
                cx = _parse_num(amap.get("cx"))
                cy = _parse_num(amap.get("cy"))
                rx = _parse_num(amap.get("r"), _parse_num(amap.get("rx"), 12.0))
                ry = _parse_num(amap.get("r"), _parse_num(amap.get("ry"), rx))
                self.cur_svg["primitives"].append({
                    "p": "ellipse",
                    "x": cx - rx,
                    "y": cy - ry,
                    "w": rx * 2.0,
                    "h": ry * 2.0,
                    "fill": resolve_color_hex(fill_raw, self.tokens, bg_hex, None),
                    "stroke": resolve_color_hex(stroke_raw, self.tokens, bg_hex, None),
                    "sw": sw,
                })
            elif tag_l == "line":
                self.cur_svg["primitives"].append({
                    "p": "line",
                    "x1": _parse_num(amap.get("x1")),
                    "y1": _parse_num(amap.get("y1")),
                    "x2": _parse_num(amap.get("x2")),
                    "y2": _parse_num(amap.get("y2")),
                    "stroke": resolve_color_hex(stroke_raw, self.tokens, bg_hex, "1E293B"),
                    "sw": max(1.0, sw),
                    "dash": dash,
                })
            elif tag_l == "path":
                d_str = amap.get("d", "").strip()
                pts = [float(n) for n in re.findall(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", d_str)]
                if re.fullmatch(r"[MmLlHhVvZz0-9.,\s+-]+", d_str) and len(pts) >= 4:
                    # Decompose simple orthogonal/polyline M/L paths into line segments
                    cmds = re.findall(r"([MmLl])\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))[\s,]+([+-]?(?:\d+(?:\.\d*)?|\.\d+))", d_str)
                    stroke_col = resolve_color_hex(stroke_raw, self.tokens, bg_hex, "1E293B")
                    for idx_c in range(len(cmds) - 1):
                        if cmds[idx_c + 1][0].upper() == "L":
                            self.cur_svg["primitives"].append({
                                "p": "line",
                                "x1": float(cmds[idx_c][1]),
                                "y1": float(cmds[idx_c][2]),
                                "x2": float(cmds[idx_c + 1][1]),
                                "y2": float(cmds[idx_c + 1][2]),
                                "stroke": stroke_col,
                                "sw": max(1.5, sw),
                                "dash": dash,
                            })
            elif tag_l == "polygon":
                raw_pts = [float(n) for n in re.findall(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", amap.get("points", ""))]
                pairs = [(raw_pts[i], raw_pts[i + 1]) for i in range(0, len(raw_pts) - 1, 2)]
                if len(pairs) >= 3:
                    self.cur_svg["primitives"].append({
                        "p": "polygon",
                        "points": pairs,
                        "fill": resolve_color_hex(fill_raw, self.tokens, bg_hex, "1E293B"),
                        "stroke": resolve_color_hex(stroke_raw, self.tokens, bg_hex, None),
                        "sw": sw,
                    })
            elif tag_l == "text":
                fs = _parse_num(amap.get("font-size") or st_props.get("font-size"), 22.0)
                fw = amap.get("font-weight") or st_props.get("font-weight") or "400"
                bold = fw in ("bold", "700", "800", "900") or (_parse_num(fw) >= 650)
                self.cur_svg_text = {
                    "p": "text",
                    "x": _parse_num(amap.get("x")),
                    "y": _parse_num(amap.get("y")),
                    "fs": fs,
                    "bold": bold,
                    "anchor": (amap.get("text-anchor") or st_props.get("text-anchor") or "start").strip().lower(),
                    "color": resolve_color_hex(fill_raw or st_props.get("color"), self.tokens, bg_hex, "1E293B") or "1E293B",
                    "chunks": [],
                }
            return

        # Table handling
        if tag_l == "table":
            self.in_table = True
            self.cur_table_rows = []
            return
        if self.in_table:
            if tag_l == "tr":
                self.cur_row = []
            elif tag_l in ("th", "td") and self.cur_row is not None:
                self.cur_cell = {"is_header": tag_l == "th", "chunks": [], "bold": tag_l == "th", "accent": False}
            elif tag_l in ("strong", "b") and self.cur_cell is not None:
                self.cur_cell["bold"] = True
            elif "swiss-highlight" in classes and self.cur_cell is not None:
                self.cur_cell["accent"] = True
                self.cur_cell["bold"] = True
            return

        if tag_l == "img" and amap.get("src"):
            props = self._lookup_props(s_num, tag_l, classes, amap.get("style", ""))
            ix = _parse_num(props.get("left"), 1080.0)
            iy = _parse_num(props.get("top"), self.cur_slide["_cursor_y"])
            iw = _parse_num(props.get("width") or amap.get("width"), 640.0)
            ih = _parse_num(props.get("height") or amap.get("height"), 420.0)
            self.cur_slide["elements"].append({
                "kind": "image",
                "src": amap["src"],
                "x": ix,
                "y": iy,
                "w": iw,
                "h": ih,
                "morph_id": amap.get("data-morph-id", "").strip(),
            })
            return

        if tag_l == "div":
            props = self._lookup_props(s_num, tag_l, classes, amap.get("style", ""))
            toks = lg.class_tokens(classes)
            if "split" in toks:
                self.cur_slide["_has_split"] = True
            is_kpi = ("kpi" in toks) and not (toks & {"split", "box", "stat", "stats", "grid", "chart"})
            self.div_stack.append({"classes": classes, "tokens": toks, "props": props, "morph_id": amap.get("data-morph-id", "").strip()})
            if is_kpi and self.cur_text_block is None:
                fs = _parse_num(props.get("font-size"), 160.0)
                col = resolve_color_hex(props.get("color"), self.tokens, bg_hex, resolve_color_hex("var(--accent)", self.tokens, bg_hex, "1D4ED8"))
                self.cur_text_block = {
                    "kind": "text",
                    "tag": "kpi",
                    "fs": fs,
                    "bold": True,
                    "color": col or "1D4ED8",
                    "morph_id": amap.get("data-morph-id", "").strip(),
                    "chunks": [],
                    "props": props,
                }
            return

        if tag_l in self.TEXT_BLOCK_TAGS and self.cur_text_block is None:
            props = self._lookup_props(s_num, tag_l, classes, amap.get("style", ""))
            default_fs = {"h1": 96.0, "h2": 56.0, "h3": 40.0, "p": 28.0, "li": 26.0}.get(tag_l, 28.0)
            fs = _parse_num(props.get("font-size"), default_fs)
            fw = props.get("font-weight", "800" if tag_l in ("h1", "h2", "h3") else "400")
            bold = fw in ("bold", "700", "800", "900") or (_parse_num(fw) >= 650) or tag_l in ("h1", "h2", "h3")
            default_var = "var(--ink)" if tag_l in ("h1", "h2", "h3", "li") else "var(--ink-muted)"
            col = resolve_color_hex(props.get("color") or default_var, self.tokens, bg_hex, "1E293B")
            self.cur_text_block = {
                "kind": "text",
                "tag": tag_l,
                "fs": fs,
                "bold": bold,
                "color": col or "1E293B",
                "morph_id": amap.get("data-morph-id", "").strip(),
                "chunks": [],
                "props": props,
            }

    def handle_data(self, data: str) -> None:
        if self._in_doc_title:
            self.doc_title = data.strip() or self.doc_title
            return
        if self._skip_overview > 0 or self._skip_tag > 0 or self.cur_slide is None:
            return
        if self.in_header > 0:
            if self._header_role == "brand":
                self.header_brand.append(data)
            elif self._header_role == "page":
                self.header_page.append(data)
            return
        if self.cur_svg_text is not None:
            self.cur_svg_text["chunks"].append(data)
            return
        if self.cur_cell is not None:
            self.cur_cell["chunks"].append(data)
            return
        if self.cur_text_block is not None:
            self.cur_text_block["chunks"].append(data)

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l == "title" and self._in_doc_title:
            self._in_doc_title = False
            return
        if self._skip_overview > 0:
            if tag_l in ("div", "nav", "aside", "section"):
                self._skip_overview -= 1
            return
        if self._skip_tag > 0:
            if tag_l in ("style", "script", "title", "desc", "defs", "symbol"):
                self._skip_tag -= 1
            return
        if self.cur_slide is None:
            return

        if tag_l == "header" and self.in_header > 0:
            self.in_header -= 1
            self._header_role = None
            b_txt = "".join(self.header_brand).strip()
            p_txt = "".join(self.header_page).strip()
            ink_hex = resolve_color_hex("var(--ink)", self.tokens, self.cur_slide["bg_hex"], "1E293B") or "1E293B"
            mut_hex = resolve_color_hex("var(--ink-muted)", self.tokens, self.cur_slide["bg_hex"], "525866") or "525866"
            if b_txt:
                self.cur_slide["elements"].append({
                    "kind": "text", "tag": "header", "text": b_txt,
                    "x": 112.0, "y": 52.0, "w": 520.0, "h": 44.0,
                    "fs": 25.0, "bold": True, "color": ink_hex, "align": "l",
                })
            if p_txt:
                self.cur_slide["elements"].append({
                    "kind": "text", "tag": "page", "text": p_txt,
                    "x": float(self.canvas_w - 312), "y": 54.0, "w": 200.0, "h": 40.0,
                    "fs": 22.0, "bold": True, "color": mut_hex, "align": "r",
                })
            return
        if self.in_header > 0 and tag_l == "span":
            self._header_role = None
            return

        if self.cur_svg is not None:
            if tag_l == "text" and self.cur_svg_text is not None:
                txt = " ".join("".join(self.cur_svg_text["chunks"]).split())
                if txt:
                    self.cur_svg_text["text"] = txt
                    self.cur_svg["primitives"].append(self.cur_svg_text)
                self.cur_svg_text = None
                return
            if tag_l == "svg" and self.svg_stack:
                popped = self.svg_stack.pop()
                if not self.svg_stack:
                    self.cur_svg = None
                    if not popped["hidden"] and popped["primitives"]:
                        cy = max(240.0, self.cur_slide["_cursor_y"])
                        avail_h = max(320.0, self.canvas_h - cy - 84.0)
                        has_left_kpi = any(e.get("tag") == "kpi" for e in self.cur_slide["elements"]) or bool(self.cur_slide.get("_has_split"))
                        sx = float(self.canvas_w * 0.48) if has_left_kpi else 112.0
                        sw = float(self.canvas_w - sx - 112.0)
                        if has_left_kpi:
                            cy = 180.0
                            avail_h = float(self.canvas_h - 270.0)
                        popped.update({"x": sx, "y": cy, "w": sw, "h": avail_h})
                        self.cur_slide["elements"].append(popped)
                        self.cur_slide["_cursor_y"] = min(float(self.canvas_h - 90), cy + avail_h + 24.0)
                return

        if self.in_table:
            if tag_l in ("th", "td") and self.cur_cell is not None and self.cur_row is not None:
                self.cur_cell["text"] = " ".join("".join(self.cur_cell["chunks"]).split())
                self.cur_row.append(self.cur_cell)
                self.cur_cell = None
            elif tag_l == "tr" and self.cur_row is not None:
                if self.cur_row:
                    self.cur_table_rows.append(self.cur_row)
                self.cur_row = None
            elif tag_l == "table":
                self.in_table = False
                if self.cur_table_rows:
                    ty = max(260.0, self.cur_slide["_cursor_y"] + 16.0)
                    th = min(float(self.canvas_h - ty - 84.0), max(220.0, len(self.cur_table_rows) * 96.0))
                    self.cur_slide["elements"].append({
                        "kind": "table",
                        "x": 112.0,
                        "y": ty,
                        "w": float(self.canvas_w - 224),
                        "h": th,
                        "rows": self.cur_table_rows,
                    })
                    self.cur_slide["_cursor_y"] = ty + th + 24.0
            return

        if tag_l == "div":
            if self.cur_text_block is not None and self.cur_text_block["tag"] == "kpi":
                self._commit_text_block()
            if self.div_stack:
                self.div_stack.pop()
            return

        if self.cur_text_block is not None and tag_l == self.cur_text_block["tag"]:
            self._commit_text_block()
            return

        if tag_l == "section" and self.cur_slide is not None:
            self.cur_slide.pop("_cursor_y", None)
            self.cur_slide.pop("_stat_cursor_y", None)
            self.cur_slide.pop("_has_split", None)
            self.slides.append(self.cur_slide)
            self.cur_slide = None

    def _commit_text_block(self) -> None:
        blk = self.cur_text_block
        self.cur_text_block = None
        if not blk or self.cur_slide is None:
            return
        txt = " ".join("".join(blk["chunks"]).split())
        if not txt:
            return
        props = blk["props"]
        fs = blk["fs"]
        anc_toks = {t for d in self.div_stack for t in d.get("tokens", set())}
        anc_cls = {c.lower() for d in self.div_stack for c in d["classes"]}
        if anc_toks & {"stat", "stats"}:
            x, w = float(self.canvas_w * 0.60), float(self.canvas_w * 0.40 - 112.0)
            y = float(self.cur_slide.get("_stat_cursor_y", 420.0))
            lines = max(1, len(lg.estimate_wrapped_lines(txt, fs, w, bold=blk["bold"])))
            h = max(fs * 1.32 * lines, 48.0)
            self.cur_slide["_stat_cursor_y"] = y + h + 22.0
        else:
            x = _parse_num(props.get("left"), 112.0)
            in_split = "split" in anc_toks
            in_cover_grid = bool(anc_cls & {"ed-grid", "cover-grid", "hero-grid", "asymmetric-grid"})
            w = float(self.canvas_w * 0.40) if in_split else (float(self.canvas_w * 0.50) if in_cover_grid else float(self.canvas_w - 224))
            y = _parse_num(props.get("top"), self.cur_slide["_cursor_y"])
            lines = max(1, len(lg.estimate_wrapped_lines(txt, fs, w, bold=blk["bold"])))
            h = max(fs * 1.38 * lines, 48.0)
            self.cur_slide["_cursor_y"] = y + h + (28.0 if blk["tag"] in ("h1", "h2") else 18.0)

        is_title = blk["tag"] in ("h1", "h2") and not any(e.get("is_title") for e in self.cur_slide["elements"])
        self.cur_slide["elements"].append({
            "kind": "text",
            "tag": blk["tag"],
            "is_title": is_title,
            "text": txt,
            "x": x,
            "y": y,
            "w": w,
            "h": h,
            "fs": fs,
            "bold": blk["bold"],
            "color": blk["color"],
            "align": "l",
            "morph_id": blk["morph_id"],
        })


# ---------------------------------------------------------------------------
# Optional Live Playwright DOM Enricher (when `playwright` + browser exist)
# ---------------------------------------------------------------------------
def _try_enrich_with_playwright(html_path: Path, slides_ir: list[dict[str, Any]], canvas_w: int, canvas_h: int) -> bool:
    if not HAS_PLAYWRIGHT:
        return False
    staged = []
    try:
        file_url = html_path.resolve().as_uri()
        with pw_sync.sync_playwright() as p:
            browser = ru.launch_chromium(p, headless=True)
            context = browser.new_context(viewport={"width": canvas_w, "height": canvas_h},
                                          device_scale_factor=1, offline=True, reduced_motion="reduce")
            page = context.new_page()
            for sl in slides_ir:
                s_idx = sl["slide_number"]
                page.goto(f"{file_url}?slide={s_idx}", wait_until="load", timeout=15000)
                page.wait_for_function("document.fonts.status === 'loaded'", timeout=5000)
                dom_data = page.evaluate(EXTRACT_JS, s_idx)
                if not isinstance(dom_data, dict):
                    return False
                artwork = []
                for el in sl["elements"]:
                    if el["kind"] not in ("text", "image"):
                        copied = dict(el)
                        copied.pop("morph_id", None)
                        artwork.append(copied)
                for el in dom_data["text"]:
                    el["color"] = resolve_color_hex(el.pop("css_color"), {}, sl["bg_hex"])
                for kind, key in (("svg", "svgs"), ("table", "tables")):
                    elements = [el for el in artwork if el["kind"] == kind]
                    boxes = dom_data[key]
                    if len(elements) == len(boxes):
                        for el, bounds in zip(elements, boxes):
                            if bounds["w"] > 0 and bounds["h"] > 0:
                                el.update(bounds)
                dom_images = [dict(im) for im in (dom_data.get("images") or [])]
                text, title_count = dom_data["text"], dom_data["titleCount"]
                staged.append((
                    text[:title_count] + artwork + dom_images + text[title_count:],
                    list(dom_data.get("morphDiagnostics") or []),
                    list(dom_data.get("attemptedMorphIds") or []),
                ))
            context.close()
            browser.close()
    except (pw_sync.Error, KeyError, TypeError, ValueError, RuntimeError):
        return False
    # Commit only a complete DOM pass; never mix static and live text across slides.
    for sl, (elements, morph_diags, attempted_ids) in zip(slides_ir, staged):
        sl["elements"] = elements
        sl["_morph_diagnostics"] = morph_diags
        sl["_attempted_morph_ids"] = attempted_ids
    return True


# ---------------------------------------------------------------------------
# Pure-Stdlib OOXML (.pptx) Package Writer
# ---------------------------------------------------------------------------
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
        if ext == "webp" and HAS_PILLOW:
            with Image.open(io.BytesIO(blob)) as im:
                buf = io.BytesIO()
                im.convert("RGBA").save(buf, format="PNG")
                blob = buf.getvalue()
                ext = "png"
        if ext not in ("png", "jpg", "gif"):
            self.dropped.append({"slide": slide_num, "src": raw_src})
            return None
        digest = hashlib.sha256(blob).hexdigest()
        if digest in self.by_hash:
            return self.by_hash[digest]
        idx = len(self.items) + 1
        mime = "image/jpeg" if ext == "jpg" else f"image/{ext}"
        rec = {"index": idx, "name": f"image{idx}.{ext}", "ext": ext, "mime": mime, "blob": blob, "sha256": digest}
        self.by_hash[digest] = rec
        self.items.append(rec)
        return rec


def _make_text_sp_xml(
    shape_id: int,
    name: str,
    text: str,
    *,
    x: float,
    y: float,
    w: float,
    h: float,
    fs_px: float,
    bold: bool,
    color_hex: str,
    align: str = "l",
    is_title: bool = False,
    latin_font: str = "",
    single_line: bool = False,
) -> str:
    ph_xml = '<p:ph type="title"/>' if is_title else ""
    b_attr = ' b="1"' if bold else ' b="0"'
    if not latin_font or latin_font.lower() in {"serif", "sans-serif", "monospace", "system-ui"}:
        latin_font = "Arial Black" if (bold and fs_px >= 72) else ("Segoe UI" if not bold else "Segoe UI Semibold")
    wrap = "none" if single_line else "square"
    sz = px_sz_hundredths(fs_px)
    algn = {"c": "ctr", "ctr": "ctr", "middle": "ctr", "r": "r", "end": "r"}.get(align, "l")
    return f"""<p:sp>
  <p:nvSpPr>
    <p:cNvPr id="{shape_id}" name="{_xml_esc(name)}"/>
    <p:cNvSpPr txBox="1"/>
    <p:nvPr>{ph_xml}</p:nvPr>
  </p:nvSpPr>
  <p:spPr>
    <a:xfrm><a:off x="{px_emu(x)}" y="{px_emu(y)}"/><a:ext cx="{max(36000, px_emu(w))}" cy="{max(36000, px_emu(h))}"/></a:xfrm>
    <a:prstGeom prst="rect"><a:avLst/></a:prstGeom>
    <a:noFill/>
  </p:spPr>
  <p:txBody>
    <a:bodyPr wrap="{wrap}" lIns="0" tIns="0" rIns="0" bIns="0" rtlCol="0"><a:spAutoFit/></a:bodyPr>
    <a:lstStyle/>
    <a:p>
      <a:pPr algn="{algn}"/>
      <a:r>
        <a:rPr lang="zh-CN" altLang="en-US" sz="{sz}"{b_attr} spc="0" dirty="0">
          <a:solidFill><a:srgbClr val="{color_hex}"/></a:solidFill>
          <a:latin typeface="{_xml_esc(latin_font)}"/>
          <a:ea typeface="Microsoft YaHei"/>
        </a:rPr>
        <a:t>{_xml_esc(text)}</a:t>
      </a:r>
    </a:p>
  </p:txBody>
</p:sp>"""


def _compile_svg_primitives_xml(
    svg_el: dict[str, Any],
    start_id: int,
) -> tuple[list[str], int, dict[str, int]]:
    vb_x, vb_y, vb_w, vb_h = svg_el["vb"]
    box_x, box_y, box_w, box_h = svg_el["x"], svg_el["y"], svg_el["w"], svg_el["h"]
    scale = min(box_w / max(1.0, vb_w), box_h / max(1.0, vb_h))
    off_x = box_x + (box_w - vb_w * scale) * 0.5
    off_y = box_y + (box_h - vb_h * scale) * 0.5

    def _mx(vx: float) -> float:
        return off_x + (vx - vb_x) * scale

    def _my(vy: float) -> float:
        return off_y + (vy - vb_y) * scale

    shapes_xml: list[str] = []
    sid = start_id
    counts = {"vector_shapes": 0, "svg_texts": 0}

    for prim in svg_el["primitives"]:
        kind = prim["p"]
        if kind in ("rect", "ellipse"):
            px = _mx(prim["x"])
            py = _my(prim["y"])
            pw = max(2.0, prim["w"] * scale)
            ph = max(2.0, prim["h"] * scale)
            prst = "ellipse" if kind == "ellipse" else ("roundRect" if prim.get("rx", 0) > 0 else "rect")
            fill_xml = f'<a:solidFill><a:srgbClr val="{prim["fill"]}"/></a:solidFill>' if prim.get("fill") else "<a:noFill/>"
            ln_xml = ""
            if prim.get("stroke") and prim.get("sw", 0) > 0:
                dash_xml = '<a:prstDash val="dash"/>' if prim.get("dash") else ""
                ln_w = max(9525, round(prim["sw"] * scale * EMU_PER_PX))
                ln_xml = f'<a:ln w="{ln_w}"><a:solidFill><a:srgbClr val="{prim["stroke"]}"/></a:solidFill>{dash_xml}</a:ln>'
            shapes_xml.append(
                f"""<p:sp>
  <p:nvSpPr><p:cNvPr id="{sid}" name="SVG {kind} {sid}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
  <p:spPr>
    <a:xfrm><a:off x="{px_emu(px)}" y="{px_emu(py)}"/><a:ext cx="{px_emu(pw)}" cy="{px_emu(ph)}"/></a:xfrm>
    <a:prstGeom prst="{prst}"><a:avLst/></a:prstGeom>
    {fill_xml}{ln_xml}
  </p:spPr>
</p:sp>"""
            )
            sid += 1
            counts["vector_shapes"] += 1
        elif kind == "line":
            x1, y1 = _mx(prim["x1"]), _my(prim["y1"])
            x2, y2 = _mx(prim["x2"]), _my(prim["y2"])
            lx, ly = min(x1, x2), min(y1, y2)
            lw, lh = abs(x2 - x1), abs(y2 - y1)
            flip_h = ' flipH="1"' if x2 < x1 else ""
            flip_v = ' flipV="1"' if y2 < y1 else ""
            dash_xml = '<a:prstDash val="dash"/>' if prim.get("dash") else ""
            ln_w = max(12700, round(prim["sw"] * scale * EMU_PER_PX))
            col = prim.get("stroke") or "1E293B"
            shapes_xml.append(
                f"""<p:cxnSp>
  <p:nvCxnSpPr><p:cNvPr id="{sid}" name="SVG line {sid}"/><p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr>
  <p:spPr>
    <a:xfrm{flip_h}{flip_v}><a:off x="{px_emu(lx)}" y="{px_emu(ly)}"/><a:ext cx="{px_emu(lw)}" cy="{px_emu(lh)}"/></a:xfrm>
    <a:prstGeom prst="line"><a:avLst/></a:prstGeom>
    <a:ln w="{ln_w}"><a:solidFill><a:srgbClr val="{col}"/></a:solidFill>{dash_xml}</a:ln>
  </p:spPr>
</p:cxnSp>"""
            )
            sid += 1
            counts["vector_shapes"] += 1
        elif kind == "polygon":
            pts = [(_mx(vx), _my(vy)) for vx, vy in prim["points"]]
            min_x = min(p[0] for p in pts)
            min_y = min(p[1] for p in pts)
            max_x = max(p[0] for p in pts)
            max_y = max(p[1] for p in pts)
            pw_emu = max(12700, px_emu(max_x - min_x))
            ph_emu = max(12700, px_emu(max_y - min_y))
            path_cmds = [f'<a:moveTo><a:pt x="{px_emu(pts[0][0] - min_x)}" y="{px_emu(pts[0][1] - min_y)}"/></a:moveTo>']
            for vx, vy in pts[1:]:
                path_cmds.append(f'<a:lnTo><a:pt x="{px_emu(vx - min_x)}" y="{px_emu(vy - min_y)}"/></a:lnTo>')
            path_cmds.append("<a:close/>")
            fill_xml = f'<a:solidFill><a:srgbClr val="{prim["fill"]}"/></a:solidFill>' if prim.get("fill") else "<a:noFill/>"
            shapes_xml.append(
                f"""<p:sp>
  <p:nvSpPr><p:cNvPr id="{sid}" name="SVG polygon {sid}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
  <p:spPr>
    <a:xfrm><a:off x="{px_emu(min_x)}" y="{px_emu(min_y)}"/><a:ext cx="{pw_emu}" cy="{ph_emu}"/></a:xfrm>
    <a:custGeom><a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/><a:rect l="l" t="t" r="r" b="b"/>
      <a:pathLst><a:path w="{pw_emu}" h="{ph_emu}">{"".join(path_cmds)}</a:path></a:pathLst>
    </a:custGeom>
    {fill_xml}
  </p:spPr>
</p:sp>"""
            )
            sid += 1
            counts["vector_shapes"] += 1
        elif kind == "text":
            fs_px = max(14.0, prim["fs"] * scale)
            txt = prim["text"]
            is_bold = bool(prim.get("bold"))
            est_w = max(fs_px * 2.5, lg.estimate_text_width_px(txt, fs_px, bold=is_bold) + 20.0)
            est_h = fs_px * 1.45
            tx = _mx(prim["x"])
            ty = _my(prim["y"]) - fs_px * 0.92
            anc = prim.get("anchor", "start")
            if anc == "middle":
                tx -= est_w * 0.5
            elif anc == "end":
                tx -= est_w
            shapes_xml.append(
                _make_text_sp_xml(
                    sid,
                    f"SVG Label {sid}",
                    txt,
                    x=max(0.0, tx),
                    y=max(0.0, ty),
                    w=est_w,
                    h=est_h,
                    fs_px=fs_px,
                    bold=is_bold,
                    color_hex=prim["color"],
                    align=anc,
                    single_line=True,
                )
            )
            sid += 1
            counts["svg_texts"] += 1

    return shapes_xml, sid, counts


def _compile_table_xml(
    shape_id: int,
    tbl: dict[str, Any],
    *,
    ink_hex: str,
    muted_hex: str,
    accent_hex: str,
    border_hex: str,
) -> str:
    rows = tbl["rows"]
    num_cols = max(len(r) for r in rows)
    col_w_emu = max(120000, px_emu(tbl["w"]) // max(1, num_cols))
    row_h_emu = max(120000, px_emu(tbl["h"]) // max(1, len(rows)))
    grid_xml = "".join(f'<a:gridCol w="{col_w_emu}"/>' for _ in range(num_cols))

    trs_xml: list[str] = []
    for r in rows:
        tcs_xml: list[str] = []
        for c_idx in range(num_cols):
            cell = r[c_idx] if c_idx < len(r) else {"text": "", "is_header": False, "bold": False, "accent": False}
            is_hdr = bool(cell.get("is_header"))
            col_val = accent_hex if cell.get("accent") else (muted_hex if is_hdr else ink_hex)
            sz = px_sz_hundredths(21.0 if is_hdr else 26.0)
            b_attr = ' b="1"' if (is_hdr or cell.get("bold")) else ' b="0"'
            top_w = 19050 if is_hdr else 9525
            bot_w = 19050 if is_hdr else 9525
            tcs_xml.append(
                f"""<a:tc>
  <a:txBody>
    <a:bodyPr/><a:lstStyle/>
    <a:p><a:r>
      <a:rPr lang="zh-CN" altLang="en-US" sz="{sz}"{b_attr} dirty="0">
        <a:solidFill><a:srgbClr val="{col_val}"/></a:solidFill>
        <a:latin typeface="Segoe UI"/><a:ea typeface="Microsoft YaHei"/>
      </a:rPr>
      <a:t>{_xml_esc(cell.get("text", ""))}</a:t>
    </a:r></a:p>
  </a:txBody>
  <a:tcPr marL="114300" marR="114300" marT="76200" marB="76200" anchor="ctr">
    <a:lnL><a:noFill/></a:lnL><a:lnR><a:noFill/></a:lnR>
    <a:lnT w="{top_w}"><a:solidFill><a:srgbClr val="{border_hex}"/></a:solidFill></a:lnT>
    <a:lnB w="{bot_w}"><a:solidFill><a:srgbClr val="{border_hex}"/></a:solidFill></a:lnB>
    <a:noFill/>
  </a:tcPr>
</a:tc>"""
            )
        trs_xml.append(f'<a:tr h="{row_h_emu}">{"".join(tcs_xml)}</a:tr>')

    return f"""<p:graphicFrame>
  <p:nvGraphicFramePr>
    <p:cNvPr id="{shape_id}" name="Table {shape_id}"/>
    <p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr>
    <p:nvPr/>
  </p:nvGraphicFramePr>
  <p:xfrm><a:off x="{px_emu(tbl['x'])}" y="{px_emu(tbl['y'])}"/><a:ext cx="{px_emu(tbl['w'])}" cy="{px_emu(tbl['h'])}"/></p:xfrm>
  <a:graphic>
    <a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">
      <a:tbl>
        <a:tblPr firstRow="1" bandRow="0"><a:noFill/></a:tblPr>
        <a:tblGrid>{grid_xml}</a:tblGrid>
        {"".join(trs_xml)}
      </a:tbl>
    </a:graphicData>
  </a:graphic>
</p:graphicFrame>"""


def _plan_slide_morphs(slides_ir: list[dict[str, Any]]) -> tuple[list[set[str]], list[str], list[dict[str, Any]]]:
    """Validate single-textbox / single-image morph anchors and resolve transitions per target slide."""
    diagnostics: list[dict[str, Any]] = []
    valid_maps: list[dict[str, str]] = []
    attempted_sets: list[set[str]] = []

    for idx, sl in enumerate(slides_ir):
        s_num = idx + 1
        slide_diags = [dict(d) for d in (sl.get("_morph_diagnostics") or [])]
        diagnosed_ids = {str(d.get("morph_id") or "").strip() for d in slide_diags if str(d.get("morph_id") or "").strip()}
        attempted = {str(m).strip() for m in (sl.get("_attempted_morph_ids") or []) if str(m).strip()}
        candidates_by_id: dict[str, list[dict[str, Any]]] = {}

        for el in sl["elements"]:
            mid = str(el.get("morph_id") or "").strip()
            if not mid:
                continue
            attempted.add(mid)
            ekind = el.get("kind")
            if ekind == "text":
                candidates_by_id.setdefault(mid, []).append(el)
            elif ekind == "image":
                if "_media_rec" in el and el.get("_media_rec") is None:
                    el["morph_id"] = ""
                    if mid not in diagnosed_ids:
                        diagnosed_ids.add(mid)
                        slide_diags.append({
                            "slide": s_num,
                            "morph_id": mid,
                            "reason": "missing_morph_image",
                            "message": f"slide {s_num}: image with data-morph-id '{mid}' could not be embedded; morph anchor skipped",
                        })
                    continue
                candidates_by_id.setdefault(mid, []).append(el)
            else:
                el["morph_id"] = ""
                if mid not in diagnosed_ids:
                    diagnosed_ids.add(mid)
                    slide_diags.append({
                        "slide": s_num,
                        "morph_id": mid,
                        "reason": "no_editable_textbox",
                        "message": f"slide {s_num}: data-morph-id '{mid}' on {ekind} does not map to a single editable text box or picture; morph anchor skipped",
                    })

        for mid, items in candidates_by_id.items():
            if len(items) > 1:
                for it in items:
                    it["morph_id"] = ""
                if mid not in diagnosed_ids:
                    diagnosed_ids.add(mid)
                    slide_diags.append({
                        "slide": s_num,
                        "morph_id": mid,
                        "reason": "duplicate_morph_id",
                        "message": f"slide {s_num}: duplicate data-morph-id '{mid}' appears {len(items)} times on the same slide; morph anchor skipped",
                    })

        valid_maps.append({
            str(e.get("morph_id") or "").strip(): str(e.get("kind"))
            for e in sl["elements"]
            if e.get("kind") in ("text", "image") and str(e.get("morph_id") or "").strip()
        })
        attempted_sets.append(attempted)
        diagnostics.extend(slide_diags)

    active_morphs: list[set[str]] = [set() for _ in slides_ir]
    transitions: list[str] = ["none" for _ in slides_ir]
    suppressed_by_none: list[set[str]] = [set() for _ in slides_ir]
    reported_unpaired: set[tuple[int, str]] = set()

    for idx, sl in enumerate(slides_ir):
        s_num = idx + 1
        raw_trans = str(sl.get("transition") or "auto").strip().lower()
        if idx > 0:
            prev_map = valid_maps[idx - 1]
            curr_map = valid_maps[idx]
            common_ids = set(prev_map) & set(curr_map)
            shared = {m for m in common_ids if prev_map[m] == curr_map[m]}
            mismatched = sorted(common_ids - shared)
        else:
            prev_map = {}
            curr_map = valid_maps[0] if valid_maps else {}
            shared = set()
            mismatched = []

        if raw_trans == "none":
            transitions[idx] = "none"
            if idx > 0:
                suppressed_by_none[idx] |= shared
                suppressed_by_none[idx - 1] |= shared
        elif raw_trans == "morph":
            for m in mismatched:
                reported_unpaired.add((idx - 1, m))
                reported_unpaired.add((idx, m))
                diagnostics.append({
                    "slide": s_num,
                    "morph_id": m,
                    "reason": "mismatched_morph_kind",
                    "message": f"slide {s_num}: data-morph-id '{m}' pairs {prev_map[m]} on slide {s_num - 1} with {curr_map[m]} on slide {s_num}; morph anchor skipped",
                })
            if idx == 0:
                transitions[idx] = "fade"
                cand = sorted(attempted_sets[0])
                mid_str = cand[0] if len(cand) == 1 else ",".join(cand)
                for m in cand:
                    reported_unpaired.add((0, m))
                diagnostics.append({
                    "slide": s_num,
                    "morph_id": mid_str,
                    "reason": "no_previous_slide",
                    "message": f"slide {s_num}: explicit transition='morph' has no previous slide to pair with; degraded to fade",
                })
            else:
                if shared:
                    transitions[idx] = "morph"
                    active_morphs[idx - 1] |= shared
                    active_morphs[idx] |= shared
                else:
                    transitions[idx] = "fade"
                    only_prev = sorted(set(prev_map) - set(curr_map))
                    only_curr = sorted(set(curr_map) - set(prev_map))
                    unpaired = only_prev + [m for m in only_curr if m not in only_prev]
                    if unpaired:
                        for m in only_prev:
                            reported_unpaired.add((idx - 1, m))
                        for m in only_curr:
                            reported_unpaired.add((idx, m))
                        mid_str = unpaired[0] if len(unpaired) == 1 else ",".join(unpaired)
                        parts = []
                        if only_prev:
                            parts.append(f"slide {s_num - 1} only has {only_prev}")
                        if only_curr:
                            parts.append(f"slide {s_num} only has {only_curr}")
                        diagnostics.append({
                            "slide": s_num,
                            "morph_id": mid_str,
                            "reason": "unpaired_morph_id",
                            "message": f"slide {s_num}: explicit transition='morph' found no valid adjacent pair ({'; '.join(parts)}); degraded to fade",
                        })
                    else:
                        cand = sorted(attempted_sets[idx - 1] | attempted_sets[idx])
                        mid_str = cand[0] if len(cand) == 1 else ",".join(cand)
                        reason = "no_valid_morph_pair" if cand else "no_morph_anchors"
                        detail = f"for data-morph-id {cand}" if cand else f"on slides {s_num - 1}..{s_num}"
                        diagnostics.append({
                            "slide": s_num,
                            "morph_id": mid_str,
                            "reason": reason,
                            "message": f"slide {s_num}: explicit transition='morph' found no valid adjacent pair {detail}; degraded to fade",
                        })
        elif raw_trans in ("auto", "") and idx > 0:
            for m in mismatched:
                reported_unpaired.add((idx - 1, m))
                reported_unpaired.add((idx, m))
                diagnostics.append({
                    "slide": s_num,
                    "morph_id": m,
                    "reason": "mismatched_morph_kind",
                    "message": f"slide {s_num}: data-morph-id '{m}' pairs {prev_map[m]} on slide {s_num - 1} with {curr_map[m]} on slide {s_num}; morph anchor skipped",
                })
            if shared:
                transitions[idx] = "morph"
                active_morphs[idx - 1] |= shared
                active_morphs[idx] |= shared

    for idx, vmap in enumerate(valid_maps):
        s_num = idx + 1
        for mid in sorted(vmap):
            if mid in active_morphs[idx] or mid in suppressed_by_none[idx] or (idx, mid) in reported_unpaired:
                continue
            diagnostics.append({
                "slide": s_num,
                "morph_id": mid,
                "reason": "unpaired_morph_id",
                "message": f"slide {s_num}: data-morph-id '{mid}' has no valid adjacent pair; morph anchor skipped",
            })

    return active_morphs, transitions, diagnostics


def _write_ooxml_pptx(
    slides_ir: list[dict[str, Any]],
    out_path: Path,
    *,
    title: str,
    canvas_w: int,
    canvas_h: int,
    assets_root: Path,
    tokens: dict[str, str],
    compile_mode: str = "static-ooxml",
) -> dict[str, Any]:
    slide_w_emu = px_emu(canvas_w)
    slide_h_emu = px_emu(canvas_h)
    media_reg = _MediaRegistry(assets_root)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    for idx, sl in enumerate(slides_ir):
        s_num = idx + 1
        sl["_bg_media_rec"] = media_reg.register(sl.get("bg_image", ""), s_num) if sl.get("bg_image") else None
        for el in sl["elements"]:
            if el.get("kind") == "image":
                el["_media_rec"] = media_reg.register(el.get("src", ""), s_num)

    active_morphs_per_slide, transitions_per_slide, morph_diagnostics = _plan_slide_morphs(slides_ir)

    slide_xml_map: dict[str, str] = {}
    slide_rels_map: dict[str, str] = {}
    notes_xml_map: dict[str, str] = {}
    notes_rels_map: dict[str, str] = {}
    per_slide_stats: list[dict[str, Any]] = []

    for idx, sl in enumerate(slides_ir):
        s_num = idx + 1
        bg_hex = sl.get("bg_hex") or "FFFFFF"
        ink_hex = resolve_color_hex("var(--ink)", tokens, bg_hex, "1E293B" if sl.get("polarity") != "dark" else "F4F7FB") or "1E293B"
        mut_hex = resolve_color_hex("var(--ink-muted)", tokens, bg_hex, "525866") or "525866"
        acc_hex = resolve_color_hex("var(--accent)", tokens, bg_hex, "1D4ED8") or "1D4ED8"
        brd_hex = resolve_color_hex("var(--border)", tokens, bg_hex, "CBD5E1") or "CBD5E1"

        active_morphs = active_morphs_per_slide[idx]
        eff_transition = transitions_per_slide[idx]
        has_incoming_morph = eff_transition == "morph"

        rels_entries: list[str] = [
            '<Relationship Id="rIdLayout" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
        ]
        rel_seq = 1

        def _add_img_rel(rec: dict[str, Any]) -> str:
            nonlocal rel_seq
            rid = f"rIdMedia{rel_seq}"
            rel_seq += 1
            rels_entries.append(
                f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/{rec["name"]}"/>'
            )
            return rid

        # Background (<p:bg>)
        bg_rec = sl.pop("_bg_media_rec", None)
        if bg_rec is not None:
            bg_rid = _add_img_rel(bg_rec)
            bg_xml = f"""<p:bg><p:bgPr>
  <a:blipFill dpi="0" rotWithShape="1"><a:blip r:embed="{bg_rid}"/><a:stretch><a:fillRect/></a:stretch></a:blipFill>
  <a:effectLst/>
</p:bgPr></p:bg>"""
        else:
            bg_xml = f'<p:bg><p:bgPr><a:solidFill><a:srgbClr val="{bg_hex}"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'

        shapes_xml: list[str] = []
        sid = 2
        st_counts = {
            "slide": s_num,
            "text_boxes": 0,
            "tables": 0,
            "pictures": 0,
            "vector_shapes": 0,
            "transition": eff_transition,
            "morph": has_incoming_morph,
        }

        for el in sl["elements"]:
            ekind = el["kind"]
            mid = str(el.get("morph_id") or "").strip()
            morph_name = f"!!{mid}" if (ekind in ("text", "image") and mid and mid in active_morphs) else ""
            if ekind == "text":
                sname = morph_name or ("Title 1" if el.get("is_title") else f"TextBox {sid}")
                shapes_xml.append(
                    _make_text_sp_xml(
                        sid,
                        sname,
                        el["text"],
                        x=el["x"],
                        y=el["y"],
                        w=el["w"],
                        h=el["h"],
                        fs_px=el.get("fs", 28.0),
                        bold=bool(el.get("bold")),
                        color_hex=el.get("color") or ink_hex,
                        align=el.get("align", "l"),
                        is_title=bool(el.get("is_title")),
                        latin_font=el.get("latin_font", ""),
                        single_line=bool(el.get("single_line")),
                    )
                )
                sid += 1
                st_counts["text_boxes"] += 1
            elif ekind == "table":
                shapes_xml.append(
                    _compile_table_xml(
                        sid, el, ink_hex=ink_hex, muted_hex=mut_hex, accent_hex=acc_hex, border_hex=brd_hex
                    )
                )
                sid += 1
                st_counts["tables"] += 1
            elif ekind == "svg":
                svg_shapes, sid, sc = _compile_svg_primitives_xml(el, sid)
                shapes_xml.extend(svg_shapes)
                st_counts["vector_shapes"] += sc["vector_shapes"]
                st_counts["text_boxes"] += sc["svg_texts"]
            elif ekind == "image":
                rec = el.pop("_media_rec", None)
                if rec is not None:
                    rid = _add_img_rel(rec)
                    pname = morph_name or f"Picture {sid}"
                    shapes_xml.append(
                        f"""<p:pic>
  <p:nvPicPr><p:cNvPr id="{sid}" name="{_xml_esc(pname)}"/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>
  <p:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>
  <p:spPr><a:xfrm><a:off x="{px_emu(el['x'])}" y="{px_emu(el['y'])}"/><a:ext cx="{max(36000, px_emu(el['w']))}" cy="{max(36000, px_emu(el['h']))}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>
</p:pic>"""
                    )
                    sid += 1
                    st_counts["pictures"] += 1

        trans_xml = ""
        if eff_transition == "morph":
            trans_xml = """<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" xmlns:p159="http://schemas.microsoft.com/office/powerpoint/2015/09/main">
  <mc:Choice Requires="p159"><p:transition spd="med"><p159:morph option="byObject"/></p:transition></mc:Choice>
  <mc:Fallback><p:transition spd="med"><p:fade/></p:transition></mc:Fallback>
</mc:AlternateContent>"""
        elif eff_transition == "fade":
            trans_xml = '<p:transition spd="med"><p:fade/></p:transition>'

        notes_txt = str(sl.get("notes") or "").strip()
        if notes_txt:
            rels_entries.append(
                f'<Relationship Id="rIdNotes" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide{s_num}.xml"/>'
            )
            notes_xml_map[f"ppt/notesSlides/notesSlide{s_num}.xml"] = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:notes xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld><p:spTree>
    <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
    <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
    <p:sp>
      <p:nvSpPr><p:cNvPr id="2" name="Notes Placeholder"/><p:cNvSpPr/><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>
      <p:spPr/>
      <p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr lang="zh-CN" altLang="en-US"/><a:t>{_xml_esc(notes_txt)}</a:t></a:r></a:p></p:txBody>
    </p:sp>
  </p:spTree></p:cSld>
</p:notes>"""
            notes_rels_map[f"ppt/notesSlides/_rels/notesSlide{s_num}.xml.rels"] = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="../slides/slide{s_num}.xml"/>
</Relationships>"""

        slide_xml_map[f"ppt/slides/slide{s_num}.xml"] = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld>
    {bg_xml}
    <p:spTree>
      <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
      <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
      {"".join(shapes_xml)}
    </p:spTree>
  </p:cSld>
  <p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>
  {trans_xml}
</p:sld>"""
        slide_rels_map[f"ppt/slides/_rels/slide{s_num}.xml.rels"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(rels_entries)
            + "</Relationships>"
        )
        per_slide_stats.append(st_counts)

    # Assemble package boilerplate parts
    ct_defaults = [
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
        '<Default Extension="xml" ContentType="application/xml"/>',
    ]
    seen_exts: set[str] = set()
    for m in media_reg.items:
        if m["ext"] not in seen_exts:
            seen_exts.add(m["ext"])
            ct_defaults.append(f'<Default Extension="{m["ext"]}" ContentType="{m["mime"]}"/>')

    ct_overrides = [
        '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>',
        '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>',
        '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>',
        '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>',
        '<Override PartName="/ppt/presProps.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presProps+xml"/>',
        '<Override PartName="/ppt/viewProps.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.viewProps+xml"/>',
        '<Override PartName="/ppt/tableStyles.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.tableStyles+xml"/>',
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>',
        '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>',
    ]
    for s_idx in range(1, len(slides_ir) + 1):
        ct_overrides.append(
            f'<Override PartName="/ppt/slides/slide{s_idx}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
        )
    for n_part in sorted(notes_xml_map):
        ct_overrides.append(
            f'<Override PartName="/{n_part}" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>'
        )

    pres_sld_ids = [
        f'<p:sldId id="{255 + i}" r:id="rIdSlide{i}"/>' for i in range(1, len(slides_ir) + 1)
    ]
    pres_rels = [
        '<Relationship Id="rIdMaster1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>',
        '<Relationship Id="rIdTheme1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="theme/theme1.xml"/>',
        '<Relationship Id="rIdPresProps" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/presProps" Target="presProps.xml"/>',
        '<Relationship Id="rIdViewProps" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/viewProps" Target="viewProps.xml"/>',
        '<Relationship Id="rIdTableStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/tableStyles" Target="tableStyles.xml"/>',
    ] + [
        f'<Relationship Id="rIdSlide{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>'
        for i in range(1, len(slides_ir) + 1)
    ]

    out_abs = out_path.resolve()
    out_abs.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_abs, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            + "".join(ct_defaults + ct_overrides)
            + "</Types>",
        )
        zf.writestr(
            "_rels/.rels",
            """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
  <Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>
</Relationships>""",
        )
        zf.writestr(
            "docProps/core.xml",
            f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <dc:title>{_xml_esc(title)}</dc:title>
  <dc:creator>otto-slide</dc:creator>
  <dcterms:created xsi:type="dcterms:W3CDTF">{now_iso}</dcterms:created>
  <dcterms:modified xsi:type="dcterms:W3CDTF">{now_iso}</dcterms:modified>
</cp:coreProperties>""",
        )
        zf.writestr(
            "docProps/app.xml",
            f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">
  <Application>otto-slide</Application>
  <Manager>{_xml_esc(compile_mode)}</Manager>
  <Slides>{len(slides_ir)}</Slides>
</Properties>""",
        )
        zf.writestr(
            "ppt/presentation.xml",
            f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rIdMaster1"/></p:sldMasterIdLst>
  <p:sldIdLst>{"".join(pres_sld_ids)}</p:sldIdLst>
  <p:sldSz cx="{slide_w_emu}" cy="{slide_h_emu}"/>
  <p:notesSz cx="6858000" cy="9144000"/>
  <p:defaultTextStyle/>
</p:presentation>""",
        )
        zf.writestr(
            "ppt/_rels/presentation.xml.rels",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(pres_rels)
            + "</Relationships>",
        )
        zf.writestr(
            "ppt/presProps.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:presProps xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"/>',
        )
        zf.writestr(
            "ppt/viewProps.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><p:viewProps xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"/>',
        )
        zf.writestr(
            "ppt/tableStyles.xml",
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><a:tblStyleLst xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" def="{5C22544A-7EE6-4342-B048-85BDC9FD1C3A}"/>',
        )
        zf.writestr(
            "ppt/theme/theme1.xml",
            """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="OttoSlideTheme">
  <a:themeElements>
    <a:clrScheme name="Otto">
      <a:dk1><a:sysClr val="windowText" lastClr="000000"/></a:dk1>
      <a:lt1><a:sysClr val="window" lastClr="FFFFFF"/></a:lt1>
      <a:dk2><a:srgbClr val="1E293B"/></a:dk2>
      <a:lt2><a:srgbClr val="F4F6F9"/></a:lt2>
      <a:accent1><a:srgbClr val="1D4ED8"/></a:accent1>
      <a:accent2><a:srgbClr val="0F766E"/></a:accent2>
      <a:accent3><a:srgbClr val="B45309"/></a:accent3>
      <a:accent4><a:srgbClr val="BE2C2C"/></a:accent4>
      <a:accent5><a:srgbClr val="6C3DB5"/></a:accent5>
      <a:accent6><a:srgbClr val="237435"/></a:accent6>
      <a:hlink><a:srgbClr val="1D4ED8"/></a:hlink>
      <a:folHlink><a:srgbClr val="6C3DB5"/></a:folHlink>
    </a:clrScheme>
    <a:fontScheme name="OttoFonts">
      <a:majorFont><a:latin typeface="Segoe UI"/><a:ea typeface="Microsoft YaHei"/><a:cs typeface=""/></a:majorFont>
      <a:minorFont><a:latin typeface="Segoe UI"/><a:ea typeface="Microsoft YaHei"/><a:cs typeface=""/></a:minorFont>
    </a:fontScheme>
    <a:fmtScheme name="OttoFmt">
      <a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>
      <a:lnStyleLst><a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>
      <a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>
      <a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst>
    </a:fmtScheme>
  </a:themeElements>
</a:theme>""",
        )
        zf.writestr(
            "ppt/slideMasters/slideMaster1.xml",
            """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld><p:bg><p:bgRef idx="1001"><a:schemeClr val="bg1"/></p:bgRef></p:bg>
    <p:spTree>
      <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
      <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
    </p:spTree>
  </p:cSld>
  <p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>
  <p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rIdLayout1"/></p:sldLayoutIdLst>
</p:sldMaster>""",
        )
        zf.writestr(
            "ppt/slideMasters/_rels/slideMaster1.xml.rels",
            """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rIdLayout1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>
  <Relationship Id="rIdTheme1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>
</Relationships>""",
        )
        zf.writestr(
            "ppt/slideLayouts/slideLayout1.xml",
            """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" type="blank" preserve="1">
  <p:cSld name="Blank"><p:spTree>
    <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
    <p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>
  </p:spTree></p:cSld>
  <p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>
</p:sldLayout>""",
        )
        zf.writestr(
            "ppt/slideLayouts/_rels/slideLayout1.xml.rels",
            """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rIdMaster1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>
</Relationships>""",
        )

        for path_k, xml_v in slide_xml_map.items():
            zf.writestr(path_k, xml_v)
        for path_k, xml_v in slide_rels_map.items():
            zf.writestr(path_k, xml_v)
        for path_k, xml_v in notes_xml_map.items():
            zf.writestr(path_k, xml_v)
        for path_k, xml_v in notes_rels_map.items():
            zf.writestr(path_k, xml_v)
        for m in media_reg.items:
            zf.writestr(f"ppt/media/{m['name']}", m["blob"])

    return {
        "out": str(out_abs),
        "bytes": out_abs.stat().st_size,
        "slide_count": len(slides_ir),
        "canvas": {"width": canvas_w, "height": canvas_h, "w_emu": slide_w_emu, "h_emu": slide_h_emu},
        "compiled_slides": per_slide_stats,
        "media_embedded": len(media_reg.items),
        "dropped_images": media_reg.dropped,
        "diagnostics": morph_diagnostics,
    }


def audit_compiled_pptx(pptx_path: Path, *, expected_slides: int, expected_w_emu: int, expected_h_emu: int) -> dict[str, Any]:
    """Programmatically open and validate every XML part, slide dimension, and editable shape in the output .pptx."""
    issues: list[str] = []
    ns = {
        "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
        "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    }
    total_texts = 0
    total_vectors = 0
    total_tables = 0
    total_pics = 0
    morph_slides = 0

    with zipfile.ZipFile(pptx_path, "r") as zf:
        names = set(zf.namelist())
        for name in sorted(names):
            if name.endswith((".xml", ".rels")):
                try:
                    ET.fromstring(zf.read(name))
                except ET.ParseError as exc:
                    issues.append(f"Malformed XML in {name}: {exc}")

        if "ppt/presentation.xml" not in names:
            issues.append("Missing ppt/presentation.xml")
        else:
            proot = ET.fromstring(zf.read("ppt/presentation.xml"))
            sz = proot.find("p:sldSz", ns)
            if sz is None:
                issues.append("Missing <p:sldSz> in presentation.xml")
            else:
                cx, cy = int(sz.attrib.get("cx", "0")), int(sz.attrib.get("cy", "0"))
                if cx != expected_w_emu or cy != expected_h_emu:
                    issues.append(f"Slide size EMU mismatch: got {cx}x{cy}, expected {expected_w_emu}x{expected_h_emu}")

        slide_files = sorted(
            (n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
            key=lambda p: int(re.search(r"slide(\d+)\.xml$", p).group(1)),  # type: ignore[union-attr]
        )
        if len(slide_files) != expected_slides:
            issues.append(f"Slide count mismatch: got {len(slide_files)}, expected {expected_slides}")

        for sf in slide_files:
            m_num = re.search(r"slide(\d+)\.xml$", sf)
            s_idx = int(m_num.group(1)) if m_num else 1
            raw_xml = zf.read(sf).decode("utf-8", errors="replace")
            if "p159:morph" in raw_xml:
                morph_slides += 1
            sroot = ET.fromstring(raw_xml)
            for sp in sroot.findall(".//p:sp", ns):
                t_nodes = [t.text for t in sp.findall(".//a:t", ns) if t.text and t.text.strip()]
                if t_nodes:
                    total_texts += 1
                else:
                    total_vectors += 1
            total_vectors += len(sroot.findall(".//p:cxnSp", ns))
            total_tables += len(sroot.findall(".//a:tbl", ns))
            total_pics += len(sroot.findall(".//p:pic", ns))
            issues.extend(lg.audit_ooxml_slide_overlaps(sroot, s_idx, ns))

    return {
        "ok": len(issues) == 0,
        "slide_count": expected_slides,
        "editable_text_shapes": total_texts,
        "native_vector_shapes": total_vectors,
        "native_tables": total_tables,
        "pictures": total_pics,
        "morph_transitions": morph_slides,
        "issues": issues,
    }


def compile_html_to_pptx(
    html_path: Path,
    out_path: Path,
    *,
    ratio: str | None = None,
    width: int | None = None,
    height: int | None = None,
    no_browser: bool = False,
    do_audit: bool = True,
) -> dict[str, Any]:
    html_abs = html_path.resolve()
    if not html_abs.is_file():
        raise FileNotFoundError(f"HTML deck not found: {html_abs}")
    raw_html = html_abs.read_text(encoding="utf-8")
    cw, ch = detect_canvas_size(raw_html, ratio=ratio, width=width, height=height)
    tokens, rules = parse_css_tokens_and_rules(raw_html)

    parser = _StaticDeckParser(tokens, rules, cw, ch)
    parser.feed(raw_html)
    parser.close()
    if not parser.slides:
        raise ValueError(f"No <section class=\"slide\"> elements found in {html_abs}")

    warnings: list[str] = []
    used_playwright = False
    if not no_browser:
        used_playwright = _try_enrich_with_playwright(html_abs, parser.slides, cw, ch)
        if not used_playwright:
            reason = "Python 'playwright' package is not installed" if not HAS_PLAYWRIGHT else "headless Chromium DOM measurement failed"
            warnings.append(
                f"degraded-to-static-ooxml: {reason}; exported via static layout estimator "
                "(install 'playwright' for exact browser line-break geometry, or pass --no-browser when intentional)"
            )

    compile_mode = "dom-playwright" if used_playwright else ("static-ooxml" if no_browser else "static-ooxml-fallback")
    pkg = _write_ooxml_pptx(
        parser.slides,
        out_path,
        title=parser.doc_title,
        canvas_w=cw,
        canvas_h=ch,
        assets_root=html_abs.parent,
        tokens=tokens,
        compile_mode=compile_mode,
    )
    res: dict[str, Any] = {
        "ok": True,
        "mode": "dom-playwright" if used_playwright else "static-ooxml",
        "html": str(html_abs),
        "warnings": warnings,
        **pkg,
    }
    if do_audit:
        audit = audit_compiled_pptx(
            Path(pkg["out"]),
            expected_slides=pkg["slide_count"],
            expected_w_emu=pkg["canvas"]["w_emu"],
            expected_h_emu=pkg["canvas"]["h_emu"],
        )
        if pkg["dropped_images"]:
            audit["issues"].append(f"Dropped {len(pkg['dropped_images'])} missing image(s): {pkg['dropped_images'][:3]!r}")
            audit["ok"] = False
        res["audit"] = audit
        res["ok"] = audit["ok"]
    return res


def build_pptx_from_manifest(
    manifest_path: Path,
    out_path: Path,
    *,
    assets_dir: Path | None = None,
    ratio: str | None = None,
    do_audit: bool = True,
) -> dict[str, Any]:
    m_abs = manifest_path.resolve()
    if not m_abs.is_file():
        raise FileNotFoundError(f"Manifest not found: {m_abs}")
    data = json.loads(m_abs.read_text(encoding="utf-8"))
    cw, ch = detect_canvas_size("", ratio=ratio or data.get("ratio"))
    if isinstance(data.get("canvas"), dict):
        cw = int(data["canvas"].get("width") or cw)
        ch = int(data["canvas"].get("height") or ch)

    slides_ir: list[dict[str, Any]] = []
    for idx, raw_sl in enumerate(data.get("slides") or [], start=1):
        bg_hex = resolve_color_hex(raw_sl.get("bg") or data.get("bg") or "#FFFFFF", {}, "FFFFFF", "FFFFFF") or "FFFFFF"
        els: list[dict[str, Any]] = []
        cy = 272.0
        if raw_sl.get("title"):
            t_str = str(raw_sl["title"])
            t_fs = 72.0 if idx == 1 else 54.0
            t_w = float(cw - 224)
            t_lines = max(1, len(lg.estimate_wrapped_lines(t_str, t_fs, t_w, bold=True)))
            t_h = max(110.0, t_fs * 1.35 * t_lines)
            els.append({
                "kind": "text", "tag": "h1", "is_title": True, "text": t_str,
                "x": 112.0, "y": 132.0, "w": t_w, "h": t_h,
                "fs": t_fs, "bold": True,
                "color": resolve_color_hex(raw_sl.get("ink") or "#1E293B", {}, bg_hex, "1E293B"),
                "morph_id": raw_sl.get("morph_id", ""),
            })
            cy = max(272.0, 132.0 + t_h + 28.0)
        for line in raw_sl.get("texts") or []:
            l_str = str(line)
            l_w = float(cw - 224)
            l_lines = max(1, len(lg.estimate_wrapped_lines(l_str, 28.0, l_w, bold=False)))
            l_h = max(52.0, 28.0 * 1.38 * l_lines)
            els.append({
                "kind": "text", "tag": "p", "is_title": False, "text": l_str,
                "x": 112.0, "y": cy, "w": l_w, "h": l_h,
                "fs": 28.0, "bold": False,
                "color": resolve_color_hex(raw_sl.get("ink_muted") or "#475569", {}, bg_hex, "475569"),
            })
            cy += l_h + 16.0
        for tbl in raw_sl.get("tables") or []:
            rows_ir = [
                [{"text": str(c), "is_header": r_i == 0, "bold": r_i == 0, "accent": False} for c in row]
                for r_i, row in enumerate(tbl)
            ]
            if rows_ir:
                els.append({"kind": "table", "x": 112.0, "y": cy, "w": float(cw - 224), "h": len(rows_ir) * 84.0, "rows": rows_ir})
                cy += len(rows_ir) * 84.0 + 24.0
        for el in raw_sl.get("elements") or []:
            els.append(el)
        slides_ir.append({
            "slide_number": idx,
            "bg_hex": bg_hex,
            "bg_image": str(raw_sl.get("bg_image") or ""),
            "notes": str(raw_sl.get("notes") or ""),
            "transition": str(raw_sl.get("transition") or "auto"),
            "elements": els,
        })

    if not slides_ir:
        raise ValueError("Manifest contains no slides")

    root_dir = (assets_dir or m_abs.parent).resolve()
    pkg = _write_ooxml_pptx(
        slides_ir,
        out_path,
        title=str(data.get("title") or "Presentation"),
        canvas_w=cw,
        canvas_h=ch,
        assets_root=root_dir,
        tokens={},
        compile_mode="manifest",
    )
    res: dict[str, Any] = {"ok": True, "mode": "manifest", "manifest": str(m_abs), "warnings": [], **pkg}
    if do_audit:
        audit = audit_compiled_pptx(
            Path(pkg["out"]),
            expected_slides=pkg["slide_count"],
            expected_w_emu=pkg["canvas"]["w_emu"],
            expected_h_emu=pkg["canvas"]["h_emu"],
        )
        res["audit"] = audit
        res["ok"] = audit["ok"]
    return res


def main(argv: list[str] | None = None) -> int:
    ru.configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Compile HTML/SVG deck or manifest JSON into native editable .pptx.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--html", type=Path, help="Input web/index.html")
    group.add_argument("--from-manifest", type=Path, help="Input deck-manifest.json (headless-free)")
    parser.add_argument("--assets-dir", type=Path, default=None, help="Assets root directory for --from-manifest")
    parser.add_argument("--out", type=Path, required=True, help="Output .pptx path")
    parser.add_argument("--ratio", type=str, default=None, help="16:9, 3:4, 9:16, or 1:1")
    parser.add_argument("--width", type=int, default=None)
    parser.add_argument("--height", type=int, default=None)
    parser.add_argument("--no-browser", action="store_true", help="Force pure static HTML/SVG compilation without Playwright")
    parser.add_argument("--audit", action="store_true", help="Audit generated OOXML package structure and shapes")
    parser.add_argument("--json", action="store_true", help="Emit JSON summary")
    args = parser.parse_args(argv)

    try:
        if args.from_manifest:
            res = build_pptx_from_manifest(
                args.from_manifest, args.out, assets_dir=args.assets_dir, ratio=args.ratio, do_audit=True
            )
        else:
            res = compile_html_to_pptx(
                args.html,
                args.out,
                ratio=args.ratio,
                width=args.width,
                height=args.height,
                no_browser=args.no_browser,
                do_audit=True,
            )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        for warn in res.get("warnings") or []:
            print(f"[WARN] {warn}", file=sys.stderr)
        for diag in res.get("diagnostics") or []:
            print(f"Morph diagnostic: {diag['message']}", file=sys.stderr)
        print(
            f"html_to_pptx ({res['mode']}): ok={res['ok']} slides={res['slide_count']} "
            f"out={res['out']} ({res['bytes']} bytes)"
        )
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
