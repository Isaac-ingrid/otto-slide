#!/usr/bin/env python3
"""Zero-dependency 2D SVG geometry, text collision, line/border crossing, and viewBox guards."""
from __future__ import annotations

import math
import re
import unicodedata
from typing import Any

_NUM_RE = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_LEN_UNIT_RE = re.compile(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*([a-zA-Z%]*)")
_TRANSFORM_RE = re.compile(r"([a-zA-Z]+)\s*\(([^)]*)\)")
_CSS_DECL_RE = re.compile(r"([a-zA-Z-]+)\s*:\s*([^;]+)")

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


def safe_float(raw: Any, default: float = 0.0) -> float:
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


def _apply_pt(mat: Affine2D, px: float, py: float) -> tuple[float, float]:
    (a, c, tx), (b, d, ty) = mat
    return (a * px + c * py + tx, b * px + d * py + ty)


def _apply_affine_bbox(mat: Affine2D, x0: float, y0: float, x1: float, y1: float) -> tuple[float, float, float, float]:
    pts = [_apply_pt(mat, px, py) for px, py in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)


class SvgTextCollisionTracker:
    """Streaming tracker for `<svg>` text boxes, lines, stroked rects, and root viewBox."""

    def __init__(self) -> None:
        self._stack: list[dict[str, Any]] = []
        self._active_svg: dict[str, Any] | None = None
        self._active_text: dict[str, Any] | None = None
        self.completed_svgs: list[dict[str, Any]] = []

    def _derive_state(self, parent: dict[str, Any], tag_l: str, attr_map: dict[str, str]) -> dict[str, Any]:
        st = {k.strip().lower(): v.strip() for k, v in _CSS_DECL_RE.findall(attr_map.get("style") or "")}
        fs_raw = attr_map.get("font-size") or st.get("font-size")
        fs = parse_svg_length(fs_raw, parent["fs"], parent["fs"]) if fs_raw else parent["fs"]
        fw_raw = (attr_map.get("font-weight") or st.get("font-weight") or "").strip().lower()
        bold = (fw_raw in ("bold", "bolder") or safe_float(fw_raw, 400.0) >= 650.0) if fw_raw else parent["bold"]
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
            or (op_raw is not None and safe_float(op_raw, 1.0) <= 0.01)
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
        raw_stroke = (attr_map.get("stroke") if "stroke" in attr_map else st.get("stroke"))
        stroke = raw_stroke.strip().lower() if raw_stroke is not None else parent.get("stroke", "")
        sw_raw = attr_map.get("stroke-width") if "stroke-width" in attr_map else st.get("stroke-width")
        sw = parse_svg_length(sw_raw, fs, parent.get("sw", 1.0)) if sw_raw is not None else parent.get("sw", 1.0)
        return {
            "tag": tag_l, "mat": mat, "fs": max(1.0, fs), "bold": bold,
            "anchor": anchor, "baseline": baseline, "hidden": hidden, "vw": vw, "vh": vh,
            "stroke": stroke, "sw": sw,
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
        self._active_svg["boxes"].append({
            "text": joined, "x0": bx0, "y0": by0, "x1": bx1, "y1": by1, "fs": max_fs, "anchor": anc,
        })

    def _record_primitive(self, tag_l: str, attr_map: dict[str, str], cur: dict[str, Any]) -> None:
        if cur["hidden"] or self._active_svg is None:
            return
        st = {k.strip().lower(): v.strip() for k, v in _CSS_DECL_RE.findall(attr_map.get("style") or "")}
        disp = (attr_map.get("display") or st.get("display") or "").strip().lower()
        vis = (attr_map.get("visibility") or st.get("visibility") or "").strip().lower()
        op_raw = attr_map.get("opacity") or st.get("opacity")
        if "hidden" in attr_map or disp == "none" or vis == "hidden" or (op_raw is not None and safe_float(op_raw, 1.0) <= 0.05):
            return
        mat = _mat_mul(cur["mat"], parse_svg_transform(attr_map.get("transform")))
        fs, vw, vh = cur["fs"], cur["vw"], cur["vh"]
        raw_stroke = attr_map.get("stroke") if "stroke" in attr_map else st.get("stroke")
        stroke = (raw_stroke if raw_stroke is not None else cur.get("stroke", "")).strip().lower()
        sw_raw = attr_map.get("stroke-width") if "stroke-width" in attr_map else st.get("stroke-width")
        sw = parse_svg_length(sw_raw, fs, cur.get("sw", 1.0)) if sw_raw is not None else (cur.get("sw", 1.0) if stroke else 0.0)
        has_stroke = bool(stroke and stroke not in ("none", "transparent") and sw > 0.05)

        if tag_l == "line" and has_stroke:
            x1 = parse_svg_length(attr_map.get("x1"), fs, 0.0, pct_base=vw)
            y1 = parse_svg_length(attr_map.get("y1"), fs, 0.0, pct_base=vh)
            x2 = parse_svg_length(attr_map.get("x2"), fs, 0.0, pct_base=vw)
            y2 = parse_svg_length(attr_map.get("y2"), fs, 0.0, pct_base=vh)
            p1, p2 = _apply_pt(mat, x1, y1), _apply_pt(mat, x2, y2)
            self._active_svg["lines"].append({"x1": p1[0], "y1": p1[1], "x2": p2[0], "y2": p2[1]})
        elif tag_l == "rect" and has_stroke:
            rx = parse_svg_length(attr_map.get("x"), fs, 0.0, pct_base=vw)
            ry = parse_svg_length(attr_map.get("y"), fs, 0.0, pct_base=vh)
            rw = parse_svg_length(attr_map.get("width"), fs, 0.0, pct_base=vw)
            rh = parse_svg_length(attr_map.get("height"), fs, 0.0, pct_base=vh)
            if rw > 8.0 and rh > 8.0:
                bx0, by0, bx1, by1 = _apply_affine_bbox(mat, rx, ry, rx + rw, ry + rh)
                self._active_svg["rects"].append({"x0": bx0, "y0": by0, "x1": bx1, "y1": by1})
        elif tag_l in ("polyline", "polygon") and has_stroke:
            nums = [float(v) for v in _NUM_RE.findall(attr_map.get("points") or "")]
            pts = [_apply_pt(mat, nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
            if len(pts) >= 2:
                for i in range(len(pts) - 1):
                    self._active_svg["lines"].append({"x1": pts[i][0], "y1": pts[i][1], "x2": pts[i + 1][0], "y2": pts[i + 1][1]})
                if tag_l == "polygon" and len(pts) >= 3:
                    self._active_svg["lines"].append({"x1": pts[-1][0], "y1": pts[-1][1], "x2": pts[0][0], "y2": pts[0][1]})

    def on_starttag(self, tag_l: str, attr_map: dict[str, str]) -> None:
        if tag_l == "svg" and not self._stack:
            base = {
                "tag": "root", "mat": IDENTITY_2D, "fs": 16.0, "bold": False,
                "anchor": "start", "baseline": "alphabetic", "hidden": False, "vw": 800.0, "vh": 480.0,
                "stroke": "", "sw": 1.0,
            }
            root_st = self._derive_state(base, "svg", attr_map)
            vb_nums = [float(x) for x in _NUM_RE.findall(attr_map.get("viewbox") or "")]
            vb = tuple(vb_nums) if (len(vb_nums) == 4 and vb_nums[2] > 0 and vb_nums[3] > 0) else None
            self._stack = [root_st]
            self._active_svg, self._active_text = {"boxes": [], "lines": [], "rects": [], "viewbox": vb}, None
            return
        if not self._stack:
            return
        if tag_l in ("line", "rect", "polyline", "polygon"):
            self._record_primitive(tag_l, attr_map, self._stack[-1])
            return
        if tag_l not in SVG_CONTAINER_TAGS:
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
            self.completed_svgs.append(self._active_svg)
            self._active_svg, self._active_text = None, None

    def force_close_all(self) -> dict[str, Any]:
        if self._active_text is not None:
            self._flush_active_runs()
            self._active_text = None
        snap = dict(self._active_svg) if self._active_svg is not None else {"boxes": [], "lines": [], "rects": [], "viewbox": None}
        self._stack.clear()
        self._active_svg = None
        return snap


def _clipped_segment_length_in_rect(
    x1: float, y1: float, x2: float, y2: float, rx0: float, ry0: float, rx1: float, ry1: float,
) -> float:
    """Liang-Barsky clipped chord length of segment `(x1,y1)->(x2,y2)` inside `[rx0,rx1] x [ry0,ry1]`."""
    if rx1 <= rx0 or ry1 <= ry0:
        return 0.0
    dx, dy = x2 - x1, y2 - y1
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x1 - rx0), (dx, rx1 - x1), (-dy, y1 - ry0), (dy, ry1 - y1)):
        if abs(p) <= 1e-9:
            if q < 0.0:
                return 0.0
        else:
            r = q / p
            if p < 0.0:
                if r > t1:
                    return 0.0
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return 0.0
                if r < t1:
                    t1 = r
    return math.hypot(dx, dy) * max(0.0, t1 - t0) if t1 > t0 else 0.0


def find_svg_geometry_issues(svg_geom: dict[str, Any] | list[dict[str, Any]]) -> list[str]:
    """Check text-vs-text overlaps, text crossing lines/rect borders (including diagonals), and viewBox clipping."""
    if isinstance(svg_geom, list):
        boxes, lines, rects, vb = svg_geom, [], [], None
    else:
        boxes = svg_geom.get("boxes") or []
        lines = svg_geom.get("lines") or []
        rects = svg_geom.get("rects") or []
        vb = svg_geom.get("viewbox")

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

    if vb is not None:
        vx, vy, vw, vh = vb
        for tb in boxes:
            fs = tb.get("fs", 16.0)
            anc = tb.get("anchor", "start")
            tol_y = max(8.0, fs * 0.40)
            tol_left = max(10.0, fs * 0.45) if anc == "start" else max(16.0, vw * 0.03 + fs * 0.75)
            tol_right = max(10.0, fs * 0.45) if anc == "end" else max(16.0, vw * 0.03 + fs * 0.75)
            if (
                tb["x0"] < vx - tol_left
                or tb["x1"] > vx + vw + tol_right
                or tb["y0"] < vy - tol_y
                or tb["y1"] > vy + vh + tol_y
            ):
                issues.append(f"svg-text-out-of-viewbox: {tb['text']!r} exceeds viewBox ({vx:g},{vy:g},{vw:g},{vh:g})")

    for tb in boxes:
        tw, th = max(1.0, tb["x1"] - tb["x0"]), max(1.0, tb["y1"] - tb["y0"])
        cy0, cy1 = tb["y0"] + th * 0.22, tb["y1"] - th * 0.22
        cx0, cx1 = tb["x0"] + tw * 0.20, tb["x1"] - tw * 0.20
        dx0, dx1 = tb["x0"] + tw * 0.08, tb["x1"] - tw * 0.08
        for ln in lines:
            seg_len = math.hypot(ln["x2"] - ln["x1"], ln["y2"] - ln["y1"])
            if seg_len < 24.0:
                continue
            if abs(ln["y1"] - ln["y2"]) <= 1.5:
                lx0, lx1 = min(ln["x1"], ln["x2"]), max(ln["x1"], ln["x2"])
                ly = (ln["y1"] + ln["y2"]) * 0.5
                if cy0 < ly < cy1 and (min(tb["x1"], lx1) - max(tb["x0"], lx0)) > max(6.0, min(tw * 0.25, 20.0)):
                    issues.append(f"svg-text-line-overlap: {tb['text']!r} crosses horizontal line at y={ly:.1f}")
                    break
            elif abs(ln["x1"] - ln["x2"]) <= 1.5:
                ly0, ly1 = min(ln["y1"], ln["y2"]), max(ln["y1"], ln["y2"])
                lx = (ln["x1"] + ln["x2"]) * 0.5
                if cx0 < lx < cx1 and (min(tb["y1"], ly1) - max(tb["y0"], ly0)) > max(6.0, th * 0.35):
                    issues.append(f"svg-text-line-overlap: {tb['text']!r} crosses vertical line at x={lx:.1f}")
                    break
            else:
                chord = _clipped_segment_length_in_rect(ln["x1"], ln["y1"], ln["x2"], ln["y2"], dx0, cy0, dx1, cy1)
                if chord > max(6.0, min(tw * 0.22, th * 0.45, 20.0)):
                    issues.append(f"svg-text-line-overlap: {tb['text']!r} crosses diagonal line")
                    break

        for rc in rects:
            rw, rh = rc["x1"] - rc["x0"], rc["y1"] - rc["y0"]
            if vb is not None and rw >= vb[2] * 0.94 and rh >= vb[3] * 0.94:
                continue
            ov_x = min(tb["x1"], rc["x1"]) - max(tb["x0"], rc["x0"])
            if ov_x > max(8.0, min(tw * 0.25, 24.0)):
                if cy0 < rc["y0"] < cy1 or cy0 < rc["y1"] < cy1:
                    issues.append(f"svg-text-border-overlap: {tb['text']!r} crosses stroked rect border")
                    break

    return issues
