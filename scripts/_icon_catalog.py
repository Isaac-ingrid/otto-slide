#!/usr/bin/env python3
"""Zero-dependency 64-icon monochrome `currentColor` catalog & build-time `data-icon` expander."""
from __future__ import annotations

import argparse
from functools import lru_cache
import html as html_lib
import json
from pathlib import Path
import re
from typing import Any

_CATALOG_PATH = Path(__file__).resolve().parent.parent / "assets" / "icons" / "catalog.json"
_ATTR_RE = re.compile(r'([a-zA-Z0-9_:-]+)\s*(?:=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s"\'=<>`]+)))?')
_DATA_ICON_SVG_RE = re.compile(
    r"<svg\b([^>]*\bdata-icon\s*=\s*(?:\"[^\"]+\"|'[^']+')[^>]*)(?:/>|>\s*</svg>)",
    re.IGNORECASE | re.DOTALL,
)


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

    sw = caller_map.get("data-icon-stroke") or caller_map.get("stroke-width") or str(spec.get("stroke_width", 1.75))
    has_a11y_label = any(k in caller_map for k in ("aria-label", "aria-labelledby")) or caller_map.get("role") == "img"

    ordered: list[tuple[str, str]] = [("data-icon", canonical)]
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
    default_keys = {k.lower() for k, _ in defaults} | {"data-icon", "data-icon-stroke"}
    for dk, dv in defaults:
        ordered.append((dk, caller_map.get(dk.lower(), dv)))

    for k, v in caller:
        kl = k.lower()
        if kl in default_keys or (kl == "aria-hidden" and not has_a11y_label):
            continue
        ordered.append((k, v))

    attr_str = " ".join(f'{k}="{html_lib.escape(str(v), quote=True)}"' for k, v in ordered)
    children = "".join(f'<path d="{html_lib.escape(p, quote=True)}"/>' for p in spec["paths"])
    return f"<svg {attr_str}>{children}</svg>"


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
    parser = argparse.ArgumentParser(description="Inspect or render monochrome 24x24 presentation icons.")
    parser.add_argument("--list", action="store_true", help="List all 64 icon names by category")
    parser.add_argument("--render", type=str, default=None, help="Render one icon SVG snippet by name")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)
    cat = load_icon_catalog()
    if args.render:
        svg = render_icon_svg(args.render)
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
    raise SystemExit(main())
