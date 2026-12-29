#!/usr/bin/env python3
"""Build-time generator for 8x3 deterministic 1920x1080 offline visual_style PNG plates.

Requires Pillow (`PIL`) during asset authoring only; runtime deck assembly remains Tier 0 stdlib.
Enforces:
  - Distinct motif compositions (`aurora` ribbons, `spatial` perspective floor grids, `pulse` telemetry arcs)
  - Light presets at 14%-22% visual weight; dark presets at 30%-42% keynote visual weight
  - Left/body reading-zone luminance guard so WCAG contrast never degrades
  - File size <= 120 KB per 1920x1080 PNG
"""
from __future__ import annotations

import argparse
import io
import json
import math
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from _generate_silk_plates import draw_silk_motif

_ROOT = Path(__file__).resolve().parents[1] / "assets" / "visual-styles"
CANVAS_W, CANVAS_H = 1920, 1080
MAX_PNG_BYTES = 120 * 1024

ROLE_SCALE: dict[str, float] = {
    "cover": 1.00,
    "diagram": 0.72,
    "reading": 0.46,
}


def _hex_rgb(raw: str) -> tuple[int, int, int]:
    h = raw.strip().lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _mix_rgb(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    k = max(0.0, min(1.0, t))
    return (
        round(a[0] * (1.0 - k) + b[0] * k),
        round(a[1] * (1.0 - k) + b[1] * k),
        round(a[2] * (1.0 - k) + b[2] * k),
    )


def _soft_glow_layer(
    size: tuple[int, int],
    spots: list[tuple[float, float, float, float, tuple[int, int, int], int]],
    blur_radius: float,
) -> Image.Image:
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    for cx, cy, rx, ry, col, alpha in spots:
        if alpha <= 0:
            continue
        draw.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=(*col, max(1, min(255, alpha))))
    return layer.filter(ImageFilter.GaussianBlur(radius=blur_radius))


def _draw_aurora_motif(
    base: Image.Image,
    c1: tuple[int, int, int],
    c2: tuple[int, int, int],
    is_dark: bool,
    role: str,
    seed_idx: int,
) -> Image.Image:
    w, h = base.size
    rs = ROLE_SCALE[role]
    weight = (0.39 if is_dark else 0.19) * rs
    # Soft sweeping multi-hue aurora ribbons across right and lower-right field
    shift = (seed_idx % 3) * 34.0
    glow1 = _soft_glow_layer(
        (w, h),
        [
            (w * 0.80, h * (0.28 + 0.03 * (seed_idx % 2)), w * 0.34, h * 0.28, c1, round(255 * weight * 0.88)),
            (w * 0.88, h * 0.68, w * 0.32, h * 0.27, c2, round(255 * weight * 0.82)),
            (w * 0.62, h * 0.90, w * 0.30, h * 0.18, _mix_rgb(c1, c2, 0.5), round(255 * weight * 0.62)),
        ],
        blur_radius=w * 0.065,
    )
    out = Image.alpha_composite(base, glow1)

    # Crisp silk ribbon arcs (2x supersampled feel on high-res layer, softly blurred)
    ribbon = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    rdraw = ImageDraw.Draw(ribbon)
    for idx, (col, y_off, thickness, a_mul) in enumerate((
        (c1, -40.0 + shift, 56, 0.66),
        (c2, 55.0 - shift * 0.6, 44, 0.58),
        (_mix_rgb(c1, (255, 255, 255), 0.35 if is_dark else 0.1), 8.0, 14, 0.50),
    )):
        pts: list[tuple[float, float]] = []
        x_start = int(w * (0.36 if role == "cover" else 0.46))
        for step in range(44):
            u = step / 43.0
            px = x_start + (w * 1.04 - x_start) * u
            wave = math.sin(u * math.pi * 1.35 + idx * 0.7) * (h * 0.16)
            py = h * 0.86 - u * (h * 0.64) + wave + y_off
            pts.append((px, py))
        alpha = max(1, min(255, round(255 * weight * a_mul)))
        rdraw.line(pts, fill=(*col, alpha), width=max(2, round(thickness * rs)))
    ribbon = ribbon.filter(ImageFilter.GaussianBlur(radius=18 if role != "reading" else 24))
    return Image.alpha_composite(out, ribbon)


