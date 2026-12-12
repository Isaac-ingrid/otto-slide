"""Opt-in visual styles for portable 16:9 HTML and native PPTX exports."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1] / 'assets' / 'visual-styles'
_ROLES = {'cover', 'diagram', 'reading'}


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
