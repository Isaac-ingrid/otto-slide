#!/usr/bin/env python3
"""Zero-dependency SVG `<path>` & primitive builder (lines, quadratics, cubics, arcs) to OOXML."""
from __future__ import annotations

import math
import re
from typing import Any

from _pptx_parts import _parse_num, _xml_esc, resolve_color_hex, resolve_css_paint
import _svg_guards as sg

EMU_PER_PX = 6350.0
_FLOAT_RE = re.compile(r"\s*,?\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)")
_FLAG_RE = re.compile(r"\s*,?\s*([01])")
_CMD_SET = frozenset("MmLlHhVvCcSsQqTtAaZz")


def _px_emu(px: float) -> int:
    return max(0, round(float(px) * EMU_PER_PX))


def blend_hex6(fg_hex: str | None, bg_hex: str, opacity: float) -> str | None:
    """Alpha-blend a 6-char uppercase RGB hex over `bg_hex` when `0 < opacity < 0.99`."""
    if not fg_hex or len(fg_hex) != 6 or opacity >= 0.99:
        return fg_hex
    a = max(0.0, min(1.0, float(opacity)))
    if len(bg_hex) != 6:
        bg_hex = "FFFFFF"
    fr, fg, fb = int(fg_hex[0:2], 16), int(fg_hex[2:4], 16), int(fg_hex[4:6], 16)
    br, bg_g, bb = int(bg_hex[0:2], 16), int(bg_hex[2:4], 16), int(bg_hex[4:6], 16)
    return f"{round(fr * a + br * (1.0 - a)):02X}{round(fg * a + bg_g * (1.0 - a)):02X}{round(fb * a + bb * (1.0 - a)):02X}"


