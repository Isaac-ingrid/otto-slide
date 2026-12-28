#!/usr/bin/env python3
"""WCAG 2.x contrast verifier & theme token resolver for otto-slide (16 skins x 8 palettes).

Pure Python 3.10+ standard library. Single source of truth for the 16 calibrated
skins (8 dark + 8 light) and 8 categorical palettes (1,024 combinations >= 4.63:1),
adapted from otto-diagram-studio and extended with slide theme export (`--export-theme`).

Usage:
  python scripts/verify_contrast.py --matrix [--json]
  python scripts/verify_contrast.py --pair "#af3029" "#fffcf0" [--min-ratio 4.5] [--json]
  python scripts/verify_contrast.py --profile path/to/profile.md [--json]
  python scripts/verify_contrast.py --export-theme flexoki:observable [--json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
import _color_oklch as okc
import _runtime_utils as ru

THEMES: dict[str, dict[str, str]] = {
    "daisy-dark": {
        "name": "DaisyUI Dark", "pol": "dark", "wpol": "light",
        "b1": "#1d232a", "b2": "#191e24", "b3": "#14191f",
        "bc": "#ecf0f7", "muted": "#a6b0c3", "primary": "#9aa0ff", "pc": "#14191f",
        "neutral": "#11161c", "nc": "#ecf0f7",
        "border": "rgba(236,240,247,0.10)", "borderStrong": "rgba(236,240,247,0.22)",
        "wbg": "#e6eaf1", "wcard": "#ffffff", "wink": "#242b36", "wmut": "#4b5565",
        "wrule": "rgba(36,43,54,0.18)", "wacc": "#b53200", "wlnk": "#1d4ed8", "sacc": "#2dd4bf",
    },
    "dracula": {
        "name": "Dracula", "pol": "dark", "wpol": "dark",
        "b1": "#282a36", "b2": "#21222c", "b3": "#191a22",
        "bc": "#f8f8f2", "muted": "#b4c0e2", "primary": "#ff79c6", "pc": "#191a22",
        "neutral": "#1b1c24", "nc": "#f8f8f2",
        "border": "rgba(180,192,226,0.14)", "borderStrong": "rgba(180,192,226,0.28)",
        "wbg": "#282a36", "wcard": "#303341", "wink": "#f8f8f2", "wmut": "#b4c0e2",
        "wrule": "rgba(180,192,226,0.24)", "wacc": "#ff79c6", "wlnk": "#8be9fd", "sacc": "#ff79c6",
    },
    "mocha": {
        "name": "Catppuccin Mocha", "pol": "dark", "wpol": "dark",
        "b1": "#1e1e2e", "b2": "#181825", "b3": "#11111b",
        "bc": "#cdd6f4", "muted": "#bac2de", "primary": "#fab387", "pc": "#11111b",
        "neutral": "#141420", "nc": "#cdd6f4",
        "border": "rgba(205,214,244,0.12)", "borderStrong": "rgba(205,214,244,0.25)",
        "wbg": "#1e1e2e", "wcard": "#28283d", "wink": "#cdd6f4", "wmut": "#bac2de",
        "wrule": "rgba(205,214,244,0.22)", "wacc": "#fab387", "wlnk": "#89b4fa", "sacc": "#fab387",
    },
    "tokyo": {
        "name": "Tokyo Night", "pol": "dark", "wpol": "dark",
        "b1": "#1a1b26", "b2": "#16161e", "b3": "#101017",
        "bc": "#c0caf5", "muted": "#9aa5ce", "primary": "#7aa2f7", "pc": "#101017",
        "neutral": "#13141c", "nc": "#c0caf5",
        "border": "rgba(192,202,245,0.12)", "borderStrong": "rgba(192,202,245,0.25)",
        "wbg": "#1a1b26", "wcard": "#24283b", "wink": "#c0caf5", "wmut": "#9aa5ce",
        "wrule": "rgba(192,202,245,0.24)", "wacc": "#bb9af7", "wlnk": "#7dcfff", "sacc": "#bb9af7",
    },
    "dim": {
        "name": "DaisyUI Dim", "pol": "dark", "wpol": "dark",
        "b1": "#2a303c", "b2": "#242933", "b3": "#1e222b",
        "bc": "#ecf0f7", "muted": "#b2bcd1", "primary": "#93c5fd", "pc": "#1e222b",
        "neutral": "#1a1e26", "nc": "#ecf0f7",
        "border": "rgba(236,240,247,0.10)", "borderStrong": "rgba(236,240,247,0.22)",
        "wbg": "#2a303c", "wcard": "#333b4a", "wink": "#ecf0f7", "wmut": "#b2bcd1",
        "wrule": "rgba(236,240,247,0.22)", "wacc": "#fbbf24", "wlnk": "#67e8f9", "sacc": "#fbbf24",
    },
    "rosepine": {
        "name": "Rosé Pine", "pol": "dark", "wpol": "dark",
        "b1": "#191724", "b2": "#1f1d2e", "b3": "#13111c",
        "bc": "#e0def4", "muted": "#a8a4c2", "primary": "#ebbcba", "pc": "#191724",
        "neutral": "#13111c", "nc": "#e0def4",
        "border": "rgba(224,222,244,0.12)", "borderStrong": "rgba(224,222,244,0.24)",
        "wbg": "#191724", "wcard": "#26233a", "wink": "#e0def4", "wmut": "#a8a4c2",
        "wrule": "rgba(224,222,244,0.22)", "wacc": "#f6c177", "wlnk": "#9ccfd8", "sacc": "#f6c177",
    },
    "gruvbox-dk": {
        "name": "Gruvbox Dark", "pol": "dark", "wpol": "dark",
        "b1": "#282828", "b2": "#1d2021", "b3": "#161819",
        "bc": "#ebdbb2", "muted": "#c4b594", "primary": "#fe8019", "pc": "#1d2021",
        "neutral": "#161819", "nc": "#ebdbb2",
        "border": "rgba(235,219,178,0.12)", "borderStrong": "rgba(235,219,178,0.25)",
        "wbg": "#282828", "wcard": "#32302f", "wink": "#ebdbb2", "wmut": "#c4b594",
        "wrule": "rgba(235,219,178,0.22)", "wacc": "#fabd2f", "wlnk": "#83a598", "sacc": "#fabd2f",
    },
    "everforest": {
        "name": "Everforest Dark", "pol": "dark", "wpol": "dark",
        "b1": "#2d353b", "b2": "#272e33", "b3": "#1e2326",
        "bc": "#d3c6aa", "muted": "#a7b3a8", "primary": "#a7c080", "pc": "#1e2326",
        "neutral": "#1e2326", "nc": "#d3c6aa",
        "border": "rgba(211,198,170,0.13)", "borderStrong": "rgba(211,198,170,0.25)",
        "wbg": "#2d353b", "wcard": "#374148", "wink": "#d3c6aa", "wmut": "#a7b3a8",
        "wrule": "rgba(211,198,170,0.22)", "wacc": "#e69875", "wlnk": "#7fbbb3", "sacc": "#e69875",
    },
    "flexoki": {
        "name": "Flexoki Paper", "pol": "light", "wpol": "light",
        "b1": "#fffcf0", "b2": "#f2f0e5", "b3": "#e6e4d9",
        "bc": "#100f0f", "muted": "#575653", "primary": "#af3029", "pc": "#fffcf0",
        "neutral": "#1c1b1a", "nc": "#fffcf0",
        "border": "rgba(16,15,15,0.12)", "borderStrong": "rgba(16,15,15,0.24)",
        "wbg": "#fffcf0", "wcard": "#ffffff", "wink": "#100f0f", "wmut": "#575653",
        "wrule": "rgba(16,15,15,0.18)", "wacc": "#af3029", "wlnk": "#205ea6", "sacc": "#af3029",
    },
    "latte": {
        "name": "Catppuccin Latte", "pol": "light", "wpol": "light",
        "b1": "#eff1f5", "b2": "#e6e9ef", "b3": "#dce0e8",
        "bc": "#4c4f69", "muted": "#555870", "primary": "#b53200", "pc": "#ffffff",
        "neutral": "#2d3142", "nc": "#f5f5f5",
        "border": "rgba(76,79,105,0.14)", "borderStrong": "rgba(76,79,105,0.28)",
        "wbg": "#eff1f5", "wcard": "#ffffff", "wink": "#4c4f69", "wmut": "#555870",
        "wrule": "rgba(76,79,105,0.20)", "wacc": "#b53200", "wlnk": "#1858d6", "sacc": "#b53200",
    },
    "corporate": {
        "name": "Corporate Light", "pol": "light", "wpol": "light",
        "b1": "#f4f6f9", "b2": "#e9edf3", "b3": "#dde3ec",
        "bc": "#1e293b", "muted": "#475569", "primary": "#1d4ed8", "pc": "#ffffff",
        "neutral": "#0f172a", "nc": "#f8fafc",
        "border": "rgba(30,41,59,0.12)", "borderStrong": "rgba(30,41,59,0.24)",
        "wbg": "#f4f6f9", "wcard": "#ffffff", "wink": "#1e293b", "wmut": "#475569",
        "wrule": "rgba(30,41,59,0.18)", "wacc": "#1d4ed8", "wlnk": "#0f766e", "sacc": "#1d4ed8",
    },
    "nord": {
        "name": "Nord Light", "pol": "light", "wpol": "light",
        "b1": "#eceff4", "b2": "#e5e9f0", "b3": "#d8dee9",
        "bc": "#2e3440", "muted": "#4c566a", "primary": "#3b5998", "pc": "#ffffff",
        "neutral": "#2e3440", "nc": "#eceff4",
        "border": "rgba(46,52,64,0.12)", "borderStrong": "rgba(46,52,64,0.25)",
        "wbg": "#eceff4", "wcard": "#ffffff", "wink": "#2e3440", "wmut": "#4c566a",
        "wrule": "rgba(46,52,64,0.18)", "wacc": "#3b5998", "wlnk": "#0e7490", "sacc": "#3b5998",
    },
    "emerald": {
        "name": "Emerald Editorial", "pol": "light", "wpol": "light",
        "b1": "#f3f7f4", "b2": "#e7f0ea", "b3": "#d9e6de",
        "bc": "#172b24", "muted": "#3f5a50", "primary": "#0f766e", "pc": "#ffffff",
        "neutral": "#132620", "nc": "#f3f7f4",
        "border": "rgba(23,43,36,0.12)", "borderStrong": "rgba(23,43,36,0.24)",
        "wbg": "#f3f7f4", "wcard": "#ffffff", "wink": "#172b24", "wmut": "#3f5a50",
        "wrule": "rgba(23,43,36,0.18)", "wacc": "#0f766e", "wlnk": "#1d4ed8", "sacc": "#0f766e",
    },
    "cupcake": {
        "name": "Cupcake Warm", "pol": "light", "wpol": "light",
        "b1": "#faf7f5", "b2": "#efeae6", "b3": "#e5ded8",
        "bc": "#291334", "muted": "#5d4967", "primary": "#a61e69", "pc": "#ffffff",
        "neutral": "#291334", "nc": "#faf7f5",
        "border": "rgba(41,19,52,0.12)", "borderStrong": "rgba(41,19,52,0.24)",
        "wbg": "#faf7f5", "wcard": "#ffffff", "wink": "#291334", "wmut": "#5d4967",
        "wrule": "rgba(41,19,52,0.18)", "wacc": "#a61e69", "wlnk": "#2c53b8", "sacc": "#a61e69",
    },
    "silk": {
        "name": "Silk Minimal", "pol": "light", "wpol": "light",
        "b1": "#f8f8f6", "b2": "#efefe9", "b3": "#e4e4dc",
        "bc": "#1c1917", "muted": "#57534e", "primary": "#b45309", "pc": "#ffffff",
        "neutral": "#1c1917", "nc": "#f8f8f6",
        "border": "rgba(28,25,23,0.12)", "borderStrong": "rgba(28,25,23,0.24)",
        "wbg": "#f8f8f6", "wcard": "#ffffff", "wink": "#1c1917", "wmut": "#57534e",
        "wrule": "rgba(28,25,53,0.18)", "wacc": "#b45309", "wlnk": "#1d4ed8", "sacc": "#b45309",
    },
    "caramel": {
        "name": "Caramel Studio", "pol": "light", "wpol": "light",
        "b1": "#faf4ec", "b2": "#f2e7d8", "b3": "#e8d8c3",
        "bc": "#2c1d11", "muted": "#614a37", "primary": "#9a3412", "pc": "#ffffff",
        "neutral": "#2c1d11", "nc": "#faf4ec",
        "border": "rgba(44,29,17,0.12)", "borderStrong": "rgba(44,29,17,0.24)",
        "wbg": "#faf4ec", "wcard": "#ffffff", "wink": "#2c1d11", "wmut": "#614a37",
        "wrule": "rgba(44,29,17,0.18)", "wacc": "#9a3412", "wlnk": "#1d4ed8", "sacc": "#9a3412",
    },
}

PALETTES: dict[str, dict[str, Any]] = {
    "observable": {
        "name": "Observable10",
        "light": ["#2c53b8", "#8e5500", "#b8311b", "#0c7166", "#1f7634", "#b32463", "#7b39d1", "#565b66"],
        "dark": ["#7db4ff", "#fbbf24", "#ff8484", "#5eead4", "#7ee081", "#f9a8d4", "#c4b5fd", "#cbd5e1"],
    },
    "okabe": {
        "name": "Okabe-Ito",
        "light": ["#8a5400", "#00649e", "#007355", "#766500", "#00598a", "#a64500", "#9c3e75", "#4c5460"],
        "dark": ["#f5b74a", "#67cbff", "#5ee2b3", "#f0e442", "#79b8ff", "#ff9b63", "#f4a3d2", "#cbd5e1"],
    },
    "paired": {
        "name": "Paired Vivid",
        "light": ["#1d5fa7", "#237435", "#be2c2c", "#984d00", "#6c3db5", "#8a4b1f", "#0b6e75", "#525866"],
        "dark": ["#7dc2ff", "#7de086", "#ff8787", "#fbbf59", "#c7a3ff", "#e8b07b", "#5ce1e6", "#cbd5e1"],
    },
    "catppuccin": {
        "name": "Catppuccin",
        "light": ["#1e5ad8", "#9e4d00", "#b92848", "#0d706a", "#267428", "#a82d7d", "#7430c9", "#52576b"],
        "dark": ["#89b4fa", "#fab387", "#f38ba8", "#94e2d5", "#a6e3a1", "#f5c2e7", "#cba6f7", "#bac2de"],
    },
    "kanagawa": {
        "name": "Kanagawa",
        "light": ["#2b5a8e", "#8f5614", "#ad3038", "#1d6f67", "#3f6e33", "#8d3b68", "#6d48a6", "#58564f"],
        "dark": ["#7fb4ca", "#e6c384", "#ff7582", "#7aa89f", "#98bb6c", "#dc8ba5", "#b39df3", "#c8c093"],
    },
    "cyber": {
        "name": "Cyber Neon",
        "light": ["#006694", "#a81d6f", "#6a2cd4", "#007452", "#9e4900", "#b82040", "#1f54d4", "#4d5566"],
        "dark": ["#5ce1ff", "#ff75d8", "#c299ff", "#5cf2b6", "#ffb84d", "#ff7a90", "#82aaff", "#d0d7e5"],
    },
    "nord-cat": {
        "name": "Nord Polar",
        "light": ["#2f5d8a", "#994c2e", "#a83340", "#196d6b", "#406b35", "#804775", "#4c5499", "#4c566a"],
        "dark": ["#88c0d0", "#dc937c", "#eb7e89", "#8fbcbb", "#a3be8c", "#d19ac2", "#94a9e6", "#d8dee9"],
    },
    "pastel": {
        "name": "Warm Editorial",
        "light": ["#345f8c", "#9c5119", "#ad3838", "#1f7062", "#476e2c", "#9e3b68", "#6b479e", "#5b554e"],
        "dark": ["#99c2eb", "#f0b27a", "#f1948a", "#76d7c4", "#a9dfbf", "#f4a7c8", "#c39bd3", "#d5cfc7"],
    },
}


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.strip().lstrip("#")
    if len(cleaned) == 3:
        cleaned = "".join(c * 2 for c in cleaned)
    if not re.fullmatch(r"[0-9a-fA-F]{6}", cleaned):
        raise ValueError(f"Invalid hex color: {hex_color!r}")
    return int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16)


def relative_luminance(hex_color: str) -> float:
    def channel(v: int) -> float:
        s = v / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = hex_to_rgb(hex_color)
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_ratio(fg: str, bg: str) -> float:
    l1 = relative_luminance(fg)
    l2 = relative_luminance(bg)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def resolve_slide_theme(
    skin_key: str,
    palette_key: str = "observable",
    *,
    variant: str = "default",
    brand_color: str | None = None,
) -> dict[str, Any]:
    """Resolve a 16x8 skin + categorical palette into a ready-to-use slide theme dictionary."""
    sk = (skin_key or "corporate").strip().lower()
    pk = (palette_key or "observable").strip().lower()
    if ":" in sk and palette_key == "observable":
        sk, pk = [p.strip() for p in sk.split(":", 1)]
    if sk not in THEMES:
        raise ValueError(f"Unknown skin {sk!r}. Available: {', '.join(sorted(THEMES))}")
    if pk not in PALETTES:
        raise ValueError(f"Unknown palette {pk!r}. Available: {', '.join(sorted(PALETTES))}")

    is_inverse = str(variant or "default").strip().lower() in ("inverse", "invert", "chapter")
    base_skin = sk
    if is_inverse:
        sk = okc.resolve_inverse_skin(sk)

    t = THEMES[sk]
    wpol = t["wpol"]
    swatches = PALETTES[pk][wpol]
    accent_hex = t["wacc"]
    if brand_color and str(brand_color).strip():
        accent_hex, _, _ = okc.calibrate_brand_accent_oklch(str(brand_color).strip(), t["wbg"], t["wacc"])
    on_accent = "#14191f" if okc.relative_luminance(accent_hex) > 0.34 else "#ffffff"
    semantic_tokens = okc.derive_semantic_tokens(t["wbg"], t["wcard"], t["wink"], accent_hex, wpol)

    tokens: dict[str, str] = {
        **semantic_tokens,
        "--paper": t["wbg"],
        "--paper-2": t["b2"] if t["pol"] == wpol else semantic_tokens["--paper-2"],
        "--well-card": t["wcard"],
        "--well-ink": t["wink"],
        "--well-muted": t["wmut"],
        "--well-accent": accent_hex,
        "--well-on-accent": on_accent,
        "--well-link": t["wlnk"],
        "--well-rule": t["wrule"],
    }
    for idx, sw in enumerate(swatches, start=1):
        tokens[f"--cat-{idx}"] = sw

    return {
        "skin": sk,
        "base_skin": base_skin,
        "inverse_skin": okc.resolve_inverse_skin(sk),
        "variant": "inverse" if is_inverse else "default",
        "skin_name": t["name"],
        "palette": pk,
        "palette_name": PALETTES[pk]["name"],
        "polarity": wpol,
        "bg": t["wbg"],
        "ink": t["wink"],
        "ink_muted": t["wmut"],
        "accent": accent_hex,
        "surface": t["wcard"],
        "border": t["wrule"],
        "tokens": tokens,
    }


def audit_matrix(min_ratio: float = 4.5) -> dict[str, Any]:
    failures: list[dict[str, Any]] = []
    min_cr = 21.0
    total_pairs = 0
    role_checks = 0
    semantic_checks = 0

    for tkey, theme in THEMES.items():
        wbg = theme["wbg"]
        inv_key = okc.resolve_inverse_skin(tkey)
        if inv_key not in THEMES or THEMES[inv_key]["wpol"] == theme["wpol"]:
            failures.append({"scope": f"{tkey}:inverse_skin", "fg": inv_key, "bg": wbg, "ratio": 0.0})
        on_acc = "#14191f" if theme["wpol"] == "dark" else "#ffffff"
        for role_name, fg in (
            ("well-ink", theme["wink"]),
            ("well-muted", theme["wmut"]),
            ("well-accent", theme["wacc"]),
            ("well-link", theme["wlnk"]),
        ):
            ratio = contrast_ratio(fg, wbg)
            role_checks += 1
            min_cr = min(min_cr, ratio)
            if ratio < min_ratio:
                failures.append({"scope": f"{tkey}:{role_name}", "fg": fg, "bg": wbg, "ratio": round(ratio, 2)})

        on_acc_ratio = contrast_ratio(on_acc, theme["wacc"])
        role_checks += 1
        if on_acc_ratio < min_ratio:
            failures.append({"scope": f"{tkey}:on-accent", "fg": on_acc, "bg": theme["wacc"], "ratio": round(on_acc_ratio, 2)})

        sem_toks = okc.derive_semantic_tokens(wbg, theme["wcard"], theme["wink"], theme["wacc"], theme["wpol"])
        for s_role in ("--status-ok", "--status-warn", "--status-danger", "--status-info"):
            s_hex = sem_toks[s_role]
            for surf_label, surf_hex in (("wbg", wbg), ("wcard", theme["wcard"])):
                s_ratio = contrast_ratio(s_hex, surf_hex)
                semantic_checks += 1
                min_cr = min(min_cr, s_ratio)
                if s_ratio < min_ratio:
                    failures.append({"scope": f"{tkey}:{s_role}@{surf_label}", "fg": s_hex, "bg": surf_hex, "ratio": round(s_ratio, 2)})

        for pkey, pal in PALETTES.items():
            for idx, swatch in enumerate(pal[theme["wpol"]], 1):
                total_pairs += 1
                ratio = contrast_ratio(swatch, wbg)
                min_cr = min(min_cr, ratio)
                if ratio < min_ratio:
                    failures.append({"scope": f"{tkey}:{pkey}:S{idx}", "fg": swatch, "bg": wbg, "ratio": round(ratio, 2)})

    return {
        "status": "OK" if not failures else "FAIL",
        "themes": len(THEMES),
        "palettes": len(PALETTES),
        "palette_pairs_checked": total_pairs,
        "role_checks": role_checks,
        "semantic_checks": semantic_checks,
        "min_ratio": round(min_cr, 2),
        "threshold": min_ratio,
        "failures": failures,
    }


def audit_profile(profile_path: Path, min_ratio: float = 4.5) -> dict[str, Any]:
    text = profile_path.read_text(encoding="utf-8")
    rows: dict[str, tuple[str, str]] = {}
    for line in text.splitlines():
        m = re.match(r"^\|\s*`([^`]+)`\s*\|[^|]+\|\s*`([^`]+)`\s*\|\s*`([^`]+)`\s*\|", line)
        if m:
            rows[m.group(1).strip()] = (m.group(2).strip(), m.group(3).strip())

    required = ("paper", "ink", "muted", "accent", "link")
    missing = [r for r in required if r not in rows]
    if missing:
        return {"status": "FAIL", "error": f"Missing required roles: {', '.join(missing)}", "failures": []}

    failures: list[dict[str, Any]] = []
    checks: list[dict[str, Any]] = []
    for skin_idx, skin_name in ((0, "light"), (1, "dark")):
        bg = rows["paper"][skin_idx]
        for role in ("ink", "muted", "soft", "accent", "link"):
            if role not in rows:
                continue
            fg = rows[role][skin_idx]
            if not fg.startswith("#"):
                continue
            ratio = contrast_ratio(fg, bg)
            entry = {"skin": skin_name, "role": role, "fg": fg, "bg": bg, "ratio": round(ratio, 2)}
            checks.append(entry)
            if ratio < min_ratio:
                failures.append(entry)

    return {
        "status": "OK" if not failures else "FAIL",
        "profile": str(profile_path),
        "checks": checks,
        "failures": failures,
        "threshold": min_ratio,
    }


def main(argv: list[str] | None = None) -> int:
    ru.configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Verify WCAG 2.x contrast or export calibrated slide themes.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--matrix", action="store_true", help="Verify full 16 skins x 8 palettes x 8 swatches matrix")
    group.add_argument("--pair", nargs=2, metavar=("FG_HEX", "BG_HEX"), help="Verify one foreground/background hex pair")
    group.add_argument("--profile", type=Path, help="Verify light & dark role contrast in a Client Profile .md file")
    group.add_argument("--export-theme", metavar="SKIN[:PALETTE]", help="Export calibrated theme.json object (e.g. flexoki:observable)")
    parser.add_argument("--variant", choices=("default", "inverse"), default="default", help="Theme polarity variant for --export-theme")
    parser.add_argument("--brand-color", type=str, default=None, help="Optional brand hex to OKLCH-calibrate for --export-theme")
    parser.add_argument("--min-ratio", type=float, default=4.5, help="Minimum WCAG ratio (default: 4.5)")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    if args.export_theme:
        try:
            theme_obj = resolve_slide_theme(args.export_theme, variant=args.variant, brand_color=args.brand_color)
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(theme_obj, ensure_ascii=False, indent=2))
        return 0

    if args.matrix:
        result = audit_matrix(args.min_ratio)
    elif args.pair:
        fg, bg = args.pair
        try:
            ratio = contrast_ratio(fg, bg)
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        result = {
            "status": "OK" if ratio >= args.min_ratio else "FAIL",
            "fg": fg,
            "bg": bg,
            "ratio": round(ratio, 2),
            "threshold": args.min_ratio,
        }
    else:
        if not args.profile.is_file():
            print(f"Profile not found: {args.profile}", file=sys.stderr)
            return 2
        result = audit_profile(args.profile, args.min_ratio)

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        if args.matrix:
            print(
                f"{result['status']} contrast matrix: {result['palette_pairs_checked']} palette pairs + "
                f"{result['role_checks']} role checks, min {result['min_ratio']:.2f}:1 "
                f"(threshold {result['threshold']:.1f}:1, {len(result['failures'])} failure(s))"
            )
        elif args.pair:
            print(f"{result['status']} pair {result['fg']} on {result['bg']}: {result['ratio']:.2f}:1 (min {result['threshold']:.1f}:1)")
        else:
            print(
                f"{result['status']} profile {result.get('profile')}: "
                f"{len(result.get('checks', []))} checks, {len(result.get('failures', []))} failure(s)"
            )
    return 0 if result["status"] == "OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
