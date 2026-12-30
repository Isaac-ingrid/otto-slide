#!/usr/bin/env python3
"""Deterministic Deck Shell Assembler for otto-slide (16:9, 3:4, 9:16, 1:1).

Pure Python 3.10+ standard library. Assembles compact per-slide HTML/JSON fragments
plus a theme configuration into a zero-dependency, offline-ready single-file HTML
presentation (`web/index.html`) using `assets/stage/stage.html.tmpl`, `_deck_css.py`,
and build-time `data-icon` inline expansion (`_icon_catalog.py`).
"""
from __future__ import annotations

import argparse
import base64
import html as html_lib
import json
import os
from pathlib import Path
from _asset_root import ASSETS
import re
import sys
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import _color_oklch as okc
from _layout_guards import _OuterSectionScanner
from _deck_css import (
    HEX_RE,
    RGB_RE,
    SPRING_FLOW,
    SPRING_GLIDE,
    SPRING_SNAP,
    _build_font_faces,
    extract_and_strip_notes as _extract_and_strip_notes,
    extract_css_bg_image_url,
    extract_solid_hex as _extract_solid_hex,
    extract_visible_html_text as _extract_visible_html_text,
    find_baked_reference_embeds,
    infer_polarity as _infer_polarity,
    inspect_slide_root_css,
    lint_deck_html,
    load_ambient_sections,
    load_pointer_glow_sections,
    load_stage_template,
    scope_slide_css,
    synthesize_spring_linear,
    try_extract_css_hex,
    type_scale_defaults as _type_scale_defaults,
)
from _icon_catalog import expand_data_icons
from _qr_svg import expand_data_qrs
import _runtime_utils as ru
import _story_deck as sdeck
from _visual_styles import (
    build_slide_token_overrides,
    publish_style_assets,
    resolve_ambient_config,
    resolve_pointer_glow_config,
    resolve_style,
    should_enable_slide_ambient,
)
import verify_contrast as vc

_STAGE_TMPL_PATH = ASSETS / "stage" / "stage.html.tmpl"
CANVAS_PRESETS: dict[str, tuple[int, int, str]] = {
    "16:9": (1920, 1080, "16:9"), "3:4": (1080, 1440, "3:4"),
    "9:16": (1080, 1920, "9:16"), "1:1": (1440, 1440, "1:1"),
    "1920x1080": (1920, 1080, "16:9"), "1080x1440": (1080, 1440, "3:4"),
    "1080x1920": (1080, 1920, "9:16"), "1440x1440": (1440, 1440, "1:1"),
}
_SLIDE_META_COMMENT_RE = re.compile(r"^\s*<!--\s*slide\s*:\s*(\{.*?\})\s*-->", re.I | re.S)
_STYLE_TAG_RE = re.compile(r"<style\b[^>]*>(.*?)</style>", re.I | re.S)
_CJK_CHAR_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_INVERSE_VARIANTS = frozenset({"inverse", "invert", "chapter"})


def resolve_canvas_dimensions(
    ratio: str | None = None, width: int | None = None, height: int | None = None, theme: dict[str, Any] | None = None,
) -> tuple[int, int, str]:
    theme_cfg = theme if isinstance(theme, dict) else {}
    w = width if width is not None else theme_cfg.get("width")
    h = height if height is not None else theme_cfg.get("height")
    canvas_obj = theme_cfg.get("canvas")
    if isinstance(canvas_obj, dict):
        w = w if w is not None else canvas_obj.get("width")
        h = h if h is not None else canvas_obj.get("height")
        if ratio is None and canvas_obj.get("ratio"):
            ratio = str(canvas_obj["ratio"])
    if w is not None and h is not None:
        cw, ch = int(w), int(h)
        if cw > 0 and ch > 0:
            preset = CANVAS_PRESETS.get(f"{cw}x{ch}")
            return (cw, ch, preset[2] if preset else f"{cw}:{ch}")
    raw_ratio = ratio or theme_cfg.get("ratio") or theme_cfg.get("aspect_ratio") or (canvas_obj if isinstance(canvas_obj, str) else None) or theme_cfg.get("size")
    if raw_ratio:
        token = str(raw_ratio).strip().lower().replace("×", "x").replace("/", ":")
        if token in CANVAS_PRESETS:
            return CANVAS_PRESETS[token]
        if m := re.fullmatch(r"(\d+)\s*x\s*(\d+)", token):
            cw, ch = int(m.group(1)), int(m.group(2))
            if cw > 0 and ch > 0:
                preset = CANVAS_PRESETS.get(f"{cw}x{ch}")
                return (cw, ch, preset[2] if preset else f"{cw}:{ch}")
        raise ValueError(f"Unsupported canvas ratio/size: {raw_ratio!r} (expected '16:9', '3:4', '9:16', '1:1', or 'WxH')")
    return (1920, 1080, "16:9")


def _escape_double_quoted_attr(val: str) -> str:
    return val.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;").replace(">", "&gt;")


def _escape_css_url(url: str) -> str:
    return url.strip().replace("\\", "\\\\").replace("'", "%27").replace('"', "%22")


def _build_header_html(header_cfg: dict[str, Any], slide_num: int, total_slides: int) -> str:
    logo_svg, logo_src = (header_cfg.get("logo_svg") or "").strip(), (header_cfg.get("logo_src") or "").strip()
    brand_name, logo_h = (header_cfg.get("brand_name") or "").strip(), int(header_cfg.get("logo_height") or 42)
    left_parts: list[str] = []
    if logo_svg:
        left_parts.append(f'<span class="brand-logo-svg" style="height:{logo_h}px;">{expand_data_icons(logo_svg)}</span>')
    elif logo_src:
        left_parts.append(f'<img class="brand-logo" src="{html_lib.escape(logo_src, quote=True)}" alt="{html_lib.escape(brand_name or "Logo", quote=True)}" style="height:{logo_h}px;" />')
    if brand_name:
        left_parts.append(f'<span class="brand-name">{html_lib.escape(brand_name)}</span>')
    right_html = f'<span class="page-num">{slide_num:02d} / {total_slides:02d}</span>' if bool(header_cfg.get("show_page_num", True)) else ""
    return f'        <header class="slide-header"><div class="brand-lockup">{"".join(left_parts)}</div>{right_html}</header>'


