#!/usr/bin/env python3
"""Zero-dependency 2D text/shape geometry and overlap guards for otto-slide.

Pure Python 3.10+ standard library. Provides:
  - CJK / fullwidth and bold-Latin aware character width & word-wrap estimation.
  - SVG `<text>` / `<tspan>` 2D affine bounding-box collision detection for `lint_deck.py`.
  - Compiled OOXML (`ppt/slides/slideN.xml`) text-box & table collision auditing for `html_to_pptx.py`.
"""
from __future__ import annotations

import math
import re
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

EMU_PER_PX = 6350.0
_NUM_RE = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_LEN_UNIT_RE = re.compile(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([a-zA-Z%]*)")
_TRANSFORM_RE = re.compile(r"([a-zA-Z]+)\s*\(([^)]*)\)")
_CSS_DECL_RE = re.compile(r"([a-zA-Z-]+)\s*:\s*([^;]+)")
_WORD_OR_CHAR_RE = re.compile(r"\s+|[A-Za-z0-9._%+:/-]+|.")
_CLS_SPLIT_RE = re.compile(r"[-_]+")

SVG_CONTAINER_TAGS = frozenset({
    "svg", "g", "a", "text", "tspan", "defs", "symbol",
    "clippath", "mask", "pattern", "marker", "switch", "foreignobject",
})
SVG_SKIP_SUBTREE_TAGS = frozenset({
    "defs", "symbol", "clippath", "mask", "pattern", "marker",
    "title", "desc", "metadata", "style", "script", "foreignobject",
})

Affine2D = tuple[tuple[float, float, float], tuple[float, float, float]]
IDENTITY_2D: Affine2D = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0))


def _safe_float(raw: Any, default: float = 0.0) -> float:
    if raw is None:
        return default
    try:
        val = float(str(raw).strip())
        return val if math.isfinite(val) else default
    except (TypeError, ValueError):
        m = _NUM_RE.search(str(raw))
        if not m:
            return default
        val = float(m.group(0))
        return val if math.isfinite(val) else default


def parse_svg_length(raw: str | None, base_px: float, default: float = 0.0, *, pct_base: float | None = None) -> float:
    """Parse an SVG length/offset supporting px, pt, em, rem, ex, and % units."""
    if not raw or not (m := _LEN_UNIT_RE.search(raw.strip())):
        return default
    val = float(m.group(1))
    if not math.isfinite(val):
        return default
    unit = m.group(2).lower()
    if unit == "em":
        return val * base_px
    if unit == "rem":
        return val * 16.0
    if unit == "ex":
        return val * base_px * 0.5
    if unit == "%":
        return (val / 100.0) * (base_px if pct_base is None else pct_base)
    return val * (4.0 / 3.0) if unit == "pt" else val


def class_tokens(classes: list[str]) -> set[str]:
    return {tok for cls in classes for tok in _CLS_SPLIT_RE.split(cls.lower()) if tok}


def estimate_char_width_px(ch: str, fs_px: float, *, bold: bool = False) -> float:
    if ch.isspace():
        return (0.33 if bold else 0.30) * fs_px
    if unicodedata.east_asian_width(ch) in ("W", "F"):
        return (1.03 if bold else 1.00) * fs_px
    if ch in ".,:;!|iIl1'`\"":
        return (0.40 if (bold and fs_px >= 72.0) else (0.36 if bold else 0.32)) * fs_px
    if ch in "MW@%" or ("A" <= ch <= "Z"):
        return (0.78 if (bold and fs_px >= 72.0) else (0.72 if bold else 0.67)) * fs_px
    return (0.68 if (bold and fs_px >= 72.0) else (0.60 if bold else 0.56)) * fs_px


def estimate_text_width_px(text: str, fs_px: float, *, bold: bool = False) -> float:
    norm = " ".join(text.split())
    return sum(estimate_char_width_px(ch, fs_px, bold=bold) for ch in norm)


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


def _mat_mul(m1: Affine2D, m2: Affine2D) -> Affine2D:
    (a1, c1, tx1), (b1, d1, ty1) = m1
    (a2, c2, tx2), (b2, d2, ty2) = m2
    return (
        (a1 * a2 + c1 * b2, a1 * c2 + c1 * d2, a1 * tx2 + c1 * ty2 + tx1),
        (b1 * a2 + d1 * b2, b1 * c2 + d1 * d2, b1 * tx2 + d1 * ty2 + ty1),
    )