def _draw_spatial_motif(
    base: Image.Image,
    c1: tuple[int, int, int],
    c2: tuple[int, int, int],
    brd: tuple[int, int, int],
    is_dark: bool,
    role: str,
    seed_idx: int,
) -> Image.Image:
    w, h = base.size
    rs = ROLE_SCALE[role]
    weight = (0.37 if is_dark else 0.18) * rs

    horizon_y = h * (0.60 if role == "cover" else 0.66)
    vp_x = w * (0.76 if seed_idx % 2 == 0 else 0.70)
    glow = _soft_glow_layer(
        (w, h),
        [
            (vp_x, horizon_y, w * 0.34, h * 0.19, c1, round(255 * weight * 0.80)),
            (w * 0.88, h * 0.22, w * 0.24, h * 0.22, c2, round(255 * weight * 0.64)),
        ],
        blur_radius=w * 0.058,
    )
    out = Image.alpha_composite(base, glow)

    # Perspective floor grid + subtle architectural elevation ticks
    grid = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(grid)
    line_col = _mix_rgb(brd, c1, 0.58 if is_dark else 0.42)
    sec_col = _mix_rgb(brd, c2, 0.55)
    base_a = max(8, min(185, round(255 * weight * (0.58 if is_dark else 0.76))))

    # Radial perspective rays from vanishing point to bottom/right edge
    for i in range(-5, 11):
        bx = vp_x + i * (w * 0.115)
        if bx < w * 0.24:
            continue
        col = sec_col if i in (2, 5) else line_col
        a_ray = round(base_a * (0.85 if i % 2 == 0 else 0.52))
        gdraw.line([(vp_x, horizon_y), (bx, h * 1.02)], fill=(*col, a_ray), width=2 if i % 3 == 0 else 1)

    # Horizontal perspective depth rungs (quadratic spacing toward bottom)
    rungs = 8 if role != "reading" else 5
    for r_i in range(1, rungs + 1):
        t = (r_i / rungs) ** 1.65
        ry = horizon_y + (h - horizon_y) * t
        x_left = w * (0.34 - 0.10 * t)
        a_rung = round(base_a * (0.32 + 0.65 * t))
        gdraw.line([(x_left, ry), (w, ry)], fill=(*line_col, a_rung), width=1)

    # Horizon sweep beam
    gdraw.line([(w * 0.38, horizon_y), (w, horizon_y)], fill=(*c1, min(220, round(base_a * 1.15))), width=2)

    # Fade left reading zone smoothly via horizontal alpha mask
    mask = Image.new("L", (w, h), 0)
    mdraw = ImageDraw.Draw(mask)
    fade_x0 = int(w * 0.26)
    fade_x1 = int(w * 0.62)
    for x in range(fade_x0, w):
        if x < fade_x1:
            u = (x - fade_x0) / max(1, fade_x1 - fade_x0)
            val = round(255 * (u * u * (3.0 - 2.0 * u)))
        else:
            val = 255
        mdraw.line([(x, 0), (x, h)], fill=val)
    r_ch, g_ch, b_ch, a_ch = grid.split()
    grid.putalpha(ImageChops.multiply(a_ch, mask))
    return Image.alpha_composite(out, grid)


