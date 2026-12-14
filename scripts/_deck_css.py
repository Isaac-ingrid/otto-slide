#!/usr/bin/env python3
"""Font ladders, analytical 2nd-order spring curves, CSS scoping, and shell text/color helpers."""
from __future__ import annotations

from html.parser import HTMLParser
import math
from pathlib import Path
import re
from typing import Any

STAGE_CHROME_IDS = frozenset({
    "deck-overview", "deck-controls", "deck-notes-hud",
    "deck-lightbox", "deck-blackout", "deck-presenter",
    "deck-proofbar", "deck-progress",
    "deck-ambient-webgl", "deck-cursor-spot",
})


def load_ambient_sections(stage_dir: Path, ambient: str) -> tuple[str, str]:
    """Return `(css_section, js_section)` for opt-in ambient stages; empty when `ambient == 'none'`."""
    if ambient != "webgl-silk":
        return "", ""
    css = (stage_dir / "stage-ambient-silk.css").read_text(encoding="utf-8")
    js = (stage_dir / "stage-ambient-silk.js").read_text(encoding="utf-8")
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

HEX_RE = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
RGB_RE = re.compile(r"rgba?\(\s*(\d{1,3})\s*[,\s]\s*(\d{1,3})\s*[,\s]\s*(\d{1,3})", re.IGNORECASE)
_NOTES_ASIDE_RE = re.compile(r"<aside\b[^>]*\bclass\s*=\s*[\"'][^\"']*\bnotes\b[^\"']*[\"'][^>]*>(.*?)</aside>", re.I | re.S)
_BAKED_REF_RE = re.compile(r"assets/reference/(?:s\d+|deck-2x2|overview[^\s\"'()]*)\.(?:png|jpe?g|webp)", re.IGNORECASE)
_ALREADY_SCOPED_RE = re.compile(r"^(?:section)?\.slide\s*\[\s*data-slide\s*=|^:root\b|^html\b|^body\b", re.IGNORECASE)
_LEADING_SLIDE_SELF_RE = re.compile(r"^(?:section)?\.slide(?=$|[\s:.\[>+~])", re.IGNORECASE)
_NESTABLE_AT_RULE_RE = re.compile(r"^@(?:media|supports|container|layer)\b", re.IGNORECASE)


def extract_solid_hex(bg: str | None, fallback: str = "#FFFFFF") -> str:
    for candidate in (bg, fallback):
        if not candidate:
            continue
        if m := HEX_RE.search(candidate):
            h = m.group(1)
            return f"#{(''.join(c * 2 for c in h) if len(h) == 3 else h).upper()}"
        if mr := RGB_RE.search(candidate):
            r, g, b = (max(0, min(255, int(mr.group(i)))) for i in (1, 2, 3))
            return f"#{r:02X}{g:02X}{b:02X}"
    return "#FFFFFF"