def parse_svg_transform(raw: str | None) -> Affine2D:
    if not raw or not raw.strip():
        return IDENTITY_2D
    cur = IDENTITY_2D
    for fn_raw, args_raw in _TRANSFORM_RE.findall(raw):
        fn = fn_raw.lower()
        nums = [float(x) for x in _NUM_RE.findall(args_raw)]
        step = IDENTITY_2D
        if fn == "translate" and nums:
            step = ((1.0, 0.0, nums[0]), (0.0, 1.0, nums[1] if len(nums) > 1 else 0.0))
        elif fn == "scale" and nums:
            step = ((nums[0], 0.0, 0.0), (0.0, nums[1] if len(nums) > 1 else nums[0], 0.0))
        elif fn == "rotate" and nums:
            rad = math.radians(nums[0])
            cs, sn = math.cos(rad), math.sin(rad)
            rot: Affine2D = ((cs, -sn, 0.0), (sn, cs, 0.0))
            if len(nums) >= 3:
                cx, cy = nums[1], nums[2]
                step = _mat_mul(_mat_mul(((1.0, 0.0, cx), (0.0, 1.0, cy)), rot), ((1.0, 0.0, -cx), (0.0, 1.0, -cy)))
            else:
                step = rot
        elif fn == "matrix" and len(nums) >= 6:
            a, b, c, d, e, f = nums[:6]
            step = ((a, c, e), (b, d, f))
        cur = _mat_mul(cur, step)
    return cur


def _apply_affine_bbox(mat: Affine2D, x0: float, y0: float, x1: float, y1: float) -> tuple[float, float, float, float]:
    (a, c, tx), (b, d, ty) = mat
    pts = [(a * px + c * py + tx, b * px + d * py + ty) for px, py in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)