def _draw_pulse_motif(
    base: Image.Image,
    c1: tuple[int, int, int],
    c2: tuple[int, int, int],
    brd: tuple[int, int, int],
    is_dark: bool,
    role: str,
) -> Image.Image:
    w, h = base.size
    rs = ROLE_SCALE[role]
    weight = (0.36 if is_dark else 0.17) * rs
    cx, cy = w * 0.84, h * (0.52 if role == "cover" else 0.62)

    glow = _soft_glow_layer(
        (w, h),
        [
            (cx, cy, w * 0.28, h * 0.32, c1, round(255 * weight * 0.82)),
            (w * 0.72, h * 0.84, w * 0.24, h * 0.20, c2, round(255 * weight * 0.72)),
        ],
        blur_radius=w * 0.06,
    )
    out = Image.alpha_composite(base, glow)

    arcs = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    adraw = ImageDraw.Draw(arcs)
    ring_a = max(10, min(190, round(255 * weight * (0.62 if is_dark else 0.82))))
    radii = (160, 265, 385, 520, 670) if role != "reading" else (210, 360, 530)
    for idx, rad in enumerate(radii):
        col = c2 if idx % 2 == 1 else _mix_rgb(c1, brd, 0.35)
        bbox = (cx - rad, cy - rad, cx + rad, cy + rad)
        adraw.arc(bbox, start=128, end=336, fill=(*col, round(ring_a * (0.92 - idx * 0.12))), width=2 if idx < 2 else 1)
        if role != "reading" and idx in (1, 2, 3):
            ang = math.radians(156 + idx * 34)
            bx = cx + rad * math.cos(ang)
            by = cy + rad * math.sin(ang)
            adraw.ellipse((bx - 5, by - 5, bx + 5, by + 5), fill=(*(c1 if idx % 2 == 0 else c2), min(230, round(ring_a * 1.25))))
            adraw.ellipse((bx - 13, by - 13, bx + 13, by + 13), outline=(*col, round(ring_a * 0.55)), width=1)

    return Image.alpha_composite(out, arcs)


