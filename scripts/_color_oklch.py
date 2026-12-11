#!/usr/bin/env python3
"""Zero-dependency OKLCH perceptual color calibration, semantic status tokens, and polarity pairing."""
from __future__ import annotations

import math
import re
from typing import Any

_HEX_RE = re.compile(r"#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")

# Bidirectional paired chapter polarity map (every light wpol skin <-> harmonious dark wpol skin)
INVERSE_SKIN_MAP: dict[str, str] = {
    "corporate": "dim",
    "daisy-dark": "dim",
    "dim": "corporate",
    "flexoki": "gruvbox-dk",
    "caramel": "gruvbox-dk",
    "silk": "gruvbox-dk",
    "gruvbox-dk": "flexoki",
    "latte": "mocha",
    "dracula": "latte",
    "mocha": "latte",
    "nord": "tokyo",
    "tokyo": "nord",
    "emerald": "everforest",
    "everforest": "emerald",
    "cupcake": "rosepine",
    "rosepine": "cupcake",
}

_SEMANTIC_SEEDS: dict[str, dict[str, str]] = {
    "light": {
        "ok": "#0b7256",      # Blue-shifted teal-emerald (colorblind-safe vs danger/warn)
        "warn": "#8c5200",    # Deep ochre-amber
        "danger": "#b4232a",  # Vermilion-crimson
        "info": "#1a56b8",    # Cobalt-azure
    },
    "dark": {
        "ok": "#4ce0a8",
        "warn": "#f9c23c",
        "danger": "#ff8585",
        "info": "#7cc4ff",
    },
}


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(c * 2 for c in cleaned)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", cleaned):
        raise ValueError(f"Invalid hex color: {hex_color!r}")
    return int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16)


def rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{max(0, min(255, r)):02x}{max(0, min(255, g)):02x}{max(0, min(255, b)):02x}"


def _srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(c: float) -> float:
    if c <= 0.0:
        return 0.0
    return 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055


def relative_luminance(hex_color: str) -> float:
    r, g, b = hex_to_rgb(hex_color)
    rl = r / 255.0
    gl = g / 255.0
    bl = b / 255.0
    c_fn = lambda s: s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4
    return 0.2126 * c_fn(rl) + 0.7152 * c_fn(gl) + 0.0722 * c_fn(bl)


def contrast_ratio(fg: str, bg: str) -> float:
    l1, l2 = relative_luminance(fg), relative_luminance(bg)
    return (max(l1, l2) + 0.05) / (min(l1, l2) + 0.05)


def _cbrt(x: float) -> float:
    return math.copysign(abs(x) ** (1.0 / 3.0), x)


def hex_to_oklch(hex_color: str) -> tuple[float, float, float]:
    """Convert `#RRGGBB` sRGB hex into perceptual `(L, C, h_rad)` in OKLCH."""
    ri, gi, bi = hex_to_rgb(hex_color)
    r, g, b = _srgb_to_linear(ri / 255.0), _srgb_to_linear(gi / 255.0), _srgb_to_linear(bi / 255.0)
    l_ = _cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    m_ = _cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    s_ = _cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b_ok = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    C = math.hypot(a, b_ok)
    h = math.atan2(b_ok, a)
    return L, C, h


def _oklch_to_linear_rgb(L: float, C: float, h: float) -> tuple[float, float, float]:
    a = C * math.cos(h)
    b = C * math.sin(h)
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l3, m3, s3 = l_ * l_ * l_, m_ * m_ * m_, s_ * s_ * s_
    r = +4.0767416621 * l3 - 3.3077115913 * m3 + 0.2309699292 * s3
    g = -1.2684380046 * l3 + 2.6097574011 * m3 - 0.3413193965 * s3
    b_lin = -0.0041960863 * l3 - 0.7034186147 * m3 + 1.7076147010 * s3
    return r, g, b_lin


def _in_srgb_gamut(r: float, g: float, b: float, eps: float = 1e-4) -> bool:
    return (-eps <= r <= 1.0 + eps) and (-eps <= g <= 1.0 + eps) and (-eps <= b <= 1.0 + eps)