def _coerce_positive_slide_int(raw_val: Any, *, field_name: str, source_name: str) -> int:
    if isinstance(raw_val, bool):
        raise ValueError(f"{source_name}: invalid {field_name}={raw_val!r} (expected positive integer)")
    s = str(raw_val).strip()
    if not s or not re.fullmatch(r"\+?\d+", s) or int(s) <= 0:
        raise ValueError(f"{source_name}: invalid {field_name}={raw_val!r} (expected positive integer)")
    return int(s)


_SAMPLE_PHOTOS = {
    "otto-sample:dial": "silver_audio_controlle.jpg",
    "otto-sample:coast": "blue_hour_lighthouse_coastal.jpg",
    "otto-sample:clay": "artisan_ceramic_hands_wheel.jpg",
    "otto-sample:bowls": "bowls.png",
    "otto-sample:beach": "beach.png",
    "otto-sample:dawn": "dawn.png",
    "otto-sample:surf": "surf.png",
    "otto-sample:knurl": "knurl.png",
    "otto-sample:desk": "desk.png",
    "otto-sample:glaze": "glaze.png",
    "otto-sample:dusk": "dusk.png",
}


def _sample_photo_uri(key: str) -> str:
    """Only resolve bundled examples, never an author-supplied filesystem path."""
    if key not in _SAMPLE_PHOTOS:
        raise ValueError(f"Unknown built-in photo {key!r}")
    photo = ASSETS / "previews" / _SAMPLE_PHOTOS[key]
    mime = "image/png" if photo.suffix == ".png" else "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(photo.read_bytes()).decode("ascii")


def parse_slide_fragment_html(text: str, default_slide_number: int = 1, *, source_name: str = "<slide-fragment>") -> dict[str, Any]:
    meta: dict[str, Any] = {}
    working = (text or "").lstrip("\ufeff")
    if m_meta := _SLIDE_META_COMMENT_RE.match(working):
        try:
            parsed = json.loads(m_meta.group(1))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{source_name}: invalid <!-- slide: {{...}} --> JSON metadata: {exc}") from exc
        if not isinstance(parsed, dict):
            raise ValueError(f"{source_name}: <!-- slide: ... --> metadata must be a JSON object")
        meta.update(parsed)
        working = working[m_meta.end() :]

    if "slide_number" in meta and meta["slide_number"] is not None:
        meta["slide_number"] = _coerce_positive_slide_int(meta["slide_number"], field_name="slide_number", source_name=source_name)

    css_parts: list[str] = []
    # Editions inherit only the layout's styles, never its sample copy, image or page number.
    if "base_layout" in meta:
        layout = meta.pop("base_layout")
        if not isinstance(layout, str) or not re.fullmatch(r"s(?:0[1-9]|1[0-5])", layout):
            raise ValueError(f"{source_name}: base_layout must be s01 through s15")
        root = ASSETS / "layouts"
        base, = root.glob(f"{layout}-*.html")
        css_parts.extend(m[1] for m in _STYLE_TAG_RE.finditer(base.read_text(encoding="utf-8")))
        css_parts.append((root / "editions.css").read_text(encoding="utf-8"))
    working = _STYLE_TAG_RE.sub(lambda m: (css_parts.append((m.group(1) or "").strip()) or "") if (m.group(1) or "").strip() else "", working).strip()

    scanner = _OuterSectionScanner()
    scanner.prime_source(working)
    scanner.feed(working)
    scanner.close()
    if (
        scanner.top_elements == 1 and not scanner.non_ws_outside and scanner.depth == 0
        and scanner.outer_attrs is not None and scanner.open_end is not None and scanner.close_start is not None
    ):
        attrs = scanner.outer_attrs
        if "slide" in attrs.get("class", "").split() or "data-slide" in attrs or "data-bg" in attrs:
            if "data-slide" in attrs and attrs["data-slide"].strip() != "":
                ds_num = _coerce_positive_slide_int(attrs["data-slide"], field_name="data-slide", source_name=source_name)
                if "slide_number" not in meta:
                    meta["slide_number"] = ds_num
            if "id" not in meta and attrs.get("id", "").strip():
                meta["id"] = html_lib.unescape(attrs["id"].strip())
            for ak, mk in (("data-bg", "bg"), ("data-polarity", "polarity"), ("data-variant", "variant"), ("data-tier", "tier"), ("data-density", "density"), ("data-chrome", "chrome"), ("data-ambient-slide", "ambient"), ("data-ambient", "ambient"), ("data-pointer-glow", "pointer_glow"), ("data-transition", "transition"), ("data-transition-dur", "transition_dur")):
                if mk not in meta and attrs.get(ak):
                    meta[mk] = html_lib.unescape(attrs[ak])
            if "bg_image" not in meta and "data-bg-image" in attrs:
                meta["bg_image"] = html_lib.unescape(attrs["data-bg-image"])
            if "notes" not in meta and attrs.get("data-notes"):
                meta["notes"] = html_lib.unescape(attrs["data-notes"])
            working = working[scanner.open_end : scanner.close_start].strip()

    working, combined_notes = _extract_and_strip_notes(working, meta.get("notes"))
    if str(meta.get("bg_image", "")).startswith("otto-sample:"):
        meta["bg_image"] = _sample_photo_uri(meta["bg_image"])
    if "otto-sample:" in working:
        working = re.sub(
            r"""(<img\b[^>]*?\ssrc\s*=\s*)(["'])(otto-sample:[^"']+)\2""",
            lambda m: m[1] + m[2] + _sample_photo_uri(m[3]) + m[2], working, flags=re.I,
        )
    s_num = int(meta["slide_number"]) if meta.get("slide_number") else _coerce_positive_slide_int(default_slide_number, field_name="default_slide_number", source_name=source_name)
    result: dict[str, Any] = {**meta, "slide_number": s_num, "html": working}
    if combined_notes:
        result["notes"] = combined_notes
    if css_parts:
        prev_css = str(result.get("css") or "").strip()
        joined = "\n\n".join(css_parts)
        result["css"] = f"{prev_css}\n\n{joined}".strip() if prev_css else joined
    return result