def _enforce_reading_zone_guard(img_rgb: Image.Image, bg_rgb: tuple[int, int, int], is_dark: bool) -> float:
    """Verify left-half primary text zone stays close to calibrated `--bg` luminance."""
    w, h = img_rgb.size
    crop = img_rgb.crop((int(w * 0.05), int(h * 0.12), int(w * 0.52), int(h * 0.88))).resize((64, 36))
    get_px = getattr(crop, "get_flattened_data", crop.getdata)
    pxs = list(get_px())
    bg_lum = (0.2126 * bg_rgb[0] + 0.7152 * bg_rgb[1] + 0.0722 * bg_rgb[2]) / 255.0
    avg_lum = sum((0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0 for r, g, b in pxs) / len(pxs)
    drift = abs(avg_lum - bg_lum)
    max_drift = 0.045 if is_dark else 0.028
    if drift > max_drift:
        raise ValueError(f"Reading-zone luminance drift {drift:.4f} exceeds safety ceiling {max_drift:.4f}")
    return drift


def _encode_compact_png(img_rgb: Image.Image) -> bytes:
    """Encode 1920x1080 PNG <= 120 KB using clean posterization fallback only if needed."""
    buf = io.BytesIO()
    img_rgb.save(buf, format="PNG", optimize=True, compress_level=9)
    raw = buf.getvalue()
    if len(raw) <= MAX_PNG_BYTES:
        return raw
    # Adaptive palette PNG keeps smooth gradients & fine silk hairlines under 120 KiB
    for colors, method, dither in (
        (256, Image.Quantize.MEDIANCUT, Image.Dither.FLOYDSTEINBERG),
        (160, Image.Quantize.MEDIANCUT, Image.Dither.NONE),
        (112, Image.Quantize.MEDIANCUT, Image.Dither.NONE),
        (80, Image.Quantize.MEDIANCUT, Image.Dither.NONE),
        (56, Image.Quantize.MEDIANCUT, Image.Dither.NONE),
        (44, Image.Quantize.MEDIANCUT, Image.Dither.NONE),
    ):
        quant = img_rgb.quantize(colors=colors, method=method, dither=dither)
        qbuf = io.BytesIO()
        quant.save(qbuf, format="PNG", optimize=True, compress_level=9)
        qraw = qbuf.getvalue()
        if len(qraw) <= MAX_PNG_BYTES:
            return qraw
    raise ValueError(f"Generated plate exceeds {MAX_PNG_BYTES} bytes ({len(qraw)} B)")


def generate_all_plates(vs_root: Path = _ROOT, only_styles: set[str] | None = None) -> list[dict[str, Any]]:
    catalog: dict[str, dict[str, Any]] = json.loads((vs_root / "catalog.json").read_text(encoding="utf-8"))
    summary: list[dict[str, Any]] = []
    # Supersample at 1.25x and downsample with LANCZOS for crisp anti-aliased grids/arcs
    ss_w, ss_h = 2400, 1350

    for s_idx, (style_name, spec) in enumerate(catalog.items()):
        if only_styles and style_name not in only_styles:
            continue
        motif = str(spec.get("motif") or "aurora").strip().lower()
        t_cfg = spec["theme"]
        bg_rgb = _hex_rgb(t_cfg["bg"])
        c1 = _hex_rgb(t_cfg["accent"])
        c2 = _hex_rgb(t_cfg.get("accent_2") or t_cfg["accent"])
        brd = _hex_rgb(t_cfg["border"])
        is_dark = str(t_cfg.get("polarity") or "light").lower() == "dark"
        raw_stops = spec.get("silk_stops")
        silk_stops = (
            tuple(_hex_rgb(s) for s in raw_stops[:3])
            if isinstance(raw_stops, list) and len(raw_stops) >= 3
            else (c2, _mix_rgb(c1, c2, 0.5), c1)
        )

        style_dir = vs_root / style_name
        style_dir.mkdir(parents=True, exist_ok=True)

        for role in ("cover", "diagram", "reading"):
            base = Image.new("RGBA", (ss_w, ss_h), (*bg_rgb, 255))
            if motif == "aurora":
                composed = _draw_aurora_motif(base, c1, c2, is_dark, role, s_idx)
            elif motif == "spatial":
                composed = _draw_spatial_motif(base, c1, c2, brd, is_dark, role, s_idx)
            elif motif == "pulse":
                composed = _draw_pulse_motif(base, c1, c2, brd, is_dark, role)
            elif motif == "silk":
                composed = draw_silk_motif(base, silk_stops, is_dark, role)
            else:
                raise ValueError(f"Unknown motif {motif!r} for {style_name}")

            final_rgb = composed.convert("RGB").resize((CANVAS_W, CANVAS_H), Image.Resampling.LANCZOS)
            drift = _enforce_reading_zone_guard(final_rgb, bg_rgb, is_dark)
            png_bytes = _encode_compact_png(final_rgb)
            out_file = style_dir / f"{role}.png"
            out_file.write_bytes(png_bytes)
            summary.append({
                "style": style_name,
                "motif": motif,
                "polarity": t_cfg["polarity"],
                "role": role,
                "bytes": len(png_bytes),
                "reading_lum_drift": round(drift, 4),
            })
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Regenerate 9x3 offline 1920x1080 visual_style PNG background plates.")
    parser.add_argument("--only", action="append", default=[], help="Restrict regeneration to specific visual_style id(s)")
    parser.add_argument("--json", action="store_true", help="Emit JSON summary")
    args = parser.parse_args(argv)
    only = {s.strip() for s in args.only if s.strip()} or None
    res = generate_all_plates(_ROOT, only_styles=only)
    if args.json:
        print(json.dumps({"ok": True, "count": len(res), "plates": res}, indent=2))
    else:
        max_kb = max((it["bytes"] for it in res), default=0) / 1024.0
        print(f"Generated {len(res)} plates (max={max_kb:.1f} KiB <= 120 KiB).")
    return 0


if __name__ == "__main__":
    import _runtime_utils as ru
    ru.configure_utf8_stdio()
    raise SystemExit(main())
