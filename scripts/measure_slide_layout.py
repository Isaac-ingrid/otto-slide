#!/usr/bin/env python3
"""Fast local Pixel Eyedropper & Multi-Ratio Coordinate Layout Skeleton extractor.

Requires Tier 1 `Pillow`. Inspects Stage-1 reference images (`s1.png..sN.png`) across
`16:9`, `3:4`, `9:16`, or `1:1` canvases in < 0.5s and emits `verify/layout-skeleton.json`:
  - edge-clustered background hex, polarity, gradient delta, and texture energy
  - backdrop_recommendation (`flat_solid` | `css_micro_gradient` | `clean_backdrop_plate`)
  - primary ink hex and high-saturation focal accent hex
  - left/right content bounding boxes, split gutter X, right visual bleed detection
  - estimated headline and hero KPI font heights in exact canvas pixels

Usage:
  python scripts/measure_slide_layout.py --ref-dir assets/reference --out verify/layout-skeleton.json --json
  python scripts/measure_slide_layout.py s1.png s2.png --ratio 16:9 --out verify/layout-skeleton.json --json
"""
from __future__ import annotations

import argparse
import colorsys
from collections import Counter
import json
import math
import re
import statistics
import sys
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
import _runtime_utils as ru

try:
    from PIL import Image, ImageFilter, ImageStat
    HAS_PILLOW = True
except ImportError:
    HAS_PILLOW = False

CANVAS_BY_RATIO: dict[str, tuple[int, int, str]] = {
    "16:9": (1920, 1080, "16:9"),
    "3:4": (1080, 1440, "3:4"),
    "9:16": (1080, 1920, "9:16"),
    "1:1": (1440, 1440, "1:1"),
    "1920x1080": (1920, 1080, "16:9"),
    "1080x1440": (1080, 1440, "3:4"),
    "1080x1920": (1080, 1920, "9:16"),
    "1440x1440": (1440, 1440, "1:1"),
}


def resolve_measure_canvas(src_w: int, src_h: int, ratio: str | None = None) -> tuple[int, int, str]:
    if ratio:
        tok = ratio.strip().lower().replace("×", "x").replace("/", ":")
        if tok in CANVAS_BY_RATIO:
            return CANVAS_BY_RATIO[tok]
        m = re.fullmatch(r"(\d+)x(\d+)", tok)
        if m and int(m.group(1)) > 0 and int(m.group(2)) > 0:
            cw, ch = int(m.group(1)), int(m.group(2))
            preset = CANVAS_BY_RATIO.get(f"{cw}x{ch}")
            return (cw, ch, preset[2] if preset else f"{cw}:{ch}")
        raise ValueError(f"Unsupported ratio {ratio!r}")
    if src_w > 0 and src_h > 0:
        aspect = src_w / float(src_h)
        if aspect >= 1.18:
            return (1920, 1080, "16:9")
        if aspect >= 0.88:
            return (1440, 1440, "1:1")
        if aspect >= 0.65:
            return (1080, 1440, "3:4")
        return (1080, 1920, "9:16")
    return (1920, 1080, "16:9")


