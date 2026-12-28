#!/usr/bin/env python3
"""Native OOXML DrawingML surface compiler for HTML glass panels, pills, light seams, and rules.

Bridges HTML container chrome (`.vs-panel`, `.vs-metric-pill`, `.vs-seam`, `.vs-rail`, and
`[data-pptx-surface="true"]`) into editable bottom-layer DrawingML vector shapes (`<p:sp>` and
`<p:cxnSp>`) across both browser DOM (`dom-playwright` / `dom-cdp`) and browser-free
(`static-ooxml`) compilation pipelines.
"""
from __future__ import annotations

import re
from typing import Any

from _pptx_parts import EMU_PER_PX, _xml_esc, px_emu, resolve_color_hex
from _pptx_svg_path import blend_hex6

_RGBA_RE = re.compile(
    r"rgba?\(\s*(\d{1,3})\s*[,\s]\s*(\d{1,3})\s*[,\s]\s*(\d{1,3})(?:\s*[,/]\s*([0-9.]+%?))?\s*\)",
    re.IGNORECASE,
)
_HEX6_RE = re.compile(r"^[0-9A-F]{6}$")
_VALID_ROLES = frozenset({"panel", "pill", "seam", "rule"})


def _clean_hex6(raw: Any, fallback: str = "CBD5E1") -> str:
    cand = str(raw or "").strip().lstrip("#").upper()
    if len(cand) == 3 and all(c in "0123456789ABCDEF" for c in cand):
        cand = "".join(c * 2 for c in cand)
    return cand if _HEX6_RE.fullmatch(cand) else fallback


def parse_css_rgba(raw: str | None) -> tuple[str | None, float]:
    """Extract (6-char uppercase hex, alpha 0..1) from CSS rgb()/rgba()/#hex strings."""
    if not raw:
        return None, 0.0
    s = raw.strip()
    if not s or s.lower() in ("transparent", "none"):
        return None, 0.0
    if s.startswith("#"):
        h = s[1:].strip()
        if len(h) == 3 and all(c in "0123456789abcdefABCDEF" for c in h):
            return "".join(c * 2 for c in h).upper(), 1.0
        if len(h) == 6 and _HEX6_RE.fullmatch(h.upper()):
            return h.upper(), 1.0
        if len(h) == 8 and _HEX6_RE.fullmatch(h[:6].upper()):
            return h[:6].upper(), max(0.0, min(1.0, int(h[6:8], 16) / 255.0))
    if m := _RGBA_RE.search(s):
        r, g, b = (max(0, min(255, int(m.group(i)))) for i in (1, 2, 3))
        if r == 0 and g == 0 and b == 0 and m.group(4) is not None and m.group(4).strip() in ("0", "0.0", "0%"):
            return None, 0.0
        a_raw = m.group(4)
        if a_raw is None:
            alpha = 1.0
        elif a_raw.endswith("%"):
            alpha = max(0.0, min(1.0, float(a_raw[:-1]) / 100.0))
        else:
            alpha = max(0.0, min(1.0, float(a_raw)))
        if alpha <= 0.004:
            return None, 0.0
        return f"{r:02X}{g:02X}{b:02X}", alpha
    return None, 0.0


