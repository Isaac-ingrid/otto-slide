"""Opt-in visual styles and per-slide ambient background eligibility for 16:9 HTML & PPTX."""
from __future__ import annotations

import html as html_lib
import json
import math
from pathlib import Path
from _asset_root import ASSETS
import re
from typing import Any

import _color_oklch as okc
from _style_composition import compose_fragment
from _deck_css import (
    _split_css_top_level,
    extract_solid_hex as _extract_solid_hex,
    inspect_slide_root_css,
    iter_screen_css_rules,
    resolve_css_vars,
    try_extract_css_hex,
)

_ROOT = ASSETS / 'visual-styles'
_ROLES = {'cover', 'diagram', 'reading'}
_AMBIENT_MODES = frozenset({'none', 'webgl-silk'})
_POINTER_GLOW_OFF = frozenset({'', 'none', 'off', 'false'})
_POINTER_GLOW_ON = frozenset({'on', 'true', 'subtle', 'compact'})
_POINTER_GLOW_DEFAULT_RADIUS = 185
_POINTER_GLOW_MIN_RADIUS = 80
_POINTER_GLOW_MAX_RADIUS = 280
_STYLE_PLATE_URL_RE = re.compile(
    r'^(?:\./)?media/otto-styles/[a-z0-9-]+/(?:cover|diagram|reading|hero)\.png$',
    re.IGNORECASE,
)


def _calibrate_pointer_glow_rgbs(acc1_hex: str, acc2_hex: str | None) -> tuple[str, str]:
    """Derive chroma-pure OKLCH `(core_rgb, halo_rgb)` so neutral/gray `accent_2` never creates a muddy ring on black."""
    l1, c1, h1 = okc.hex_to_oklch(acc1_hex)
    if c1 < 0.035:
        core_hex = okc.oklch_to_gamut_hex(max(0.74, min(0.86, l1)), 0.0, h1)
        halo_hex = okc.oklch_to_gamut_hex(0.56, 0.0, h1)
    else:
        core_hex = okc.oklch_to_gamut_hex(max(0.55, min(0.74, l1)), max(c1 * 1.25, 0.20), h1)
        halo_hex = ""
        if acc2_hex:
            l2, c2, h2 = okc.hex_to_oklch(acc2_hex)
            dh = abs(math.degrees((h2 - h1 + math.pi) % (2.0 * math.pi) - math.pi))
            if c2 >= 0.09 and dh <= 115.0:
                halo_hex = okc.oklch_to_gamut_hex(min(0.56, max(0.42, l2 - 0.08)), max(c2 * 1.15, 0.17), h2)
        if not halo_hex:
            halo_hex = okc.oklch_to_gamut_hex(0.46, max(c1 * 1.30, 0.22), h1)
    rgb1 = ','.join(str(c) for c in okc.hex_to_rgb(core_hex))
    rgb2 = ','.join(str(c) for c in okc.hex_to_rgb(halo_hex))
    return rgb1, rgb2


