#!/usr/bin/env python3
"""Font ladders, analytical 2nd-order spring curves, CSS scoping, and shell text/color helpers."""
from __future__ import annotations

from html.parser import HTMLParser
import math
from pathlib import Path
import re
from typing import Any

import _color_oklch as okc

STAGE_CHROME_IDS = frozenset({
    "deck-overview", "deck-controls", "deck-notes-hud",
    "deck-lightbox", "deck-blackout", "deck-presenter",
    "deck-proofbar", "deck-progress",
    "deck-ambient-webgl", "deck-cursor-spot", "deck-pointer-glow",
})


def load_ambient_sections(stage_dir: Path, ambient: str) -> tuple[str, str]:
    """Return `(css_section, js_section)` for opt-in ambient stages; empty when `ambient == 'none'`."""
    if ambient != "webgl-silk":
        return "", ""
    css = (stage_dir / "stage-ambient-silk.css").read_text(encoding="utf-8")
    js = (stage_dir / "stage-ambient-silk.js").read_text(encoding="utf-8")
    return f"\n{css}\n", f"{js}\n"


def load_pointer_glow_sections(stage_dir: Path, enabled: bool) -> tuple[str, str]:
    """Return `(css_section, js_section)` for opt-in compact pointer glow; empty when disabled."""
    if not enabled:
        return "", ""
    css = (stage_dir / "stage-pointer-glow.css").read_text(encoding="utf-8")
    js = (stage_dir / "stage-pointer-glow.js").read_text(encoding="utf-8")
    return f"\n{css}\n", f"{js}\n"


def load_stage_template(stage_dir: Path) -> str:
    """Compose `stage.html.tmpl` with modular presenter/lightbox/signature addon fragments."""
    raw = (stage_dir / "stage.html.tmpl").read_text(encoding="utf-8")
    for marker, fname in (
        ("/*__STAGE_ADDONS_CSS__*/", "stage-addons.css.tmpl"),
        ("/*__STAGE_SIGNATURE_CSS__*/", "stage-signature.css.tmpl"),
        ("<!--__STAGE_ADDONS_HTML__-->", "stage-addons.html.tmpl"),
        ("/*__STAGE_SIGNATURE_JS__*/", "stage-signature.js.tmpl"),
        ("/*__STAGE_ADDONS_JS__*/", "stage-addons.js.tmpl"),
    ):
        raw = raw.replace(marker, (stage_dir / fname).read_text(encoding="utf-8"))
    return raw