def oklch_to_gamut_hex(L: float, C: float, h: float) -> str:
    """Convert `(L, C, h_rad)` to `#rrggbb`, binary-clipping chroma `C` to stay hue-true inside sRGB."""
    L_clamped = max(0.0, min(1.0, L))
    if C <= 1e-6:
        r, g, b = _oklch_to_linear_rgb(L_clamped, 0.0, h)
    else:
        r, g, b = _oklch_to_linear_rgb(L_clamped, C, h)
        if not _in_srgb_gamut(r, g, b):
            lo, hi = 0.0, C
            for _ in range(20):
                mid = (lo + hi) * 0.5
                rm, gm, bm = _oklch_to_linear_rgb(L_clamped, mid, h)
                if _in_srgb_gamut(rm, gm, bm):
                    lo = mid
                else:
                    hi = mid
            r, g, b = _oklch_to_linear_rgb(L_clamped, lo, h)
    sr = round(max(0.0, min(1.0, _linear_to_srgb(r))) * 255.0)
    sg = round(max(0.0, min(1.0, _linear_to_srgb(g))) * 255.0)
    sb = round(max(0.0, min(1.0, _linear_to_srgb(b))) * 255.0)
    return rgb_to_hex(sr, sg, sb)


def hue_delta_deg(hex_a: str, hex_b: str) -> float:
    _, ca, ha = hex_to_oklch(hex_a)
    _, cb, hb = hex_to_oklch(hex_b)
    if ca < 0.01 or cb < 0.01:
        return 0.0
    diff = abs(math.degrees(ha - hb)) % 360.0
    return 360.0 - diff if diff > 180.0 else diff


def calibrate_brand_accent_oklch(
    brand_hex: str,
    bg_hex: str,
    fallback_accent: str,
    *,
    min_ratio: float = 4.5,
) -> tuple[str, float, bool]:
    """Preserve OKLCH perceptual hue `h` while solving for minimal lightness shift meeting `min_ratio`."""
    r, g, b = hex_to_rgb(brand_hex)
    clean_brand = rgb_to_hex(r, g, b)
    init_ratio = contrast_ratio(clean_brand, bg_hex)
    if init_ratio >= min_ratio:
        return clean_brand, round(init_ratio, 2), False

    L0, C0, h0 = hex_to_oklch(clean_brand)
    # Preserve vibrancy when shifting lightness (gamut clipper bounds C safely)
    target_c = 0.0 if C0 < 0.008 else max(C0, min(0.16, C0 * 1.08))
    bg_lum = relative_luminance(bg_hex)
    go_lighter = bg_lum < 0.5
    extreme_L = 0.985 if go_lighter else 0.12

    ext_hex = oklch_to_gamut_hex(extreme_L, target_c, h0)
    ext_ratio = contrast_ratio(ext_hex, bg_hex)
    if ext_ratio < min_ratio:
        fb_ratio = contrast_ratio(fallback_accent, bg_hex)
        if fb_ratio >= ext_ratio:
            return fallback_accent, round(fb_ratio, 2), True
        return ext_hex, round(ext_ratio, 2), True

    # Binary search between L0 (insufficient) and extreme_L (sufficient) for minimal lightness delta
    bad_L, good_L = L0, extreme_L
    best_hex, best_ratio = ext_hex, ext_ratio
    for _ in range(26):
        mid_L = (bad_L + good_L) * 0.5
        cand_hex = oklch_to_gamut_hex(mid_L, target_c, h0)
        c_ratio = contrast_ratio(cand_hex, bg_hex)
        if c_ratio >= min_ratio:
            good_L = mid_L
            best_hex, best_ratio = cand_hex, c_ratio
        else:
            bad_L = mid_L
    return best_hex, round(best_ratio, 2), True


def blend_hex(fg_hex: str, bg_hex: str, alpha: float) -> str:
    fr, fg, fb = hex_to_rgb(fg_hex)
    br, bg_g, bb = hex_to_rgb(bg_hex)
    t = max(0.0, min(1.0, float(alpha)))
    return rgb_to_hex(
        round(fr * t + br * (1.0 - t)),
        round(fg * t + bg_g * (1.0 - t)),
        round(fb * t + bb * (1.0 - t)),
    )


def _extract_hex_or(raw: str, fallback: str) -> str:
    m = _HEX_RE.search(raw or "")
    if not m:
        return fallback
    h = m.group(1)
    return f"#{(''.join(c * 2 for c in h) if len(h) == 3 else h).lower()}"