def serialize_slide_fragment_html(slide: dict[str, Any]) -> str:
    meta_keys = ("slide_number", "variant", "bg", "bg_image", "bg_alt", "polarity", "tier", "density", "chrome", "ambient", "pointer_glow", "notes", "include_header", "transition", "transition_dur", "visual_role")
    meta = {k: slide[k] for k in meta_keys if k in slide and slide[k] is not None}
    parts = [f"<!-- slide: {json.dumps(meta, ensure_ascii=False)} -->"] if meta else []
    if css := str(slide.get("css") or "").strip():
        parts.append(f"<style>\n{css}\n</style>")
    if html := str(slide.get("html") or "").strip():
        parts.append(html)
    return "\n".join(parts) + "\n"


def resolve_deck_lang(slides: list[dict[str, Any]], *, title: str | None = None, theme: dict[str, Any] | None = None, lang: str | None = None) -> str:
    for explicit in ((lang or "").strip(), str((theme or {}).get("lang") or "").strip()):
        if explicit and explicit.lower() != "auto":
            return explicit
    samples = [html_lib.unescape(str(s)) for s in (title, (theme or {}).get("title")) if s]
    samples.extend(_extract_visible_html_text(str(sl["html"])) for sl in (slides or []) if isinstance(sl, dict) and sl.get("html"))
    return "zh-CN" if _CJK_CHAR_RE.search("\n".join(samples)) else "en"


def _hydrate_theme_with_wcag_skin(raw_theme: dict[str, Any]) -> dict[str, Any]:
    cfg = dict(raw_theme or {})
    if skin := str(cfg.get("skin") or "").strip():
        calibrated = vc.resolve_slide_theme(skin, str(cfg.get("palette") or "observable").strip(), brand_color=cfg.get("brand_color"))
        for k in ("polarity", "bg", "ink", "ink_muted", "accent", "surface", "border"):
            if not cfg.get(k):
                cfg[k] = calibrated[k]
        merged_tokens = dict(calibrated.get("tokens") or {})
        if isinstance(cfg.get("tokens"), dict):
            merged_tokens.update(cfg["tokens"])
        cfg["tokens"] = merged_tokens
    return cfg