def resolve_pointer_glow_config(
    theme_cfg: dict[str, Any],
    default_accent: str,
    root_tokens: dict[str, Any],
) -> tuple[bool, int, str]:
    """Validate opt-in compact `pointer_glow` toggle; return `(enabled, radius_px, body_attrs)`."""
    raw = theme_cfg.get('pointer_glow')
    radius = _POINTER_GLOW_DEFAULT_RADIUS
    color_override: str | None = None
    enabled = False
    if raw is None or raw is False:
        enabled = False
    elif raw is True:
        enabled = True
    elif isinstance(raw, str):
        tok = raw.strip().lower()
        if tok in _POINTER_GLOW_OFF:
            enabled = False
        elif tok in _POINTER_GLOW_ON:
            enabled = True
        else:
            raise ValueError(
                f"Unknown pointer_glow {raw!r}; choose false/none, true/subtle/compact, or {{'enabled': true, 'radius': 80..280}}"
            )
    elif isinstance(raw, dict):
        en_raw = raw.get('enabled', True)
        if not isinstance(en_raw, bool):
            raise ValueError(f"Invalid pointer_glow.enabled {en_raw!r}; expected boolean")
        enabled = en_raw
        if 'radius' in raw and raw['radius'] is not None:
            r_raw = raw['radius']
            if isinstance(r_raw, bool) or not isinstance(r_raw, (int, float)):
                raise ValueError(f"Invalid pointer_glow.radius {r_raw!r}; expected number in {_POINTER_GLOW_MIN_RADIUS}..{_POINTER_GLOW_MAX_RADIUS}")
            radius = max(_POINTER_GLOW_MIN_RADIUS, min(_POINTER_GLOW_MAX_RADIUS, int(round(float(r_raw)))))
        if 'color' in raw and raw['color'] is not None:
            c_raw = raw['color']
            if not isinstance(c_raw, str) or not c_raw.strip():
                raise ValueError(f"Invalid pointer_glow.color {c_raw!r}; expected CSS color hex")
            try:
                color_override = okc.normalize_css_color_hex(c_raw)
            except ValueError as exc:
                raise ValueError(f"Invalid pointer_glow.color {c_raw!r}: {exc}") from None
    else:
        raise ValueError(
            f"Invalid pointer_glow {raw!r}; expected boolean, string ('none'|'subtle'|'compact'), or dict"
        )
    if not enabled:
        return False, radius, ''
    if color_override:
        acc1 = color_override
        acc2: str | None = None
    else:
        acc1 = _extract_solid_hex(default_accent, '#FFA458')
        raw_acc2 = str(root_tokens.get('--accent-2') or theme_cfg.get('accent_2') or '').strip()
        acc2 = _extract_solid_hex(raw_acc2, acc1) if raw_acc2 else None
    rgb1, rgb2 = _calibrate_pointer_glow_rgbs(acc1, acc2)
    attrs = (
        f' data-pointer-glow="on" data-pointer-glow-radius="{radius}"'
        f' data-pointer-glow-rgb="{rgb1}" data-pointer-glow-rgb2="{rgb2}"'
    )
    return True, radius, attrs


_BUSINESS_PLATE = re.compile(r"media/otto-business/(consult|keynote|blue|linen|finance)\.png")


def is_otto_style_plate_url(raw_url: str | None) -> bool:
    """Return True if `raw_url` points to a built-in `media/otto-styles/<style>/<role>.png` plate."""
    if not raw_url:
        return False
    clean = str(raw_url).strip().replace('\\', '/').split('?', 1)[0].split('#', 1)[0]
    return bool(_STYLE_PLATE_URL_RE.match(clean) or _BUSINESS_PLATE.fullmatch(clean))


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
    has_css_root_bg: bool = False,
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
    if is_inv or has_css_root_bg:
        return False
    if slide.get('bg') is not None and str(slide.get('bg')).strip() != '':
        return False
    if 'bg_image' in slide and slide['bg_image'] is not None and str(slide['bg_image']).strip() == '':
        return False
    if slide_bg_image and not is_otto_style_plate_url(slide_bg_image):
        return False
    return True


def _tough_bg(bg_hex: str, surf_hex: str, polarity: str) -> str:
    lum_bg, lum_sf = okc.relative_luminance(bg_hex), okc.relative_luminance(surf_hex)
    if polarity == 'light':
        return bg_hex if lum_bg < lum_sf else surf_hex
    return bg_hex if lum_bg > lum_sf else surf_hex


def _safe_calibrate(raw: str, bg_hex: str, fallback: str, *, min_ratio: float) -> str:
    norm = okc.normalize_css_color_hex(raw, bg_hex=bg_hex, fallback=fallback)
    return okc.calibrate_brand_accent_oklch(norm, bg_hex, fallback, min_ratio=min_ratio)[0]


def _derive_surface_for_polarity(s_ink: str, slide_bg_hex: str, slide_polarity: str) -> str:
    if slide_polarity == 'light':
        return okc.blend_hex(s_ink, slide_bg_hex, 0.04) if okc.relative_luminance(slide_bg_hex) > 0.92 else '#ffffff'
    return okc.blend_hex(s_ink, slide_bg_hex, 0.07)