def derive_semantic_tokens(
    bg_hex: str,
    surface_raw: str,
    ink_hex: str,
    accent_hex: str,
    polarity: str,
    *,
    min_ratio: float = 4.68,
) -> dict[str, str]:
    """Derive WCAG-verified semantic status tokens and deterministic solid surface/tint hexes."""
    pol = "dark" if str(polarity).lower() == "dark" else "light"
    bg_clean = _extract_hex_or(bg_hex, "#1a1b26" if pol == "dark" else "#f4f6f9")
    surf_clean = _extract_hex_or(surface_raw, blend_hex(ink_hex, bg_clean, 0.06 if pol == "dark" else 0.0))
    # Calibrate against the tougher of (bg, surface) so status text passes on both canvas and cards
    if pol == "light":
        tough_bg = bg_clean if relative_luminance(bg_clean) < relative_luminance(surf_clean) else surf_clean
    else:
        tough_bg = bg_clean if relative_luminance(bg_clean) > relative_luminance(surf_clean) else surf_clean

    seeds = _SEMANTIC_SEEDS[pol]
    status_hexes: dict[str, str] = {}
    for role, seed in seeds.items():
        cal_hex, _, _ = calibrate_brand_accent_oklch(seed, tough_bg, seed, min_ratio=min_ratio)
        status_hexes[role] = cal_hex

    ink_clean = _extract_hex_or(ink_hex, "#f4f7fb" if pol == "dark" else "#1e293b")
    tint_alpha = 0.11 if pol == "light" else 0.17
    elev_target = "#ffffff" if pol == "light" else ink_clean
    elev_alpha = 0.65 if pol == "light" else 0.07

    return {
        "--paper-2": blend_hex(ink_clean, bg_clean, 0.055 if pol == "light" else 0.09),
        "--status-ok": status_hexes["ok"],
        "--status-warn": status_hexes["warn"],
        "--status-danger": status_hexes["danger"],
        "--status-info": status_hexes["info"],
        "--accent-tint": blend_hex(_extract_hex_or(accent_hex, status_hexes["info"]), bg_clean, tint_alpha),
        "--surface-elevated": blend_hex(elev_target, surf_clean, elev_alpha),
        "--status-ok-tint": blend_hex(status_hexes["ok"], bg_clean, tint_alpha),
        "--status-warn-tint": blend_hex(status_hexes["warn"], bg_clean, tint_alpha),
        "--status-danger-tint": blend_hex(status_hexes["danger"], bg_clean, tint_alpha),
        "--status-info-tint": blend_hex(status_hexes["info"], bg_clean, tint_alpha),
    }


def resolve_inverse_skin(skin_key: str) -> str:
    sk = (skin_key or "corporate").strip().lower()
    return INVERSE_SKIN_MAP.get(sk, "dim" if sk != "dim" else "corporate")


def invert_custom_theme(bg_hex: str, ink_hex: str, accent_hex: str, polarity: str) -> dict[str, Any]:
    """Synthesize an inverse-polarity chapter palette when no named 16x8 skin was given."""
    inv_pol = "dark" if str(polarity).lower() == "light" else "light"
    bg_clean = _extract_hex_or(bg_hex, "#f4f6f9")
    ink_clean = _extract_hex_or(ink_hex, "#1e293b")
    acc_clean = _extract_hex_or(accent_hex, "#1d4ed8")
    inv_bg = ink_clean if ((inv_pol == "dark" and relative_luminance(ink_clean) < 0.25) or (inv_pol == "light" and relative_luminance(ink_clean) > 0.6)) else ("#161b24" if inv_pol == "dark" else "#f6f8fb")
    inv_ink, _, _ = calibrate_brand_accent_oklch(bg_clean, inv_bg, "#f4f7fb" if inv_pol == "dark" else "#18202c", min_ratio=9.0)
    inv_muted = blend_hex(inv_ink, inv_bg, 0.72)
    inv_muted, _, _ = calibrate_brand_accent_oklch(inv_muted, inv_bg, inv_ink, min_ratio=4.65)
    inv_acc, _, _ = calibrate_brand_accent_oklch(acc_clean, inv_bg, "#7aa2f7" if inv_pol == "dark" else "#1d4ed8", min_ratio=4.65)
    inv_surf = blend_hex(inv_ink, inv_bg, 0.07) if inv_pol == "dark" else "#ffffff"
    ir, ig, ib = hex_to_rgb(inv_ink)
    inv_border = f"rgba({ir},{ig},{ib},0.20)"
    sem = derive_semantic_tokens(inv_bg, inv_surf, inv_ink, inv_acc, inv_pol)
    return {
        "polarity": inv_pol,
        "bg": inv_bg,
        "ink": inv_ink,
        "ink_muted": inv_muted,
        "accent": inv_acc,
        "surface": inv_surf,
        "border": inv_border,
        "tokens": {
            "--paper": inv_bg,
            "--well-card": inv_surf,
            "--well-ink": inv_ink,
            "--well-muted": inv_muted,
            "--well-accent": inv_acc,
            "--well-on-accent": "#14191f" if inv_pol == "dark" else "#ffffff",
            "--well-rule": inv_border,
            **sem,
        },
    }
