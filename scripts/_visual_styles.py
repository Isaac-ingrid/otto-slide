"""Opt-in visual styles and per-slide ambient background eligibility for 16:9 HTML & PPTX."""
from __future__ import annotations

import html as html_lib
import json
from pathlib import Path
import re
from typing import Any

from _deck_css import extract_solid_hex as _extract_solid_hex

_ROOT = Path(__file__).resolve().parents[1] / 'assets' / 'visual-styles'
_ROLES = {'cover', 'diagram', 'reading'}
_AMBIENT_MODES = frozenset({'none', 'webgl-silk'})
_STYLE_PLATE_URL_RE = re.compile(
    r'^(?:\./)?media/otto-styles/[a-z0-9-]+/(?:cover|diagram|reading)\.png$',
    re.IGNORECASE,
)


def is_otto_style_plate_url(raw_url: str | None) -> bool:
    """Return True if `raw_url` points to a built-in `media/otto-styles/<style>/<role>.png` plate."""
    if not raw_url:
        return False
    clean = str(raw_url).strip().replace('\\', '/').split('?', 1)[0].split('#', 1)[0]
    return bool(_STYLE_PLATE_URL_RE.match(clean))


def resolve_ambient_config(
    theme_cfg: dict[str, Any],
    default_bg_hex: str,
    default_polarity: str,
    default_accent: str,
    root_tokens: dict[str, Any],
) -> tuple[str, str, list[str]]:
    """Validate opt-in `ambient` mode; return `(effective_mode, body_attrs, warnings)`."""
    raw = str(theme_cfg.get('ambient') or 'none').strip().lower()
    if raw not in _AMBIENT_MODES:
        raise ValueError(f"Unknown ambient {raw!r}; choose {', '.join(sorted(_AMBIENT_MODES))}")
    if raw == 'none':
        return 'none', '', []
    if default_polarity != 'dark':
        return 'none', '', [
            "ambient='webgl-silk' is reserved for dark-field decks and was safely downgraded to 'none' on light polarity."
        ]
    raw_stops = theme_cfg.get('silk_stops')
    acc1 = _extract_solid_hex(default_accent, '#FFA458')
    acc2 = _extract_solid_hex(str(root_tokens.get('--accent-2') or theme_cfg.get('accent_2') or acc1), acc1)
    if isinstance(raw_stops, list) and len(raw_stops) >= 3:
        c1, c2, c3 = (_extract_solid_hex(str(s), acc1) for s in raw_stops[:3])
    else:
        c1, c2, c3 = acc2, acc1, acc2
    pal_json = json.dumps({'bg': default_bg_hex, 'c1': c1, 'c2': c2, 'c3': c3}, separators=(',', ':'))
    vs_slug = str(theme_cfg.get('visual_style') or '').strip()
    vs_attr = f' data-visual-style="{html_lib.escape(vs_slug, quote=True)}"' if vs_slug else ''
    attrs = f' data-ambient="webgl-silk"{vs_attr} data-ambient-palette="{html_lib.escape(pal_json, quote=True)}"'
    return 'webgl-silk', attrs, []


def should_enable_slide_ambient(
    eff_ambient: str,
    *,
    slide: dict[str, Any],
    slide_polarity: str,
    slide_bg_image: str,
    is_inv: bool,
) -> bool:
    """Decide per-slide ambient eligibility without overriding light or explicit custom backgrounds."""
    if eff_ambient != 'webgl-silk' or slide_polarity != 'dark':
        return False
    raw_override = slide.get('ambient')
    if raw_override is False:
        return False
    sl_amb = str(raw_override or '').strip().lower()
    if sl_amb in ('none', 'off', 'false'):
        return False
    if sl_amb == 'webgl-silk':
        return True
    if is_inv:
        return False
    if slide.get('bg') is not None and str(slide.get('bg')).strip() != '':
        return False
    if 'bg_image' in slide and slide['bg_image'] is not None and str(slide['bg_image']).strip() == '':
        return False
    if slide_bg_image and not is_otto_style_plate_url(slide_bg_image):
        return False
    return True


def resolve_style(
    theme: dict[str, Any], slides: list[dict[str, Any]], canvas: tuple[int, int],
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, bytes]]:
    """Return derived inputs and local media to materialize beside the HTML output."""
    name = theme.get('visual_style')
    if name is None:
        return theme, slides, {}
    catalog = json.loads((_ROOT / 'catalog.json').read_text(encoding='utf-8'))
    if not isinstance(name, str) or name not in catalog:
        raise ValueError(f'Unknown visual_style {name!r}; choose {", ".join(catalog)}')
    w, h = canvas
    if w * 9 != h * 16:
        raise ValueError('visual_style background plates require a 16:9 canvas')
    styled_theme = {**catalog[name]['theme'], **theme}
    if catalog[name].get('motif') and 'motif' not in styled_theme:
        styled_theme['motif'] = catalog[name]['motif']
    if catalog[name].get('silk_stops') and 'silk_stops' not in styled_theme:
        styled_theme['silk_stops'] = catalog[name]['silk_stops']
    acc2 = str(styled_theme.get('accent_2') or styled_theme.get('accent') or '').strip()
    if acc2:
        toks = dict(styled_theme.get('tokens') or {}) if isinstance(styled_theme.get('tokens'), dict) else {}
        toks.setdefault('--accent-2', acc2)
        styled_theme['tokens'] = toks
    styled_theme['global_css'] = (_ROOT / 'components.css').read_text(encoding='utf-8') + '\n' + str(theme.get('global_css') or '')
    derived, assets = [], {}
    first = min(range(len(slides)), key=lambda i: int(slides[i].get('slide_number') or i + 1), default=-1)
    for i, slide in enumerate(slides):
        props = dict(slide)
        role = props.get('visual_role', 'cover' if i == first else 'reading')
        if not isinstance(role, str) or role not in _ROLES:
            raise ValueError(f'Invalid visual_role {role!r} on slide {i + 1}; choose cover, diagram, or reading')
        props['visual_role'] = role
        if props.get('bg_image') is None and not any(props.get(k) for k in ('bg', 'variant')) and not theme.get('bg_image'):
            rel = f'media/otto-styles/{name}/{role}.png'
            if rel not in assets:
                assets[rel] = (_ROOT / name / f'{role}.png').read_bytes()
            props['bg_image'] = rel
        derived.append(props)
    return styled_theme, derived, assets


def publish_style_assets(root: Path, assets: dict[str, bytes]) -> None:
    """Copy only selected plates; never overwrite a conflicting user file."""
    missing = []
    for rel, data in assets.items():
        path = root / rel
        if not path.resolve().is_relative_to(root):
            raise ValueError(f'Visual style asset path escapes the output directory: {path}')
        if path.exists():
            if not path.is_file() or path.read_bytes() != data:
                raise ValueError(f'Visual style asset conflicts with an existing file: {path}')
        else:
            missing.append((path, data))
    for path, data in missing:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write(data)