HEX_RE = re.compile(r"#([0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})(?![0-9a-fA-F])")
RGB_RE = re.compile(r"rgba?\([^)]+\)", re.IGNORECASE)
_HSL_RE = re.compile(r"hsla?\([^)]+\)", re.IGNORECASE)
_CSS_URL_RE = re.compile(r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^'")]+))\s*\)""", re.IGNORECASE)
_WORD_TOK_RE = re.compile(r"(?<![-\w])([a-zA-Z]{3,20})(?![-\w])")
_NOTES_ASIDE_RE = re.compile(r"<aside\b[^>]*\bclass\s*=\s*[\"'][^\"']*\bnotes\b[^\"']*[\"'][^>]*>(.*?)</aside>", re.I | re.S)
_BAKED_REF_RE = re.compile(r"assets/reference/(?:s\d+|deck-2x2|overview[^\s\"'()]*)\.(?:png|jpe?g|webp)", re.IGNORECASE)
_ALREADY_SCOPED_RE = re.compile(r"^(?:section)?\.slide\s*\[\s*data-slide\s*=|^:root\b|^html\b|^body\b", re.IGNORECASE)
_LEADING_SLIDE_SELF_RE = re.compile(r"^(?:section)?\.slide(?=$|[\s:.\[>+~])", re.IGNORECASE)
_SLIDE_ROOT_ONLY_SEL_RE = re.compile(r"^(?:section)?\.slide(?:\[[^\]]*\]|\.(?:is-active|is-entering|is-leaving))*$", re.IGNORECASE)
_SCOPED_SLIDE_ROOT_SEL_RE = re.compile(r'^(?:section)?\.slide\[data-slide="(\d+)"\](?:\.(?:is-active|is-entering|is-leaving))*$', re.IGNORECASE)
_NESTABLE_AT_RULE_RE = re.compile(r"^@(?:media|supports|container|layer)\b", re.IGNORECASE)


def resolve_css_vars(expr: str, tokens: dict[str, str] | None) -> str:
    """Resolve nested CSS `var(--name, fallback)` expressions with balanced parentheses."""
    s = expr or ""
    if not s or "var(" not in s.lower():
        return s
    tok_map = {k.lower(): v for k, v in (tokens or {}).items()}
    for _ in range(8):
        low = s.lower()
        idx = low.find("var(")
        if idx < 0:
            break
        depth, i, n, comma_pos, quote = 1, idx + 4, len(s), -1, None
        while i < n and depth > 0:
            ch = s[i]
            if quote:
                i += 2 if (ch == "\\" and i + 1 < n) else 1
                if ch == quote:
                    quote = None
                continue
            if ch in ("'", '"'):
                quote = ch
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    break
            elif ch == "," and depth == 1 and comma_pos < 0:
                comma_pos = i
            i += 1
        if depth != 0:
            break
        inner = s[idx + 4 : i]
        if comma_pos >= 0:
            var_name = s[idx + 4 : comma_pos].strip().lower()
            fb_expr = s[comma_pos + 1 : i].strip()
        else:
            var_name = inner.strip().lower()
            fb_expr = ""
        rep = tok_map.get(var_name, "").strip() or fb_expr
        nxt = s[:idx] + rep + s[i + 1 :]
        if nxt == s:
            break
        s = nxt
    return s


def _strip_css_vars(raw: str) -> str:
    """Remove `var(...)` calls so custom property identifiers cannot match CSS named colors."""
    s = raw
    for _ in range(8):
        idx = s.lower().find("var(")
        if idx < 0:
            break
        depth, i, n, quote = 1, idx + 4, len(s), None
        while i < n and depth > 0:
            ch = s[i]
            if quote:
                i += 2 if (ch == "\\" and i + 1 < n) else 1
                if ch == quote:
                    quote = None
                continue
            if ch in ("'", '"'):
                quote = ch
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        if depth != 0:
            break
        s = s[:idx] + " " + s[i + 1 :]
    return s


def try_extract_css_hex(raw: str | None, *, bg_hex: str = "#FFFFFF") -> str | None:
    if not raw or not raw.strip():
        return None
    stripped = _strip_css_vars(_CSS_URL_RE.sub(" ", raw)).strip()
    if not stripped:
        return None
    kind, _ = okc.parse_css_color_rgba(stripped, allow_embedded_hex=False)
    if kind == "color":
        return okc.normalize_css_color_hex(stripped, bg_hex=bg_hex, allow_embedded_hex=False).upper()
    for pat in (HEX_RE, RGB_RE, _HSL_RE):
        for m in pat.finditer(stripped):
            tok = m.group(0)
            if okc.parse_css_color_rgba(tok, allow_embedded_hex=False)[0] == "color":
                return okc.normalize_css_color_hex(tok, bg_hex=bg_hex, allow_embedded_hex=False).upper()
    for m_w in _WORD_TOK_RE.finditer(stripped):
        named = okc._NAMED_CSS_HEX.get(m_w.group(1).lower())
        if named:
            return named.upper()
    return None


def extract_solid_hex(bg: str | None, fallback: str = "#FFFFFF") -> str:
    fb = try_extract_css_hex(fallback, bg_hex="#FFFFFF") or "#FFFFFF"
    return try_extract_css_hex(bg, bg_hex=fb) or fb


def infer_polarity(bg: str | None, fallback: str = "light") -> str:
    base = "#000000" if str(fallback).lower() == "dark" else "#FFFFFF"
    hx = try_extract_css_hex(bg, bg_hex=base)
    if not hx:
        return fallback
    r, g, b = okc.hex_to_rgb(hx)
    return "light" if (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0 >= 0.5 else "dark"


def type_scale_defaults(canvas_w: int, canvas_h: int) -> dict[str, str]:
    if canvas_h > canvas_w:
        return {"--pad-x": "76px", "--pad-y": "84px", "--ts-kicker": "20px", "--ts-body": "26px", "--ts-lead": "30px", "--ts-h3": "34px", "--ts-h2": "48px", "--ts-h1": "72px", "--ts-hero-num": "136px"}
    return {"--pad-x": "112px", "--pad-y": "88px", "--ts-kicker": "21px", "--ts-body": "27px", "--ts-lead": "31px", "--ts-h3": "38px", "--ts-h2": "56px", "--ts-h1": "96px", "--ts-hero-num": "176px"}


class _VisibleTextExtractor(HTMLParser):
    _SKIP_TAGS = frozenset({"script", "style", "noscript", "template"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self.chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in self._SKIP_TAGS:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in self._SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0 and data:
            self.chunks.append(data)


def extract_visible_html_text(raw_html: str) -> str:
    p = _VisibleTextExtractor()
    p.feed(raw_html)
    p.close()
    return " ".join(p.chunks).strip()


def extract_and_strip_notes(html_body: str, existing_notes: str | None = None) -> tuple[str, str]:
    notes_parts = [str(existing_notes).strip()] if (existing_notes and str(existing_notes).strip()) else []
    cleaned = _NOTES_ASIDE_RE.sub(lambda m: (notes_parts.append(t) or "") if (t := extract_visible_html_text(m.group(1) or "")) else "", html_body or "").strip()
    return cleaned, "\n".join(notes_parts).strip()


def synthesize_spring_linear(response: float, bounce: float, samples: int = 28) -> str:
    """Synthesize a zero-dependency CSS `linear(...)` curve from 2nd-order damped spring parameters."""
    omega = 2.0 * math.pi / max(0.05, response)
    zeta = max(0.0, min(0.999, 1.0 - bounce)) if bounce >= 0 else 1.0
    duration = max(0.18, response * (2.2 + bounce * 1.8))
    pts: list[str] = []
    for i in range(samples + 1):
        t = (i / samples) * duration
        if i == 0:
            val = 0.0
        elif i == samples:
            val = 1.0
        elif zeta < 1.0:
            omega_d = omega * math.sqrt(1.0 - zeta * zeta)
            decay = math.exp(-zeta * omega * t)
            val = 1.0 - decay * (math.cos(omega_d * t) + (zeta * omega / omega_d) * math.sin(omega_d * t))
        else:
            decay = math.exp(-omega * t)
            val = 1.0 - decay * (1.0 + omega * t)
        pts.append(f"{val:.4f}".rstrip("0").rstrip(".") or "0")
    return f"linear({', '.join(pts)})"


SPRING_SNAP = synthesize_spring_linear(0.20, 0.08)
SPRING_GLIDE = synthesize_spring_linear(0.38, 0.02)
SPRING_FLOW = synthesize_spring_linear(0.48, 0.14)


def _build_font_faces(font_style: str) -> tuple[str, str, str, str, str]:
    """Emit full 400-900 @font-face rules using curated commercial-free CJK + Latin fonts."""
    style = (font_style or "sans").strip().lower()
    heavy_cjk_800 = (
        "local('AlibabaPuHuiTi_3_95_ExtraBold'), local('Alibaba PuHuiTi 3.0 95 ExtraBold'), "
        "local('AlibabaPuHuiTi_3_105_Heavy'), local('Alibaba PuHuiTi 3.0 105 Heavy'), "
        "local('AlibabaPuHuiTi_3_115_Black'), local('Alibaba PuHuiTi 3.0 115 Black'), "
        "local('AlimamaShuHeiTi'), local('Alimama ShuHeiTi Bold'), "
        "local('Source Han Sans SC Heavy'), local('SourceHanSansSC-Heavy'), local('Source Han Sans CN Heavy'), "
        "local('Noto Sans CJK SC Black'), local('NotoSansCJKsc-Black'), "
        "local('Lantinghei SC Heavy'), local('FZLanTingHeiS-H-GB'), "
        "local('AlibabaPuHuiTi_3_85_Bold'), local('Alibaba PuHuiTi 3.0 85 Bold'), "
        "local('HiraginoSansGB-W6'), local('PingFangSC-Semibold'), "
        "local('Noto Sans CJK SC Bold'), local('NotoSansCJKsc-Bold'), local('Microsoft YaHei Bold')"
    )
    heavy_cjk_900 = (
        "local('AlibabaPuHuiTi_3_115_Black'), local('Alibaba PuHuiTi 3.0 115 Black'), "
        "local('AlibabaPuHuiTi_3_105_Heavy'), local('Alibaba PuHuiTi 3.0 105 Heavy'), "
        "local('AlimamaShuHeiTi'), local('Alimama ShuHeiTi Bold'), "
        "local('Source Han Sans SC Heavy'), local('SourceHanSansSC-Heavy'), local('Source Han Sans CN Heavy'), "
        "local('Noto Sans CJK SC Black'), local('NotoSansCJKsc-Black'), "
        "local('Lantinghei SC Heavy'), local('FZLanTingHeiS-H-GB'), "
        "local('AlibabaPuHuiTi_3_95_ExtraBold'), local('Alibaba PuHuiTi 3.0 95 ExtraBold'), "
        "local('AlibabaPuHuiTi_3_85_Bold'), local('Alibaba PuHuiTi 3.0 85 Bold'), "
        "local('HiraginoSansGB-W6'), local('PingFangSC-Semibold'), "
        "local('Noto Sans CJK SC Bold'), local('NotoSansCJKsc-Bold'), local('Microsoft YaHei Bold')"
    )
    bold_cjk_700 = (
        "local('AlibabaPuHuiTi_3_85_Bold'), local('Alibaba PuHuiTi 3.0 85 Bold'), "
        "local('Source Han Sans SC Bold'), local('SourceHanSansSC-Bold'), "
        "local('Noto Sans CJK SC Bold'), local('NotoSansCJKsc-Bold'), "
        "local('HiraginoSansGB-W6'), local('PingFangSC-Semibold'), local('Microsoft YaHei Bold')"
    )
    face_specs = [
        ("AlibabaPuHuiTi3", "local('AlibabaPuHuiTi_3_55_Regular'), local('Alibaba PuHuiTi 3.0 55 Regular'), local('PingFangSC-Regular'), local('HiraginoSansGB-W3'), local('Noto Sans CJK SC'), local('NotoSansCJKsc-Regular'), local('Source Han Sans SC'), local('Microsoft YaHei'), local('WenQuanYi Micro Hei')", "400"),
        ("AlibabaPuHuiTi3", "local('AlibabaPuHuiTi_3_65_Medium'), local('Alibaba PuHuiTi 3.0 65 Medium'), local('PingFangSC-Medium'), local('HiraginoSansGB-W3'), local('Noto Sans CJK SC Medium'), local('NotoSansCJKsc-Medium'), local('Source Han Sans SC Medium'), local('Microsoft YaHei')", "500"),
        ("AlibabaPuHuiTi3", "local('AlibabaPuHuiTi_3_75_SemiBold'), local('Alibaba PuHuiTi 3.0 75 SemiBold'), local('HiraginoSansGB-W6'), local('PingFangSC-Semibold'), local('Noto Sans CJK SC Bold'), local('NotoSansCJKsc-Bold'), local('Source Han Sans SC Bold'), local('Microsoft YaHei Bold')", "600"),
        ("AlibabaPuHuiTi3", bold_cjk_700, "700"),
        ("AlibabaPuHuiTi3", heavy_cjk_800, "800"),
        ("AlibabaPuHuiTi3", heavy_cjk_900, "900"),
        ("AlimamaShuHei", heavy_cjk_900, "600 900"),
        ("SmileySans", "local('Smiley Sans Oblique'), local('SmileySans-Oblique'), local('Smiley Sans'), local('AlimamaShuHeiTi'), local('HiraginoSansGB-W6'), local('Noto Sans CJK SC Bold')", "400 900"),
        ("LXGWWenKai", "local('LXGW WenKai'), local('LXGW WenKai Lite'), local('LXGWWenKai-Regular'), local('LXGWWenKai-Medium'), local('Kaiti SC'), local('STKaiti'), local('Noto Serif CJK SC')", "400 700"),
        ("ZhuqueFangsong", "local('ZhuqueFangsong-Regular'), local('Zhuque Fangsong (technical preview)'), local('STSongti-SC-Regular'), local('Noto Serif CJK SC'), local('NotoSerifCJKsc-Regular'), local('Source Han Serif SC'), local('FangSong'), local('SimSun')", "400 900"),
        ("BrandDisplay", heavy_cjk_800, "700 900"),
        ("BrandSerif", "local('STSongti-SC-Bold'), local('Songti SC Bold'), local('STSongti-SC-Black'), local('Noto Serif CJK SC Bold'), local('NotoSerifCJKsc-Bold'), local('Source Han Serif SC Bold'), local('SimSun')", "600 900"),
        ("BrandNumeric", "local('SFProDisplay-Bold'), local('SF Pro Display Bold'), local('HelveticaNeue-Bold'), local('AlibabaPuHuiTi_3_85_Bold'), local('Segoe UI Bold'), local('Noto Sans Bold')", "600 900"),
        ("BrandSans", "local('AlibabaPuHuiTi_3_55_Regular'), local('PingFangSC-Regular'), local('HiraginoSansGB-W3'), local('Noto Sans CJK SC'), local('Microsoft YaHei')", "400 600"),
        ("BrandSans", bold_cjk_700, "700 900"),
    ]
    shared_faces = "\n".join(
        f"    @font-face {{\n      font-family: '{fam}';\n      src: {src};\n      font-weight: {wt};\n      font-style: normal;\n    }}"
        for fam, src, wt in face_specs
    )

    body_default = "'Plus Jakarta Sans', 'MiSans', 'AlibabaPuHuiTi3', 'BrandSans', 'PingFang SC', 'Noto Sans CJK SC', 'Microsoft YaHei', sans-serif"
    mono_jet = "'JetBrains Mono', 'IBM Plex Mono', 'SFMono-Regular', Menlo, Consolas, monospace"
    mono_ibm = "'IBM Plex Mono', 'JetBrains Mono', 'SFMono-Regular', Menlo, Consolas, monospace"
    stacks: dict[str, tuple[str, str, str, str]] = {
        "tech": ("'Space Grotesk', 'MiSans', 'AlibabaPuHuiTi3', 'BrandDisplay', 'Hiragino Sans GB', 'PingFang SC', 'Noto Sans CJK SC', 'Microsoft YaHei', sans-serif", body_default.replace("'PingFang SC', ", "'PingFang SC', 'Hiragino Sans GB', "), "'Space Grotesk', 'MiSans', 'AlibabaPuHuiTi3', 'BrandNumeric', 'Microsoft YaHei', sans-serif", "'JetBrains Mono', 'IBM Plex Mono', 'Geist Mono', 'SFMono-Regular', Menlo, Consolas, monospace"),
        "serif": ("'Fraunces', 'Source Han Serif CN VF', 'Noto Serif SC', 'Noto Serif CJK SC', 'BrandSerif', 'STSongti-SC-Bold', 'Songti SC', 'SimSun', Georgia, serif", body_default, "'Fraunces', 'Source Han Serif CN VF', 'Noto Serif SC', 'BrandNumeric', Georgia, serif", mono_ibm),
        "editorial": ("'Instrument Serif', 'Zhuque Fangsong (technical preview)', 'ZhuqueFangsong', 'Source Han Serif CN VF', 'Noto Serif SC', 'Noto Serif CJK SC', 'BrandSerif', 'STSongti-SC-Regular', 'FangSong', Georgia, serif", body_default, "'Instrument Serif', 'Fraunces', 'Source Han Serif CN VF', 'Noto Serif SC', Georgia, serif", mono_ibm),
        "poster": ("'Syne', 'Space Grotesk', 'Alimama ShuHeiTi', 'AlimamaShuHei', 'MiSans', 'AlibabaPuHuiTi3', 'BrandDisplay', 'Hiragino Sans GB', 'Noto Sans CJK SC', 'Microsoft YaHei', sans-serif", body_default, "'Space Grotesk', 'Alimama ShuHeiTi', 'AlimamaShuHei', 'MiSans', 'AlibabaPuHuiTi3', 'Microsoft YaHei', sans-serif", mono_jet),
        "kinetic": ("'Space Grotesk', 'Smiley Sans', 'SmileySans', 'Alimama ShuHeiTi', 'AlimamaShuHei', 'MiSans', 'Hiragino Sans GB', 'Noto Sans CJK SC', sans-serif", body_default, "'Space Grotesk', 'Smiley Sans', 'SmileySans', 'MiSans', sans-serif", mono_jet),
        "wenkai": ("'Fraunces', 'LXGW WenKai Lite', 'LXGWWenKai', 'LXGW WenKai', 'Source Han Serif CN VF', 'Noto Serif SC', Georgia, serif", "'Plus Jakarta Sans', 'LXGW WenKai Lite', 'LXGWWenKai', 'MiSans', 'PingFang SC', 'Noto Sans CJK SC', sans-serif", "'Plus Jakarta Sans', 'LXGW WenKai Lite', 'LXGWWenKai', sans-serif", mono_ibm),
    }
    disp, body, num, mono = stacks.get(style, ("'Plus Jakarta Sans', 'MiSans', 'AlibabaPuHuiTi3', 'BrandDisplay', 'Hiragino Sans GB', 'PingFang SC', 'Noto Sans CJK SC', 'Microsoft YaHei', sans-serif", body_default.replace("'PingFang SC', ", "'PingFang SC', 'Hiragino Sans GB', "), "'Plus Jakarta Sans', 'MiSans', 'AlibabaPuHuiTi3', 'BrandNumeric', 'Microsoft YaHei', sans-serif", mono_jet))
    return shared_faces, disp, body, num, mono


def find_baked_reference_embeds(text: str) -> list[str]:
    return sorted(set(_BAKED_REF_RE.findall(text))) if text else []


def lint_deck_html(html_text: str) -> list[str]:
    warnings: list[str] = []
    if baked := find_baked_reference_embeds(html_text):
        warnings.append(
            f"Forbidden text-baked reference draft(s) embedded in HTML: {', '.join(baked)}. "
            "Restore slides into editable HTML text with clean assets/plates/ or assets/crops/ instead."
        )
    if "calc(100vw" in html_text or "calc(100vh" in html_text:
        warnings.append("Detected calc(100vw/100vh) in CSS; use JS fitStage() scaling instead.")
    if 'rel="icon"' not in html_text and "rel='icon'" not in html_text:
        warnings.append('Missing <link rel="icon" href="data:,">.')
    if "deck-stage" not in html_text:
        warnings.append("Missing .deck-stage container.")
    if "URLSearchParams" not in html_text:
        warnings.append("Missing ?slide=1..N URLSearchParams handler.")
    if "fetch(" in html_text:
        warnings.append("Avoid fetch() in web/index.html so file:// works without CORS errors.")
    for block in re.findall(r"@font-face\s*\{[^}]+\}", html_text, re.I | re.S):
        if re.search(r"font-weight\s*:\s*(?:700|800|900)", block):
            idx_pf, idx_hi = block.find("PingFangSC-Semibold"), block.find("HiraginoSansGB-W6")
            if idx_pf != -1 and idx_hi != -1 and idx_pf < idx_hi:
                warnings.append("local('PingFangSC-Semibold') appears before local('HiraginoSansGB-W6') in heavy @font-face.")
                break
    raw_styles = "\n".join(re.findall(r"<style\b[^>]*>(.*?)</style>", html_text, re.I | re.S))
    for s_id in find_scoped_slide_bg_css_slides(raw_styles):
        warnings.append(
            f"slide {s_id}: per-slide CSS sets .slide background directly; prefer slide metadata 'bg' or 'bg_image' so screen, print, ambient stage, and PPTX stay aligned."
        )
    return warnings


def _is_print_only_at_rule(prelude: str) -> bool:
    low = prelude.strip().lower()
    return low.startswith("@media") and bool(re.search(r"\bprint\b", low)) and not bool(re.search(r"\bnot\s+print\b|\b(?:screen|all)\b", low))


def _scan_css_blocks(text: str):
    n, i = len(text), 0
    while i < n:
        ws = i
        while i < n and text[i].isspace():
            i += 1
        if i > ws:
            yield ("raw", text[ws:i])
        if i >= n:
            break
        if text[i : i + 2] == "/*":
            end = text.find("*/", i + 2)
            if end == -1:
                yield ("raw", text[i:])
                break
            yield ("raw", text[i : end + 2])
            i = end + 2
            continue
        p_start, quote, brace_pos, semi_pos = i, None, -1, -1
        while i < n:
            ch = text[i]
            if quote:
                i += 2 if (ch == "\\" and i + 1 < n) else 1
                if ch == quote:
                    quote = None
                continue
            if ch == "/" and text[i : i + 2] == "/*":
                end = text.find("*/", i + 2)
                i = n if end == -1 else end + 2
                continue
            if ch in ("'", '"'):
                quote = ch
            elif ch == "{":
                brace_pos = i
                i += 1
                break
            elif ch == ";":
                semi_pos = i
                i += 1
                break
            i += 1
        if semi_pos != -1:
            yield ("raw", text[p_start : semi_pos + 1])
            continue
        if brace_pos == -1:
            yield ("raw", text[p_start:])
            break
        prelude = text[p_start:brace_pos].strip()
        depth, b_start, quote = 1, brace_pos + 1, None
        while i < n and depth > 0:
            ch = text[i]
            if quote:
                i += 2 if (ch == "\\" and i + 1 < n) else 1
                if ch == quote:
                    quote = None
                continue
            if ch == "/" and text[i : i + 2] == "/*":
                end = text.find("*/", i + 2)
                i = n if end == -1 else end + 2
                continue
            if ch in ("'", '"'):
                quote = ch
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        body = text[b_start:i]
        if i < n and text[i] == "}":
            i += 1
        yield ("rule", prelude, body)


def strip_css_comments(text: str) -> str:
    """Strip CSS `/* ... */` comments while respecting single/double quoted strings."""
    if not text or "/*" not in text:
        return text or ""
    out: list[str] = []
    n, i, quote = len(text), 0, None
    while i < n:
        ch = text[i]
        if quote:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                i += 1
                out.append(text[i])
            elif ch == quote:
                quote = None
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            if end == -1:
                break
            i = end + 2
            continue
        if ch in ("'", '"'):
            quote = ch
        out.append(ch)
        i += 1
    return "".join(out)


def iter_screen_css_rules(css_text: str):
    cleaned = strip_css_comments(css_text or "")
    for item in _scan_css_blocks(cleaned):
        if item[0] != "rule":
            continue
        _, prelude, body = item
        if prelude.startswith("@"):
            if _NESTABLE_AT_RULE_RE.match(prelude) and not _is_print_only_at_rule(prelude):
                yield from iter_screen_css_rules(body)
        else:
            yield prelude, body


def find_scoped_slide_bg_css_slides(css_text: str | None) -> list[int]:
    if not css_text:
        return []
    hits: set[int] = set()
    for prelude, body in iter_screen_css_rules(css_text):
        slide_ids = [
            int(m.group(1))
            for s in _split_css_top_level(prelude, ",")
            if (m := _SCOPED_SLIDE_ROOT_SEL_RE.fullmatch(s.strip()))
        ]
        if not slide_ids:
            continue
        has_bg_decl = any(
            ":" in decl and decl.split(":", 1)[0].strip().lower() in ("background", "background-color", "background-image")
            for decl in _split_css_top_level(body, ";")
        )
        if has_bg_decl:
            hits.update(slide_ids)
    return sorted(hits)


def inspect_slide_root_css(css_text: str | None) -> dict[str, str]:
    """Extract screen-applicable declarations targeting the `.slide` root element in per-slide CSS."""
    if not css_text or not css_text.strip():
        return {}
    props: dict[str, str] = {}
    for prelude, body in iter_screen_css_rules(css_text):
        sels = [s.strip() for s in _split_css_top_level(prelude, ",") if s.strip()]
        if not any(_SLIDE_ROOT_ONLY_SEL_RE.match(s) for s in sels):
            continue
        for decl in _split_css_top_level(body, ";"):
            if ":" not in decl:
                continue
            k, v = decl.split(":", 1)
            kl = k.strip().lower()
            vc_str = re.sub(r"\s*!important\s*$", "", v.strip(), flags=re.I).strip()
            if not kl or not vc_str:
                continue
            if kl == "background":
                props.pop("background-color", None)
                props.pop("background-image", None)
            props[kl] = vc_str
    return props


def extract_css_bg_image_url(root_css: dict[str, str]) -> tuple[str | None, bool]:
    """Return `(url_or_none, explicitly_cleared)` from `.slide` root CSS declarations."""
    raw_bi = root_css.get("background-image", "").strip()
    raw_bg = root_css.get("background", "").strip()
    for val in (raw_bi, raw_bg):
        if val and (m := _CSS_URL_RE.search(val)):
            if u := (m.group(1) or m.group(2) or m.group(3) or "").strip():
                return u, False
    if raw_bi or raw_bg:
        return None, True
    return None, False


def _split_css_top_level(text: str, sep: str = ",") -> list[str]:
    parts, buf = [], []
    n, i, paren, bracket, quote = len(text), 0, 0, 0, None
    while i < n:
        ch = text[i]
        if quote:
            buf.append(ch)
            if ch == "\\" and i + 1 < n:
                i += 1
                buf.append(text[i])
            elif ch == quote:
                quote = None
            i += 1
            continue
        if ch == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            if end == -1:
                buf.append(text[i:])
                break
            buf.append(text[i : end + 2])
            i = end + 2
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch == "(":
            paren += 1
        elif ch == ")" and paren > 0:
            paren -= 1
        elif ch == "[":
            bracket += 1
        elif ch == "]" and bracket > 0:
            bracket -= 1
        elif ch == sep and paren == 0 and bracket == 0:
            parts.append("".join(buf))
            buf = []
            i += 1
            continue
        buf.append(ch)
        i += 1
    if buf or parts:
        parts.append("".join(buf))
    return parts


def _scope_selector_list(selector_text: str, scope: str) -> str:
    scoped: list[str] = []
    for raw_sel in _split_css_top_level(selector_text, ","):
        if not (sel := raw_sel.strip()):
            continue
        if _ALREADY_SCOPED_RE.match(sel):
            scoped.append(sel)
        elif _LEADING_SLIDE_SELF_RE.match(sel):
            scoped.append(_LEADING_SLIDE_SELF_RE.sub(scope, sel, count=1))
        else:
            scoped.append(f"{scope} {sel}")
    return ", ".join(scoped) if scoped else selector_text.strip()


def scope_slide_css(css_text: str, slide_pos: int) -> str:
    """Scope per-slide CSS rules under `.slide[data-slide="<slide_pos>"]`."""
    if not (src := (css_text or "").strip()):
        return ""
    scope = f'.slide[data-slide="{int(slide_pos)}"]'

    def _transform(text: str) -> str:
        out: list[str] = []
        for item in _scan_css_blocks(text):
            if item[0] == "raw":
                out.append(item[1])
            else:
                _, prelude, body = item
                if prelude.startswith("@"):
                    out.append(f"{prelude} {{{_transform(body)}}}" if _NESTABLE_AT_RULE_RE.match(prelude) else f"{prelude} {{{body}}}")
                else:
                    out.append(f"{_scope_selector_list(prelude, scope)} {{{body}}}")
        return "".join(out)

    return _transform(src)