def assemble_deck_html(
    slides: list[dict[str, Any]], theme: dict[str, Any] | None = None, title: str | None = None,
    *, ratio: str | None = None, width: int | None = None, height: int | None = None, lang: str | None = None,
) -> str:
    if not slides:
        raise ValueError("slides must be a non-empty list of slide fragment objects.")
    baked_hits = find_baked_reference_embeds(str((theme or {}).get("bg_image") or ""))
    for sl in slides:
        if isinstance(sl, dict):
            for fn in ("bg_image", "css", "html"):
                if isinstance(sl.get(fn), str):
                    baked_hits.extend(find_baked_reference_embeds(sl[fn]))
    if baked_hits:
        raise ValueError(
            f"Refusing to embed text-baked reference draft(s) ({', '.join(sorted(set(baked_hits)))}) into web/index.html. "
            "Restore slides into editable HTML/CSS/SVG text with clean assets/plates/ or assets/crops/."
        )

    theme_cfg = _hydrate_theme_with_wcag_skin(dict(theme or {}))
    canvas_w, canvas_h, ratio_str = resolve_canvas_dimensions(ratio=ratio, width=width, height=height, theme=theme_cfg)
    deck_title = (title or theme_cfg.get("title") or "Presentation").strip()
    font_style = str(theme_cfg.get("font_style") or "sans").strip().lower()
    motion_preset = str(theme_cfg.get("motion") or "none").strip().lower()
    if motion_preset not in ("none", "refined", "cinematic"):
        motion_preset = "none"

    normalized_slides: list[dict[str, Any]] = []
    for idx, raw in enumerate(slides, start=1):
        if not isinstance(raw, dict):
            raise ValueError(f"slides[{idx - 1}] must be an object/dict.")
        s_num_i = int(raw.get("slide_number") or idx)
        clean_html, clean_notes = _extract_and_strip_notes(str(raw.get("html") or ""), raw.get("notes"))
        expanded_html = expand_data_qrs(expand_data_icons(clean_html), slide_num=s_num_i)
        normalized_slides.append({**raw, "slide_number": s_num_i, "html": expanded_html, "notes": clean_notes})
    normalized_slides.sort(key=lambda s: s["slide_number"])

    total_slides = len(normalized_slides)
    default_bg = str(theme_cfg.get("bg") or normalized_slides[0].get("bg") or "#FFFFFF").strip()
    default_bg_hex = _extract_solid_hex(default_bg, "#FFFFFF")
    default_bg_image = str(theme_cfg.get("bg_image") or "").strip()
    default_polarity = str(theme_cfg.get("polarity") or _infer_polarity(default_bg_hex)).strip().lower()
    if default_polarity not in ("light", "dark"):
        default_polarity = _infer_polarity(default_bg_hex)

    default_ink = str(theme_cfg.get("ink") or ("#1A1F1C" if default_polarity == "light" else "#F4F7FB")).strip()
    default_ink_muted = str(theme_cfg.get("ink_muted") or ("#525866" if default_polarity == "light" else "#9FB0C9")).strip()
    default_accent = str(theme_cfg.get("accent") or ("#1D4ED8" if default_polarity == "light" else "#7AA2F7")).strip()
    default_surface = str(theme_cfg.get("surface") or ("#FFFFFF" if default_polarity == "light" else "rgba(255, 255, 255, 0.06)")).strip()
    default_border = str(theme_cfg.get("border") or ("rgba(26, 31, 28, 0.14)" if default_polarity == "light" else "rgba(255, 255, 255, 0.16)")).strip()

    root_tokens: dict[str, Any] = {
        **okc.derive_semantic_tokens(default_bg_hex, default_surface, default_ink, default_accent, default_polarity),
        **_type_scale_defaults(canvas_w, canvas_h),
    }
    if acc2_cfg := str(theme_cfg.get("accent_2") or "").strip():
        root_tokens["--accent-2"] = acc2_cfg
    if isinstance(theme_cfg.get("tokens"), dict):
        for k, v in theme_cfg["tokens"].items():
            if ks := str(k).strip():
                root_tokens[ks if ks.startswith("--") else f"--{ks}"] = v
    extra_tokens_block = ("\n" + "\n".join(f"      {k}: {v};" for k, v in root_tokens.items())) if root_tokens else ""

    inv_theme: dict[str, Any] | None = None
    if any(str(s.get("variant") or "").strip().lower() in _INVERSE_VARIANTS for s in normalized_slides):
        if sk := str(theme_cfg.get("skin") or "").strip():
            inv_theme = vc.resolve_slide_theme(sk, str(theme_cfg.get("palette") or "observable").strip(), variant="inverse", brand_color=theme_cfg.get("brand_color"))
        else:
            inv_theme = okc.invert_custom_theme(default_bg_hex, default_ink, default_accent, default_polarity)

    font_face_css, display_stack, body_stack, num_stack, mono_stack = _build_font_faces(font_style)
    header_cfg = theme_cfg.get("header") if isinstance(theme_cfg.get("header"), dict) else None
    hdr_top, hdr_left, hdr_right = (int(header_cfg.get("top", 56)), int(header_cfg.get("left", 112)), int(header_cfg.get("right", 112))) if header_cfg else (56, 112, 112)
    hdr_color = str(header_cfg.get("color") or "var(--ink)") if header_cfg else "var(--ink)"
    hdr_page_color = str(header_cfg.get("page_num_color") or "var(--ink-muted)") if header_cfg else "var(--ink-muted)"
    global_css = (theme_cfg.get("global_css") or "").strip()

    eff_ambient, ambient_body_attrs, _ = resolve_ambient_config(
        theme_cfg, default_bg_hex, default_polarity, default_accent, root_tokens
    )
    ambient_css_section, ambient_js_section = load_ambient_sections(_STAGE_TMPL_PATH.parent, eff_ambient)
    pg_enabled, _, pg_body_attrs = resolve_pointer_glow_config(theme_cfg, default_accent, root_tokens)
    pg_css_section, pg_js_section = load_pointer_glow_sections(_STAGE_TMPL_PATH.parent, pg_enabled)
    ambient_body_attrs = ambient_body_attrs + pg_body_attrs
    if theme_cfg.get("independent_transitions"):
        ambient_body_attrs += ' data-independent-transitions="true"'
    ambient_css_section = ambient_css_section + pg_css_section
    ambient_js_section = ambient_js_section + pg_js_section
    if motion_preset != "none" and any("data-light-trail=" in s["html"] for s in normalized_slides):
        stage = _STAGE_TMPL_PATH.parent
        art = (stage / "stage-creative-scenes.js").read_text(encoding="utf8")
        trails = (stage / "stage-light-trails.js").read_text(encoding="utf8")
        player = (stage / "stage-art-player.js").read_text(encoding="utf8")
        ambient_js_section += (
            '\n<script>\n(() => {\n"use strict";\n'
            f'const trails=(()=>{{{trails}\nreturn draw}})();\n'
            f'const scenes=(()=>{{{art}\nreturn draw}})();\n'
            'const draw=(ctx,mode,t)=>(mode==="knot"||mode==="wave"?trails:scenes)(ctx,mode,t);\n'
            + player + '\n})();\n</script>\n')
        ambient_css_section += """
    .slide:is(.is-active,.is-leaving) img[data-light-trail]:has(+ .trail-surface) {visibility:hidden}
    .trail-surface {pointer-events:none}
    @media print, (prefers-reduced-motion: reduce) {
      .trail-surface {display:none!important}
      img[data-light-trail] {visibility:visible!important}
    }
"""

    per_slide_css_blocks: list[str] = []
    slide_sections: list[str] = []
    any_notes = False

    edition = theme_cfg.get("edition_motion")
    profile = theme_cfg.get("sample_profile") or (edition if edition in ("clay","dial","coast") else None)
    for pos, slide in enumerate(normalized_slides, start=1):
        is_inv = str(slide.get("variant") or "").strip().lower() in _INVERSE_VARIANTS and inv_theme is not None
        base_s_bg = inv_theme["bg"] if is_inv else default_bg  # type: ignore[index]
        base_s_pol = inv_theme["polarity"] if is_inv else default_polarity  # type: ignore[index]
        root_css = inspect_slide_root_css(slide.get("css"))
        css_bg_img, css_bg_img_cleared = extract_css_bg_image_url(root_css)
        has_css_bg = any(k in root_css for k in ("background", "background-color", "background-image"))
        base_hex_for_css = _extract_solid_hex(base_s_bg, default_bg_hex)
        css_color_hex = next(
            (hx for k in ("background-color", "background", "background-image")
             if (raw_c := root_css.get(k, "").strip()) and (hx := try_extract_css_hex(raw_c, bg_hex=base_hex_for_css))),
            None,
        )
        raw_bg_src = slide.get("bg") or (css_color_hex if (not slide.get("bg") and css_color_hex) else None)
        slide_bg = str(raw_bg_src or base_s_bg).strip()
        slide_bg_hex = _extract_solid_hex(slide_bg, _extract_solid_hex(base_s_bg, default_bg_hex))
        if "bg_image" in slide and slide["bg_image"] is not None:
            slide_bg_image = str(slide["bg_image"]).strip()
        elif css_bg_img:
            slide_bg_image = css_bg_img
        elif css_bg_img_cleared:
            slide_bg_image = ""
        else:
            slide_bg_image = default_bg_image
        slide_polarity = str(slide.get("polarity") or (_infer_polarity(slide_bg_hex, base_s_pol) if raw_bg_src else base_s_pol)).strip().lower()
        if slide_polarity not in ("light", "dark"):
            slide_polarity = _infer_polarity(slide_bg_hex, base_s_pol)
        slide_tier, slide_density = str(slide.get("tier") or "").strip(), str(slide.get("density") or "").strip()
        slide_chrome = str(slide.get("chrome") or "").strip().lower()
        slide_vrole = str(slide.get("visual_role") or "").strip().lower()
        slide_notes = str(slide.get("notes") or "").strip()
        any_notes = any_notes or bool(slide_notes)
        slide_transition = str(slide.get("transition") or "auto").strip().lower()
        if slide_transition not in ("auto", "none", "fade", "push", "morph"):
            slide_transition = "auto"
        raw_dur = slide.get("transition_dur")
        slide_transition_dur: int | None = None
        if raw_dur is not None and str(raw_dur).strip() != "":
            try:
                slide_transition_dur = max(150, min(2000, int(float(raw_dur))))
            except (TypeError, ValueError):
                slide_transition_dur = None

        sample_effect = None
        if profile and slide_transition == "auto" and motion_preset != "none":
            from _transitions import sample_transition, edition_lead
            sample_effect, slide_transition_dur = sample_transition(profile, pos)

        slide_rules: list[str] = []
        slide_vars = build_slide_token_overrides(
            slide, is_inv=is_inv, inv_theme=inv_theme, slide_bg=slide_bg, slide_bg_hex=slide_bg_hex,
            slide_polarity=slide_polarity, default_bg_hex=default_bg_hex, default_polarity=default_polarity,
            default_ink=default_ink, default_ink_muted=default_ink_muted, default_accent=default_accent,
            default_surface=default_surface, default_border=default_border, root_tokens=root_tokens,
        )
        if slide_vars:
            decls = "; ".join(f"{k}: {v}" for k, v in slide_vars.items())
            slide_rules.append(f'.slide[data-slide="{pos}"] {{ color: var(--ink); {decls}; }}')
        if slide_css := (slide.get("css") or "").strip():
            slide_rules.append(scope_slide_css(slide_css, pos))
        if slide_rules:
            per_slide_css_blocks.append(f"    /* --- Slide {pos} --- */\n" + "\n".join(slide_rules))

        slide_html = (slide.get("html") or "").strip()
        header_snippet = (_build_header_html(header_cfg, pos, total_slides) + "\n") if (header_cfg and slide.get("include_header", True) and "<header" not in slide_html.lower()) else ""
        preserve_css_bg_img = bool(has_css_bg and not slide_bg_image and not slide.get("bg") and ("background-image" in root_css or "gradient(" in root_css.get("background", "").lower()))
        bg_prop = "background-color" if preserve_css_bg_img else "background"
        bg_style = f"{slide_bg_hex} url('{_escape_css_url(slide_bg_image)}') center / cover no-repeat" if slide_bg_image else (slide_bg_hex if preserve_css_bg_img else slide_bg)
        slide_id_attr = str(slide.get("id") or "").strip()
        use_slide_ambient = should_enable_slide_ambient(
            eff_ambient, slide=slide, slide_polarity=slide_polarity, slide_bg_image=slide_bg_image, is_inv=is_inv, has_css_root_bg=has_css_bg
        )
        slide_bg_alt = str(slide.get("bg_alt") or "").strip() if slide_bg_image else ""
        sl_pg_raw = slide.get("pointer_glow")
        sl_pg_off = (sl_pg_raw is False) or (isinstance(sl_pg_raw, str) and sl_pg_raw.strip().lower() in ("off", "none", "false"))
        design = str(theme_cfg.get("visual_style") or "")
        attrs_extra = "".join([
            f' data-page-id="{html_lib.escape(slide["page_id"], quote=True)}"' if slide.get("page_id") else "",
            f' data-project-id="{html_lib.escape(slide["project_id"], quote=True)}"' if slide.get("project_id") else "",
            f' data-design="{html_lib.escape(design, quote=True)}"' if design else "",
            f' id="{html_lib.escape(slide_id_attr, quote=True)}"' if slide_id_attr else "",
            f' data-bg-alt="{html_lib.escape(slide_bg_alt, quote=True)}"' if slide_bg_alt else "",
            ' data-variant="inverse"' if is_inv else "",
            ' data-ambient-slide="webgl-silk"' if use_slide_ambient else "",
            ' data-pointer-glow="off"' if sl_pg_off else "",
            f' data-tier="{html_lib.escape(slide_tier, quote=True)}"' if slide_tier else "",
            f' data-density="{html_lib.escape(slide_density, quote=True)}"' if slide_density else "",
            f' data-chrome="{html_lib.escape(slide_chrome, quote=True)}"' if slide_chrome else "",
            f' data-visual-role="{html_lib.escape(slide_vrole, quote=True)}"' if slide_vrole else "",
            f' data-notes="{html_lib.escape(slide_notes, quote=True)}"' if slide_notes else "",
            f' data-transition="{html_lib.escape(slide_transition, quote=True)}"' if slide_transition != "auto" else "",
            f' data-transition-dur="{slide_transition_dur}"' if slide_transition_dur is not None else "",
            f' data-sample-effect="{sample_effect}"' if sample_effect else "",
            f' data-entry-lead="{edition_lead(profile,pos)}"' if sample_effect and edition in ("clay","dial","coast") else "",
        ])
        slide_sections.append(
            f'      <section class="slide{" is-active" if pos == 1 else ""}" data-slide="{pos}" '
            f'data-bg="{html_lib.escape(slide_bg_hex, quote=True)}" data-polarity="{html_lib.escape(slide_polarity, quote=True)}"{attrs_extra} '
            f'style="{bg_prop}: {_escape_double_quoted_attr(bg_style)};">\n'
            f"{header_snippet}{slide_html}\n      </section>"
        )

    tmpl = load_stage_template(_STAGE_TMPL_PATH.parent)
    motion_js = "null"
    if edition == "annual":
        source = (_STAGE_TMPL_PATH.parent / "annual-motion.js").read_text(encoding="utf-8")
        motion_js = f"({source}\n)()"
    elif edition in ("clay", "dial", "coast"):
        source = (_STAGE_TMPL_PATH.parent / "edition-motion.js").read_text(encoding="utf-8")
        motion_js = f"({source}\n)('{edition}')"
    return tmpl.format(
        edition_motion=motion_js,
        escaped_lang=html_lib.escape(resolve_deck_lang(slides, title=deck_title, theme=theme_cfg, lang=lang), quote=True),
        escaped_title=html_lib.escape(deck_title),
        font_face_css=font_face_css, display_stack=display_stack, num_stack=num_stack, body_stack=body_stack, mono_stack=mono_stack,
        default_bg=default_bg, default_ink=default_ink, default_ink_muted=default_ink_muted,
        default_accent=default_accent, default_surface=default_surface, default_border=default_border,
        SPRING_SNAP=SPRING_SNAP, SPRING_GLIDE=SPRING_GLIDE, SPRING_FLOW=SPRING_FLOW,
        extra_tokens_block=extra_tokens_block, default_bg_hex=default_bg_hex, canvas_w=canvas_w, canvas_h=canvas_h,
        hdr_top=hdr_top, hdr_left=hdr_left, hdr_right=hdr_right, hdr_color=hdr_color, hdr_page_color=hdr_page_color,
        global_css_section=f"\n    /* === Theme Global CSS === */\n{global_css}\n" if global_css else "",
        slides_css_section=("\n    /* === Per-Slide CSS === */\n" + "\n\n".join(per_slide_css_blocks) + "\n") if per_slide_css_blocks else "",
        ambient_css_section=ambient_css_section, ambient_body_attrs=ambient_body_attrs, ambient_js_section=ambient_js_section,
        default_polarity=default_polarity, escaped_bg=html_lib.escape(default_bg_hex, quote=True),
        font_style=html_lib.escape(font_style, quote=True), motion_preset=motion_preset, ratio_str=ratio_str,
        progress_attr="off" if theme_cfg.get("progress_bar") is False else "on",
        sections_html="\n".join(slide_sections), total_slides=total_slides,
        notes_btn_html='    <button type="button" id="deck-notes-btn" title="Speaker notes (S)" aria-label="Toggle speaker notes">N</button>\n' if any_notes else "",
        canvas_w_94=int(canvas_w * 0.94), canvas_h_92=int(canvas_h * 0.92), canvas_w_72=int(canvas_w * 0.72), canvas_h_64=int(canvas_h * 0.64),
    )