def _rgb_hex(rgb: tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"


def _rgb_dist(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _lum(rgb: tuple[int, int, int]) -> float:
    return (0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]) / 255.0


def find_reference_slides(ref_dir: Path) -> list[Path]:
    if not ref_dir.is_dir():
        return []
    exts = {".png", ".jpg", ".jpeg", ".webp"}
    skip_words = ("overview", "2x2", "grid", "sheet", "compare", "brand", "swatch", "preview", "bg-plate")
    cands = [
        p
        for p in sorted(ref_dir.iterdir())
        if p.is_file()
        and p.suffix.lower() in exts
        and not any(sw in p.stem.lower() for sw in skip_words)
    ]

    def _skey(p: Path) -> tuple[int, str]:
        m = re.search(r"(?:^|[^0-9])(?:s|slide)?0*(\d+)(?:[^0-9]|$)", p.stem, re.IGNORECASE)
        return (int(m.group(1)) if m else 9999, p.name.lower())

    cands.sort(key=_skey)
    return cands


def measure_single_slide(img_path: Path, *, ratio: str | None = None, slide_index: int = 1) -> dict[str, Any]:
    if not HAS_PILLOW:
        raise RuntimeError("Pillow is required for measure_slide_layout.py (pip install pillow)")

    with Image.open(img_path) as raw:
        src_w, src_h = raw.size
        canvas_w, canvas_h, ratio_str = resolve_measure_canvas(src_w, src_h, ratio=ratio)
        scale = 4
        work_w = max(60, canvas_w // scale)
        work_h = max(60, canvas_h // scale)
        im = raw.convert("RGB").resize((work_w, work_h), Image.Resampling.BILINEAR)

    px = im.load()
    # 1. Sample outer border strips to cluster dominant background
    border_samples: list[tuple[int, int, int]] = []
    pad_x = max(2, work_w // 32)
    pad_y = max(2, work_h // 28)
    for x in range(0, work_w, 2):
        for y in (pad_y // 2, work_h - 1 - pad_y // 2):
            border_samples.append(px[x, y])
    for y in range(0, work_h, 2):
        for x in (pad_x // 2, work_w - 1 - pad_x // 2):
            border_samples.append(px[x, y])

    quant_counts = Counter((r // 8 * 8, g // 8 * 8, b // 8 * 8) for r, g, b in border_samples)
    top_bucket = quant_counts.most_common(1)[0][0]
    near_bg = [c for c in border_samples if _rgb_dist(c, top_bucket) <= 22.0] or border_samples
    bg_rgb = (
        round(statistics.median(c[0] for c in near_bg)),
        round(statistics.median(c[1] for c in near_bg)),
        round(statistics.median(c[2] for c in near_bg)),
    )
    polarity = "light" if _lum(bg_rgb) >= 0.5 else "dark"

    # 2. Gradient delta & background texture energy (inset 2px to avoid FIND_EDGES border artifact; ignore foreground bleed)
    ins = 2
    pw_box = max(12, work_w // 9)
    ph_box = max(8, work_h // 9)
    quad_boxes = [
        (ins, ins, ins + pw_box, ins + ph_box),
        (work_w - ins - pw_box, ins, work_w - ins, ins + ph_box),
        (ins, work_h - ins - ph_box, ins + pw_box, work_h - ins),
        (work_w - ins - pw_box, work_h - ins - ph_box, work_w - ins, work_h - ins),
        (work_w // 2 - pw_box // 2, ins, work_w // 2 + pw_box // 2, ins + ph_box),
        (work_w // 2 - pw_box // 2, work_h - ins - ph_box, work_w // 2 + pw_box // 2, work_h - ins),
    ]
    bg_patch_meds: list[tuple[int, int, int]] = []
    edge_im = im.filter(ImageFilter.FIND_EDGES)
    bg_tex_vals: list[float] = []
    for qbox in quad_boxes:
        st = ImageStat.Stat(im.crop(qbox))
        qmed = tuple(int(round(v)) for v in st.median[:3])
        qstd = float(max(st.stddev[:3]))
        dist_bg = _rgb_dist(qmed, bg_rgb)
        if dist_bg <= 72.0 or qstd >= 6.0:
            bg_patch_meds.append(qmed)
            est = ImageStat.Stat(edge_im.crop(qbox))
            bg_tex_vals.append(float(sum(est.mean[:3]) / 3.0))

    if len(bg_patch_meds) >= 2:
        grad_delta = round(max(_rgb_dist(a, b) for i, a in enumerate(bg_patch_meds) for b in bg_patch_meds[i + 1 :]), 1)
    else:
        grad_delta = 0.0
    tex_energy = round(max(bg_tex_vals), 2) if bg_tex_vals else 0.0

    if grad_delta >= 34.0 or tex_energy >= 9.5:
        backdrop_rec = "clean_backdrop_plate"
    elif grad_delta >= 12.0:
        backdrop_rec = "css_micro_gradient"
    else:
        backdrop_rec = "flat_solid"

    # 3. Foreground mask, ink & accent sampling, bounding boxes & row bands
    fg_threshold = 30.0
    ink_candidates: list[tuple[int, int, int]] = []
    accent_candidates: list[tuple[float, tuple[int, int, int]]] = []
    col_fg = [0] * work_w
    row_fg = [0] * work_h

    for y in range(work_h):
        for x in range(work_w):
            c = px[x, y]
            d = _rgb_dist(c, bg_rgb)
            if d >= fg_threshold:
                col_fg[x] += 1
                row_fg[y] += 1
                _, sat, val = colorsys.rgb_to_hsv(c[0] / 255.0, c[1] / 255.0, c[2] / 255.0)
                if sat >= 0.38 and val >= 0.28:
                    accent_candidates.append((sat * d, c))
                else:
                    ink_candidates.append(c)

    if ink_candidates:
        ink_q = Counter((r // 12 * 12, g // 12 * 12, b // 12 * 12) for r, g, b in ink_candidates).most_common(1)[0][0]
        near_ink = [c for c in ink_candidates if _rgb_dist(c, ink_q) <= 24.0] or ink_candidates
        ink_rgb = (
            round(statistics.median(c[0] for c in near_ink)),
            round(statistics.median(c[1] for c in near_ink)),
            round(statistics.median(c[2] for c in near_ink)),
        )
    else:
        ink_rgb = (24, 30, 40) if polarity == "light" else (242, 246, 252)

    if accent_candidates:
        accent_candidates.sort(key=lambda t: t[0], reverse=True)
        top_acc = [c for _, c in accent_candidates[: max(8, len(accent_candidates) // 5)]]
        accent_rgb = (
            round(statistics.median(c[0] for c in top_acc)),
            round(statistics.median(c[1] for c in top_acc)),
            round(statistics.median(c[2] for c in top_acc)),
        )
    else:
        accent_rgb = (29, 78, 216) if polarity == "light" else (122, 162, 247)

    # Split X gutter & left/right bboxes
    mid_lo, mid_hi = int(work_w * 0.35), int(work_w * 0.65)
    split_work_x = min(range(mid_lo, mid_hi), key=lambda ix: col_fg[ix]) if mid_hi > mid_lo else work_w // 2

    def _region_bbox(x_start: int, x_end: int) -> dict[str, int] | None:
        xs = [x for x in range(x_start, x_end) if col_fg[x] > 1]
        if not xs:
            return None
        ys = [y for y in range(pad_y, work_h - pad_y) if any(_rgb_dist(px[x, y], bg_rgb) >= fg_threshold for x in range(xs[0], xs[-1] + 1, 2))]
        if not ys:
            return None
        return {
            "x": xs[0] * scale,
            "y": ys[0] * scale,
            "w": (xs[-1] - xs[0] + 1) * scale,
            "h": (ys[-1] - ys[0] + 1) * scale,
        }

    left_bbox = _region_bbox(pad_x, split_work_x)
    right_bbox = _region_bbox(split_work_x, work_w - 1)
    right_bleed = sum(col_fg[work_w - 3 :]) >= work_h * 0.18

    # Estimate headline height from contiguous active row bands in top 55% of slide
    bands: list[int] = []
    cur_band = 0
    for y in range(int(work_h * 0.08), int(work_h * 0.62)):
        if row_fg[y] >= max(3, work_w // 45):
            cur_band += 1
        elif cur_band > 0:
            if 4 <= cur_band <= int(work_h * 0.24):
                bands.append(cur_band * scale)
            cur_band = 0
    if 4 <= cur_band <= int(work_h * 0.24):
        bands.append(cur_band * scale)

    est_headline_px = max(bands) if bands else (96 if slide_index == 1 else 56)
    est_headline_px = max(40, min(148, round(est_headline_px * 1.12)))
    est_kpi_px = max(120, min(240, round(est_headline_px * 1.65)))

    return {
        "slide": slide_index,
        "file": img_path.name,
        "source_size": [src_w, src_h],
        "canvas": {"width": canvas_w, "height": canvas_h, "ratio": ratio_str},
        "polarity": polarity,
        "bg_hex": _rgb_hex(bg_rgb),
        "ink_hex": _rgb_hex(ink_rgb),
        "accent_hex": _rgb_hex(accent_rgb),
        "has_gradient": grad_delta >= 12.0,
        "gradient_delta": grad_delta,
        "bg_texture_energy": tex_energy,
        "backdrop_recommendation": backdrop_rec,
        "layout": {
            "split_x": split_work_x * scale,
            "left_bbox": left_bbox,
            "right_bbox": right_bbox,
            "has_right_visual_bleed": right_bleed,
        },
        "typography": {
            "headline_est_font_px": est_headline_px,
            "hero_kpi_est_px": est_kpi_px,
        },
    }


def measure_deck_layout(
    slide_paths: list[Path],
    *,
    ratio: str | None = None,
    out_path: Path | None = None,
) -> dict[str, Any]:
    if not slide_paths:
        raise ValueError("No reference slide images provided")
    slides_out = [
        measure_single_slide(p, ratio=ratio, slide_index=idx)
        for idx, p in enumerate(slide_paths, start=1)
    ]
    pol_counts = Counter(s["polarity"] for s in slides_out)
    deck_pol = "mixed" if len(pol_counts) > 1 else slides_out[0]["polarity"]
    dom_bg = Counter(s["bg_hex"] for s in slides_out).most_common(1)[0][0]
    dom_ink = Counter(s["ink_hex"] for s in slides_out).most_common(1)[0][0]
    dom_acc = Counter(s["accent_hex"] for s in slides_out).most_common(1)[0][0]
    clean_plate_slides = [s["slide"] for s in slides_out if s["backdrop_recommendation"] == "clean_backdrop_plate"]
    cw = slides_out[0]["canvas"]["width"]
    ch = slides_out[0]["canvas"]["height"]

    payload: dict[str, Any] = {
        "ok": True,
        "slide_count": len(slides_out),
        "canvas": slides_out[0]["canvas"],
        "deck_summary": {
            "polarity": deck_pol,
            "dominant_bg_hex": dom_bg,
            "dominant_ink_hex": dom_ink,
            "dominant_accent_hex": dom_acc,
            "backdrop_recommendation": "clean_backdrop_plate" if clean_plate_slides else slides_out[0]["backdrop_recommendation"],
            "clean_backdrop_slides": clean_plate_slides,
            "header_lock": {
                "top_px": round(ch * 0.052),
                "left_px": round(cw * 0.058),
                "right_inset_px": round(cw * 0.058),
                "logo_height_px": 42,
            },
        },
        "slides": slides_out,
    }
    if out_path is not None:
        out_abs = out_path.resolve()
        out_abs.parent.mkdir(parents=True, exist_ok=True)
        out_abs.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        payload["out"] = str(out_abs)
    return payload


def main(argv: list[str] | None = None) -> int:
    ru.configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Measure reference slide color tokens and canvas pixel layout skeleton.")
    parser.add_argument("images", nargs="*", type=Path, help="Explicit slide reference image(s)")
    parser.add_argument("--ref-dir", type=Path, default=None, help="Directory containing s1.png..sN.png")
    parser.add_argument("--ratio", type=str, default=None, help="Canvas ratio override (16:9, 3:4, 9:16, 1:1)")
    parser.add_argument("--out", type=Path, default=None, help="Output JSON path (e.g. verify/layout-skeleton.json)")
    parser.add_argument("--json", action="store_true", help="Print JSON payload to stdout")
    args = parser.parse_args(argv)

    paths = list(args.images or [])
    if args.ref_dir is not None:
        paths.extend(find_reference_slides(args.ref_dir))
    if not paths:
        print("Error: provide image file(s) or --ref-dir containing s1..sN images.", file=sys.stderr)
        return 2

    try:
        res = measure_deck_layout(paths, ratio=args.ratio, out_path=args.out)
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.json or args.out is None:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(
            f"measure_slide_layout: slides={res['slide_count']} bg={res['deck_summary']['dominant_bg_hex']} "
            f"backdrop={res['deck_summary']['backdrop_recommendation']} out={res.get('out')}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
