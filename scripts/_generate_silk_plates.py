#!/usr/bin/env python3
"""Offline pure-Python + Pillow 3D parametric silk ribbon plate renderer.

Generates deterministic 1920x1080 (supersampled from 2400x1350) static 3D silk
PNG plates (`cover`, `diagram`, `reading`) matching the live WebGL 3-role
hierarchy:
  - `cover`: full 3D twisted silk ribbons as the opening focal memory point
  - `diagram`: low-glare directional path-guiding stream behind architecture flow
  - `reading`: pure obsidian reading field with restrained perimeter edge glow only
"""
from __future__ import annotations

import math

from PIL import Image, ImageChops, ImageDraw, ImageFilter

_ROLE_CFG: dict[str, dict[str, float]] = {
    "cover":   {"shift_y": -0.02, "tilt":  0.00, "twist": 1.00, "fan": 1.00, "energy": 1.04, "ribbon_gain": 1.00, "edge_only": 0.00, "phase": 0.00},
    "diagram": {"shift_y": -0.18, "tilt":  0.09, "twist": 0.82, "fan": 0.76, "energy": 0.74, "ribbon_gain": 0.46, "edge_only": 0.28, "phase": 1.70},
    "reading": {"shift_y": -0.22, "tilt": -0.05, "twist": 0.72, "fan": 0.86, "energy": 0.58, "ribbon_gain": 0.14, "edge_only": 1.00, "phase": 3.40},
}


def _mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    k = max(0.0, min(1.0, t))
    return (
        round(a[0] + (b[0] - a[0]) * k),
        round(a[1] + (b[1] - a[1]) * k),
        round(a[2] + (b[2] - a[2]) * k),
    )


def _scale_rgb(c: tuple[int, int, int], gain: float) -> tuple[int, int, int]:
    g = max(0.0, gain)
    return (min(255, round(c[0] * g)), min(255, round(c[1] * g)), min(255, round(c[2] * g)))


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if abs(edge1 - edge0) < 1e-6:
        return 1.0 if x >= edge1 else 0.0
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def _spectrum(stops: tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]], t: float) -> tuple[int, int, int]:
    c1, c2, c3 = stops
    k = max(0.0, min(1.0, t))
    lo = _mix(c1, c2, _smoothstep(0.06, 0.54, k))
    return _mix(lo, c3, _smoothstep(0.48, 0.94, k))


def _eval_ribbon(u: float, v: float, bundle_id: int, cfg: dict[str, float]) -> tuple[float, float, float]:
    """3D twisted parametric silk surface matching stage-ambient-silk.js."""
    t = 1.8 * 0.185
    ph = cfg["phase"] + bundle_id * 1.42
    x = -1.24 + 2.48 * u
    sy, tilt, twist, fan = cfg["shift_y"], cfg["tilt"], cfg["twist"], cfg["fan"]

    if bundle_id == 0:
        arch = -0.30 + 1.26 * (u ** 0.88) + 0.20 * math.sin(u * 3.35 - 0.32 + t * 0.52 + ph * 0.25)
        y = arch + 0.052 * math.sin(u * 2.15 + t * 0.84 + ph) + sy * 0.65 + (u - 0.45) * tilt * 0.55
        z = -0.20 + 0.16 * math.sin(u * 2.7 + t * 0.48 + ph)
        width = (0.19 + 0.14 * _smoothstep(0.18, 0.92, u)) * fan
        ang = (0.52 + u * 2.45 * twist) + 0.26 * math.sin(u * 1.85 + t * 0.62 + ph)
    elif bundle_id == 1:
        s_curve = -0.92 + 1.58 * _smoothstep(-0.04, 1.06, u) - 0.15 * math.sin(u * math.pi)
        y = s_curve + 0.072 * math.sin(u * 2.55 - t * 0.74 + ph) + sy + (u - 0.5) * tilt * 0.85
        z = 0.06 + 0.22 * math.cos(u * 2.4 - t * 0.55 + ph)
        waist = 0.72 + 0.54 * _smoothstep(0.32, 0.95, u) + 0.20 * (1.0 - _smoothstep(0.0, 0.45, u))
        width = 0.25 * waist * fan
        ang = (-0.62 + u * 3.35 * twist) + 0.30 * math.sin(u * 2.1 - t * 0.58 + ph)
    else:
        low_arc = -0.84 + 0.94 * (u ** 1.04) + 0.16 * math.sin(u * 2.80 + 0.42 + t * 0.62 + ph)
        y = low_arc + 0.045 * math.cos(u * 3.8 - t * 0.46) + sy * 0.80 + (u - 0.5) * tilt * 0.60
        z = 0.18 + 0.20 * math.sin(u * 3.0 + t * 0.50 + ph)
        width = (0.21 + 0.16 * _smoothstep(0.22, 0.94, u)) * fan
        ang = (0.92 + u * 2.85 * twist) - 0.24 * math.cos(u * 2.0 + t * 0.55 + ph)

    ripple = 0.024 * math.sin(v * 3.0 + u * 4.2 - t * 0.92 + bundle_id * 2.1)
    cv, sv = math.cos(ang), math.sin(ang)
    ly = (v * width) * cv + ripple * sv
    lz = (v * width) * sv - ripple * cv
    px = x - lz * 0.16
    py = y + ly
    pz = z + lz
    persp = 1.0 / (1.0 - pz * 0.20)
    return px * persp, py * persp, pz


def _left_safe(su: float, sv: float) -> float:
    dx = (su - 0.22) * 1.24
    dy = (sv - 0.58) * 1.12
    return 1.0 - 0.80 * math.exp(-(dx * dx + dy * dy) * 3.1)


