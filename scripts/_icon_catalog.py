#!/usr/bin/env python3
"""Zero-dependency 96-icon monochrome/duotone `currentColor` catalog & build-time `data-icon` expander."""
from __future__ import annotations

import argparse
from functools import lru_cache
import html as html_lib
import json
from pathlib import Path
from _asset_root import ASSETS
import re
from typing import Any

_CATALOG_PATH = ASSETS / "icons" / "catalog.json"
_ATTR_RE = re.compile(r'([a-zA-Z0-9_:-]+)\s*(?:=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s"\'=<>`]+)))?')
_DATA_ICON_SVG_RE = re.compile(
    r"<svg\b([^>]*\bdata-icon\s*=\s*(?:\"[^\"]+\"|'[^']+')[^>]*)(?:/>|>\s*</svg>)",
    re.IGNORECASE | re.DOTALL,
)
_SUBPATH_RE = re.compile(r"[Mm][^Mm]*")
_CLASS_STROKE_SCALE: tuple[tuple[str, str], ...] = (
    ("vs-symbol", "1.42"),
    ("icon-xl", "1.48"),
    ("icon-lg", "1.60"),
    ("icon-md", "1.75"),
    ("icon-sm", "1.90"),
)
_VALID_VARIANTS = frozenset({"mono", "monochrome", "outline", "duotone"})
_VALID_FRAMES = frozenset({"none", "", "halo", "tile", "reticle"})


def _closed_subpaths(paths: list[str]) -> list[str]:
    closed: list[str] = []
    for raw in paths:
        subs = [seg.strip() for seg in _SUBPATH_RE.findall(raw or "") if seg.strip().endswith(("Z", "z"))]
        if subs:
            closed.append(" ".join(subs))
    return closed


def _infer_optical_stroke(class_attr: str, default_sw: Any) -> str:
    cls_tokens = {tok.strip().lower() for tok in (class_attr or "").split() if tok.strip()}
    for cls_name, sw_val in _CLASS_STROKE_SCALE:
        if cls_name in cls_tokens:
            return sw_val
    return str(default_sw)


def _render_frame_primitives(frame: str) -> str:
    if frame == "halo":
        return (
            '<circle cx="12" cy="12" r="10.4" fill="currentColor" fill-opacity="0.07" stroke="none"/>'
            '<circle cx="12" cy="12" r="10.8" fill="none" stroke="currentColor" stroke-width="0.95" '
            'stroke-opacity="0.34" stroke-dasharray="2.2 2.4"/>'
        )
    if frame == "tile":
        return (
            '<rect x="1.5" y="1.5" width="21" height="21" rx="5.6" '
            'fill="currentColor" fill-opacity="0.08" stroke="currentColor" stroke-width="1.0" stroke-opacity="0.26"/>'
        )
    if frame == "reticle":
        return (
            '<path d="M2 6.2V2H6.2 M17.8 2H22V6.2 M22 17.8V22H17.8 M6.2 22H2V17.8" '
            'fill="none" stroke="currentColor" stroke-width="1.05" stroke-opacity="0.38"/>'
        )
    return ""


@lru_cache(maxsize=1)
def load_icon_catalog() -> dict[str, Any]:
    data = json.loads(_CATALOG_PATH.read_text(encoding="utf-8"))
    icons: dict[str, dict[str, Any]] = data.get("icons") or {}
    aliases: dict[str, str] = {}
    for canonical, spec in icons.items():
        aliases[canonical] = canonical
        aliases[f"icon-{canonical}"] = canonical
        for al in spec.get("aliases") or []:
            al_clean = str(al).strip().lower()
            if al_clean:
                aliases[al_clean] = canonical
                aliases[f"icon-{al_clean}"] = canonical
    return {"version": data.get("version", "0.2.0"), "icons": icons, "aliases": aliases, "categories": data.get("categories") or []}


def resolve_icon(name: str) -> tuple[str, dict[str, Any]]:
    cat = load_icon_catalog()
    key = (name or "").strip().lower()
    canonical = cat["aliases"].get(key)
    if not canonical:
        avail = ", ".join(sorted(cat["icons"])[:16])
        raise ValueError(f"Unknown data-icon {name!r} (sample icons: {avail} ...; total {len(cat['icons'])})")
    return canonical, cat["icons"][canonical]


