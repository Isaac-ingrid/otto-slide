#!/usr/bin/env python3
"""Zero-dependency 2D text/shape geometry and overlap guards for otto-slide.

Pure Python 3.10+ standard library. Delegates SVG 2D geometry checks to `_svg_guards.py`
and provides word-wrap estimation plus compiled OOXML (`ppt/slides/slideN.xml`) shape
collision auditing for `html_to_pptx.py` and `verify_deck.py`.
"""
from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
import re
from typing import Any
import xml.etree.ElementTree as ET
import zipfile

from _pptx_parts import BoundedOpcReader
from _svg_guards import (
    SvgTextCollisionTracker,
    _apply_affine_bbox,
    estimate_char_width_px,
    estimate_text_width_px,
    find_svg_geometry_issues,
    parse_svg_length,
    parse_svg_transform,
    safe_float,
)

EMU_PER_PX = 6350.0
_WORD_OR_CHAR_RE = re.compile(r"\s+|[A-Za-z0-9._%+:/-]+|.")
_CLS_SPLIT_RE = re.compile(r"[-_]+")

find_svg_text_overlaps = find_svg_geometry_issues


def class_tokens(classes: list[str]) -> set[str]:
    return {tok for cls in classes for tok in _CLS_SPLIT_RE.split(cls.lower()) if tok}