def infer_polarity(bg: str | None, fallback: str = "light") -> str:
    if not bg or not (m := HEX_RE.search(bg)):
        return fallback
    h = "".join(c * 2 for c in m.group(1)) if len(m.group(1)) == 3 else m.group(1)
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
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
        "tech": (
            "'Space Grotesk', 'MiSans', 'AlibabaPuHuiTi3', 'BrandDisplay', 'Hiragino Sans GB', 'PingFang SC', 'Noto Sans CJK SC', 'Microsoft YaHei', sans-serif",
            "'Plus Jakarta Sans', 'MiSans', 'AlibabaPuHuiTi3', 'BrandSans', 'PingFang SC', 'Hiragino Sans GB', 'Noto Sans CJK SC', 'Microsoft YaHei', sans-serif",
            "'Space Grotesk', 'MiSans', 'AlibabaPuHuiTi3', 'BrandNumeric', 'Microsoft YaHei', sans-serif",
            "'JetBrains Mono', 'IBM Plex Mono', 'Geist Mono', 'SFMono-Regular', Menlo, Consolas, monospace",
        ),
        "serif": (
            "'Fraunces', 'Source Han Serif CN VF', 'Noto Serif SC', 'Noto Serif CJK SC', 'BrandSerif', 'STSongti-SC-Bold', 'Songti SC', 'SimSun', Georgia, serif",
            body_default,
            "'Fraunces', 'Source Han Serif CN VF', 'Noto Serif SC', 'BrandNumeric', Georgia, serif",
            mono_ibm,
        ),
        "editorial": (
            "'Instrument Serif', 'Zhuque Fangsong (technical preview)', 'ZhuqueFangsong', 'Source Han Serif CN VF', 'Noto Serif SC', 'Noto Serif CJK SC', 'BrandSerif', 'STSongti-SC-Regular', 'FangSong', Georgia, serif",
            body_default,
            "'Instrument Serif', 'Fraunces', 'Source Han Serif CN VF', 'Noto Serif SC', Georgia, serif",
            mono_ibm,
        ),
        "poster": (
            "'Syne', 'Space Grotesk', 'Alimama ShuHeiTi', 'AlimamaShuHei', 'MiSans', 'AlibabaPuHuiTi3', 'BrandDisplay', 'Hiragino Sans GB', 'Noto Sans CJK SC', 'Microsoft YaHei', sans-serif",
            body_default,
            "'Space Grotesk', 'Alimama ShuHeiTi', 'AlimamaShuHei', 'MiSans', 'AlibabaPuHuiTi3', 'Microsoft YaHei', sans-serif",
            mono_jet,
        ),
        "kinetic": (
            "'Space Grotesk', 'Smiley Sans', 'SmileySans', 'Alimama ShuHeiTi', 'AlimamaShuHei', 'MiSans', 'Hiragino Sans GB', 'Noto Sans CJK SC', sans-serif",
            body_default,
            "'Space Grotesk', 'Smiley Sans', 'SmileySans', 'MiSans', sans-serif",
            mono_jet,
        ),
        "wenkai": (
            "'Fraunces', 'LXGW WenKai Lite', 'LXGWWenKai', 'LXGW WenKai', 'Source Han Serif CN VF', 'Noto Serif SC', Georgia, serif",
            "'Plus Jakarta Sans', 'LXGW WenKai Lite', 'LXGWWenKai', 'MiSans', 'PingFang SC', 'Noto Sans CJK SC', sans-serif",
            "'Plus Jakarta Sans', 'LXGW WenKai Lite', 'LXGWWenKai', sans-serif",
            mono_ibm,
        ),
    }
    disp, body, num, mono = stacks.get(style, (
        "'Plus Jakarta Sans', 'MiSans', 'AlibabaPuHuiTi3', 'BrandDisplay', 'Hiragino Sans GB', 'PingFang SC', 'Noto Sans CJK SC', 'Microsoft YaHei', sans-serif",
        "'Plus Jakarta Sans', 'MiSans', 'AlibabaPuHuiTi3', 'BrandSans', 'PingFang SC', 'Hiragino Sans GB', 'Noto Sans CJK SC', 'Microsoft YaHei', sans-serif",
        "'Plus Jakarta Sans', 'MiSans', 'AlibabaPuHuiTi3', 'BrandNumeric', 'Microsoft YaHei', sans-serif",
        mono_jet,
    ))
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
    return warnings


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
        n, i = len(text), 0
        while i < n:
            ws_start = i
            while i < n and text[i].isspace():
                i += 1
            if i > ws_start:
                out.append(text[ws_start:i])
            if i >= n:
                break
            if text[i] == "/" and i + 1 < n and text[i + 1] == "*":
                end = text.find("*/", i + 2)
                if end == -1:
                    out.append(text[i:])
                    break
                out.append(text[i : end + 2])
                i = end + 2
                continue
            prelude_start, quote, brace_pos, semi_pos = i, None, -1, -1
            while i < n:
                ch = text[i]
                if quote:
                    if ch == "\\" and i + 1 < n:
                        i += 2
                        continue
                    if ch == quote:
                        quote = None
                    i += 1
                    continue
                if ch == "/" and i + 1 < n and text[i + 1] == "*":
                    end = text.find("*/", i + 2)
                    i = n if end == -1 else end + 2
                    continue
                if ch in ("'", '"'):
                    quote = ch
                    i += 1
                    continue
                if ch == "{":
                    brace_pos = i
                    i += 1
                    break
                if ch == ";":
                    semi_pos = i
                    i += 1
                    break
                i += 1
            if semi_pos != -1:
                out.append(text[prelude_start : semi_pos + 1])
                continue
            if brace_pos == -1:
                out.append(text[prelude_start:])
                break
            prelude = text[prelude_start:brace_pos].strip()
            depth, body_start, quote = 1, brace_pos + 1, None
            while i < n and depth > 0:
                ch = text[i]
                if quote:
                    if ch == "\\" and i + 1 < n:
                        i += 2
                        continue
                    if ch == quote:
                        quote = None
                    i += 1
                    continue
                if ch == "/" and i + 1 < n and text[i + 1] == "*":
                    end = text.find("*/", i + 2)
                    i = n if end == -1 else end + 2
                    continue
                if ch in ("'", '"'):
                    quote = ch
                    i += 1
                    continue
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        break
                i += 1
            body_end = i
            if i < n and text[i] == "}":
                i += 1
            body = text[body_start:body_end]
            if prelude.startswith("@"):
                out.append(f"{prelude} {{{_transform(body)}}}" if _NESTABLE_AT_RULE_RE.match(prelude) else f"{prelude} {{{body}}}")
            else:
                out.append(f"{_scope_selector_list(prelude, scope)} {{{body}}}")
        return "".join(out)

    return _transform(src)
