#!/usr/bin/env python3
"""Zero-dependency 2D text/shape geometry and overlap guards for otto-slide.

Pure Python 3.10+ standard library. Delegates SVG 2D geometry checks to `_svg_guards.py`
and provides word-wrap estimation plus compiled OOXML (`ppt/slides/slideN.xml`) shape
collision auditing for `html_to_pptx.py` and `verify_deck.py`.
"""
from __future__ import annotations

from pathlib import Path
import re
from typing import Any
import xml.etree.ElementTree as ET
import zipfile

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


def read_pptx_compile_mode(pptx_path: Path) -> str:
    try:
        with zipfile.ZipFile(pptx_path, "r") as zf:
            if "docProps/app.xml" in zf.namelist():
                raw = zf.read("docProps/app.xml").decode("utf-8", errors="replace")
                for mode in ("static-ooxml-fallback", "dom-playwright", "dom-cdp", "static-ooxml", "manifest"):
                    if f"<Manager>{mode}</Manager>" in raw or mode in raw:
                        return mode
    except (OSError, zipfile.BadZipFile):
        pass
    return ""


def audit_ooxml_slide_overlaps(sroot: ET.Element, slide_num: int, ns: dict[str, str]) -> list[str]:
    """Detect overlapping editable text boxes and tables in a compiled `slideN.xml`."""
    boxes: list[dict[str, Any]] = []
    for sp in sroot.findall(".//p:sp", ns):
        xfrm = sp.find("p:spPr/a:xfrm", ns)
        off = xfrm.find("a:off", ns) if xfrm is not None else None
        ext = xfrm.find("a:ext", ns) if xfrm is not None else None
        if off is None or ext is None:
            continue
        paras, max_sz, any_bold, algn = [], 0.0, False, "l"
        for p_el in sp.findall(".//a:p", ns):
            p_pr = p_el.find("a:pPr", ns)
            if p_pr is not None and p_pr.get("algn"):
                algn = p_pr.get("algn", "l")
            p_chunks: list[str] = []
            for r_el in p_el.findall("a:r", ns):
                r_pr = r_el.find("a:rPr", ns)
                if r_pr is not None:
                    max_sz = max(max_sz, safe_float(r_pr.get("sz"), 0.0))
                    if r_pr.get("b") in ("1", "true"):
                        any_bold = True
                t_el = r_el.find("a:t", ns)
                if t_el is not None and t_el.text:
                    p_chunks.append(t_el.text)
            if not p_chunks:
                p_chunks = [t_el.text for t_el in p_el.findall(".//a:t", ns) if t_el.text]
            if p_txt := " ".join("".join(p_chunks).split()):
                paras.append(p_txt)
        if not paras:
            continue

        x, y = safe_float(off.get("x")) / EMU_PER_PX, safe_float(off.get("y")) / EMU_PER_PX
        w, h = safe_float(ext.get("cx")) / EMU_PER_PX, safe_float(ext.get("cy")) / EMU_PER_PX
        if w <= 1.0 or h <= 1.0:
            continue
        fs_px = (max_sz / 50.0) if max_sz > 0.0 else 28.0
        body_pr = sp.find("p:txBody/a:bodyPr", ns)
        wrap = (body_pr.get("wrap", "square") if body_pr is not None else "square").lower()
        cnv = sp.find("p:nvSpPr/p:cNvPr", ns)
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
            "x0": max(0.0, x0), "y0": y0, "x1": max(0.0, x0) + est_w, "y1": y1,
        })

    for gf in sroot.findall(".//p:graphicFrame", ns):
        tbl, xfrm = gf.find(".//a:tbl", ns), gf.find("p:xfrm", ns)
        off = xfrm.find("a:off", ns) if xfrm is not None else None
        ext = xfrm.find("a:ext", ns) if xfrm is not None else None
        if tbl is None or off is None or ext is None:
            continue
        tx, ty = safe_float(off.get("x")) / EMU_PER_PX, safe_float(off.get("y")) / EMU_PER_PX
        tw = safe_float(ext.get("cx")) / EMU_PER_PX
        row_sum = sum(safe_float(tr.get("h")) for tr in tbl.findall("a:tr", ns))
        th = max(safe_float(ext.get("cy")), row_sum) / EMU_PER_PX
        cnv = gf.find("p:nvGraphicFramePr/p:cNvPr", ns)
        tname = cnv.get("name", "Table") if cnv is not None else "Table"
        if tw > 1.0 and th > 1.0:
            boxes.append({"name": tname, "label": tname, "x0": tx, "y0": ty, "x1": tx + tw, "y1": ty + th})

    issues: list[str] = []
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