def build_slide_token_overrides(
    slide: dict[str, Any],
    *,
    is_inv: bool,
    inv_theme: dict[str, Any] | None,
    slide_bg: str,
    slide_bg_hex: str,
    slide_polarity: str,
    default_bg_hex: str,
    default_polarity: str,
    default_ink: str,
    default_ink_muted: str,
    default_accent: str,
    default_surface: str,
    default_border: str,
    root_tokens: dict[str, Any],
) -> dict[str, str]:
    """Derive WCAG-safe per-slide CSS token overrides when polarity flips or custom bg/colors apply."""
    explicit_keys = {k for k in ('ink', 'ink_muted', 'accent', 'accent_2', 'surface', 'border', 'tokens') if slide.get(k) is not None}
    out_vars: dict[str, str] = {}
    fb_ink = '#101828' if slide_polarity == 'light' else '#f4f7fb'
    fb_acc = '#1d4ed8' if slide_polarity == 'light' else '#7aa2f7'

    if is_inv and inv_theme is not None:
        out_vars = {
            '--bg': slide_bg, '--ink': inv_theme['ink'], '--ink-muted': inv_theme['ink_muted'],
            '--accent': inv_theme['accent'], '--surface': inv_theme['surface'], '--border': inv_theme['border'],
            **inv_theme.get('tokens', {}),
        }
        inv_base_hex = _extract_solid_hex(str(inv_theme.get('bg') or slide_bg_hex), slide_bg_hex)
        inv_pol = str(inv_theme.get('polarity') or '').strip().lower()
        if slide_bg_hex.lower() != inv_base_hex.lower():
            s_ink = _safe_calibrate(out_vars['--ink'], slide_bg_hex, fb_ink, min_ratio=9.0)
            s_mut = _safe_calibrate(out_vars['--ink-muted'], slide_bg_hex, s_ink, min_ratio=4.68)
            if inv_pol and slide_polarity != inv_pol:
                s_surf = _derive_surface_for_polarity(s_ink, slide_bg_hex, slide_polarity)
                ir, ig, ib = okc.hex_to_rgb(s_ink)
                s_brd = f'rgba({ir}, {ig}, {ib}, 0.18)'
                out_vars.update({
                    '--surface': s_surf, '--border': s_brd, '--well-card': s_surf,
                    '--well-rule': s_brd, '--well-on-accent': '#14191f' if slide_polarity == 'dark' else '#ffffff',
                })
            surf_hex = okc.normalize_css_color_hex(out_vars['--surface'], bg_hex=slide_bg_hex, fallback=slide_bg_hex)
            tough = _tough_bg(slide_bg_hex, surf_hex, slide_polarity)
            s_acc = _safe_calibrate(out_vars['--accent'], tough, fb_acc, min_ratio=4.68)
            out_vars.update({'--ink': s_ink, '--ink-muted': s_mut, '--accent': s_acc, '--paper': slide_bg_hex, '--well-ink': s_ink, '--well-muted': s_mut, '--well-accent': s_acc})
            out_vars.update(okc.derive_semantic_tokens(slide_bg_hex, out_vars['--surface'], s_ink, s_acc, slide_polarity))
        if '--accent-2' in root_tokens and '--accent-2' not in out_vars:
            surf_hex = okc.normalize_css_color_hex(out_vars['--surface'], bg_hex=slide_bg_hex, fallback=slide_bg_hex)
            tough = _tough_bg(slide_bg_hex, surf_hex, slide_polarity)
            out_vars['--accent-2'] = _safe_calibrate(str(root_tokens['--accent-2']), tough, out_vars['--accent'], min_ratio=4.68)
    elif slide_polarity != default_polarity:
        seed_ink = inv_theme['ink'] if (inv_theme and inv_theme.get('polarity') == slide_polarity) else default_bg_hex
        min_ink_r = 12.0 if slide_bg_hex.upper() in ('#FFFFFF', '#000000') else 9.0
        s_ink = _safe_calibrate(seed_ink, slide_bg_hex, fb_ink, min_ratio=min_ink_r)
        s_mut = _safe_calibrate(okc.blend_hex(s_ink, slide_bg_hex, 0.72), slide_bg_hex, s_ink, min_ratio=4.68)
        s_surf = _derive_surface_for_polarity(s_ink, slide_bg_hex, slide_polarity)
        surf_hex = okc.normalize_css_color_hex(s_surf, bg_hex=slide_bg_hex, fallback=slide_bg_hex)
        tough = _tough_bg(slide_bg_hex, surf_hex, slide_polarity)
        s_acc = _safe_calibrate(default_accent, tough, fb_acc, min_ratio=4.68)
        ir, ig, ib = okc.hex_to_rgb(s_ink)
        s_brd = f'rgba({ir}, {ig}, {ib}, 0.18)'
        out_vars = {
            '--bg': slide_bg, '--ink': s_ink, '--ink-muted': s_mut, '--accent': s_acc, '--surface': s_surf, '--border': s_brd,
            '--paper': slide_bg_hex, '--well-card': s_surf, '--well-ink': s_ink, '--well-muted': s_mut,
            '--well-accent': s_acc, '--well-on-accent': '#14191f' if slide_polarity == 'dark' else '#ffffff', '--well-rule': s_brd,
            **okc.derive_semantic_tokens(slide_bg_hex, s_surf, s_ink, s_acc, slide_polarity),
        }
        if '--accent-2' in root_tokens:
            out_vars['--accent-2'] = _safe_calibrate(str(root_tokens['--accent-2']), tough, s_acc, min_ratio=4.68)
    elif slide_bg_hex.lower() != default_bg_hex.lower() or explicit_keys:
        out_vars['--bg'] = slide_bg
        ink_c = okc.normalize_css_color_hex(default_ink, bg_hex=slide_bg_hex, fallback=fb_ink)
        if okc.contrast_ratio(ink_c, slide_bg_hex) < 4.5:
            ink_c = _safe_calibrate(ink_c, slide_bg_hex, fb_ink, min_ratio=7.0)
            out_vars['--ink'] = ink_c
        mut_c = okc.normalize_css_color_hex(default_ink_muted, bg_hex=slide_bg_hex, fallback=ink_c)
        if okc.contrast_ratio(mut_c, slide_bg_hex) < 4.5:
            out_vars['--ink-muted'] = _safe_calibrate(mut_c, slide_bg_hex, ink_c, min_ratio=4.68)
        surf_c = okc.normalize_css_color_hex(default_surface, bg_hex=slide_bg_hex, fallback=slide_bg_hex)
        tough = _tough_bg(slide_bg_hex, surf_c, slide_polarity)
        acc_c = okc.normalize_css_color_hex(default_accent, bg_hex=slide_bg_hex, fallback=fb_acc)
        if okc.contrast_ratio(acc_c, slide_bg_hex) < 3.0:
            acc_c = _safe_calibrate(acc_c, tough, fb_acc, min_ratio=4.68)
            out_vars['--accent'] = acc_c
        if '--accent-2' in root_tokens:
            a2_c = okc.normalize_css_color_hex(str(root_tokens['--accent-2']), bg_hex=slide_bg_hex, fallback=acc_c)
            if okc.contrast_ratio(a2_c, slide_bg_hex) < 4.5 or okc.contrast_ratio(a2_c, surf_c) < 4.5:
                out_vars['--accent-2'] = _safe_calibrate(a2_c, tough, acc_c, min_ratio=4.68)
        if slide_bg_hex.lower() != default_bg_hex.lower():
            sem = okc.derive_semantic_tokens(slide_bg_hex, default_surface, ink_c, acc_c, slide_polarity)
            for st_k in ('--status-ok', '--status-warn', '--status-danger', '--status-info'):
                cur_st = str(root_tokens.get(st_k) or '')
                if cur_st and okc.parse_css_color_rgba(cur_st)[0] == 'color' and okc.contrast_ratio(okc.normalize_css_color_hex(cur_st, bg_hex=slide_bg_hex), slide_bg_hex) < 4.5:
                    out_vars[st_k] = sem[st_k]

    for meta_k, css_k in (('ink', '--ink'), ('ink_muted', '--ink-muted'), ('accent', '--accent'), ('accent_2', '--accent-2'), ('surface', '--surface'), ('border', '--border')):
        if slide.get(meta_k) is not None and str(slide[meta_k]).strip():
            out_vars[css_k] = str(slide[meta_k]).strip()
    if isinstance(slide.get('tokens'), dict):
        for k, v in slide['tokens'].items():
            if ks := str(k).strip():
                out_vars[ks if ks.startswith('--') else f'--{ks}'] = str(v).strip()
    return out_vars