def normalize_dom_surfaces(
    dom_surfaces: list[dict[str, Any]] | None,
    *,
    tokens: dict[str, str],
    bg_hex: str,
    polarity: str,
) -> list[dict[str, Any]]:
    """Normalize raw DOM surface records from `_pptx_dom.py` into deterministic Surface IR."""
    if not dom_surfaces:
        return []
    acc_hex = resolve_color_hex("var(--accent)", tokens, bg_hex, "1D4ED8") or "1D4ED8"
    acc2_hex = resolve_color_hex("var(--accent-2)", tokens, bg_hex, acc_hex) or acc_hex
    brd_hex = resolve_color_hex("var(--border)", tokens, bg_hex, "CBD5E1") or "CBD5E1"
    is_dark = (polarity or "").lower() == "dark"

    out: list[dict[str, Any]] = []
    for raw in dom_surfaces:
        raw_role = str(raw.get("role") or "panel").strip().lower()
        role = raw_role if raw_role in _VALID_ROLES else "panel"
        x, y = float(raw.get("x") or 0.0), float(raw.get("y") or 0.0)
        w, h = float(raw.get("w") or 0.0), float(raw.get("h") or 0.0)
        op = max(0.0, min(1.0, float(raw.get("opacity", 1.0))))
        if w <= 1.0 or (role in ("panel", "pill") and h <= 1.0) or op <= 0.01:
            continue

        bg_col, bg_a = parse_css_rgba(raw.get("bg_css"))
        brd_col, brd_a = parse_css_rgba(raw.get("border_css"))
        bw = max(0.0, float(raw.get("border_w") or 0.0))
        rx = max(0.0, float(raw.get("rx") or 0.0))

        if role in ("panel", "pill"):
            if not bg_col:
                bg_col = "FFFFFF"
                bg_a = (0.045 if is_dark else 0.72) if role == "panel" else (0.06 if is_dark else 0.72)
            eff_border = blend_hex6(brd_col, bg_hex, brd_a * op) if (brd_col and brd_a > 0) else blend_hex6(brd_hex, bg_hex, op)
            out.append({
                "kind": "surface", "role": role,
                "x": x, "y": y, "w": w, "h": max(6.0, h),
                "rx": (max(6.0, h) * 0.5) if role == "pill" else (rx or 20.0),
                "fill_hex": bg_col,
                "fill_alpha": round(max(0.02, min(1.0, bg_a * op)), 4),
                "border_hex": eff_border or brd_hex,
                "border_w": bw if bw > 0 else 1.0,
                "top_rim_hex": blend_hex6(acc_hex, bg_hex, op) if role == "panel" else "",
                "top_rim_2_hex": blend_hex6(acc2_hex, bg_hex, op) if role == "panel" else "",
                "top_rim_w": 1.5 if role == "panel" else 0.0,
                "beacon_hex": "", "beacon_r": 0.0, "opacity": op,
            })
        elif role == "seam":
            out.append({
                "kind": "surface", "role": "seam",
                "x": x, "y": y, "w": w, "h": max(2.0, h), "rx": 0.0,
                "fill_hex": "", "fill_alpha": 0.0,
                "border_hex": blend_hex6(brd_hex, bg_hex, op) or brd_hex, "border_w": 1.2,
                "top_rim_hex": blend_hex6(acc_hex, bg_hex, op) or acc_hex,
                "top_rim_2_hex": blend_hex6(acc2_hex, bg_hex, op) or acc2_hex,
                "top_rim_w": 1.6,
                "beacon_hex": blend_hex6(acc_hex, bg_hex, op) or acc_hex,
                "beacon_r": 3.0, "opacity": op,
            })
        elif role == "rule":
            rule_col = blend_hex6(brd_col, bg_hex, brd_a * op) if (brd_col and brd_a > 0) else (blend_hex6(brd_hex, bg_hex, op) or brd_hex)
            out.append({
                "kind": "surface", "role": "rule",
                "x": x, "y": y, "w": w, "h": max(1.5, h), "rx": 0.0,
                "fill_hex": "", "fill_alpha": 0.0,
                "border_hex": rule_col, "border_w": max(1.0, bw or 1.0),
                "top_rim_hex": "", "top_rim_2_hex": "", "top_rim_w": 0.0,
                "beacon_hex": "", "beacon_r": 0.0, "opacity": op,
            })
    return out


def make_static_surface(
    role: str,
    *,
    x: float,
    y: float,
    w: float,
    h: float,
    rx: float = 20.0,
    opacity: float = 1.0,
    tokens: dict[str, str],
    bg_hex: str,
    polarity: str,
) -> dict[str, Any]:
    """Construct a matching Surface IR dictionary for the `--no-browser` static pipeline."""
    norm_role = role.strip().lower() if role and role.strip().lower() in _VALID_ROLES else "panel"
    is_dark = (polarity or "").lower() == "dark"
    fill_css = f"rgba(255, 255, 255, {0.045 if is_dark else 0.72})"
    return normalize_dom_surfaces(
        [{
            "role": norm_role, "x": x, "y": y, "w": w, "h": h, "rx": rx,
            "bg_css": fill_css if norm_role in ("panel", "pill") else "",
            "border_css": "", "border_w": 1.0, "opacity": opacity,
        }],
        tokens=tokens, bg_hex=bg_hex, polarity=polarity,
    )[0]