class SvgTextCollisionTracker:
    """Streaming tracker for `<svg>` text boxes used inside `lint_deck.DeckInspector`."""

    def __init__(self) -> None:
        self._stack: list[dict[str, Any]] = []
        self._active_svg: dict[str, Any] | None = None
        self._active_text: dict[str, Any] | None = None
        self.completed_svgs: list[list[dict[str, Any]]] = []

    def _derive_state(self, parent: dict[str, Any], tag_l: str, attr_map: dict[str, str]) -> dict[str, Any]:
        st = {k.strip().lower(): v.strip() for k, v in _CSS_DECL_RE.findall(attr_map.get("style") or "")}
        fs_raw = attr_map.get("font-size") or st.get("font-size")
        fs = parse_svg_length(fs_raw, parent["fs"], parent["fs"]) if fs_raw else parent["fs"]
        fw_raw = (attr_map.get("font-weight") or st.get("font-weight") or "").strip().lower()
        bold = (fw_raw in ("bold", "bolder") or _safe_float(fw_raw, 400.0) >= 650.0) if fw_raw else parent["bold"]
        anchor = (attr_map.get("text-anchor") or st.get("text-anchor") or parent["anchor"]).strip().lower()
        baseline = (
            attr_map.get("dominant-baseline") or attr_map.get("alignment-baseline")
            or st.get("dominant-baseline") or st.get("alignment-baseline") or parent["baseline"]
        ).strip().lower()
        disp = (attr_map.get("display") or st.get("display") or "").strip().lower()
        vis = (attr_map.get("visibility") or st.get("visibility") or "").strip().lower()
        op_raw = attr_map.get("opacity") or st.get("opacity")
        hidden = (
            parent["hidden"] or tag_l in SVG_SKIP_SUBTREE_TAGS or "hidden" in attr_map
            or attr_map.get("aria-hidden", "").strip().lower() == "true"
            or disp == "none" or vis == "hidden"
            or (op_raw is not None and _safe_float(op_raw, 1.0) <= 0.01)
        )
        vw, vh = parent["vw"], parent["vh"]
        vb_nums = [float(x) for x in _NUM_RE.findall(attr_map.get("viewbox") or "")]
        if len(vb_nums) == 4 and vb_nums[2] > 0 and vb_nums[3] > 0:
            vw, vh = vb_nums[2], vb_nums[3]
        local_m = parse_svg_transform(attr_map.get("transform"))
        if tag_l == "svg" and self._stack:
            sx = parse_svg_length(attr_map.get("x"), fs, 0.0, pct_base=parent["vw"])
            sy = parse_svg_length(attr_map.get("y"), fs, 0.0, pct_base=parent["vh"])
            if sx or sy:
                local_m = _mat_mul(((1.0, 0.0, sx), (0.0, 1.0, sy)), local_m)
        mat = IDENTITY_2D if (tag_l == "svg" and not self._stack) else _mat_mul(parent["mat"], local_m)
        return {
            "tag": tag_l, "mat": mat, "fs": max(1.0, fs), "bold": bold,
            "anchor": anchor, "baseline": baseline, "hidden": hidden, "vw": vw, "vh": vh,
        }

    def _flush_active_runs(self) -> None:
        t = self._active_text
        if t is None or self._active_svg is None or t["hidden"]:
            return
        total_w, max_fs, pieces = 0.0, t["fs"], []
        for idx, run in enumerate(t["runs"]):
            raw = "".join(run["chunks"])
            if not (clean := " ".join(raw.split())):
                continue
            if pieces and raw[:1].isspace():
                total_w += estimate_char_width_px(" ", run["fs"], bold=run["bold"])
                pieces.append(" ")
            total_w += run.get("dx", 0.0) + estimate_text_width_px(clean, run["fs"], bold=run["bold"])
            max_fs = max(max_fs, run["fs"])
            pieces.append(clean)
            if raw[-1:].isspace() and idx + 1 < len(t["runs"]):
                nxt = "".join(t["runs"][idx + 1]["chunks"])
                if nxt and not nxt[:1].isspace():
                    total_w += estimate_char_width_px(" ", run["fs"], bold=run["bold"])
                    pieces.append(" ")
        joined = " ".join("".join(pieces).split())
        if not joined or total_w <= 0.0:
            return
        x, y, anc, bl = t["x"], t["y"], t["anchor"], t["baseline"]
        lx0 = x - total_w * 0.5 if anc == "middle" else (x - total_w if anc == "end" else x)
        lx1 = lx0 + total_w
        if bl in ("middle", "central"):
            ly0, ly1 = y - max_fs * 0.44, y + max_fs * 0.44
        elif bl in ("hanging", "text-before-edge"):
            ly0, ly1 = y + max_fs * 0.04, y + max_fs * 0.92
        else:
            ly0, ly1 = y - max_fs * 0.78, y + max_fs * 0.14
        bx0, by0, bx1, by1 = _apply_affine_bbox(t["mat"], lx0, ly0, lx1, ly1)
        self._active_svg["boxes"].append({"text": joined, "x0": bx0, "y0": by0, "x1": bx1, "y1": by1})

    def on_starttag(self, tag_l: str, attr_map: dict[str, str]) -> None:
        if tag_l == "svg" and not self._stack:
            base = {
                "tag": "root", "mat": IDENTITY_2D, "fs": 16.0, "bold": False,
                "anchor": "start", "baseline": "alphabetic", "hidden": False, "vw": 800.0, "vh": 480.0,
            }
            self._stack = [self._derive_state(base, "svg", attr_map)]
            self._active_svg, self._active_text = {"boxes": []}, None
            return
        if not self._stack or tag_l not in SVG_CONTAINER_TAGS:
            return
        st = self._derive_state(self._stack[-1], tag_l, attr_map)
        self._stack.append(st)
        fs, vw, vh = st["fs"], st["vw"], st["vh"]
        if tag_l == "text":
            x0 = parse_svg_length(attr_map.get("x"), fs, 0.0, pct_base=vw) + parse_svg_length(attr_map.get("dx"), fs, 0.0, pct_base=vw)
            y0 = parse_svg_length(attr_map.get("y"), fs, 0.0, pct_base=vh) + parse_svg_length(attr_map.get("dy"), fs, 0.0, pct_base=vh)
            self._active_text = {
                "mat": st["mat"], "x": x0, "y": y0, "anchor": st["anchor"], "baseline": st["baseline"],
                "fs": fs, "bold": st["bold"], "hidden": st["hidden"],
                "runs": [{"chunks": [], "fs": fs, "bold": st["bold"], "dx": 0.0}],
            }
        elif tag_l == "tspan" and self._active_text is not None:
            has_x = bool((attr_map.get("x") or "").strip())
            has_y = bool((attr_map.get("y") or "").strip())
            dx_v = parse_svg_length(attr_map.get("dx"), fs, 0.0, pct_base=vw)
            dy_v = parse_svg_length(attr_map.get("dy"), fs, 0.0, pct_base=vh)
            if has_x or has_y or abs(dy_v) > 0.01:
                self._flush_active_runs()
                self._active_text["x"] = (parse_svg_length(attr_map.get("x"), fs, self._active_text["x"], pct_base=vw) if has_x else self._active_text["x"]) + dx_v
                self._active_text["y"] = (parse_svg_length(attr_map.get("y"), fs, self._active_text["y"], pct_base=vh) if has_y else self._active_text["y"]) + dy_v
                self._active_text.update({"anchor": st["anchor"], "baseline": st["baseline"], "hidden": st["hidden"]})
                self._active_text["runs"] = [{"chunks": [], "fs": fs, "bold": st["bold"], "dx": 0.0}]
            elif not st["hidden"]:
                self._active_text["runs"].append({"chunks": [], "fs": fs, "bold": st["bold"], "dx": dx_v})

    def on_data(self, data: str) -> None:
        if self._stack and self._active_text is not None and not self._stack[-1]["hidden"]:
            self._active_text["runs"][-1]["chunks"].append(data)

    def on_endtag(self, tag_l: str) -> None:
        if not self._stack or tag_l not in SVG_CONTAINER_TAGS:
            return
        if tag_l == "text" and self._active_text is not None:
            self._flush_active_runs()
            self._active_text = None
        for idx in range(len(self._stack) - 1, -1, -1):
            if self._stack[idx]["tag"] == tag_l:
                del self._stack[idx:]
                break
        if tag_l == "tspan" and self._active_text is not None and self._stack:
            cur = self._stack[-1]
            self._active_text["runs"].append({"chunks": [], "fs": cur["fs"], "bold": cur["bold"], "dx": 0.0})
        if not self._stack and self._active_svg is not None:
            self.completed_svgs.append(self._active_svg["boxes"])
            self._active_svg, self._active_text = None, None

    def force_close_all(self) -> list[dict[str, Any]]:
        if self._active_text is not None:
            self._flush_active_runs()
            self._active_text = None
        boxes = list(self._active_svg["boxes"]) if self._active_svg is not None else []
        self._stack.clear()
        self._active_svg = None
        return boxes


