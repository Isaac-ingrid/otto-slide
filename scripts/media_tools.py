#!/usr/bin/env python3
"""Unified Tier 1 Pillow media toolkit for otto-slide.

Consolidates all raster image preparation, cropping, sprite slicing, brand reference
card generation, overview stitching, and social image pack export into one clean CLI
with zero proprietary cloud coupling. Requires `Pillow` (`pip install pillow`).

Subcommands:
  python scripts/media_tools.py brand-ref --name "Otto" --colors "#1D4ED8:Primary,#0F172A:Ink" [--logo logo.png] --out-card assets/brand/brand-ref.png [--out-logo assets/brand/logo-4x.png] [--json]
  python scripts/media_tools.py prepare-ref input.png --out assets/reference/ref.jpg [--max-bytes 1950000] [--json]
  python scripts/media_tools.py stitch s1.png s2.png s3.png s4.png --out verify/deck-2x2.png [--cols 2] [--json]
  python scripts/media_tools.py crop --src s2.png --bbox 1080,180,540,720 [--coord-space 1920x1080] [--mask pill|circle|rect|rounded:24] [--remove-bg none|white|black|auto|blend] [--fade-edge bottom:30] [--matte-bg "#0A0A0A"] --out assets/crops/hero.png [--json]
  python scripts/media_tools.py sheet-prompt --items items.json [--ratio 16:9] [--json]
  python scripts/media_tools.py sheet-slice --sheet grid.png --items items.json --out-dir assets/cutouts [--format png|webp] [--json]
  python scripts/media_tools.py export-images --deck . [--ratio 3:4] [--json]
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import zipfile
from collections import deque
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
import _runtime_utils as ru

try:
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
    HAS_PILLOW = True
except ImportError:
    HAS_PILLOW = False

CANVAS_SIZES: dict[str, tuple[int, int]] = {
    "16:9": (1920, 1080),
    "3:4": (1080, 1440),
    "9:16": (1080, 1920),
    "1:1": (1440, 1440),
}

SHEET_GRIDS: dict[str, dict[int, tuple[int, int, str]]] = {
    "16:9": {
        1: (1, 1, "1024x1024"),
        2: (2, 1, "1536x1024"),
        3: (3, 1, "1536x1024"),
        4: (2, 2, "1536x1024"),
        5: (3, 2, "1536x1024"),
        6: (3, 2, "1536x1024"),
    },
    "3:4": {
        1: (1, 1, "1104x1472"),
        2: (1, 2, "1104x1472"),
        3: (1, 3, "1104x1472"),
        4: (2, 2, "1104x1472"),
        5: (2, 3, "1104x1472"),
        6: (2, 3, "1104x1472"),
    },
    "9:16": {
        1: (1, 1, "864x1536"),
        2: (1, 2, "864x1536"),
        3: (1, 3, "864x1536"),
        4: (2, 2, "1104x1472"),
        5: (2, 3, "1104x1472"),
        6: (2, 3, "1104x1472"),
    },
    "1:1": {
        1: (1, 1, "1024x1024"),
        2: (2, 1, "1536x1024"),
        3: (3, 1, "1536x1024"),
        4: (2, 2, "1024x1024"),
        5: (3, 2, "1536x1024"),
        6: (3, 2, "1536x1024"),
    },
}

SLIDE_FILENAME_RE = re.compile(r"^s0*(\d+)\.(?:png|jpe?g|webp)$", re.IGNORECASE)


def _require_pillow() -> None:
    if not HAS_PILLOW:
        raise RuntimeError("Pillow is required for Tier 1 media tools. Install via: pip install pillow")


def parse_hex_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(c * 2 for c in cleaned)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", cleaned):
        raise ValueError(f"Invalid hex color: {hex_color!r}")
    return int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16)


def normalize_ratio(raw: str | None) -> str:
    s = (raw or "16:9").strip().lower().replace("：", ":").replace("×", "x").replace("/", ":")
    if s in ("3:4", "3x4", "1080x1440", "portrait"):
        return "3:4"
    if s in ("9:16", "9x16", "1080x1920", "vertical"):
        return "9:16"
    if s in ("1:1", "1x1", "1440x1440", "square"):
        return "1:1"
    if s in ("16:9", "16x9", "1920x1080", "landscape"):
        return "16:9"
    raise ValueError(f"Unsupported canvas ratio: {raw!r} (expected 16:9, 3:4, 9:16, or 1:1)")


def _to_rgb_on_bg(im: "Image.Image", bg_rgb: tuple[int, int, int] = (255, 255, 255)) -> "Image.Image":
    if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
        rgba = im.convert("RGBA")
        bg = Image.new("RGB", rgba.size, bg_rgb)
        bg.paste(rgba, mask=rgba.getchannel("A"))
        return bg
    return im.convert("RGB")


# ---------------------------------------------------------------------------
# 1. brand-ref
# ---------------------------------------------------------------------------
def build_brand_ref_card(
    *,
    name: str,
    colors_spec: str,
    out_card: Path,
    logo_path: Path | None = None,
    out_logo: Path | None = None,
) -> dict[str, Any]:
    _require_pillow()
    swatches: list[tuple[str, str, tuple[int, int, int]]] = []
    for tok in [t.strip() for t in (colors_spec or "").split(",") if t.strip()]:
        if ":" in tok:
            hex_part, label_part = tok.split(":", 1)
        else:
            hex_part, label_part = tok, "Brand"
        rgb = parse_hex_rgb(hex_part)
        swatches.append((f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}", label_part.strip(), rgb))
    if not swatches:
        swatches.append(("#1D4ED8", "Primary", (29, 78, 216)))

    card_w, card_h = 1280, 720
    canvas = Image.new("RGB", (card_w, card_h), (247, 249, 252))
    draw = ImageDraw.Draw(canvas)
    font = ImageFont.load_default()

    # Left light well, top-right dark well, bottom swatch strip
    draw.rectangle([40, 40, 620, 460], fill=(255, 255, 255), outline=(218, 224, 235), width=2)
    draw.rectangle([660, 40, 1240, 460], fill=(15, 23, 42), outline=(45, 55, 72), width=2)
    draw.text((64, 60), f"{name} · Light Surface", fill=(20, 26, 36), font=font)
    draw.text((684, 60), f"{name} · Dark Surface", fill=(236, 242, 250), font=font)

    logo_rgba: Image.Image | None = None
    if logo_path is not None:
        if not logo_path.is_file():
            raise FileNotFoundError(f"Logo file not found: {logo_path}")
        if logo_path.suffix.lower() != ".svg":
            with Image.open(logo_path) as raw_logo:
                rgba = raw_logo.convert("RGBA")
                alpha_bbox = rgba.getchannel("A").getbbox()
                logo_rgba = rgba.crop(alpha_bbox) if alpha_bbox else rgba
        else:
            # Minimal fallback badge for SVG when no external rasterizer is invoked
            logo_rgba = Image.new("RGBA", (320, 120), (0, 0, 0, 0))
            ld = ImageDraw.Draw(logo_rgba)
            ld.rounded_rectangle([4, 4, 316, 116], radius=20, fill=(*swatches[0][2], 255))
            ld.text((32, 52), name, fill=(255, 255, 255, 255), font=font)

    if logo_rgba is not None:
        if out_logo is not None:
            out_logo.parent.mkdir(parents=True, exist_ok=True)
            logo_rgba.save(out_logo, format="PNG")
        scale = min(380.0 / max(1, logo_rgba.width), 220.0 / max(1, logo_rgba.height))
        lw = max(1, round(logo_rgba.width * scale))
        lh = max(1, round(logo_rgba.height * scale))
        thumb = logo_rgba.resize((lw, lh), Image.Resampling.LANCZOS)
        canvas.paste(thumb, (330 - lw // 2, 260 - lh // 2), mask=thumb.getchannel("A"))
        canvas.paste(thumb, (950 - lw // 2, 260 - lh // 2), mask=thumb.getchannel("A"))

    sw_y0, sw_y1 = 500, 680
    gap = 24
    avail_w = 1200 - gap * (len(swatches) - 1)
    sw_w = max(80, avail_w // len(swatches))
    for idx, (hex_str, label, rgb) in enumerate(swatches):
        x0 = 40 + idx * (sw_w + gap)
        x1 = min(1240, x0 + sw_w)
        draw.rounded_rectangle([x0, sw_y0, x1, sw_y1], radius=12, fill=rgb, outline=(210, 216, 226), width=1)
        lum = 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
        txt_col = (18, 24, 34) if lum > 145 else (248, 250, 252)
        draw.text((x0 + 18, sw_y1 - 48), f"{label}  {hex_str}", fill=txt_col, font=font)

    out_card.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_card, format="PNG", optimize=True)
    return {
        "ok": True,
        "brand": name,
        "out_card": str(out_card.resolve()),
        "out_logo": str(out_logo.resolve()) if (out_logo and out_logo.is_file()) else None,
        "swatches": [{"hex": h, "label": l} for h, l, _ in swatches],
        "size": [card_w, card_h],
    }


# ---------------------------------------------------------------------------
# 2. prepare-ref & 3. stitch
# ---------------------------------------------------------------------------
def prepare_ref_image(src: Path, out: Path, *, max_bytes: int = 1_950_000, max_dim: int = 2048) -> dict[str, Any]:
    _require_pillow()
    if not src.is_file():
        raise FileNotFoundError(f"Input image not found: {src}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as raw:
        im = _to_rgb_on_bg(raw)
        w, h = im.size
        if max(w, h) > max_dim:
            scale = max_dim / float(max(w, h))
            im = im.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.Resampling.LANCZOS)
        cur = im
        chosen_q = 70
        for _ in range(6):
            fit = False
            for q in (94, 90, 86, 82, 76, 70):
                cur.save(out, format="JPEG", quality=q, optimize=True, progressive=True)
                if out.stat().st_size <= max_bytes:
                    chosen_q = q
                    fit = True
                    break
            if fit:
                break
            cur = cur.resize((max(320, round(cur.width * 0.85)), max(180, round(cur.height * 0.85))), Image.Resampling.LANCZOS)
        return {
            "ok": True,
            "input": str(src.resolve()),
            "out": str(out.resolve()),
            "size": [cur.width, cur.height],
            "quality": chosen_q,
            "bytes": out.stat().st_size,
        }


def stitch_contact_sheet(
    inputs: list[Path],
    out: Path,
    *,
    cols: int = 2,
    pad: int = 32,
    bg_hex: str = "#E8EDF6",
    tile_width: int = 960,
    labels: list[str] | None = None,
) -> dict[str, Any]:
    _require_pillow()
    if not inputs:
        raise ValueError("stitch requires at least one input image")
    for p in inputs:
        if not p.is_file():
            raise FileNotFoundError(f"Input image not found: {p}")

    cols = max(1, cols)
    rows = math.ceil(len(inputs) / cols)
    bg_rgb = parse_hex_rgb(bg_hex)
    tiles: list[Image.Image] = []
    max_h = 1
    for p in inputs:
        with Image.open(p) as raw:
            rgb = _to_rgb_on_bg(raw)
            th = max(1, round(rgb.height * (tile_width / float(max(1, rgb.width)))))
            tiles.append(rgb.resize((tile_width, th), Image.Resampling.LANCZOS))
            max_h = max(max_h, th)

    label_h = 30 if labels else 0
    cell_h = max_h + label_h
    cw = pad + cols * (tile_width + pad)
    ch = pad + rows * (cell_h + pad)
    sheet = Image.new("RGB", (cw, ch), bg_rgb)
    draw = ImageDraw.Draw(sheet) if labels else None
    font = ImageFont.load_default() if labels else None
    ink = (18, 28, 48) if (0.2126 * bg_rgb[0] + 0.7152 * bg_rgb[1] + 0.0722 * bg_rgb[2]) > 140 else (238, 242, 255)

    for idx, tile in enumerate(tiles):
        r, c = divmod(idx, cols)
        x = pad + c * (tile_width + pad)
        y = pad + r * (cell_h + pad)
        if labels and idx < len(labels) and draw is not None:
            draw.text((x + 4, y + 4), labels[idx], fill=ink, font=font)
        sheet.paste(tile, (x, y + label_h + (max_h - tile.height) // 2))

    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, format="PNG", optimize=True)
    return {"ok": True, "count": len(tiles), "grid": [cols, rows], "out": str(out.resolve()), "size": [cw, ch]}


# ---------------------------------------------------------------------------
# 4. crop (with mask, edge-flood bg removal, fade-edge, matte-bg & bleed detection)
# ---------------------------------------------------------------------------
def parse_bbox(raw: str) -> tuple[float, float, float, float]:
    cleaned = raw.strip().strip("[]()")
    parts = [p.strip() for p in re.split(r"[,\s]+", cleaned) if p.strip()]
    if len(parts) != 4:
        raise ValueError(f"bbox must have 4 numbers 'x,y,w,h', got {raw!r}")
    x, y, w, h = (float(p) for p in parts)
    if w <= 0 or h <= 0:
        raise ValueError(f"bbox width and height must be positive, got {raw!r}")
    return x, y, w, h


def _flood_remove_border_bg(rgba: "Image.Image", mode: str, tol: float = 34.0) -> "Image.Image":
    w, h = rgba.size
    px = rgba.load()
    if mode == "white":
        ref = (255, 255, 255)
    elif mode == "black":
        ref = (0, 0, 0)
    else:
        corners = [px[0, 0][:3], px[w - 1, 0][:3], px[0, h - 1][:3], px[w - 1, h - 1][:3]]
        ref = (
            round(sum(c[0] for c in corners) / 4.0),
            round(sum(c[1] for c in corners) / 4.0),
            round(sum(c[2] for c in corners) / 4.0),
        )

    visited = bytearray(w * h)
    q: deque[tuple[int, int]] = deque()

    def _dist(rgb: tuple[int, int, int]) -> float:
        return math.sqrt((rgb[0] - ref[0]) ** 2 + (rgb[1] - ref[1]) ** 2 + (rgb[2] - ref[2]) ** 2)

    for x in range(w):
        for y in (0, h - 1):
            idx = y * w + x
            if not visited[idx] and _dist(px[x, y][:3]) <= tol:
                visited[idx] = 1
                q.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            idx = y * w + x
            if not visited[idx] and _dist(px[x, y][:3]) <= tol:
                visited[idx] = 1
                q.append((x, y))

    while q:
        cx, cy = q.popleft()
        r, g, b, _ = px[cx, cy]
        px[cx, cy] = (r, g, b, 0)
        for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
            if 0 <= nx < w and 0 <= ny < h:
                nidx = ny * w + nx
                if not visited[nidx]:
                    d = _dist(px[nx, ny][:3])
                    if d <= tol:
                        visited[nidx] = 1
                        q.append((nx, ny))
                    elif mode == "blend" and d <= tol * 1.8:
                        visited[nidx] = 1
                        er, eg, eb, ea = px[nx, ny]
                        soft_a = round(ea * ((d - tol) / (tol * 0.8)))
                        px[nx, ny] = (er, eg, eb, max(0, min(255, soft_a)))
    return rgba


def _apply_geometric_mask(rgba: "Image.Image", mask_spec: str) -> "Image.Image":
    spec = (mask_spec or "rect").strip().lower()
    if spec == "rect":
        return rgba
    w, h = rgba.size
    mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask)
    if spec == "circle":
        d = min(w, h)
        ox, oy = (w - d) // 2, (h - d) // 2
        draw.ellipse([ox, oy, ox + d - 1, oy + d - 1], fill=255)
    elif spec == "pill":
        rad = min(w, h) // 2
        draw.rounded_rectangle([0, 0, w - 1, h - 1], radius=rad, fill=255)
    elif spec.startswith("rounded:"):
        rad = max(1, round(float(spec.split(":", 1)[1])))
        draw.rounded_rectangle([0, 0, w - 1, h - 1], radius=rad, fill=255)
    else:
        raise ValueError(f"Unsupported --mask {mask_spec!r} (expected rect, pill, circle, or rounded:R)")
    combined = ImageChops.multiply(rgba.getchannel("A"), mask)
    rgba.putalpha(combined)
    return rgba


def _apply_edge_fades(rgba: "Image.Image", fade_spec: str) -> "Image.Image":
    if not fade_spec or not fade_spec.strip():
        return rgba
    w, h = rgba.size
    alpha = rgba.getchannel("A")
    apx = alpha.load()
    for part in [p.strip() for p in fade_spec.split(",") if p.strip()]:
        if ":" not in part:
            raise ValueError(f"Invalid --fade-edge token {part!r} (expected side:pct, e.g. bottom:30)")
        side, pct_s = part.split(":", 1)
        side = side.strip().lower()
        pct = max(1.0, min(100.0, float(pct_s))) / 100.0
        if side == "bottom":
            span = max(1, round(h * pct))
            for y in range(h - span, h):
                factor = (h - 1 - y) / float(max(1, span - 1)) if span > 1 else 0.0
                for x in range(w):
                    apx[x, y] = round(apx[x, y] * factor)
        elif side == "top":
            span = max(1, round(h * pct))
            for y in range(span):
                factor = y / float(max(1, span - 1)) if span > 1 else 0.0
                for x in range(w):
                    apx[x, y] = round(apx[x, y] * factor)
        elif side == "left":
            span = max(1, round(w * pct))
            for x in range(span):
                factor = x / float(max(1, span - 1)) if span > 1 else 0.0
                for y in range(h):
                    apx[x, y] = round(apx[x, y] * factor)
        elif side == "right":
            span = max(1, round(w * pct))
            for x in range(w - span, w):
                factor = (w - 1 - x) / float(max(1, span - 1)) if span > 1 else 0.0
                for y in range(h):
                    apx[x, y] = round(apx[x, y] * factor)
        else:
            raise ValueError(f"Unknown fade side {side!r} (expected top, bottom, left, or right)")
    rgba.putalpha(alpha)
    return rgba


def crop_region(
    src: Path,
    out: Path,
    *,
    bbox_raw: str,
    coord_space: str = "1920x1080",
    mask: str = "rect",
    remove_bg: str = "none",
    fade_edge: str = "",
    matte_bg: str | None = None,
) -> dict[str, Any]:
    _require_pillow()
    if not src.is_file():
        raise FileNotFoundError(f"Source image not found: {src}")
    bx, by, bw, bh = parse_bbox(bbox_raw)
    cs = (coord_space or "1920x1080").strip().lower().replace("×", "x")

    with Image.open(src) as raw:
        sw, sh = raw.size
        if cs == "native":
            cw, ch = float(sw), float(sh)
            x0, y0, x1, y1 = round(bx), round(by), round(bx + bw), round(by + bh)
        elif cs == "pct":
            cw, ch = 100.0, 100.0
            x0, y0 = round(bx / 100.0 * sw), round(by / 100.0 * sh)
            x1, y1 = round((bx + bw) / 100.0 * sw), round((by + bh) / 100.0 * sh)
        else:
            if cs in ("16:9", "3:4", "9:16", "1:1"):
                icw, ich = CANVAS_SIZES[cs]
                cw, ch = float(icw), float(ich)
            else:
                m = re.fullmatch(r"(\d+)x(\d+)", cs)
                if not m:
                    raise ValueError(f"Unsupported --coord-space {coord_space!r}")
                cw, ch = float(m.group(1)), float(m.group(2))
            x0, y0 = round(bx / cw * sw), round(by / ch * sh)
            x1, y1 = round((bx + bw) / cw * sw), round((by + bh) / ch * sh)

        x0, y0 = max(0, min(sw - 1, x0)), max(0, min(sh - 1, y0))
        x1, y1 = max(x0 + 1, min(sw, x1)), max(y0 + 1, min(sh, y1))
        cropped = raw.crop((x0, y0, x1, y1)).convert("RGBA")

    bleed_edges: list[str] = []
    edge_pad_x = max(2, round(sw * 0.008))
    edge_pad_y = max(2, round(sh * 0.008))
    if x0 <= edge_pad_x:
        bleed_edges.append("left")
    if y0 <= edge_pad_y:
        bleed_edges.append("top")
    if x1 >= sw - edge_pad_x:
        bleed_edges.append("right")
    if y1 >= sh - edge_pad_y:
        bleed_edges.append("bottom")

    rm_mode = (remove_bg or "none").strip().lower()
    if rm_mode not in ("none", "white", "black", "auto", "blend"):
        raise ValueError(f"Invalid --remove-bg {remove_bg!r}")
    if rm_mode != "none":
        cropped = _flood_remove_border_bg(cropped, rm_mode)
    if mask and mask != "rect":
        cropped = _apply_geometric_mask(cropped, mask)
    if fade_edge:
        cropped = _apply_edge_fades(cropped, fade_edge)

    out.parent.mkdir(parents=True, exist_ok=True)
    ext = out.suffix.lower().lstrip(".")
    final_im: Image.Image = cropped
    if matte_bg:
        final_im = _to_rgb_on_bg(cropped, parse_hex_rgb(matte_bg))
    elif ext in ("jpg", "jpeg"):
        final_im = _to_rgb_on_bg(cropped, (255, 255, 255))

    fmt = "JPEG" if ext in ("jpg", "jpeg") else ("WEBP" if ext == "webp" else "PNG")
    save_kw: dict[str, Any] = {"quality": 92} if fmt in ("JPEG", "WEBP") else {"optimize": True}
    final_im.save(out, format=fmt, **save_kw)

    anchor_css = " ".join(f"{edge}: 0;" for edge in bleed_edges)
    return {
        "ok": True,
        "src": str(src.resolve()),
        "out": str(out.resolve()),
        "native_box": [x0, y0, x1 - x0, y1 - y0],
        "size": [final_im.width, final_im.height],
        "mode": final_im.mode,
        "bleed_edges": bleed_edges,
        "anchor_css": anchor_css,
    }


# ---------------------------------------------------------------------------
# 5. sheet-prompt & sheet-slice
# ---------------------------------------------------------------------------
def _load_sheet_items(items_path: Path) -> list[dict[str, str]]:
    raw = json.loads(items_path.read_text(encoding="utf-8"))
    arr = raw.get("items") if isinstance(raw, dict) else raw
    if not isinstance(arr, list) or not (1 <= len(arr) <= 6):
        raise ValueError("items JSON must list between 1 and 6 asset objects")
    out: list[dict[str, str]] = []
    for idx, entry in enumerate(arr, start=1):
        if isinstance(entry, str):
            out.append({"id": f"item_{idx:02d}", "desc": entry.strip()})
        elif isinstance(entry, dict):
            item_id = re.sub(r"[^A-Za-z0-9_-]+", "_", str(entry.get("id") or entry.get("name") or f"item_{idx:02d}")).strip("_")
            desc = str(entry.get("desc") or entry.get("prompt") or entry.get("label") or "").strip()
            if not desc:
                raise ValueError(f"item #{idx} is missing 'desc'")
            out.append({"id": item_id or f"item_{idx:02d}", "desc": desc})
        else:
            raise ValueError(f"item #{idx} must be an object or string")
    return out


def build_sheet_prompt(items_path: Path, ratio: str = "16:9") -> dict[str, Any]:
    items = _load_sheet_items(items_path)
    norm_r = normalize_ratio(ratio)
    cols, rows, rec_size = SHEET_GRIDS[norm_r][len(items)]
    cell_lines = []
    for idx, it in enumerate(items):
        r, c = divmod(idx, cols)
        cell_lines.append(f"- Row {r + 1}, Column {c + 1} ({it['id']}): {it['desc']}")
    prompt = (
        f"Create a clean {cols}x{rows} sprite sheet containing {len(items)} isolated objects in the exact same "
        "art style, lighting, and color palette as Reference Image 1, arranged in an invisible even grid with generous "
        "uniform white/transparent padding around every object. Zero text, zero grid lines, zero borders, no drop-shadow clipping:\n"
        + "\n".join(cell_lines)
    )
    return {
        "ok": True,
        "count": len(items),
        "grid": [cols, rows],
        "recommended_size": rec_size,
        "items": items,
        "prompt": prompt,
    }


def slice_asset_sheet(
    sheet_path: Path,
    items_path: Path,
    out_dir: Path,
    *,
    ratio: str = "16:9",
    out_format: str = "png",
    remove_bg: str = "auto",
) -> dict[str, Any]:
    _require_pillow()
    if not sheet_path.is_file():
        raise FileNotFoundError(f"Sprite sheet not found: {sheet_path}")
    items = _load_sheet_items(items_path)
    norm_r = normalize_ratio(ratio)
    cols, rows, _ = SHEET_GRIDS[norm_r][len(items)]
    fmt_ext = "webp" if out_format.lower() == "webp" else "png"
    fmt_pil = "WEBP" if fmt_ext == "webp" else "PNG"
    out_dir.mkdir(parents=True, exist_ok=True)

    outputs: list[dict[str, Any]] = []
    with Image.open(sheet_path) as raw:
        sw, sh = raw.size
        cell_w = sw / float(cols)
        cell_h = sh / float(rows)
        for idx, it in enumerate(items):
            r, c = divmod(idx, cols)
            x0, y0 = round(c * cell_w), round(r * cell_h)
            x1, y1 = round((c + 1) * cell_w), round((r + 1) * cell_h)
            cell = raw.crop((x0, y0, x1, y1)).convert("RGBA")
            if remove_bg != "none":
                cell = _flood_remove_border_bg(cell, remove_bg if remove_bg in ("white", "black", "blend") else "auto")
            abbox = cell.getchannel("A").getbbox()
            if abbox:
                padded = (
                    max(0, abbox[0] - 2),
                    max(0, abbox[1] - 2),
                    min(cell.width, abbox[2] + 2),
                    min(cell.height, abbox[3] + 2),
                )
                trimmed = cell.crop(padded)
            else:
                trimmed = cell
            target = out_dir / f"{it['id']}.{fmt_ext}"
            trimmed.save(target, format=fmt_pil)
            outputs.append({"id": it["id"], "out": str(target.resolve()), "size": [trimmed.width, trimmed.height], "empty": abbox is None})

    return {"ok": True, "count": len(outputs), "grid": [cols, rows], "outputs": outputs}


# ---------------------------------------------------------------------------
# 6. export-images
# ---------------------------------------------------------------------------
def export_deck_images(
    deck_dir: Path,
    *,
    ref_dir: Path | None = None,
    ratio: str = "3:4",
    out_dir: Path | None = None,
    out_zip: Path | None = None,
    tolerance: float = 0.04,
    fit: str = "strict",
) -> dict[str, Any]:
    _require_pillow()
    if fit not in ("strict", "crop"):
        raise ValueError(f"Unsupported fit mode {fit!r} (expected 'strict' or 'crop')")
    deck_abs = deck_dir.resolve()
    cand_dir = ref_dir.resolve() if ref_dir else (deck_abs / "assets" / "reference")
    if not cand_dir.is_dir():
        cand_dir = deck_abs

    matched: list[tuple[int, Path]] = []
    for p in cand_dir.iterdir():
        if p.is_file():
            m = SLIDE_FILENAME_RE.match(p.name)
            if m:
                matched.append((int(m.group(1)), p))
    if not matched:
        raise FileNotFoundError(f"No slide images (s1.png..sN.png) found in {cand_dir}")
    matched.sort(key=lambda t: t[0])

    norm_r = normalize_ratio(ratio)
    cw, ch = CANVAS_SIZES[norm_r]
    exp_aspect = cw / float(ch)
    target_dir = (out_dir or (deck_abs / "dist" / "images")).resolve()
    target_zip = (out_zip or (deck_abs / "dist" / "images.zip")).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    target_zip.parent.mkdir(parents=True, exist_ok=True)

    exported: list[str] = []
    for idx, (_snum, src_p) in enumerate(matched, start=1):
        with Image.open(src_p) as im:
            act_aspect = im.width / float(max(1, im.height))
            rgb = _to_rgb_on_bg(im)
            if abs(act_aspect - exp_aspect) / exp_aspect > tolerance:
                if fit != "crop":
                    raise ValueError(
                        f"Aspect ratio mismatch for {src_p.name} ({im.width}x{im.height}) vs expected {norm_r} ({cw}x{ch}); "
                        f"generate exact {norm_r} master images (e.g. 1104x1472 for 3:4, 864x1536 for 9:16, 1536x864 for 16:9) "
                        f"or pass --fit crop (fit='crop') to center-crop fixed-size provider outputs"
                    )
                if act_aspect > exp_aspect:
                    new_w = max(1, round(rgb.height * exp_aspect))
                    left = (rgb.width - new_w) // 2
                    rgb = rgb.crop((left, 0, left + new_w, rgb.height))
                else:
                    new_h = max(1, round(rgb.width / exp_aspect))
                    top = (rgb.height - new_h) // 2
                    rgb = rgb.crop((0, top, rgb.width, top + new_h))
            if rgb.size != (cw, ch):
                rgb = rgb.resize((cw, ch), Image.Resampling.LANCZOS)
            out_file = target_dir / f"{idx:02d}.png"
            rgb.save(out_file, format="PNG", optimize=True)
            exported.append(str(out_file))

    with zipfile.ZipFile(target_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p_str in exported:
            fp = Path(p_str)
            zf.write(fp, arcname=fp.name)

    return {
        "ok": True,
        "ratio": norm_r,
        "canvas": [cw, ch],
        "count": len(exported),
        "out_dir": str(target_dir),
        "out_zip": str(target_zip),
        "files": exported,
    }


def main(argv: list[str] | None = None) -> int:
    ru.configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Tier 1 Pillow media utilities for otto-slide.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_br = sub.add_parser("brand-ref", help="Generate 1280x720 brand reference card & trimmed logo")
    p_br.add_argument("--name", required=True)
    p_br.add_argument("--colors", required=True, help="Comma-separated #HEX:Label pairs")
    p_br.add_argument("--logo", type=Path, default=None)
    p_br.add_argument("--out-card", type=Path, required=True)
    p_br.add_argument("--out-logo", type=Path, default=None)
    p_br.add_argument("--json", action="store_true")

    p_pr = sub.add_parser("prepare-ref", help="Compress >2 MiB reference image to progressive JPEG")
    p_pr.add_argument("src", type=Path)
    p_pr.add_argument("--out", type=Path, required=True)
    p_pr.add_argument("--max-bytes", type=int, default=1_950_000)
    p_pr.add_argument("--json", action="store_true")

    p_st = sub.add_parser("stitch", help="Stitch N-up overview grid PNG")
    p_st.add_argument("inputs", nargs="+", type=Path)
    p_st.add_argument("--out", type=Path, required=True)
    p_st.add_argument("--cols", type=int, default=2)
    p_st.add_argument("--bg", default="#E8EDF6")
    p_st.add_argument("--json", action="store_true")

    p_cr = sub.add_parser("crop", help="Crop region with mask, bg removal, edge fade, matte & bleed detection")
    p_cr.add_argument("--src", type=Path, required=True)
    p_cr.add_argument("--bbox", required=True, help="x,y,w,h")
    p_cr.add_argument("--coord-space", default="1920x1080")
    p_cr.add_argument("--mask", default="rect")
    p_cr.add_argument("--remove-bg", default="none")
    p_cr.add_argument("--fade-edge", default="")
    p_cr.add_argument("--matte-bg", default=None)
    p_cr.add_argument("--out", type=Path, required=True)
    p_cr.add_argument("--json", action="store_true")

    p_sp = sub.add_parser("sheet-prompt", help="Build sprite sheet prompt for 1-6 isolated items")
    p_sp.add_argument("--items", type=Path, required=True)
    p_sp.add_argument("--ratio", default="16:9")
    p_sp.add_argument("--json", action="store_true")

    p_ss = sub.add_parser("sheet-slice", help="Slice sprite sheet into trimmed transparent PNG/WebP cutouts")
    p_ss.add_argument("--sheet", type=Path, required=True)
    p_ss.add_argument("--items", type=Path, required=True)
    p_ss.add_argument("--out-dir", type=Path, required=True)
    p_ss.add_argument("--ratio", default="16:9")
    p_ss.add_argument("--format", choices=["png", "webp"], default="png")
    p_ss.add_argument("--remove-bg", default="auto")
    p_ss.add_argument("--json", action="store_true")

    p_ex = sub.add_parser("export-images", help="Export Stage-1 slides as canvas-sized PNGs + images.zip")
    p_ex.add_argument("--deck", type=Path, default=Path("."))
    p_ex.add_argument("--ref-dir", type=Path, default=None)
    p_ex.add_argument("--ratio", default="3:4")
    p_ex.add_argument("--fit", choices=["strict", "crop"], default="strict", help="Aspect handling: 'strict' (±4%% gate) or 'crop' (center-crop fixed 2:3/3:2 outputs such as OpenAI 1024x1536)")
    p_ex.add_argument("--out-dir", type=Path, default=None)
    p_ex.add_argument("--out-zip", type=Path, default=None)
    p_ex.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    try:
        if args.cmd == "brand-ref":
            res = build_brand_ref_card(
                name=args.name, colors_spec=args.colors, out_card=args.out_card, logo_path=args.logo, out_logo=args.out_logo
            )
        elif args.cmd == "prepare-ref":
            res = prepare_ref_image(args.src, args.out, max_bytes=args.max_bytes)
        elif args.cmd == "stitch":
            res = stitch_contact_sheet(args.inputs, args.out, cols=args.cols, bg_hex=args.bg)
        elif args.cmd == "crop":
            res = crop_region(
                args.src,
                args.out,
                bbox_raw=args.bbox,
                coord_space=args.coord_space,
                mask=args.mask,
                remove_bg=args.remove_bg,
                fade_edge=args.fade_edge,
                matte_bg=args.matte_bg,
            )
        elif args.cmd == "sheet-prompt":
            res = build_sheet_prompt(args.items, ratio=args.ratio)
        elif args.cmd == "sheet-slice":
            res = slice_asset_sheet(
                args.sheet, args.items, args.out_dir, ratio=args.ratio, out_format=args.format, remove_bg=args.remove_bg
            )
        else:
            res = export_deck_images(args.deck, ref_dir=args.ref_dir, ratio=args.ratio, out_dir=args.out_dir, out_zip=args.out_zip, fit=args.fit)
    except (FileNotFoundError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if getattr(args, "json", False):
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"media_tools {args.cmd}: ok={res.get('ok', True)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