def compose_deck_file(
    slides: list[dict[str, Any]], out_path: Path, theme: dict[str, Any] | None = None, title: str | None = None,
    *, ratio: str | None = None, width: int | None = None, height: int | None = None, lang: str | None = None,
) -> dict[str, Any]:
    canvas_w, canvas_h, ratio_str = resolve_canvas_dimensions(ratio=ratio, width=width, height=height, theme=theme)
    theme, slides, style_assets = resolve_style(theme or {}, slides, (canvas_w, canvas_h))
    hydrated = _hydrate_theme_with_wcag_skin(dict(theme))
    first_slide = min(slides, key=lambda s: int(s.get("slide_number") or 0)) if slides else None
    bg_hex = _extract_solid_hex(str(hydrated.get("bg") or (first_slide.get("bg") if first_slide else None) or "#FFFFFF"), "#FFFFFF")
    pol = str(hydrated.get("polarity") or _infer_polarity(bg_hex)).strip().lower()
    if pol not in ("light", "dark"):
        pol = _infer_polarity(bg_hex)
    _, _, ambient_warnings = resolve_ambient_config(hydrated, bg_hex, pol, str(hydrated.get("accent") or ""), dict(hydrated.get("tokens") or {}))
    resolve_pointer_glow_config(hydrated, str(hydrated.get("accent") or ""), dict(hydrated.get("tokens") or {}))
    resolved_lang = resolve_deck_lang(slides, title=title, theme=theme, lang=lang)
    html_text = assemble_deck_html(slides=slides, theme=theme, title=title, ratio=ratio, width=width, height=height, lang=resolved_lang)
    out_abs = out_path.resolve()
    publish_style_assets(out_abs.parent, style_assets)
    out_abs.parent.mkdir(parents=True, exist_ok=True)
    out_abs.write_text(html_text, encoding="utf-8")
    return {
        "ok": True, "out": str(out_abs), "slide_count": len(slides), "lang": resolved_lang,
        "canvas": {"width": canvas_w, "height": canvas_h, "ratio": ratio_str},
        "bytes": out_abs.stat().st_size, "lines": len(html_text.splitlines()),
        "warnings": ambient_warnings + lint_deck_html(html_text),
    }