def compile_surface_xml(surf: dict[str, Any], start_id: int) -> tuple[list[str], int]:
    """Compile a Surface IR item into bottom-layer native DrawingML XML shapes."""
    raw_role = str(surf.get("role") or "panel").strip().lower()
    role = raw_role if raw_role in _VALID_ROLES else "panel"
    sid = start_id
    shapes: list[str] = []
    x, y, w, h = float(surf["x"]), float(surf["y"]), max(2.0, float(surf["w"])), max(2.0, float(surf["h"]))

    if role in ("panel", "pill"):
        rx = max(0.0, float(surf.get("rx") or (h * 0.5 if role == "pill" else 20.0)))
        short_side = max(1.0, min(w, h))
        adj = 50000 if role == "pill" else max(0, min(50000, round((rx / short_side) * 100000)))
        av_xml = f'<a:avLst><a:gd name="adj" fmla="val {adj}"/></a:avLst>' if adj > 0 else "<a:avLst/>"
        prst = "roundRect" if adj > 0 else "rect"

        f_hex = _clean_hex6(surf.get("fill_hex"), "FFFFFF")
        f_alpha = max(0.0, min(1.0, float(surf.get("fill_alpha", 0.66))))
        alpha_val = max(1000, min(100000, round(f_alpha * 100000)))
        alpha_xml = f'<a:alpha val="{alpha_val}"/>' if alpha_val < 100000 else ""
        fill_xml = f'<a:solidFill><a:srgbClr val="{f_hex}">{alpha_xml}</a:srgbClr></a:solidFill>'

        b_hex = _clean_hex6(surf.get("border_hex"), "CBD5E1")
        bw_px = max(0.75, float(surf.get("border_w") or 1.0))
        ln_w = max(9525, round(bw_px * EMU_PER_PX))
        ln_xml = f'<a:ln w="{ln_w}"><a:solidFill><a:srgbClr val="{b_hex}"/></a:solidFill></a:ln>'
        label = "Surface Pill" if role == "pill" else "Surface Panel"
        shapes.append(
            f'<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="{_xml_esc(f"{label} {sid}")}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
            f'<p:spPr><a:xfrm><a:off x="{px_emu(x)}" y="{px_emu(y)}"/><a:ext cx="{px_emu(w)}" cy="{px_emu(h)}"/></a:xfrm>'
            f'<a:prstGeom prst="{prst}">{av_xml}</a:prstGeom>{fill_xml}{ln_xml}</p:spPr></p:sp>'
        )
        sid += 1

        raw_rim = str(surf.get("top_rim_hex") or "").strip()
        rim_w = float(surf.get("top_rim_w") or 0.0)
        if role == "panel" and raw_rim and rim_w > 0 and w > 32.0:
            rim_hex = _clean_hex6(raw_rim, b_hex)
            rx0 = x + max(rx, w * 0.08)
            rw = max(12.0, w - 2.0 * max(rx, w * 0.08))
            rim_emu = max(12700, round(rim_w * EMU_PER_PX))
            shapes.append(
                f'<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="{sid}" name="Surface TopRim {sid}"/><p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr>'
                f'<p:spPr><a:xfrm><a:off x="{px_emu(rx0)}" y="{px_emu(y)}"/><a:ext cx="{px_emu(rw)}" cy="0"/></a:xfrm>'
                f'<a:prstGeom prst="line"><a:avLst/></a:prstGeom>'
                f'<a:ln w="{rim_emu}"><a:solidFill><a:srgbClr val="{rim_hex}"/></a:solidFill></a:ln></p:spPr></p:cxnSp>'
            )
            sid += 1
    elif role == "seam":
        b_hex = _clean_hex6(surf.get("border_hex"), "CBD5E1")
        acc_hex = _clean_hex6(surf.get("top_rim_hex"), b_hex)
        acc2_hex = _clean_hex6(surf.get("top_rim_2_hex"), acc_hex)
        seg1_w = min(w * 0.26, max(24.0, w))
        seg2_w = min(w * 0.26, max(0.0, w - seg1_w))
        tail_w = max(0.0, w - seg1_w - seg2_w)
        ln_focal = max(12700, round(float(surf.get("top_rim_w") or 1.6) * EMU_PER_PX))
        ln_tail = max(9525, round(float(surf.get("border_w") or 1.0) * EMU_PER_PX))

        shapes.append(
            f'<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="{sid}" name="Surface SeamLead {sid}"/><p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr>'
            f'<p:spPr><a:xfrm><a:off x="{px_emu(x)}" y="{px_emu(y)}"/><a:ext cx="{px_emu(seg1_w)}" cy="0"/></a:xfrm>'
            f'<a:prstGeom prst="line"><a:avLst/></a:prstGeom>'
            f'<a:ln w="{ln_focal}"><a:solidFill><a:srgbClr val="{acc_hex}"/></a:solidFill></a:ln></p:spPr></p:cxnSp>'
        )
        sid += 1
        if seg2_w > 6.0:
            shapes.append(
                f'<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="{sid}" name="Surface SeamMid {sid}"/><p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr>'
                f'<p:spPr><a:xfrm><a:off x="{px_emu(x + seg1_w)}" y="{px_emu(y)}"/><a:ext cx="{px_emu(seg2_w)}" cy="0"/></a:xfrm>'
                f'<a:prstGeom prst="line"><a:avLst/></a:prstGeom>'
                f'<a:ln w="{ln_tail}"><a:solidFill><a:srgbClr val="{acc2_hex}"/></a:solidFill></a:ln></p:spPr></p:cxnSp>'
            )
            sid += 1
        if tail_w > 6.0:
            shapes.append(
                f'<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="{sid}" name="Surface SeamTail {sid}"/><p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr>'
                f'<p:spPr><a:xfrm><a:off x="{px_emu(x + seg1_w + seg2_w)}" y="{px_emu(y)}"/><a:ext cx="{px_emu(tail_w)}" cy="0"/></a:xfrm>'
                f'<a:prstGeom prst="line"><a:avLst/></a:prstGeom>'
                f'<a:ln w="{ln_tail}"><a:solidFill><a:srgbClr val="{b_hex}"><a:alpha val="58000"/></a:srgbClr></a:solidFill></a:ln></p:spPr></p:cxnSp>'
            )
            sid += 1

        beacon_hex = _clean_hex6(surf.get("beacon_hex"), acc_hex)
        br = max(2.5, float(surf.get("beacon_r") or 3.0))
        shapes.append(
            f'<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="Surface SeamBeacon {sid}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
            f'<p:spPr><a:xfrm><a:off x="{px_emu(x)}" y="{px_emu(y - br)}"/><a:ext cx="{px_emu(br * 2.0)}" cy="{px_emu(br * 2.0)}"/></a:xfrm>'
            f'<a:prstGeom prst="ellipse"><a:avLst/></a:prstGeom>'
            f'<a:solidFill><a:srgbClr val="{beacon_hex}"/></a:solidFill></p:spPr></p:sp>'
        )
        sid += 1
    elif role == "rule":
        b_hex = _clean_hex6(surf.get("border_hex"), "CBD5E1")
        ln_w = max(9525, round(max(1.0, float(surf.get("border_w") or 1.0)) * EMU_PER_PX))
        shapes.append(
            f'<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="{sid}" name="Surface Rule {sid}"/><p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr>'
            f'<p:spPr><a:xfrm><a:off x="{px_emu(x)}" y="{px_emu(y)}"/><a:ext cx="{px_emu(w)}" cy="0"/></a:xfrm>'
            f'<a:prstGeom prst="line"><a:avLst/></a:prstGeom>'
            f'<a:ln w="{ln_w}"><a:solidFill><a:srgbClr val="{b_hex}"/></a:solidFill></a:ln></p:spPr></p:cxnSp>'
        )
        sid += 1

    return shapes, sid