def tokenize_svg_path_checked(d: str) -> tuple[list[tuple[str, list[float]]], str | None]:
    """Parse an SVG `d` attribute into `(cmd, args)` tuples with strict cursor progress and diagnostics."""
    s = d or ""
    n = len(s)
    i = 0
    out: list[tuple[str, list[float]]] = []
    cmd = ""

    def _skip_ws_comma(pos: int) -> int:
        while pos < n and (s[pos].isspace() or s[pos] == ","):
            pos += 1
        return pos

    def _read_num(pos: int) -> tuple[float | None, int]:
        m = _FLOAT_RE.match(s, pos)
        return (float(m.group(1)), m.end()) if m else (None, pos)

    def _read_flag(pos: int) -> tuple[float | None, int]:
        m = _FLAG_RE.match(s, pos)
        return (float(int(m.group(1))), m.end()) if m else (None, pos)

    arity_map = {"M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0}

    while i < n:
        loop_guard = i
        i = _skip_ws_comma(i)
        if i >= n:
            break
        if s[i] in _CMD_SET:
            cmd = s[i]
            cmd_pos = i
            i += 1
            if cmd in ("Z", "z"):
                out.append((cmd, []))
                cmd = ""
                continue
        elif not cmd:
            return out, f"unexpected token {s[i]!r} at char {i} (expected SVG path command)"
        else:
            cmd_pos = i

        arity = arity_map[cmd.upper()]
        first_tuple = True
        while i < n:
            i = _skip_ws_comma(i)
            if i >= n or s[i] in _CMD_SET:
                break
            vals: list[float] = []
            start_pos = i
            for p_idx in range(arity):
                v, i = _read_flag(i) if (cmd.upper() == "A" and p_idx in (3, 4)) else _read_num(i)
                if v is None:
                    return out, f"invalid parameter for command {cmd!r} at char {i} (tuple start char {start_pos})"
                vals.append(v)
            eff_cmd = ("L" if cmd == "M" else ("l" if cmd == "m" else cmd)) if not first_tuple else cmd
            out.append((eff_cmd, vals))
            first_tuple = False
            if i <= start_pos:
                return out, f"path parser stalled for command {cmd!r} at char {i}"
        if first_tuple:
            return out, f"missing numeric parameters for command {cmd!r} at char {cmd_pos}"
        if i <= loop_guard:
            return out, f"path parser stalled at char {i}"
    return out, None


def tokenize_svg_path(d: str) -> list[tuple[str, list[float]]]:
    """Parse an SVG `d` attribute into `(cmd, args)` tuples, handling packed signs, decimals, and arc flags."""
    return tokenize_svg_path_checked(d)[0]


def _arc_to_cubics(
    x1: float, y1: float, rx_in: float, ry_in: float, phi_deg: float, fa: float, fs: float, x2: float, y2: float,
) -> list[tuple[float, float, float, float, float, float]]:
    """Convert an SVG elliptical arc (W3C F.6.5/F.6.6) into 1..4 cubic Bézier segments."""
    if math.hypot(x2 - x1, y2 - y1) < 1e-7:
        return []
    rx, ry = abs(rx_in), abs(ry_in)
    if rx < 1e-7 or ry < 1e-7:
        return [(x1, y1, x2, y2, x2, y2)]

    phi = math.radians(phi_deg % 360.0)
    cos_p, sin_p = math.cos(phi), math.sin(phi)
    dx2, dy2 = (x1 - x2) * 0.5, (y1 - y2) * 0.5
    x1p, y1p = cos_p * dx2 + sin_p * dy2, -sin_p * dx2 + cos_p * dy2

    lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if lam > 1.0:
        s_lam = math.sqrt(lam)
        rx *= s_lam
        ry *= s_lam

    rx2, ry2, x1p2, y1p2 = rx * rx, ry * ry, x1p * x1p, y1p * y1p
    denom = rx2 * y1p2 + ry2 * x1p2
    num = max(0.0, rx2 * ry2 - denom)
    sign = -1.0 if (bool(round(fa)) == bool(round(fs))) else 1.0
    coef = sign * math.sqrt(num / max(1e-12, denom))
    cxp, cyp = coef * (rx * y1p / ry), coef * (-ry * x1p / rx)
    cx = cos_p * cxp - sin_p * cyp + (x1 + x2) * 0.5
    cy = sin_p * cxp + cos_p * cyp + (y1 + y2) * 0.5

    _ang = lambda ux, uy, vx, vy: math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
    ux, uy = (x1p - cxp) / rx, (y1p - cyp) / ry
    vx, vy = (-x1p - cxp) / rx, (-y1p - cyp) / ry
    theta1, dtheta = _ang(1.0, 0.0, ux, uy), _ang(ux, uy, vx, vy)
    if not bool(round(fs)) and dtheta > 0:
        dtheta -= 2.0 * math.pi
    elif bool(round(fs)) and dtheta < 0:
        dtheta += 2.0 * math.pi

    segs = max(1, math.ceil(abs(dtheta) / (math.pi * 0.5)))
    dt = dtheta / segs
    alpha = (4.0 / 3.0) * math.tan(dt * 0.25)

    def _pt_deriv(th: float) -> tuple[float, float, float, float]:
        ct, st = math.cos(th), math.sin(th)
        return (
            cx + cos_p * rx * ct - sin_p * ry * st,
            cy + sin_p * rx * ct + cos_p * ry * st,
            -cos_p * rx * st - sin_p * ry * ct,
            -sin_p * rx * st + cos_p * ry * ct,
        )

    cubics: list[tuple[float, float, float, float, float, float]] = []
    for k in range(segs):
        ax, ay, adx, ady = _pt_deriv(theta1 + k * dt)
        bx, by, bdx, bdy = _pt_deriv(theta1 + (k + 1) * dt)
        cubics.append((ax + alpha * adx, ay + alpha * ady, bx - alpha * bdx, by - alpha * bdy, bx, by))
    return cubics


def normalize_svg_path(d: str, mat: sg.Affine2D = sg.IDENTITY_2D) -> list[tuple[str, tuple[float, ...]]]:
    """Normalize any SVG `d` string into absolute `('M'|'L'|'C'|'Z', coords)` under affine `mat`."""
    tokens = tokenize_svg_path(d)
    if not tokens:
        return []
    _xf = lambda px, py: sg._apply_pt(mat, px, py)

    ops: list[tuple[str, tuple[float, ...]]] = []
    cx = cy = sx = sy = 0.0
    last_c2: tuple[float, float] | None = None
    last_q1: tuple[float, float] | None = None
    prev_cmd = ""

    for cmd, a in tokens:
        u, rel = cmd.upper(), cmd.islower()
        if u == "M":
            cx, cy = sx, sy = (cx + a[0], cy + a[1]) if rel else (a[0], a[1])
            ops.append(("M", _xf(cx, cy)))
            last_c2 = last_q1 = None
        elif u == "L":
            cx, cy = (cx + a[0], cy + a[1]) if rel else (a[0], a[1])
            ops.append(("L", _xf(cx, cy)))
            last_c2 = last_q1 = None
        elif u == "H":
            cx = (cx + a[0]) if rel else a[0]
            ops.append(("L", _xf(cx, cy)))
            last_c2 = last_q1 = None
        elif u == "V":
            cy = (cy + a[0]) if rel else a[0]
            ops.append(("L", _xf(cx, cy)))
            last_c2 = last_q1 = None
        elif u == "C":
            x1, y1 = (cx + a[0], cy + a[1]) if rel else (a[0], a[1])
            x2, y2 = (cx + a[2], cy + a[3]) if rel else (a[2], a[3])
            nx, ny = (cx + a[4], cy + a[5]) if rel else (a[4], a[5])
            ops.append(("C", (*_xf(x1, y1), *_xf(x2, y2), *_xf(nx, ny))))
            last_c2, last_q1, cx, cy = (x2, y2), None, nx, ny
        elif u == "S":
            x1, y1 = (2.0 * cx - last_c2[0], 2.0 * cy - last_c2[1]) if (prev_cmd in ("C", "S") and last_c2) else (cx, cy)
            x2, y2 = (cx + a[0], cy + a[1]) if rel else (a[0], a[1])
            nx, ny = (cx + a[2], cy + a[3]) if rel else (a[2], a[3])
            ops.append(("C", (*_xf(x1, y1), *_xf(x2, y2), *_xf(nx, ny))))
            last_c2, last_q1, cx, cy = (x2, y2), None, nx, ny
        elif u in ("Q", "T"):
            if u == "Q":
                qx, qy = (cx + a[0], cy + a[1]) if rel else (a[0], a[1])
                nx, ny = (cx + a[2], cy + a[3]) if rel else (a[2], a[3])
            else:
                qx, qy = (2.0 * cx - last_q1[0], 2.0 * cy - last_q1[1]) if (prev_cmd in ("Q", "T") and last_q1) else (cx, cy)
                nx, ny = (cx + a[0], cy + a[1]) if rel else (a[0], a[1])
            c1x, c1y = cx + (2.0 / 3.0) * (qx - cx), cy + (2.0 / 3.0) * (qy - cy)
            c2x, c2y = nx + (2.0 / 3.0) * (qx - nx), ny + (2.0 / 3.0) * (qy - ny)
            ops.append(("C", (*_xf(c1x, c1y), *_xf(c2x, c2y), *_xf(nx, ny))))
            last_q1, last_c2, cx, cy = (qx, qy), None, nx, ny
        elif u == "A":
            nx, ny = (cx + a[5], cy + a[6]) if rel else (a[5], a[6])
            for c1x, c1y, c2x, c2y, ex, ey in _arc_to_cubics(cx, cy, a[0], a[1], a[2], a[3], a[4], nx, ny):
                ops.append(("C", (*_xf(c1x, c1y), *_xf(c2x, c2y), *_xf(ex, ey))))
            last_c2 = last_q1 = None
            cx, cy = nx, ny
        elif u == "Z":
            ops.append(("Z", ()))
            cx, cy, last_c2, last_q1 = sx, sy, None, None
        prev_cmd = u
    return ops


def _is_axis_aligned_pos(mat: sg.Affine2D) -> bool:
    return abs(mat[0][1]) <= 1e-6 and abs(mat[1][0]) <= 1e-6 and mat[0][0] > 1e-7 and mat[1][1] > 1e-7


def build_svg_primitive(
    tag_l: str,
    amap: dict[str, str],
    st_props: dict[str, str],
    ctx: dict[str, Any],
    s_toks: dict[str, str],
    bg_hex: str,
    *,
    diag_out: list[str] | None = None,
    slide_num: int = 1,
) -> dict[str, Any] | None:
    """Build a normalized SVG shape primitive dict (`rect`/`ellipse`/`line`/`path`/`polygon`)."""
    lm = sg._mat_mul(ctx["mat"], sg.parse_svg_transform(amap.get("transform")))
    op_raw = amap.get("opacity") or st_props.get("opacity")
    eff_op = max(0.0, min(1.0, ctx.get("opacity", 1.0) * (_parse_num(op_raw, 1.0) if op_raw is not None else 1.0)))
    f_op_raw = amap.get("fill-opacity") or st_props.get("fill-opacity")
    s_op_raw = amap.get("stroke-opacity") or st_props.get("stroke-opacity")
    fill_op = max(0.0, min(1.0, eff_op * (_parse_num(f_op_raw, 1.0) if f_op_raw is not None else 1.0)))
    stroke_op = max(0.0, min(1.0, eff_op * (_parse_num(s_op_raw, 1.0) if s_op_raw is not None else 1.0)))

    local_col_raw = (st_props.get("color") or amap.get("color") or "").strip()
    local_col_hex = resolve_color_hex(local_col_raw, {**s_toks, "--ink": f"#{ctx['color_hex']}"}, bg_hex, None) if local_col_raw else None
    eff_col_hex = local_col_hex or ctx["color_hex"]
    inherits_root_col = bool(ctx.get("inherits_root_color", True)) and (local_col_hex is None)
    toks = {**s_toks, "--ink": f"#{eff_col_hex}"}

    def _paint(raw_val: str | None, alpha: float) -> tuple[str | None, bool, bool]:
        if raw_val is None or alpha <= 0.01:
            return None, False, False
        is_cc = raw_val.strip().lower() == "currentcolor"
        p_kind, col = resolve_css_paint(raw_val, toks, bg_hex)
        if p_kind == "invalid" and diag_out is not None:
            diag_out.append(f"slide {slide_num}: invalid SVG paint {raw_val!r} on <{tag_l}>")
        if p_kind != "color" or col is None:
            return None, False, False
        return blend_hex6(col, bg_hex, alpha), is_cc, (is_cc and inherits_root_col)

    raw_f = (amap["fill"].strip() or None) if "fill" in amap else ((st_props.get("fill") or "").strip() or None)
    raw_s = (amap["stroke"].strip() or None) if "stroke" in amap else ((st_props.get("stroke") or "").strip() or None)
    eff_f = raw_f if raw_f is not None else (ctx["fill"] if ctx["fill"] is not None else "#000000")
    eff_s = raw_s if raw_s is not None else ctx["stroke"]
    fill_hex, cc_f, cc_f_root = _paint(eff_f, fill_op)
    stroke_hex, cc_s, cc_s_root = _paint(eff_s, stroke_op)
    sw_raw = amap.get("stroke-width") or st_props.get("stroke-width")
    sw = _parse_num(sw_raw, ctx["sw"] if ctx["sw"] > 0 else (1.0 if stroke_hex else 0.0))
    if sw <= 0.0 or not stroke_hex:
        stroke_hex = None
        sw = 0.0
    dash = bool(amap.get("stroke-dasharray") or st_props.get("stroke-dasharray"))
    mid = amap.get("data-morph-id", "").strip()
    common_meta = {
        "cc_fill": cc_f, "cc_stroke": cc_s,
        "cc_fill_root": cc_f_root, "cc_stroke_root": cc_s_root,
        "opacity": eff_op, "fill_op": fill_op, "stroke_op": stroke_op, "morph_id": mid,
    }

    if tag_l == "rect":
        rx0, ry0 = _parse_num(amap.get("x")), _parse_num(amap.get("y"))
        w0, h0 = _parse_num(amap.get("width")), _parse_num(amap.get("height"))
        if w0 <= 0.0 or h0 <= 0.0 or (not fill_hex and not stroke_hex):
            return None
        rx = min(max(0.0, _parse_num(amap.get("rx"))), w0 * 0.5)
        ry = min(max(0.0, _parse_num(amap.get("ry"), rx)), h0 * 0.5)
        if not _is_axis_aligned_pos(lm):
            if rx > 1e-4 and ry > 1e-4:
                d_eq = (
                    f"M {rx0 + rx} {ry0} H {rx0 + w0 - rx} A {rx} {ry} 0 0 1 {rx0 + w0} {ry0 + ry} "
                    f"V {ry0 + h0 - ry} A {rx} {ry} 0 0 1 {rx0 + w0 - rx} {ry0 + h0} H {rx0 + rx} "
                    f"A {rx} {ry} 0 0 1 {rx0} {ry0 + h0 - ry} V {ry0 + ry} A {rx} {ry} 0 0 1 {rx0 + rx} {ry0} Z"
                )
            else:
                d_eq = f"M {rx0} {ry0} H {rx0 + w0} V {ry0 + h0} H {rx0} Z"
            return {"p": "path", "ops": normalize_svg_path(d_eq, lm), "fill": fill_hex, "stroke": stroke_hex, "sw": sw, "dash": dash, **common_meta}
        bx0, by0, bx1, by1 = sg._apply_affine_bbox(lm, rx0, ry0, rx0 + w0, ry0 + h0)
        return {
            "p": "rect", "x": bx0, "y": by0, "w": bx1 - bx0, "h": by1 - by0, "rx": rx * abs(lm[0][0]),
            "fill": fill_hex, "stroke": stroke_hex, "sw": sw, "dash": dash, **common_meta,
        }
    if tag_l in ("circle", "ellipse"):
        cx, cy = _parse_num(amap.get("cx")), _parse_num(amap.get("cy"))
        rx = _parse_num(amap.get("r"), _parse_num(amap.get("rx"), 0.0 if tag_l == "ellipse" else 12.0))
        ry = _parse_num(amap.get("r"), _parse_num(amap.get("ry"), rx))
        if rx <= 0.0 or ry <= 0.0 or (not fill_hex and not stroke_hex):
            return None
        if not _is_axis_aligned_pos(lm):
            d_eq = f"M {cx + rx} {cy} A {rx} {ry} 0 1 1 {cx - rx} {cy} A {rx} {ry} 0 1 1 {cx + rx} {cy} Z"
            return {"p": "path", "ops": normalize_svg_path(d_eq, lm), "fill": fill_hex, "stroke": stroke_hex, "sw": sw, "dash": dash, **common_meta}
        bx0, by0, bx1, by1 = sg._apply_affine_bbox(lm, cx - rx, cy - ry, cx + rx, cy + ry)
        return {
            "p": "ellipse", "x": bx0, "y": by0, "w": bx1 - bx0, "h": by1 - by0,
            "fill": fill_hex, "stroke": stroke_hex, "sw": sw, "dash": dash, **common_meta,
        }
    if tag_l == "line":
        if not stroke_hex:
            return None
        p1 = sg._apply_pt(lm, _parse_num(amap.get("x1")), _parse_num(amap.get("y1")))
        p2 = sg._apply_pt(lm, _parse_num(amap.get("x2")), _parse_num(amap.get("y2")))
        return {
            "p": "line", "x1": p1[0], "y1": p1[1], "x2": p2[0], "y2": p2[1],
            "stroke": stroke_hex, "sw": max(1.0, sw), "dash": dash, **common_meta,
        }
    if tag_l == "path":
        raw_d = amap.get("d", "")
        toks_d, path_err = tokenize_svg_path_checked(raw_d)
        if path_err and diag_out is not None:
            diag_out.append(f"slide {slide_num}: malformed SVG <path> d attribute ({path_err})")
        ops = normalize_svg_path(raw_d, lm) if toks_d else []
        if not ops or (not fill_hex and not stroke_hex):
            return None
        if len(ops) == 2 and ops[0][0] == "M" and ops[1][0] == "L" and not fill_hex and stroke_hex:
            return {
                "p": "line", "x1": ops[0][1][0], "y1": ops[0][1][1], "x2": ops[1][1][0], "y2": ops[1][1][1],
                "stroke": stroke_hex, "sw": max(1.0, sw), "dash": dash, **common_meta,
            }
        return {"p": "path", "ops": ops, "fill": fill_hex, "stroke": stroke_hex, "sw": sw, "dash": dash, **common_meta}
    if tag_l == "polyline":
        if not fill_hex and not stroke_hex:
            return None
        raw_pts = [float(n) for n in re.findall(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", amap.get("points", ""))]
        pairs = [sg._apply_pt(lm, raw_pts[i], raw_pts[i + 1]) for i in range(0, len(raw_pts) - 1, 2)]
        if len(pairs) >= 2:
            ops = [("M", pairs[0]), *[("L", pt) for pt in pairs[1:]]]
            return {"p": "path", "ops": ops, "fill": fill_hex, "stroke": stroke_hex, "sw": sw, "dash": dash, **common_meta}
        return None
    if tag_l == "polygon":
        if not fill_hex and not stroke_hex:
            return None
        raw_pts = [float(n) for n in re.findall(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", amap.get("points", ""))]
        pairs = [sg._apply_pt(lm, raw_pts[i], raw_pts[i + 1]) for i in range(0, len(raw_pts) - 1, 2)]
        if len(pairs) >= 3:
            return {"p": "polygon", "points": pairs, "fill": fill_hex, "stroke": stroke_hex, "sw": sw, "dash": dash, **common_meta}
    return None


def compile_path_primitive_xml(
    prim: dict[str, Any],
    shape_id: int,
    *,
    mx_fn: Any,
    my_fn: Any,
    scale: float,
    shape_name: str | None = None,
) -> str | None:
    """Compile a normalized `prim={'p': 'path', 'ops': [...]}` into a native DrawingML `<p:sp>`."""
    ops: list[tuple[str, tuple[float, ...]]] = prim.get("ops") or []
    if not ops:
        return None
    pts_slide: list[tuple[float, float]] = []
    mapped_ops: list[tuple[str, tuple[float, ...]]] = []
    for op, coords in ops:
        if op in ("M", "L"):
            sx, sy = mx_fn(coords[0]), my_fn(coords[1])
            pts_slide.append((sx, sy))
            mapped_ops.append((op, (sx, sy)))
        elif op == "C":
            m_c = (mx_fn(coords[0]), my_fn(coords[1]), mx_fn(coords[2]), my_fn(coords[3]), mx_fn(coords[4]), my_fn(coords[5]))
            pts_slide.extend([(m_c[0], m_c[1]), (m_c[2], m_c[3]), (m_c[4], m_c[5])])
            mapped_ops.append(("C", m_c))
        elif op == "Z":
            mapped_ops.append(("Z", ()))

    if len(pts_slide) < 2:
        return None
    min_x, max_x = min(p[0] for p in pts_slide), max(p[0] for p in pts_slide)
    min_y, max_y = min(p[1] for p in pts_slide), max(p[1] for p in pts_slide)
    span_x, span_y = max_x - min_x, max_y - min_y
    sw_px = max(0.0, float(prim.get("sw", 0.0)) * scale)
    fill_hex, stroke_hex = prim.get("fill"), prim.get("stroke")

    if span_x < 0.35 and span_y < 0.35 and stroke_hex and not fill_hex:
        r_px = max(1.2, sw_px * 0.58)
        cx_s, cy_s = (min_x + max_x) * 0.5, (min_y + max_y) * 0.5
        d_emu = max(12700, _px_emu(r_px * 2.0))
        nm = _xml_esc(shape_name or f"SVG dot {shape_id}")
        return (
            f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="{nm}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
            f'<p:spPr><a:xfrm><a:off x="{_px_emu(cx_s - r_px)}" y="{_px_emu(cy_s - r_px)}"/><a:ext cx="{d_emu}" cy="{d_emu}"/></a:xfrm>'
            f'<a:prstGeom prst="ellipse"><a:avLst/></a:prstGeom><a:solidFill><a:srgbClr val="{stroke_hex}"/></a:solidFill></p:spPr></p:sp>'
        )

    pw_emu, ph_emu = max(12700, _px_emu(span_x)), max(12700, _px_emu(span_y))
    xml_cmds: list[str] = []
    for op, mc in mapped_ops:
        if op == "M":
            xml_cmds.append(f'<a:moveTo><a:pt x="{_px_emu(mc[0] - min_x)}" y="{_px_emu(mc[1] - min_y)}"/></a:moveTo>')
        elif op == "L":
            xml_cmds.append(f'<a:lnTo><a:pt x="{_px_emu(mc[0] - min_x)}" y="{_px_emu(mc[1] - min_y)}"/></a:lnTo>')
        elif op == "C":
            xml_cmds.append(
                f'<a:cubicBezTo><a:pt x="{_px_emu(mc[0] - min_x)}" y="{_px_emu(mc[1] - min_y)}"/>'
                f'<a:pt x="{_px_emu(mc[2] - min_x)}" y="{_px_emu(mc[3] - min_y)}"/>'
                f'<a:pt x="{_px_emu(mc[4] - min_x)}" y="{_px_emu(mc[5] - min_y)}"/></a:cubicBezTo>'
            )
        elif op == "Z":
            xml_cmds.append("<a:close/>")

    fill_xml = f'<a:solidFill><a:srgbClr val="{fill_hex}"/></a:solidFill>' if fill_hex else "<a:noFill/>"
    ln_xml = ""
    if stroke_hex and sw_px > 0:
        dash_xml = '<a:prstDash val="dash"/>' if prim.get("dash") else ""
        ln_w = max(9525, round(sw_px * EMU_PER_PX))
        ln_xml = f'<a:ln w="{ln_w}" cap="rnd"><a:solidFill><a:srgbClr val="{stroke_hex}"/></a:solidFill>{dash_xml}<a:round/></a:ln>'
    nm = _xml_esc(shape_name or f"SVG path {shape_id}")
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="{nm}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
        f'<p:spPr><a:xfrm><a:off x="{_px_emu(min_x)}" y="{_px_emu(min_y)}"/><a:ext cx="{pw_emu}" cy="{ph_emu}"/></a:xfrm>'
        f'<a:custGeom><a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/><a:rect l="l" t="t" r="r" b="b"/>'
        f'<a:pathLst><a:path w="{pw_emu}" h="{ph_emu}">{"".join(xml_cmds)}</a:path></a:pathLst></a:custGeom>'
        f'{fill_xml}{ln_xml}</p:spPr></p:sp>'
    )