def _load_slides_from_dir(slides_dir: Path) -> list[dict[str, Any]]:
    candidates = [
        p for p in sorted(slides_dir.iterdir(), key=lambda x: x.name.lower())
        if p.is_file() and not p.name.startswith(".") and p.name.lower() != "index.html" and p.suffix.lower() in (".html", ".htm", ".json")
    ]
    by_number: dict[int, tuple[float, int, dict[str, Any]]] = {}
    for idx, f in enumerate(candidates, start=1):
        m = re.search(r"(\d+)", f.stem)
        default_num = int(m.group(1)) if (m and int(m.group(1)) > 0) else idx
        if f.suffix.lower() == ".json":
            obj = ru.load_json_file(f, label="Slide fragment JSON")
            if not isinstance(obj, dict):
                raise ValueError(f"{f} must contain a JSON object for one slide fragment.")
            raw_sn = obj.get("slide_number")
            obj["slide_number"] = (
                _coerce_positive_slide_int(raw_sn, field_name="slide_number", source_name=str(f))
                if raw_sn is not None else default_num
            )
        else:
            obj = parse_slide_fragment_html(f.read_text(encoding="utf-8-sig"), default_slide_number=default_num, source_name=str(f))
        s_num, mtime, pref = int(obj["slide_number"]), f.stat().st_mtime, (1 if f.suffix.lower() in (".html", ".htm") else 0)
        if s_num not in by_number or (mtime, pref) >= (by_number[s_num][0], by_number[s_num][1]):
            by_number[s_num] = (mtime, pref, obj)
    return [by_number[k][2] for k in sorted(by_number.keys())]