def find_svg_text_overlaps(boxes: list[dict[str, Any]]) -> list[str]:
    issues: list[str] = []
    for i, a in enumerate(boxes):
        aw, ah = a["x1"] - a["x0"], a["y1"] - a["y0"]
        for b in boxes[i + 1:]:
            bw, bh = b["x1"] - b["x0"], b["y1"] - b["y0"]
            ix = min(a["x1"], b["x1"]) - max(a["x0"], b["x0"])
            iy = min(a["y1"], b["y1"]) - max(a["y0"], b["y0"])
            min_w, min_h = max(1.0, min(aw, bw)), max(1.0, min(ah, bh))
            if ix > max(2.0, min(min_w * 0.20, min_h * 0.25)) and iy > max(2.0, min_h * 0.22):
                issues.append(f"svg-text-overlap between {a['text']!r} and {b['text']!r}")
    return issues


def read_pptx_compile_mode(pptx_path: Path) -> str:
    try:
        with zipfile.ZipFile(pptx_path, "r") as zf:
            if "docProps/app.xml" in zf.namelist():
                raw = zf.read("docProps/app.xml").decode("utf-8", errors="replace")
                if "static-ooxml-fallback" in raw:
                    return "static-ooxml-fallback"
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
                    max_sz = max(max_sz, _safe_float(r_pr.get("sz"), 0.0))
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

        x, y = _safe_float(off.get("x")) / EMU_PER_PX, _safe_float(off.get("y")) / EMU_PER_PX
        w, h = _safe_float(ext.get("cx")) / EMU_PER_PX, _safe_float(ext.get("cy")) / EMU_PER_PX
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
        tx, ty = _safe_float(off.get("x")) / EMU_PER_PX, _safe_float(off.get("y")) / EMU_PER_PX
        tw = _safe_float(ext.get("cx")) / EMU_PER_PX
        row_sum = sum(_safe_float(tr.get("h")) for tr in tbl.findall("a:tr", ns))
        th = max(_safe_float(ext.get("cy")), row_sum) / EMU_PER_PX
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
