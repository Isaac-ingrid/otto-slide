#!/usr/bin/env python3
"""Static structural, accessibility, contrast, and anti-slop linter for otto-slide decks.

Pure Python 3.10+ standard library. Combines otto-diagram-studio's SVG safety/viewBox/a11y
checks with presentation-specific guardrails:
  - Security & offline checks: no inline on*= handlers, javascript: URLs, remote <script>,
    fetch() in file:// decks, or external links when --offline is enabled.
  - Anti-slop & presentation hygiene:
      * No text-baked Stage-1 reference images (`assets/reference/sN.png`).
      * No expensive SVG filters (`feTurbulence`, `feDisplacementMap`, `feConvolveMatrix`).
      * No fullwidth pipe `｜` separators in slide headings (`<h1>`-`<h3>`).
      * No interactive web form widgets (`<input>`, `<select>`, `<textarea>`) inside slides.
      * Per-slide text density budget warning (`> 360` CJK chars or `> 200` words unless opted in).
      * Root CSS token WCAG contrast verification (`--ink`, `--ink-muted`, `--accent` vs `--bg`).
      * Valid `viewBox` on all `<svg>`, accessible `<title>` + `<desc>` on `role="img"` SVGs,
        and duplicate `id` detection.

Usage:
  python scripts/lint_deck.py web/index.html [--offline] [--strict-svg] [--json]
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
from _deck_css import STAGE_CHROME_IDS, find_scoped_slide_bg_css_slides
import _layout_guards as lg
from _pptx_svg_path import tokenize_svg_path_checked
from _qr_svg import expand_data_qrs
import _runtime_utils as ru
from _visual_styles import audit_deck_token_contrast

MAX_SVG_TITLE_LEN = 60
MAX_SLIDE_CJK_CHARS = 360
MAX_SLIDE_LATIN_WORDS = 200
MIN_SLIDE_TEXT_PX = 18.0
_INLINE_FS_PX_RE = re.compile(r"(?:^|;)\s*font-size\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*px\b", re.IGNORECASE)
_SCOPED_RULE_FS_RE = re.compile(
    r'\.slide\[data-slide="(\d+)"\][^{]*\{[^}]*?\bfont-size\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*px\b',
    re.IGNORECASE | re.DOTALL,
)

REMOTE_URL_RE = re.compile(r"^\s*(?:https?:)?//", re.IGNORECASE)
CSS_URL_FUNC_RE = re.compile(r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^'")]+))\s*\)""", re.IGNORECASE)
CSS_IMAGE_SET_RE = re.compile(r"""(?:^|[^\w-])(?:-webkit-)?image-set\(\s*([^)]*)\)""", re.IGNORECASE)
CSS_QUOTED_STR_RE = re.compile(r"""(?:"([^"]*)"|'([^']*)')""")
CSS_IMPORT_RE = re.compile(
    r"""@import\s+(?:url\(\s*(?:"([^"]*)"|'([^']*)'|([^'")]+))\s*\)|"([^"]*)"|'([^']*)')""",
    re.IGNORECASE,
)
JS_URL_RE = re.compile(r"^\s*javascript\s*:", re.IGNORECASE)
BAKED_REF_RE = re.compile(
    r"assets/reference/(?:s\d+|deck-2x2|overview[^\s\"'()]*)\.(?:png|jpe?g|webp)",
    re.IGNORECASE,
)
EXPENSIVE_FILTER_TAGS = frozenset({"feturbulence", "fedisplacementmap", "feconvolvematrix"})
FORM_SLOP_TAGS = frozenset({"input", "select", "textarea"})
HEADING_TAGS = frozenset({"h1", "h2", "h3"})
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
LATIN_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['-][A-Za-z0-9]+)*")


def parse_viewbox(raw: str | None) -> str | None:
    if not raw or not raw.strip():
        return "<svg> must have a viewBox attribute"
    tokens = [t for t in re.split(r"[\s,]+", raw.strip()) if t]
    if len(tokens) != 4:
        return f"invalid viewBox {raw!r}: expected 4 numbers"
    nums: list[float] = []
    for tok in tokens:
        if "_" in tok or not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", tok):
            return f"malformed viewBox token {tok!r} in {raw!r}"
        val = float(tok)
        if not math.isfinite(val):
            return f"non-finite viewBox token {tok!r}"
        nums.append(val)
    if nums[2] <= 0 or nums[3] <= 0:
        return f"viewBox width and height must be positive (got {raw!r})"
    return None


class DeckInspector(HTMLParser):
    def __init__(self, *, offline: bool = False, strict_svg: bool = False) -> None:
        super().__init__(convert_charrefs=True)
        self.offline = offline
        self.strict_svg = strict_svg
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.all_ids: list[str] = []
        self.svg_stack: list[dict[str, Any]] = []
        self.root_svgs: list[dict[str, Any]] = []
        self.svg_text_tracker = lg.SvgTextCollisionTracker()
        self.capture_svg_tag: str | None = None
        self.capture_svg_buf: list[str] = []
        self.capture_svg_id: str | None = None
        self.in_svg_rcdata_depth = 0

        self.in_style_or_script = 0
        self.in_inert_tag = 0
        self.in_style_tag = 0
        self.style_blocks: list[str] = []
        self._cur_style_buf: list[str] = []
        self.in_notes_aside = 0
        self.in_overview = 0

        self.current_slide: dict[str, Any] | None = None
        self.slides_stats: list[dict[str, Any]] = []
        self.heading_tag: str | None = None
        self.heading_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        cls_tokens = set(attr_map.get("class", "").split())

        if "deck-overview" in cls_tokens or attr_map.get("id") in STAGE_CHROME_IDS:
            self.in_overview += 1
        elif self.in_overview > 0 and tag_l in ("div", "section", "nav", "aside"):
            self.in_overview += 1

        if tag_l == "aside" and "notes" in cls_tokens:
            self.in_notes_aside += 1

        if "id" in attr_map and attr_map["id"].strip():
            self.all_ids.append(attr_map["id"].strip())

        for k, v in attr_map.items():
            if k.startswith("on") and len(k) > 2:
                self.errors.append(f"executable inline handler {k!r} on <{tag_l}> is forbidden")
            if k in {"href", "xlink:href", "src", "action"} and JS_URL_RE.match(v):
                self.errors.append(f"javascript: URL in {k!r} on <{tag_l}> is forbidden")

        if tag_l in ("template", "noscript"):
            self.in_inert_tag += 1
        if tag_l in ("style", "script"):
            self.in_style_or_script += 1
            if tag_l == "style":
                self.in_style_tag += 1
                self._cur_style_buf = []
            elif tag_l == "script":
                src = attr_map.get("src", "")
                if src and REMOTE_URL_RE.match(src):
                    self.errors.append(f"remote <script src={src!r}> is forbidden in standalone slides")

        if self.offline:
            if tag_l == "link" and REMOTE_URL_RE.match(attr_map.get("href", "")):
                self.errors.append(f"offline mode forbids external <link href={attr_map['href']!r}>")
            if tag_l in {"img", "source", "iframe", "video", "audio", "embed", "track", "input"} and REMOTE_URL_RE.match(attr_map.get("src", "")):
                self.errors.append(f"offline mode forbids external <{tag_l} src={attr_map['src']!r}>")
            if tag_l == "video" and REMOTE_URL_RE.match(attr_map.get("poster", "")):
                self.errors.append(f"offline mode forbids external <video poster={attr_map['poster']!r}>")
            if tag_l == "object" and REMOTE_URL_RE.match(attr_map.get("data", "")):
                self.errors.append(f"offline mode forbids external <object data={attr_map['data']!r}>")
            if REMOTE_URL_RE.match(attr_map.get("background", "")):
                self.errors.append(f"offline mode forbids external <{tag_l} background={attr_map['background']!r}>")
            for ss_attr in ("srcset", "imagesrcset"):
                if ss_val := attr_map.get(ss_attr, "").strip():
                    for cand in ss_val.split(","):
                        u_tok = cand.strip().split()[0] if cand.strip() else ""
                        if u_tok and REMOTE_URL_RE.match(u_tok):
                            self.errors.append(f"offline mode forbids external {ss_attr} URL {u_tok!r} on <{tag_l}>")
            if tag_l in {"image", "use", "feimage", "mpath"}:
                for h_attr in ("href", "xlink:href"):
                    if REMOTE_URL_RE.match(attr_map.get(h_attr, "")):
                        self.errors.append(f"offline mode forbids external <{tag_l} {h_attr}={attr_map[h_attr]!r}>")
            if st_inline := attr_map.get("style", ""):
                for m_u in CSS_URL_FUNC_RE.finditer(st_inline):
                    u_val = (m_u.group(1) or m_u.group(2) or m_u.group(3) or "").strip()
                    if REMOTE_URL_RE.match(u_val):
                        self.errors.append(f"offline mode forbids external CSS url({u_val!r}) in inline style on <{tag_l}>")
                for m_is in CSS_IMAGE_SET_RE.finditer(st_inline):
                    for m_q in CSS_QUOTED_STR_RE.finditer(m_is.group(1)):
                        u_val = (m_q.group(1) or m_q.group(2) or "").strip()
                        if REMOTE_URL_RE.match(u_val):
                            self.errors.append(f"offline mode forbids external CSS image-set({u_val!r}) in inline style on <{tag_l}>")

        if tag_l in EXPENSIVE_FILTER_TAGS:
            self.errors.append(f"expensive SVG filter <{tag_l}> is forbidden (use clean plates or CSS gradients)")

        if self.current_slide is None and self.in_overview == 0 and self.in_style_or_script == 0 and self.in_inert_tag == 0 and tag_l == "section" and ("slide" in cls_tokens or "data-slide" in attr_map):
            s_num = attr_map.get("data-slide") or str(len(self.slides_stats) + 1)
            self.current_slide = {
                "slide": s_num,
                "data_bg": attr_map.get("data-bg", "").strip(),
                "density_mode": attr_map.get("data-density", "").strip().lower(),
                "section_depth": 1,
                "text_chunks": [],
                "headings": [],
            }
        elif self.current_slide is not None and self.in_overview == 0 and self.in_inert_tag == 0 and tag_l == "section":
            self.current_slide["section_depth"] = int(self.current_slide.get("section_depth", 1)) + 1

        if self.current_slide is not None and self.in_overview == 0 and self.in_inert_tag == 0:
            if tag_l in FORM_SLOP_TAGS:
                self.errors.append(
                    f"slide {self.current_slide['slide']}: interactive form element <{tag_l}> is forbidden in slides"
                )
            if tag_l in HEADING_TAGS:
                self.heading_tag = tag_l
                self.heading_buf = []
            is_hidden_el = (
                "hidden" in attr_map
                or attr_map.get("aria-hidden", "").strip().lower() == "true"
                or attr_map.get("data-allow-micro", "").strip().lower() == "true"
                or (bool(self.svg_stack) and self.svg_stack[0]["attrs"].get("aria-hidden", "").strip().lower() == "true")
            )
            if not is_hidden_el and self.in_notes_aside == 0 and self.in_style_or_script == 0:
                m_fs = _INLINE_FS_PX_RE.search(attr_map.get("style", ""))
                raw_fs = float(m_fs.group(1)) if m_fs else None
                if raw_fs is None and tag_l in ("text", "tspan") and attr_map.get("font-size"):
                    m_num = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(?:px)?\s*$", attr_map["font-size"], re.I)
                    if m_num:
                        raw_fs = float(m_num.group(1))
                if raw_fs is not None and 0.0 < raw_fs < MIN_SLIDE_TEXT_PX:
                    self.warnings.append(
                        f"slide {self.current_slide['slide']}: micro-text font-size {raw_fs:g}px (< {MIN_SLIDE_TEXT_PX:g}px projector floor) on <{tag_l}>"
                    )

        if tag_l == "svg":
            track_ov = (
                (len(self.svg_stack) == 0 and self.in_overview == 0 and self.in_notes_aside == 0 and self.in_style_or_script == 0)
                or (bool(self.svg_stack) and bool(self.svg_stack[0].get("track_overlap")))
            )
            entry = {
                "attrs": attr_map,
                "depth": len(self.svg_stack),
                "slide": self.current_slide["slide"] if self.current_slide else None,
                "first_child_tag": None,
                "title_id": None,
                "title_text": None,
                "desc_id": None,
                "desc_text": None,
                "track_overlap": track_ov,
                "svg_geom": None,
            }
            self.svg_stack.append(entry)
            if track_ov:
                self.svg_text_tracker.on_starttag(tag_l, attr_map)
            return

        if self.svg_stack:
            if tag_l == "path" and "d" in attr_map:
                _, path_err = tokenize_svg_path_checked(attr_map.get("d", ""))
                if path_err:
                    s_lbl = f"slide {self.current_slide['slide']}: " if self.current_slide else ""
                    self.errors.append(f"{s_lbl}malformed SVG <path> d attribute ({path_err})")
            if self.svg_stack[0].get("track_overlap"):
                self.svg_text_tracker.on_starttag(tag_l, attr_map)
            top = self.svg_stack[-1]
            if top["first_child_tag"] is None:
                top["first_child_tag"] = tag_l
            if tag_l in {"title", "desc"}:
                self.in_svg_rcdata_depth += 1
            if tag_l in {"title", "desc"} and len(self.svg_stack) == 1:
                if (tag_l == "title" and top["title_text"] is None) or (tag_l == "desc" and top["desc_text"] is None):
                    self.capture_svg_tag = tag_l
                    self.capture_svg_buf = []
                    self.capture_svg_id = attr_map.get("id", "").strip() or None

    def handle_data(self, data: str) -> None:
        if self.in_svg_rcdata_depth > 0 and "<" in data:
            self.errors.append("forbidden raw markup '<' inside SVG <title>/<desc> (HTML5 RCDATA parser differential)")
        if self.in_style_tag > 0:
            self._cur_style_buf.append(data)
        if self.capture_svg_tag is not None:
            self.capture_svg_buf.append(data)
        if self.in_style_or_script > 0 or self.in_inert_tag > 0 or self.in_notes_aside > 0 or self.in_overview > 0:
            return
        if self.svg_stack and self.svg_stack[0].get("track_overlap") and self.capture_svg_tag is None:
            self.svg_text_tracker.on_data(data)
        if self.heading_tag is not None:
            self.heading_buf.append(data)
        if self.current_slide is not None and not self.svg_stack:
            self.current_slide["text_chunks"].append(data)

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l == "style" and self.in_style_tag > 0:
            self.in_style_tag -= 1
            if self.in_style_tag == 0 and self._cur_style_buf:
                self.style_blocks.append("".join(self._cur_style_buf))
                self._cur_style_buf = []
        if tag_l in ("style", "script") and self.in_style_or_script > 0:
            self.in_style_or_script -= 1
        if tag_l in ("template", "noscript") and self.in_inert_tag > 0:
            self.in_inert_tag -= 1
        if tag_l == "aside" and self.in_notes_aside > 0:
            self.in_notes_aside -= 1
        if self.in_overview > 0 and tag_l in ("div", "section", "nav", "aside"):
            self.in_overview -= 1

        if self.heading_tag == tag_l and self.current_slide is not None:
            h_text = "".join(self.heading_buf).strip()
            if h_text:
                self.current_slide["headings"].append(h_text)
                if "｜" in h_text:
                    self.errors.append(
                        f"slide {self.current_slide['slide']}: forbidden fullwidth pipe '｜' in heading {h_text!r}"
                    )
            self.heading_tag = None
            self.heading_buf = []

        if tag_l in {"title", "desc"} and self.in_svg_rcdata_depth > 0:
            self.in_svg_rcdata_depth -= 1
        if self.capture_svg_tag == tag_l and self.svg_stack:
            top = self.svg_stack[-1]
            text = "".join(self.capture_svg_buf).strip()
            if tag_l == "title":
                top["title_id"] = self.capture_svg_id
                top["title_text"] = text
            elif tag_l == "desc":
                top["desc_id"] = self.capture_svg_id
                top["desc_text"] = text
            self.capture_svg_tag = None
            self.capture_svg_buf = []
            self.capture_svg_id = None

        if self.svg_stack and self.svg_stack[0].get("track_overlap"):
            self.svg_text_tracker.on_endtag(tag_l)

        if tag_l == "svg" and self.svg_stack:
            done = self.svg_stack.pop()
            if done["depth"] == 0:
                if done.get("track_overlap") and self.svg_text_tracker.completed_svgs:
                    done["svg_geom"] = self.svg_text_tracker.completed_svgs.pop(0)
                self.root_svgs.append(done)

        if tag_l == "section" and self.current_slide is not None and self.in_overview == 0 and self.in_inert_tag == 0:
            self.current_slide["section_depth"] = int(self.current_slide.get("section_depth", 1)) - 1
            if self.current_slide["section_depth"] <= 0:
                self._flush_unclosed_svgs(f"end of slide {self.current_slide['slide']}")
                self.slides_stats.append(self.current_slide)
                self.current_slide = None

    def _flush_unclosed_svgs(self, boundary: str) -> None:
        if not self.svg_stack:
            return
        root_entry = self.svg_stack[0]
        s_tag = f"slide {root_entry['slide']}: " if root_entry.get("slide") else ""
        self.errors.append(f"{s_tag}unclosed <svg> element before {boundary}")
        if root_entry.get("track_overlap"):
            root_entry["svg_geom"] = self.svg_text_tracker.force_close_all()
        self.root_svgs.append(root_entry)
        self.svg_stack.clear()
        self.capture_svg_tag = None
        self.capture_svg_buf = []
        self.capture_svg_id = None

    def close(self) -> None:
        super().close()
        self._flush_unclosed_svgs("end of document")


def _audit_root_token_contrast(
    html_text: str,
    *,
    slides_stats: list[dict[str, Any]] | None = None,
    style_blocks: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    return audit_deck_token_contrast(html_text, slides_stats=slides_stats, style_blocks=style_blocks)


def lint_deck_file(
    path: Path,
    *,
    offline: bool = False,
    strict_svg: bool = False,
    check_contrast: bool = True,
) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8", errors="replace")
    qr_errors: list[str] = []
    if "data-qr" in text.lower():
        try:
            text = expand_data_qrs(text)
        except ValueError as exc:
            qr_errors.append(str(exc))
    inspector = DeckInspector(offline=offline, strict_svg=strict_svg)
    inspector.feed(text)
    inspector.close()

    errors = qr_errors + list(inspector.errors)
    warnings = list(inspector.warnings)

    if offline and inspector.style_blocks:
        clean_css = re.sub(r"/\*.*?\*/", "", "\n".join(inspector.style_blocks), flags=re.DOTALL)
        for m_imp in CSS_IMPORT_RE.finditer(clean_css):
            imp_url = next((g.strip() for g in m_imp.groups() if g is not None), "")
            if imp_url:
                errors.append(f"offline mode forbids CSS @import {imp_url!r}")
        for m_url in CSS_URL_FUNC_RE.finditer(clean_css):
            u_val = (m_url.group(1) or m_url.group(2) or m_url.group(3) or "").strip()
            if REMOTE_URL_RE.match(u_val):
                errors.append(f"offline mode forbids external CSS url({u_val!r})")
        for m_is in CSS_IMAGE_SET_RE.finditer(clean_css):
            for m_q in CSS_QUOTED_STR_RE.finditer(m_is.group(1)):
                u_val = (m_q.group(1) or m_q.group(2) or "").strip()
                if REMOTE_URL_RE.match(u_val):
                    errors.append(f"offline mode forbids external CSS image-set({u_val!r})")

    baked = sorted(set(BAKED_REF_RE.findall(text)))
    if baked:
        errors.append(
            f"forbidden text-baked Stage-1 reference image(s) embedded: {', '.join(baked)}"
        )

    is_full_deck = "<!doctype html" in text.lower() and "deck-stage" in text
    if is_full_deck:
        if "fetch(" in text:
            errors.append("fetch() is forbidden in assembled deck HTML (breaks file:// offline viewing)")
        if "calc(100vw" in text or "calc(100vh" in text:
            warnings.append("detected calc(100vw/100vh) in CSS; rely on fitStage() scaling instead")

    if check_contrast:
        c_errs, c_warns = _audit_root_token_contrast(
            text, slides_stats=inspector.slides_stats, style_blocks=inspector.style_blocks
        )
        errors.extend(c_errs)
        warnings.extend(c_warns)

    for m_sc in _SCOPED_RULE_FS_RE.finditer(text):
        s_id, px_s = m_sc.group(1), float(m_sc.group(2))
        if 0.0 < px_s < MIN_SLIDE_TEXT_PX:
            warnings.append(f"slide {s_id}: micro-text CSS rule font-size {px_s:g}px (< {MIN_SLIDE_TEXT_PX:g}px projector floor)")
    if inspector.style_blocks:
        for s_id in find_scoped_slide_bg_css_slides("\n".join(inspector.style_blocks)):
            warnings.append(
                f"slide {s_id}: per-slide CSS sets .slide background directly; prefer slide metadata 'bg' or 'bg_image' so screen, print, ambient stage, and PPTX stay aligned"
            )

    # SVG checks
    for idx, svg in enumerate(inspector.root_svgs, start=1):
        attrs = svg["attrs"]
        is_hidden = attrs.get("aria-hidden", "").lower() == "true"
        s_tag = f"slide {svg['slide']} " if svg["slide"] else ""
        prefix = f"{s_tag}svg#{idx}: "
        vb_err = parse_viewbox(attrs.get("viewbox"))
        if vb_err:
            errors.append(prefix + vb_err)
        needs_a11y = (not is_hidden) and (strict_svg or attrs.get("role") == "img")
        if needs_a11y:
            if attrs.get("role") != "img":
                errors.append(prefix + 'diagram <svg> must carry role="img" (or aria-hidden="true" if decorative)')
            if svg["first_child_tag"] != "title":
                errors.append(prefix + "<title> must be the first child element of diagram <svg>")
            if not svg["title_text"]:
                errors.append(prefix + "<title> must not be empty")
            elif len(svg["title_text"]) > MAX_SVG_TITLE_LEN:
                errors.append(prefix + f"<title> exceeds {MAX_SVG_TITLE_LEN} chars ({len(svg['title_text'])})")
            if not svg["desc_text"]:
                errors.append(prefix + "<desc> must not be empty")
            labelledby = [tok for tok in attrs.get("aria-labelledby", "").split() if tok]
            expected = [x for x in (svg["title_id"], svg["desc_id"]) if x]
            if not labelledby or not expected or any(x not in labelledby for x in expected):
                errors.append(prefix + "aria-labelledby must reference <title> and <desc> IDs")
        if not is_hidden and svg.get("svg_geom") is not None:
            for ov_err in lg.find_svg_geometry_issues(svg["svg_geom"]):
                errors.append(prefix + ov_err)

    # Slide text density checks
    for sl in inspector.slides_stats:
        if sl["density_mode"] in ("dense", "dense-table", "handout"):
            continue
        joined = " ".join(sl["text_chunks"])
        cjk_count = len(CJK_RE.findall(joined))
        latin_words = len(LATIN_WORD_RE.findall(CJK_RE.sub(" ", joined)))
        if cjk_count > MAX_SLIDE_CJK_CHARS or latin_words > MAX_SLIDE_LATIN_WORDS:
            warnings.append(
                f"slide {sl['slide']}: high text density ({cjk_count} CJK chars, {latin_words} words); "
                "split across slides or set data-density=\"dense\" for consultation tables"
            )

    seen_ids: set[str] = set()
    for elem_id in inspector.all_ids:
        if elem_id in seen_ids:
            errors.append(f"duplicate id={elem_id!r}")
        seen_ids.add(elem_id)

    return {
        "file": str(path),
        "status": "OK" if not errors else "FAIL",
        "slide_count": len(inspector.slides_stats),
        "svg_count": len(inspector.root_svgs),
        "errors": errors,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    ru.configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Static structural, WCAG, SVG, and anti-slop linter for otto-slide.")
    parser.add_argument("files", nargs="+", type=Path, help="Deck HTML or slide fragment file(s) to check")
    parser.add_argument("--offline", action="store_true", help="Forbid external HTTP(S) stylesheets and media")
    parser.add_argument("--strict-svg", action="store_true", help="Require full <title>/<desc> a11y on all non-hidden SVGs")
    parser.add_argument("--no-contrast", action="store_true", help="Skip :root CSS token contrast audit")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    args = parser.parse_args(argv)

    reports: list[dict[str, Any]] = []
    any_fail = False
    for f in args.files:
        if not f.is_file():
            reports.append({"file": str(f), "status": "FAIL", "errors": [f"file not found: {f}"], "warnings": []})
            any_fail = True
            continue
        rep = lint_deck_file(
            f,
            offline=args.offline,
            strict_svg=args.strict_svg,
            check_contrast=not args.no_contrast,
        )
        if rep["status"] != "OK":
            any_fail = True
        reports.append(rep)

    payload = reports[0] if len(reports) == 1 else {"status": "FAIL" if any_fail else "OK", "files": reports}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for rep in reports:
            print(
                f"{rep['status']} {rep['file']} "
                f"(slides={rep.get('slide_count', 0)}, svgs={rep.get('svg_count', 0)}, "
                f"errors={len(rep['errors'])}, warnings={len(rep['warnings'])})"
            )
            for err in rep["errors"]:
                print(f"  [ERROR] {err}")
            for warn in rep["warnings"]:
                print(f"  [WARN]  {warn}")
    return 1 if any_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