def _load_explicit_theme(theme_path: Path | None) -> dict[str, Any]:
    if theme_path is None:
        return {}
    loaded = ru.load_json_file(Path(theme_path), label="Theme JSON")
    if not isinstance(loaded, dict):
        raise ValueError(f"Theme JSON ({theme_path}) must be a JSON object")
    return loaded


def assemble_from_slides_dir(
    slides_dir: Path, out_path: Path, *, theme_path: Path | None = None, title: str | None = None,
    ratio: str | None = None, width: int | None = None, height: int | None = None, lang: str | None = None,
) -> dict[str, Any]:
    slides_dir_abs = Path(slides_dir).resolve()
    if not slides_dir_abs.is_dir():
        raise FileNotFoundError(f"Slides directory not found: {slides_dir}")
    theme = _load_explicit_theme(theme_path)
    if not (slides := _load_slides_from_dir(slides_dir_abs)):
        raise ValueError(f"No slide fragments found in {slides_dir}")
    return compose_deck_file(slides=slides, out_path=out_path, theme=theme, title=title, ratio=ratio, width=width, height=height, lang=lang)


def _format_story_cli_summary(res: dict[str, Any]) -> str:
    """Format human-readable plain CLI output surfacing sync/stale/degraded verification states (Item 5)."""
    parts = [f"deck_shell: ok={res['ok']} slides={res['slide_count']} out={res['out']} ({res['lines']} lines)"]
    sync_st = res.get("story_sync_status")
    if sync_st:
        parts.append(f"sync={sync_st}")
    stale = list(res.get("stale_affected_pages") or [])
    if stale:
        parts.append(f"stale_pages={','.join(stale)}")
    vl = res.get("verification_layers") or {}
    html_st = str((vl.get("html_stage") or {}).get("status") or "")
    pv_l = vl.get("preview") or {}
    pv_st = str(pv_l.get("status") or "")
    if html_st and html_st != "passed":
        parts.append(f"verification={html_st}")
    if pv_st and pv_st != "passed":
        pv_c = str(pv_l.get("consistency") or "")
        parts.append(f"preview={pv_st}({pv_c})" if pv_c else f"preview={pv_st}")
    lines = [" ".join(parts)]
    for w in res.get("warnings") or []:
        lines.append(f"WARNING: {w}")
    if stale and not any("stale" in str(w).lower() for w in (res.get("warnings") or [])):
        lines.append(f"WARNING: Deck is partial_stale; run --update-page {','.join(stale)} to refresh stale page(s).")
    if html_st == "degraded_static_only":
        lines.append("WARNING: Verification degraded (degraded_static_only; dom_fit=skipped). Re-run without --no-browser for live DOM audit.")
    pc = res.get("preview_consistency") or {}
    pc_st = str(pc.get("status") or "")
    if pc_st in ("unverified_legacy_manifest", "unverified_partial_manifest"):
        lines.append(f"WARNING: Preview consistency unverified ({pc_st}); unverified_parts={pc.get('unverified_parts')}. Re-run preview_styles.py --story.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ru.configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Assemble a seamless HTML presentation (16:9, 3:4, 9:16, 1:1) from compact per-slide fragments.")
    parser.add_argument("--input", type=str, default=None, help="JSON file with {title?, ratio?, lang?, theme?, slides:[...]} (or '-' for stdin)")
    parser.add_argument("--slides-dir", type=Path, default=None, help="Directory of per-slide HTML/JSON fragments (s01.html..sNN.html)")
    parser.add_argument("--theme", type=Path, default=None, help="Optional theme JSON file when using --slides-dir")
    parser.add_argument("--from-story-preview", type=Path, default=None, help="Materialize fragments + deck from preview_styles --story JSON")
    parser.add_argument("--story", type=Path, default=None, help="Story JSON source for --from-story-preview or --update-page")
    parser.add_argument("--select", type=str, default=None, help="Selected option ID or direction (e.g. option-b or swiss-research)")
    parser.add_argument("--page-override", action="append", default=None, help="Per-page direction override (<page_id_or_role>=<option_id>)")
    parser.add_argument("--brand-color", type=str, default=None, help="Optional #HEX brand accent override during materialization")
    parser.add_argument("--slides-out", type=Path, default=None, help="Target slides dir for --from-story-preview (default: <out.parent>/slides)")
    parser.add_argument("--theme-out", type=Path, default=None, help="Target theme JSON for --from-story-preview (default: <out.parent>/theme.json)")
    parser.add_argument("--update-page", action="append", default=None, help="Incrementally update specific page ID(s) against story-lock.json")
    parser.add_argument("--no-browser", action="store_true", help="Skip headless browser DOM fit check during story materialization/update")
    parser.add_argument("--title", type=str, default=None, help="Optional HTML <title> override")
    parser.add_argument("--lang", type=str, default="auto", help="HTML lang attribute (default: auto)")
    parser.add_argument("--ratio", "--aspect-ratio", dest="ratio", type=str, default=None, help="16:9 (default), 3:4, 9:16, 1:1, or WxH")
    parser.add_argument("--width", type=int, default=None, help="Explicit canvas width override (px)")
    parser.add_argument("--height", type=int, default=None, help="Explicit canvas height override (px)")
    parser.add_argument("--out", type=Path, required=True, help="Output HTML path (e.g. web/index.html)")
    parser.add_argument("--json", action="store_true", help="Print JSON summary to stdout")
    args = parser.parse_args(argv)

    theme, slides, title = {}, [], args.title
    payload_ratio = payload_lang = payload_w = payload_h = None
    try:
        if args.from_story_preview:
            if not args.story or not args.select:
                raise ValueError("--from-story-preview requires both --story and --select.")
            out_parent = Path(os.path.abspath(str(args.out))).parent
            res = sdeck.materialize_story_deck(
                preview_json_path=args.from_story_preview, story_path=args.story, select_option=args.select,
                slides_out_dir=args.slides_out or (out_parent / "slides"),
                theme_out_path=args.theme_out or (out_parent / "theme.json"),
                deck_out_path=args.out, compose_fn=compose_deck_file,
                page_overrides=sdeck.parse_page_overrides(args.page_override),
                brand_color=args.brand_color, use_browser=not args.no_browser,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else _format_story_cli_summary(res))
            return 0
        if args.update_page:
            if not args.slides_dir or not args.theme or not args.story:
                raise ValueError("--update-page requires --slides-dir, --theme, and --story.")
            pids = [tok.strip() for raw in args.update_page for tok in raw.split(",") if tok.strip()]
            res = sdeck.update_story_deck_pages(
                slides_dir=args.slides_dir, theme_path=args.theme, story_path=args.story,
                page_ids=pids, deck_out_path=args.out, load_slides_fn=_load_slides_from_dir,
                compose_fn=compose_deck_file, use_browser=not args.no_browser,
            )
            print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else _format_story_cli_summary(res))
            return 0
        if args.input:
            if args.input == "-":
                try:
                    payload = json.loads(sys.stdin.read().lstrip("\ufeff"))
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid stdin JSON: {exc}") from exc
            else:
                payload = ru.load_json_file(Path(args.input), label="Input JSON")
            if isinstance(payload, list):
                slides = payload
            elif isinstance(payload, dict):
                slides, theme = list(payload.get("slides") or []), dict(payload.get("theme") or {})
                title = title or (str(payload["title"]) if payload.get("title") else None)
                payload_lang = str(payload["lang"]) if payload.get("lang") else None
                payload_ratio = str(payload.get("ratio") or payload.get("aspect_ratio")) if (payload.get("ratio") or payload.get("aspect_ratio")) else None
                cf = payload.get("canvas")
                if isinstance(cf, dict):
                    if cf.get("width") and cf.get("height"):
                        payload_w, payload_h = int(cf["width"]), int(cf["height"])
                    payload_ratio = payload_ratio or (str(cf["ratio"]) if cf.get("ratio") else None)
                elif isinstance(cf, str) and not payload_ratio:
                    payload_ratio = cf
            else:
                raise ValueError("--input JSON must be an object or array of slides.")
        elif args.slides_dir:
            if not args.slides_dir.is_dir():
                raise FileNotFoundError(f"slides directory not found: {args.slides_dir}")
            theme = _load_explicit_theme(args.theme)
            slides = _load_slides_from_dir(args.slides_dir)
        else:
            raise ValueError("provide either --input or --slides-dir.")
        if not slides:
            raise ValueError("no slide fragments found.")

        effective_lang = args.lang if (args.lang and args.lang.strip().lower() != "auto") else payload_lang
        res = compose_deck_file(
            slides=slides, out_path=args.out, theme=theme, title=title,
            ratio=args.ratio or payload_ratio,
            width=args.width if args.width is not None else payload_w,
            height=args.height if args.height is not None else payload_h,
            lang=effective_lang,
        )
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else f"deck_shell: ok={res['ok']} slides={res['slide_count']} out={res['out']} ({res['lines']} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