def _edge_mask(su: float, sv: float, edge_only: float) -> float:
    if edge_only <= 0.001:
        return 1.0
    perim = _smoothstep(0.68, 0.97, max(su, 1.0 - sv * 1.22))
    return (1.0 - edge_only) + edge_only * perim


def _to_px(nx: float, ny: float, w: int, h: int) -> tuple[float, float]:
    return (nx * 0.5 + 0.5) * w, (0.5 - ny * 0.5) * h


def draw_silk_motif(
    base: Image.Image,
    stops: tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int]],
    is_dark: bool,
    role: str,
) -> Image.Image:
    """Render 3D twisted silk veil + optical filaments tailored to cover/diagram/reading roles."""
    w, h = base.size
    cfg = _ROLE_CFG.get(role, _ROLE_CFG["reading"])
    energy = cfg["energy"] * (1.0 if is_dark else 0.45)
    ribbon_gain = cfg["ribbon_gain"]
    edge_only = cfg["edge_only"]
    c1, c2, c3 = stops

    # 1. Localized ambient glow (pushed to perimeter on `reading` slides so dense text sits on pure obsidian)
    neb = Image.new("RGB", (w, h), (0, 0, 0))
    ndraw = ImageDraw.Draw(neb)
    sy = cfg["shift_y"]
    if edge_only >= 0.8:
        spots = (
            (0.94, 0.88, 0.22, 0.16, _scale_rgb(_mix(c1, c2, 0.46), 0.18 * energy)),
            (0.96, 0.14, 0.18, 0.16, _scale_rgb(_mix(c2, c3, 0.68), 0.14 * energy)),
            (0.74, 0.97, 0.24, 0.10, _scale_rgb(c1, 0.12 * energy)),
        )
    else:
        spots = (
            (0.70 + 0.10 * edge_only, 0.76 - sy * 0.28, 0.30, 0.20, _scale_rgb(_mix(c1, c2, 0.46), 0.16 * energy)),
            (0.86 + 0.05 * edge_only, 0.14 - sy * 0.20, 0.24, 0.18, _scale_rgb(_mix(c2, c3, 0.68), 0.12 * energy)),
            (0.42 + 0.16 * edge_only, 0.88,             0.28, 0.15, _scale_rgb(c1, 0.11 * energy)),
        )
    for cx, cy, rx, ry, col in spots:
        ndraw.ellipse(((cx - rx) * w, (cy - ry) * h, (cx + rx) * w, (cy + ry) * h), fill=col)
    neb = neb.filter(ImageFilter.GaussianBlur(radius=w * 0.085))

    acc = ImageChops.add(base.convert("RGB"), neb)
    u_steps = 60
    fil_counts = (9, 13, 9)
    bundle_mul = (0.90, 1.28, 1.15)

    for b_id, count in enumerate(fil_counts):
        veil = Image.new("RGB", (w, h), (0, 0, 0))
        halo = Image.new("RGB", (w, h), (0, 0, 0))
        core = Image.new("RGB", (w, h), (0, 0, 0))
        vdraw, hdraw, cdraw = ImageDraw.Draw(veil), ImageDraw.Draw(halo), ImageDraw.Draw(core)

        for k in range(count):
            frac = k / max(1, count - 1)
            raw_v = frac * 2.0 - 1.0
            v = math.copysign(abs(raw_v) ** 0.88, raw_v)
            is_rim = k in (0, 1, count - 2, count - 1)
            is_acc = (k % 3 == 1)
            edge_env = 0.65 + 0.35 * math.sin(frac * math.pi)
            gain = (0.50 if is_rim else (0.36 if is_acc else 0.22)) * edge_env * bundle_mul[b_id] * energy * ribbon_gain

            pts = [_eval_ribbon(i / u_steps, v, b_id, cfg) for i in range(u_steps + 1)]
            for i in range(u_steps):
                u_mid = (i + 0.5) / u_steps
                nx0, ny0, _ = pts[i]
                nx1, ny1, _ = pts[i + 1]
                su = ((nx0 + nx1) * 0.25) + 0.5
                sv = ((ny0 + ny1) * 0.25) + 0.5
                u_fade = _smoothstep(0.0, 0.08, u_mid) * _smoothstep(1.0, 0.92, u_mid)
                safe = _left_safe(su, sv) * _edge_mask(su, sv, edge_only)
                shimmer = 0.68 + 0.36 * (0.5 + 0.5 * math.sin(u_mid * 5.6 - 1.15 + v * 3.8 + b_id * 2.1))
                w_gain = gain * u_fade * safe * shimmer
                if w_gain < 0.008:
                    continue

                spec_t = max(0.0, min(1.0, su * 0.52 + sv * 0.50 + (0.22 if b_id == 0 else -0.06) + v * 0.11))
                col = _spectrum(stops, spec_t)
                pearl = _mix(col, (255, 244, 252), 0.48)
                p0 = _to_px(nx0, ny0, w, h)
                p1 = _to_px(nx1, ny1, w, h)

                vdraw.line([p0, p1], fill=_scale_rgb(col, w_gain * 0.26), width=30)
                hdraw.line([p0, p1], fill=_scale_rgb(col, w_gain * 0.52), width=11 if is_rim else 8)
                cdraw.line([p0, p1], fill=_scale_rgb(pearl, w_gain * 1.16), width=3 if is_rim else 2)

        veil = veil.filter(ImageFilter.GaussianBlur(radius=w * 0.020))
        halo = halo.filter(ImageFilter.GaussianBlur(radius=w * 0.0045))
        core = core.filter(ImageFilter.GaussianBlur(radius=0.85))
        acc = ImageChops.add(acc, veil)
        acc = ImageChops.add(acc, halo)
        acc = ImageChops.add(acc, core)

    return acc.convert("RGBA")