def _parse_tag_attrs(raw_attrs: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for k, v1, v2, v3 in _ATTR_RE.findall(raw_attrs or ""):
        val = v1 if v1 != "" else (v2 if v2 != "" else v3)
        out.append((k, val))
    return out


def render_icon_svg(
    name: str,
    *,
    extra_attrs: list[tuple[str, str]] | None = None,
) -> str:
    """Render a standalone inline `<svg viewBox="0 0 24 24" ...>` for `name`."""
    canonical, spec = resolve_icon(name)
    caller = list(extra_attrs or [])
    caller_map = {k.lower(): v for k, v in caller}

    variant = (caller_map.get("data-icon-variant") or "mono").strip().lower()
    if variant not in _VALID_VARIANTS:
        raise ValueError(f"Invalid data-icon-variant {variant!r}; choose mono or duotone")
    frame = (caller_map.get("data-icon-frame") or "").strip().lower()
    if frame not in _VALID_FRAMES:
        raise ValueError(f"Invalid data-icon-frame {frame!r}; choose halo, tile, reticle, or none")

    sw = (
        caller_map.get("data-icon-stroke")
        or caller_map.get("stroke-width")
        or _infer_optical_stroke(caller_map.get("class", ""), spec.get("stroke_width", 1.75))
    )
    has_a11y_label = any(k in caller_map for k in ("aria-label", "aria-labelledby")) or caller_map.get("role") == "img"

    ordered: list[tuple[str, str]] = [("data-icon", canonical)]
    if variant == "duotone":
        ordered.append(("data-icon-variant", "duotone"))
    if frame and frame != "none":
        ordered.append(("data-icon-frame", frame))
    if not has_a11y_label and "aria-hidden" not in caller_map:
        ordered.append(("aria-hidden", "true"))
    defaults = [
        ("viewBox", spec.get("viewBox", "0 0 24 24")),
        ("fill", "none"),
        ("stroke", "currentColor"),
        ("stroke-width", str(sw)),
        ("stroke-linecap", "round"),
        ("stroke-linejoin", "round"),
    ]
    default_keys = {k.lower() for k, _ in defaults} | {
        "data-icon",
        "data-icon-stroke",
        "data-icon-variant",
        "data-icon-frame",
    }
    for dk, dv in defaults:
        ordered.append((dk, caller_map.get(dk.lower(), dv)))

    for k, v in caller:
        kl = k.lower()
        if kl in default_keys or (kl == "aria-hidden" and not has_a11y_label):
            continue
        ordered.append((k, v))

    attr_str = " ".join(f'{k}="{html_lib.escape(str(v), quote=True)}"' for k, v in ordered)
    layers: list[str] = []
    if frame and frame != "none":
        layers.append(_render_frame_primitives(frame))
    if variant == "duotone":
        explicit_tones = [str(p) for p in (spec.get("tone_paths") or []) if str(p).strip()]
        tone_paths = explicit_tones or _closed_subpaths([str(p) for p in spec["paths"]])
        if tone_paths:
            for tp in tone_paths:
                layers.append(
                    f'<path d="{html_lib.escape(tp, quote=True)}" fill="currentColor" fill-opacity="0.16" stroke="none"/>'
                )
        elif not frame or frame == "none":
            layers.append('<circle cx="12" cy="12" r="8.2" fill="currentColor" fill-opacity="0.13" stroke="none"/>')
    layers.extend(
        f'<path d="{html_lib.escape(p, quote=True)}" fill="none" stroke="currentColor"/>'
        if variant == "duotone"
        else f'<path d="{html_lib.escape(p, quote=True)}"/>'
        for p in spec["paths"]
    )
    return f"<svg {attr_str}>{''.join(layers)}</svg>"


def expand_data_icons(html_text: str) -> str:
    """Deterministically expand empty `<svg data-icon="..."></svg>` / `<svg data-icon="..." />` tags."""
    if not html_text or "data-icon" not in html_text.lower():
        return html_text

    def _repl(match: re.Match[str]) -> str:
        attrs = _parse_tag_attrs(match.group(1))
        icon_name = next((v for k, v in attrs if k.lower() == "data-icon"), "")
        return render_icon_svg(icon_name, extra_attrs=attrs)

    return _DATA_ICON_SVG_RE.sub(_repl, html_text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect or render monochrome/duotone 24x24 presentation icons.")
    parser.add_argument("--list", action="store_true", help="List all 96 icon names by category")
    parser.add_argument("--render", type=str, default=None, help="Render one icon SVG snippet by name")
    parser.add_argument("--variant", choices=("mono", "duotone"), default="mono", help="Icon rendering variant")
    parser.add_argument("--frame", choices=("none", "halo", "tile", "reticle"), default="none", help="Optional geometric frame")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)
    cat = load_icon_catalog()
    if args.render:
        extra: list[tuple[str, str]] = []
        if args.variant == "duotone":
            extra.append(("data-icon-variant", "duotone"))
        if args.frame != "none":
            extra.append(("data-icon-frame", args.frame))
        svg = render_icon_svg(args.render, extra_attrs=extra or None)
        print(json.dumps({"icon": args.render, "svg": svg}) if args.json else svg)
        return 0
    by_cat: dict[str, list[str]] = {}
    for name, spec in sorted(cat["icons"].items()):
        by_cat.setdefault(spec["category"], []).append(name)
    if args.json:
        print(json.dumps({"count": len(cat["icons"]), "categories": by_cat}, indent=2))
    else:
        print(f"otto-slide icon catalog ({len(cat['icons'])} icons):")
        for c, names in sorted(by_cat.items()):
            print(f"  {c} ({len(names)}): {', '.join(names)}")
    return 0


if __name__ == "__main__":
    import _runtime_utils as ru
    ru.configure_utf8_stdio()
    raise SystemExit(main())