class _OuterSectionScanner(HTMLParser):
    """HTML-semantic detector for a single outer `<section class="slide" ...>...</section>` wrapper."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.depth = 0
        self.top_elements = 0
        self.non_ws_outside = False
        self.outer_attrs: dict[str, str] | None = None
        self.open_end: int | None = None
        self.close_start: int | None = None
        self._line_offsets: list[int] = [0]

    def prime_source(self, src: str) -> None:
        self._line_offsets = [0]
        for idx, ch in enumerate(src):
            if ch == "\n":
                self._line_offsets.append(idx + 1)

    def _abs_offset(self) -> int:
        line_no, col = self.getpos()
        return self._line_offsets[line_no - 1] + col

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        if self.depth == 0:
            self.top_elements += 1
            if self.top_elements == 1 and tag_l == "section":
                self.outer_attrs = {k.lower(): (v if v is not None else "") for k, v in attrs}
                raw_open = self.get_starttag_text() or ""
                self.open_end = self._abs_offset() + len(raw_open)
                self.depth = 1
                return
            self.outer_attrs = None
            return
        if tag_l == "section":
            self.depth += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.depth == 0:
            self.top_elements += 1
            self.outer_attrs = None

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() != "section" or self.depth == 0:
            return
        if self.depth == 1 and self.top_elements == 1 and self.outer_attrs is not None:
            self.close_start = self._abs_offset()
        self.depth -= 1

    def handle_data(self, data: str) -> None:
        if self.depth == 0 and data.strip():
            self.non_ws_outside = True

    def handle_entityref(self, name: str) -> None:
        if self.depth == 0:
            self.non_ws_outside = True

    def handle_charref(self, name: str) -> None:
        if self.depth == 0:
            self.non_ws_outside = True


def estimate_wrapped_lines(text: str, fs_px: float, box_w_px: float, *, bold: bool = False) -> list[str]:
    """Estimate greedy word- and CJK-wrapped lines inside `box_w_px`."""
    avail_w = max(max(12.0, fs_px * 1.15), float(box_w_px))
    out_lines: list[str] = []
    for raw_para in (text.splitlines() or [text]):
        para = " ".join(raw_para.split())
        if not para:
            continue
        cur: list[str] = []
        cur_w = 0.0
        for tok in _WORD_OR_CHAR_RE.findall(para):
            is_sp = tok.isspace()
            if is_sp and not cur:
                continue
            tok_s = " " if is_sp else tok
            tok_w = sum(estimate_char_width_px(c, fs_px, bold=bold) for c in tok_s)
            if cur and (cur_w + tok_w > avail_w + 1.0):
                if line_s := "".join(cur).rstrip():
                    out_lines.append(line_s)
                cur, cur_w = [], 0.0
                if is_sp:
                    continue
            if not is_sp and tok_w > avail_w + 1.0:
                for ch in tok_s:
                    cw = estimate_char_width_px(ch, fs_px, bold=bold)
                    if cur and (cur_w + cw > avail_w + 1.0):
                        out_lines.append("".join(cur).rstrip())
                        cur, cur_w = [ch], cw
                    else:
                        cur.append(ch)
                        cur_w += cw
            else:
                cur.append(tok_s)
                cur_w += tok_w
        if tail := "".join(cur).rstrip():
            out_lines.append(tail)
    return out_lines or [""]


def read_pptx_app_metadata(pptx_path: Path) -> dict[str, Any]:
    """Read `docProps/app.xml` via `BoundedOpcReader`, returning compile_mode, step_expanded, bg provenance, and error."""
    out: dict[str, Any] = {
        "compile_mode": "", "step_expanded": False, "dom_text_grouping": None,
        "ambient_bg_baked": False, "has_bg_map": False, "slide_bg_map": {}, "error": None,
    }
    try:
        with zipfile.ZipFile(pptx_path, "r") as zf:
            opc = BoundedOpcReader(zf)
            if "docProps/app.xml" in opc.names:
                raw_bytes, root = opc.read_xml_bytes_and_tree("docProps/app.xml")
                raw = raw_bytes.decode("utf-8", errors="replace")
                raw_tags = [t.strip() for t in root.findtext("{*}Company", "").split(";") if t.strip()]
                tags = set(raw_tags)
                out["step_expanded"] = "otto-slide:steps-expanded" in tags
                out["static_trails"]="otto-slide:static-trails" in tags
                out["ambient_bg_baked"] = "otto-slide:ambient-bg-baked" in tags
                groupings = {g for g in ("line", "block", "auto") if f"otto-slide:text-grouping={g}" in tags}
                if len(groupings) == 1:
                    out["dom_text_grouping"] = groupings.pop()
                bg_map_tags = [t for t in raw_tags if t.startswith("otto-slide:bg-map=")]
                if len(bg_map_tags) > 1:
                    raise ValueError("Duplicate otto-slide:bg-map tag in docProps/app.xml")
                if len(bg_map_tags) == 1:
                    raw_map = bg_map_tags[0][len("otto-slide:bg-map="):].strip()
                    if not raw_map:
                        raise ValueError("Empty otto-slide:bg-map in docProps/app.xml")
                    parsed_map: dict[int, dict[str, str]] = {}
                    for entry in raw_map.split(","):
                        parts = entry.split(":")
                        if len(parts) != 3 or not re.fullmatch(r"[1-9][0-9]*", parts[0].strip()):
                            raise ValueError(f"Malformed bg-map entry {entry!r} in docProps/app.xml")
                        s_idx, src_kind, digest = int(parts[0].strip()), parts[1].strip(), parts[2].strip().lower()
                        if s_idx in parsed_map:
                            raise ValueError(f"Duplicate bg-map slide key {s_idx} in docProps/app.xml")
                        if src_kind not in ("baked", "static_plate", "user_bg", "solid"):
                            raise ValueError(f"Unknown bg-map source {src_kind!r} in docProps/app.xml")
                        if src_kind == "solid":
                            if digest not in ("-", ""):
                                raise ValueError(f"Invalid bg-map digest {digest!r} for solid on slide {s_idx}")
                            sha_val = ""
                        elif re.fullmatch(r"[0-9a-f]{64}", digest):
                            sha_val = digest
                        else:
                            raise ValueError(f"Invalid bg-map sha256 {digest!r} for {src_kind} on slide {s_idx}")
                        parsed_map[s_idx] = {"source": src_kind, "sha256": sha_val}
                    out["has_bg_map"] = True
                    out["slide_bg_map"] = parsed_map
                for mode in ("static-ooxml-fallback", "dom-playwright", "dom-cdp", "static-ooxml", "manifest"):
                    if f"<Manager>{mode}</Manager>" in raw or mode in raw:
                        out["compile_mode"] = mode
                        break
    except (OSError, zipfile.BadZipFile, ValueError) as exc:
        out["error"] = str(exc)
    return out


def read_pptx_compile_mode(pptx_path: Path) -> str:
    return str(read_pptx_app_metadata(pptx_path)["compile_mode"])


def read_pptx_step_expanded(pptx_path: Path) -> bool:
    return bool(read_pptx_app_metadata(pptx_path)["step_expanded"])


def audit_ooxml_slide_overlaps(
    sroot: ET.Element,
    slide_num: int,
    ns: dict[str, str],
    *,
    canvas_w_px: float | None = None,
    canvas_h_px: float | None = None,
) -> list[str]:
    """Detect overlapping or out-of-canvas editable text boxes and tables in a compiled `slideN.xml`."""
    boxes: list[dict[str, Any]] = []

    def _compose_rect(xfrm: ET.Element | None, chain: list[tuple[float, float, float, float, float, float]]) -> tuple[float, float, float, float] | None:
        if xfrm is None:
            return None
        off, ext = xfrm.find("a:off", ns), xfrm.find("a:ext", ns)
        if off is None or ext is None:
            return None
        x, y = safe_float(off.get("x")), safe_float(off.get("y"))
        w, h = safe_float(ext.get("cx")), safe_float(ext.get("cy"))
        for gx, gy, gw, gh, chx, chy, chw, chh in reversed(chain):
            sx = (gw / chw) if chw > 0 else 1.0
            sy = (gh / chh) if chh > 0 else 1.0
            x = gx + (x - chx) * sx
            y = gy + (y - chy) * sy
            w *= sx
            h *= sy
        return x / EMU_PER_PX, y / EMU_PER_PX, w / EMU_PER_PX, h / EMU_PER_PX

    def _walk_shapes(container: ET.Element, chain: list[tuple[float, ...]]) -> None:
        for child in list(container):
            local = child.tag.split("}")[-1]
            if local == "grpSp":
                gxf = child.find("p:grpSpPr/a:xfrm", ns)
                nxt = chain
                if gxf is not None:
                    go, ge = gxf.find("a:off", ns), gxf.find("a:ext", ns)
                    co, ce = gxf.find("a:chOff", ns), gxf.find("a:chExt", ns)
                    if go is not None and ge is not None:
                        gw, gh = safe_float(ge.get("cx")), safe_float(ge.get("cy"))
                        gx, gy = safe_float(go.get("x")), safe_float(go.get("y"))
                        chx = safe_float(co.get("x"), gx) if co is not None else gx
                        chy = safe_float(co.get("y"), gy) if co is not None else gy
                        chw = safe_float(ce.get("cx"), gw) if ce is not None else gw
                        chh = safe_float(ce.get("cy"), gh) if ce is not None else gh
                        nxt = [*chain, (gx, gy, gw, gh, chx, chy, chw, chh)]
                _walk_shapes(child, nxt)
                continue
            if local == "sp":
                rect = _compose_rect(child.find("p:spPr/a:xfrm", ns), chain)
                if rect is None:
                    continue
                paras, max_sz, any_bold, algn = [], 0.0, False, "l"
                for p_el in child.findall(".//a:p", ns):
                    p_pr = p_el.find("a:pPr", ns)
                    if p_pr is not None and p_pr.get("algn"):
                        algn = p_pr.get("algn", "l")
                    line_chunks: list[list[str]] = [[]]
                    for node in list(p_el):
                        ntag = node.tag.split("}")[-1]
                        if ntag == "br":
                            line_chunks.append([])
                        elif ntag == "r":
                            r_pr = node.find("a:rPr", ns)
                            if r_pr is not None:
                                max_sz = max(max_sz, safe_float(r_pr.get("sz"), 0.0))
                                if r_pr.get("b") in ("1", "true"):
                                    any_bold = True
                            t_el = node.find("a:t", ns)
                            if t_el is not None and t_el.text:
                                line_chunks[-1].append(t_el.text)
                        elif ntag == "fld":
                            t_el = node.find("a:t", ns)
                            if t_el is not None and t_el.text:
                                line_chunks[-1].append(t_el.text)
                    added = False
                    for chunk_list in line_chunks:
                        if p_txt := " ".join("".join(chunk_list).split()):
                            paras.append(p_txt)
                            added = True
                    if not added:
                        fallback = [t_el.text for t_el in p_el.findall(".//a:t", ns) if t_el.text]
                        if p_txt := " ".join("".join(fallback).split()):
                            paras.append(p_txt)
                if not paras:
                    continue

                x, y, w, h = rect
                if w <= 1.0 or h <= 1.0:
                    continue
                fs_px = (max_sz / 50.0) if max_sz > 0.0 else 28.0
                body_pr = child.find("p:txBody/a:bodyPr", ns)
                wrap = (body_pr.get("wrap", "square") if body_pr is not None else "square").lower()
                cnv = child.find("p:nvSpPr/p:cNvPr", ns)
                name = cnv.get("name", "TextBox") if cnv is not None else "TextBox"

                if wrap == "none" and len(paras) == 1:
                    est_w = min(w, estimate_text_width_px(paras[0], fs_px, bold=any_bold))
                    cy, ink_h = y + min(h, fs_px * 1.32) * 0.5, min(h, fs_px * 0.84)
                    y0, y1 = cy - ink_h * 0.5, cy + ink_h * 0.5
                else:
                    lines = paras if wrap == "none" else [ln for p in paras for ln in estimate_wrapped_lines(p, fs_px, w, bold=any_bold)]
                    n_lines = max(1, len(lines))
                    raw_max_w = max(estimate_text_width_px(ln, fs_px, bold=any_bold) for ln in lines)
                    est_w = raw_max_w if wrap == "none" else min(w, raw_max_w)
                    y0, y1 = y + fs_px * 0.12, y + fs_px * (1.26 * (n_lines - 1) + 0.98)

                x0 = (x + (w - est_w) * 0.5) if algn == "ctr" else ((x + w - est_w) if algn == "r" else x)
                label = " ".join(" ".join(paras).split())
                boxes.append({
                    "name": name, "label": (label[:33] + "...") if len(label) > 36 else label,
                    "x0": x0, "y0": y0, "x1": x0 + est_w, "y1": y1,
                })
            elif local == "graphicFrame":
                tbl = child.find(".//a:tbl", ns)
                rect = _compose_rect(child.find("p:xfrm", ns), chain)
                if tbl is None or rect is None:
                    continue
                tx, ty, tw, th_box = rect
                row_sum = sum(safe_float(tr.get("h")) for tr in tbl.findall("a:tr", ns)) / EMU_PER_PX
                th = max(th_box, row_sum)
                cnv = child.find("p:nvGraphicFramePr/p:cNvPr", ns)
                tname = cnv.get("name", "Table") if cnv is not None else "Table"
                if tw > 1.0 and th > 1.0:
                    boxes.append({"name": tname, "label": tname, "x0": tx, "y0": ty, "x1": tx + tw, "y1": ty + th})

    sp_tree = sroot.find(".//p:spTree", ns)
    _walk_shapes(sp_tree if sp_tree is not None else sroot, [])

    issues: list[str] = []
    if canvas_w_px and canvas_h_px and canvas_w_px > 0 and canvas_h_px > 0:
        tol_x = max(24.0, canvas_w_px * 0.02)
        tol_y = max(24.0, canvas_h_px * 0.025)
        for bx in boxes:
            if bx["x0"] < -tol_x or bx["x1"] > canvas_w_px + tol_x or bx["y0"] < -tol_y or bx["y1"] > canvas_h_px + tol_y:
                issues.append(
                    f"slide {slide_num}: pptx-out-of-canvas {bx['name']} ({bx['label']!r}) "
                    f"bounds=({bx['x0']:.0f},{bx['y0']:.0f},{bx['x1']:.0f},{bx['y1']:.0f}) exceeds ({canvas_w_px:g}x{canvas_h_px:g})"
                )
    for i, a in enumerate(boxes):
        aw, ah = a["x1"] - a["x0"], a["y1"] - a["y0"]
        for b in boxes[i + 1:]:
            bw, bh = b["x1"] - b["x0"], b["y1"] - b["y0"]
            ix = min(a["x1"], b["x1"]) - max(a["x0"], b["x0"])
            iy = min(a["y1"], b["y1"]) - max(a["y0"], b["y0"])
            min_w, min_h = max(1.0, min(aw, bw)), max(1.0, min(ah, bh))
            if ix > max(4.0, min(min_w * 0.15, 24.0)) and iy > max(4.0, min_h * 0.18):
                issues.append(
                    f"slide {slide_num}: pptx-shape-overlap between {a['name']} ({a['label']!r}) "
                    f"and {b['name']} ({b['label']!r})"
                )
    return issues