def summarize_ambient_bake(
    slides: list[dict[str, Any]],
    *,
    requested: bool,
    dom_mode: str | None,
    source_slide_by_frame: dict[int, int] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Build per-frame/per-source-slide bake report and warnings when requested baking degrades."""
    eligible = [sl for sl in slides if sl.get('ambient_slide') == 'webgl-silk']
    baked_frames: list[int] = []
    fallback_frames: list[dict[str, Any]] = []
    for sl in eligible:
        f_num = int(sl['slide_number'])
        src_num = int((source_slide_by_frame or {}).get(f_num, f_num))
        if sl.get('_baked_bg_bytes'):
            baked_frames.append(f_num)
        elif requested:
            why = str(sl.pop('_bake_fallback_reason', '') or ('dom_browser_unavailable' if not dom_mode else 'webgl_capture_empty_or_unavailable'))
            fallback_frames.append({'frame': f_num, 'source_slide': src_num, 'reason': why})
        else:
            sl.pop('_bake_fallback_reason', None)

    warnings: list[str] = []
    if requested and eligible and fallback_frames:
        if not baked_frames:
            reasons = sorted({item['reason'] for item in fallback_frames})
            src_list = sorted({item['source_slide'] for item in fallback_frames})
            warnings.append(
                f"--bake-ambient-bg requested, but live WebGL background capture failed across all {len(eligible)} eligible frame(s) "
                f"(source slides {src_list}; reason={','.join(reasons)}); kept static background plates."
            )
        else:
            by_src: dict[int, list[dict[str, Any]]] = {}
            for item in fallback_frames:
                by_src.setdefault(item['source_slide'], []).append(item)
            for src_num, items in sorted(by_src.items()):
                f_nums = [it['frame'] for it in items]
                why = items[0]['reason']
                warnings.append(
                    f"ambient-bake-degraded: source slide {src_num} (frame(s) {f_nums}) fell back to static background ({why})."
                )

    summary = {
        'requested': bool(requested),
        'eligible_frames': len(eligible),
        'baked_count': len(baked_frames),
        'baked_frames': baked_frames,
        'fallback_count': len(fallback_frames),
        'fallback_frames': fallback_frames,
    }
    return summary, warnings


def style_components() -> str:
    return "\n".join((_ROOT / file).read_text(encoding="utf-8") for file in ("components.css", "compositions.css", "charts.css"))


def resolve_style(
    theme: dict[str, Any], slides: list[dict[str, Any]], canvas: tuple[int, int],
) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, bytes]]:
    """Return derived inputs and local media to materialize beside the HTML output."""
    name = theme.get('visual_style')
    if name is None:
        assets = {}
        for slide in slides:
            match = _BUSINESS_PLATE.fullmatch(str(slide.get("bg_image","")))
            if match and match[0] not in assets:
                assets[match[0]] = (ASSETS/"annual"/"plates"/(match[1]+".png")).read_bytes()
            hero = re.fullmatch(r"media/otto-styles/([a-z0-9-]+)/hero\.png",str(slide.get("bg_image","")))
            if hero and hero[0] not in assets:
                assets[hero[0]] = (_ROOT/hero[1]/"hero.png").read_bytes()
        return theme, slides, assets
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
    styled_theme['global_css'] = style_components() + '\n' + str(theme.get('global_css') or '')
    derived, assets = [], {}
    first = min(range(len(slides)), key=lambda i: int(slides[i].get('slide_number') or i + 1), default=-1)
    for i, slide in enumerate(slides):
        props = dict(slide)
        if isinstance(props.get("html"), str):
            props["html"] = compose_fragment(props["html"], name)
        role = props.get('visual_role', 'cover' if i == first else 'reading')
        if not isinstance(role, str) or role not in _ROLES:
            raise ValueError(f'Invalid visual_role {role!r} on slide {i + 1}; choose cover, diagram, or reading')
        props['visual_role'] = role
        root_css = inspect_slide_root_css(props.get('css'))
        has_css_bg = any(k in root_css for k in ('background', 'background-color', 'background-image'))
        if props.get('bg_image') == f'media/otto-styles/{name}/hero.png':
            rel = props['bg_image']
            if rel not in assets:
                assets[rel] = (_ROOT / name / 'hero.png').read_bytes()
        if props.get('bg_image') is None and not has_css_bg and not any(props.get(k) for k in ('bg', 'variant')) and not theme.get('bg_image'):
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


def audit_deck_token_contrast(
    html_text: str,
    *,
    slides_stats: list[dict[str, Any]] | None = None,
    style_blocks: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    """Audit `:root` and per-slide CSS custom property contrast across all CSS color syntaxes."""
    errors: list[str] = []
    warnings: list[str] = []
    raw_css = (
        '\n'.join(style_blocks)
        if style_blocks is not None
        else '\n'.join(re.findall(r'<style\b[^>]*>(.*?)</style>', html_text, re.I | re.S))
    )
    if not raw_css and ':root' in html_text:
        raw_css = html_text
    if not raw_css:
        return errors, warnings

    root_toks: dict[str, str] = {}
    slide_toks: dict[str, dict[str, str]] = {}
    for prelude, body in iter_screen_css_rules(raw_css):
        decls: dict[str, str] = {}
        for d in _split_css_top_level(body, ';'):
            if ':' not in d:
                continue
            k, v = d.split(':', 1)
            kl = k.strip().lower()
            if kl.startswith('--'):
                decls[kl] = re.sub(r'\s*!important\s*$', '', v.strip(), flags=re.I).strip()
        if not decls:
            continue
        for sel in (s.strip() for s in _split_css_top_level(prelude, ',') if s.strip()):
            if sel == ':root':
                root_toks.update(decls)
            elif m_sr := re.fullmatch(r'(?:section)?\.slide\[data-slide="(\d+)"\]', sel, re.I):
                slide_toks.setdefault(m_sr.group(1), {}).update(decls)

    def _resolve_bg_tok(tmap: dict[str, str], raw_hint: str = '', fallback_bg: str = '#FFFFFF') -> str | None:
        for cand in (raw_hint, tmap.get('--bg', ''), tmap.get('--paper', '')):
            if not cand:
                continue
            exp = resolve_css_vars(cand, tmap).strip()
            if hx := try_extract_css_hex(exp, bg_hex=fallback_bg):
                return hx
        return None

    root_bg = _resolve_bg_tok(root_toks)

    def _resolve_tok(tmap: dict[str, str], keys: tuple[str, ...], bg_hex: str, *, opaque_only: bool = False) -> tuple[str, str | None]:
        for key in keys:
            raw_val = tmap.get(key, '')
            if not raw_val:
                continue
            val = resolve_css_vars(raw_val, tmap).strip()
            if not val:
                continue
            kind, rgba = okc.parse_css_color_rgba(val, allow_embedded_hex=False)
            if kind == 'color' and rgba is not None:
                if opaque_only and rgba[3] < 0.999:
                    return val, None
                return val, okc.normalize_css_color_hex(val, bg_hex=bg_hex, allow_embedded_hex=False)
        return '', None

    def _check_map(tmap: dict[str, str], bg_hex: str, *, slide_id: str | None) -> None:
        pfx = f'slide {slide_id}: ' if slide_id else ''
        bg_lbl = 'slide data-bg' if slide_id else '--bg'
        ink_r, ink_h = _resolve_tok(tmap, ('--ink', '--well-ink'), bg_hex)
        if ink_h and (cr := okc.contrast_ratio(ink_h, bg_hex)) < 4.5:
            errors.append(f'{pfx}WCAG contrast failure: --ink ({ink_r}) on {bg_lbl} ({bg_hex}) is {cr:.2f}:1 (< 4.5:1)')
        mut_r, mut_h = _resolve_tok(tmap, ('--ink-muted', '--well-muted'), bg_hex)
        if mut_h:
            cr = okc.contrast_ratio(mut_h, bg_hex)
            if cr < 3.5:
                errors.append(f'{pfx}WCAG contrast failure: --ink-muted ({mut_r}) on {bg_lbl} ({bg_hex}) is {cr:.2f}:1 (< 3.5:1)')
            elif cr < 4.5:
                warnings.append(f'{pfx}low muted contrast: --ink-muted ({mut_r}) on {bg_lbl} ({bg_hex}) is {cr:.2f}:1 (< 4.5:1)')
        acc_r, acc_h = _resolve_tok(tmap, ('--accent', '--well-accent'), bg_hex)
        if acc_h and (cr := okc.contrast_ratio(acc_h, bg_hex)) < 3.0:
            errors.append(f'{pfx}WCAG contrast failure: --accent ({acc_r}) on {bg_lbl} ({bg_hex}) is {cr:.2f}:1 (< 3.0:1)')
        a2_r, a2_h = _resolve_tok(tmap, ('--accent-2',), bg_hex)
        if a2_h:
            if (cr2 := okc.contrast_ratio(a2_h, bg_hex)) < 4.5:
                errors.append(f'{pfx}WCAG contrast failure: --accent-2 ({a2_r}) on {bg_lbl} ({bg_hex}) is {cr2:.2f}:1 (< 4.5:1)')
            sf_r, sf_h = _resolve_tok(tmap, ('--surface',), bg_hex, opaque_only=True)
            if sf_h and (crs := okc.contrast_ratio(a2_h, sf_h)) < 4.5:
                errors.append(f'{pfx}WCAG contrast failure: --accent-2 ({a2_r}) on --surface ({sf_r}) is {crs:.2f}:1 (< 4.5:1)')
        for st_k in ('--status-ok', '--status-warn', '--status-danger', '--status-info'):
            st_r, st_h = _resolve_tok(tmap, (st_k,), bg_hex)
            if st_h and (crs := okc.contrast_ratio(st_h, bg_hex)) < 4.5:
                errors.append(f'{pfx}WCAG contrast failure: {st_k} ({st_r}) on {bg_lbl} ({bg_hex}) is {crs:.2f}:1 (< 4.5:1)')

    if root_bg:
        _check_map(root_toks, root_bg, slide_id=None)

    if slides_stats is not None:
        entries = [(str(s['slide']), str(s.get('data_bg') or '')) for s in slides_stats]
    else:
        clean_html = re.sub(r'<(template|noscript)\b[^>]*>.*?</\1>', '', html_text, flags=re.I | re.S)
        entries = [
            (m_sn.group(1), m_bg.group(1) if m_bg else '')
            for m_sec in re.finditer(r'<section\b([^>]*\bclass="[^"]*\bslide\b[^"]*"[^>]*)>', clean_html, re.I)
            if (m_sn := re.search(r'\bdata-slide="(\d+)"', m_sec.group(1)))
            for m_bg in (re.search(r'\bdata-bg="([^"]+)"', m_sec.group(1)),)
        ]

    for sn, raw_s_bg in entries:
        eff = {**root_toks, **slide_toks.get(sn, {})}
        s_bg = _resolve_bg_tok(eff, raw_hint=raw_s_bg, fallback_bg=root_bg or '#FFFFFF') or root_bg
        if s_bg and (sn in slide_toks or not root_bg or s_bg.lower() != root_bg.lower()):
            _check_map(eff, s_bg, slide_id=sn)
    return errors, warnings
