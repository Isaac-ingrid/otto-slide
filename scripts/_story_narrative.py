#!/usr/bin/env python3
"""Narrative photography CSS, Engineering callout overlays, and 3-direction layout renderers.

Delegates asset integrity validation, explicit scene/image attribution, safe-zone/crop policy,
and single-page capacity checks to `_story_narrative_assets.py` while re-exporting public symbols.
"""
from __future__ import annotations

from html import escape
import math
from typing import Any

import _cjk_fit as cf
from _story_narrative_assets import (  # noqa: F401 - re-exported public symbols
    CANVAS_H,
    CANVAS_RATIO,
    CANVAS_W,
    EXACT_RATIO_TOL,
    _evaluate_photo_mode,
    _fit_contain_box,
    _fit_dual_shared_height_boxes,
    _load_local_image,
    cap_page_scenes_for_capacity,
    extract_narrative_photo_seed_hex,
    missing_asset_brief,
    normalize_narrative_fields,
    resolve_narrative_pages,
    resolve_slide_runtime_meta,
    select_board_page_indices,
)

_BLEED_DARK_ACCENTS: dict[str, str] = {
    "editorial": "#f0b36e",
    "swiss-research": "#8ec5ff",
    "engineering": "#7aa2f7",
}

NARRATIVE_PHOTO_CSS = """
.st-canvas-photo { display: block; padding: 0; border-top: none !important; border-left: none !important; }
.st-canvas-photo.st-dir-editorial { box-shadow: inset 0 12px 0 0 var(--ink, #100f0f); }
.st-canvas-photo.st-dir-swiss-research { box-shadow: inset 6px 0 0 0 var(--accent, #57534e); }
.st-canvas-nar.st-dir-swiss-research { border-left: 6px solid var(--accent, #57534e); }
.st-canvas-nar .st-conc-res { border-left-width: 5px; }
.st-canvas-bleed { display: block; padding: 0; border-top: none !important; border-left: none !important; }
.st-folio-photo { position: absolute; left: 112px; top: 60px; width: 1696px; z-index: 4; }
.st-canvas-bleed .st-folio-photo { border-bottom-color: rgba(244, 247, 251, 0.24); text-shadow: 0 2px 12px rgba(6, 11, 18, 0.55); }
.st-canvas-bleed .st-folio-num { color: var(--ink-muted, #ced8e5); }
.st-photo-scrim { position: absolute; inset: 0; pointer-events: none; z-index: 1; }
.st-scrim-bottom-left { background: radial-gradient(ellipse 68% 66% at 14% 92%, rgba(8, 14, 22, 0.78) 0%, rgba(8, 14, 22, 0.42) 48%, rgba(8, 14, 22, 0) 78%); }
.st-scrim-top-left { background: radial-gradient(ellipse 68% 64% at 14% 16%, rgba(8, 14, 22, 0.76) 0%, rgba(8, 14, 22, 0.38) 48%, rgba(8, 14, 22, 0) 78%); }
.st-scrim-bottom-right { background: radial-gradient(ellipse 68% 66% at 86% 92%, rgba(8, 14, 22, 0.78) 0%, rgba(8, 14, 22, 0.42) 48%, rgba(8, 14, 22, 0) 78%); }
.st-scrim-top-right { background: radial-gradient(ellipse 68% 64% at 86% 16%, rgba(8, 14, 22, 0.76) 0%, rgba(8, 14, 22, 0.38) 48%, rgba(8, 14, 22, 0) 78%); }
.st-bleed-copy { position: absolute; z-index: 3; }
.st-bleed-copy .st-h1 { color: var(--ink, #f4f7fb); text-shadow: 0 3px 18px rgba(6, 11, 18, 0.48); }
.st-bleed-copy .st-sub { margin: 22px 0 0; font-size: 30px; line-height: 1.48; color: var(--ink-muted, #ced8e5); max-width: 100%; text-shadow: 0 2px 12px rgba(6, 11, 18, 0.48); }
.st-bleed-eyebrow { margin: 0 0 14px; font-family: var(--font-mono, ui-monospace, monospace); font-size: 21px; font-weight: 700; letter-spacing: 0.08em; color: var(--accent, #8ec5ff); }
.st-bleed-meta { margin: 26px 0 0; padding-top: 16px; border-top: 1px solid rgba(244, 247, 251, 0.24); font-size: 21px; line-height: 1.4; color: var(--ink-muted, #ced8e5); }
.st-bleed-editorial { border-top: 2px solid rgba(244, 247, 251, 0.34); padding-top: 24px; }
.st-bleed-research { border-left: 8px solid var(--accent, #8ec5ff); padding-left: 28px; }
.st-bleed-engineering { border-top: 4px solid var(--accent, #7aa2f7); padding-top: 20px; }
.st-cover-split-copy { position: absolute; }
.st-cover-split-copy .st-sub { margin: 24px 0 0; font-size: 30px; line-height: 1.5; max-width: 100%; }
.st-cover-split-copy .st-pathway-summary { margin-top: 40px; font-size: 23px; }
.st-cover-eng-panel { border-left: 5px solid var(--accent, #7aa2f7); padding-left: 32px; }
.st-cover-eng-list { margin-top: 32px; }
.st-cover-eng-row { margin: 0 0 18px; padding: 16px 20px; background: var(--surface, rgba(255,255,255,0.04)); border: 1px solid var(--border, rgba(236,240,247,0.16)); font-size: 25px; line-height: 1.4; color: var(--ink, #ecf0f7); }
.st-cover-eng-code { font-family: var(--font-mono, ui-monospace, monospace); font-weight: 700; color: var(--accent, #7aa2f7); margin-right: 14px; }
.st-nar-copy, .st-nar-photo, .st-nar-caption, .st-nar-overlay, .st-eng-index, .st-obs-cell { position: absolute; }
.st-nar-photo { display: block; object-fit: contain; }
.st-nar-overlay { display: block; pointer-events: none; z-index: 3; overflow: visible; }
.st-nar-caption { margin: 0; font-size: 21px; line-height: 1.4; color: var(--ink-muted, #475569); }
.st-nar-scene { margin: 0 0 28px; padding-bottom: 22px; border-bottom: 1px solid var(--border, rgba(30,41,59,0.16)); }
.st-nar-scene:last-child { border-bottom: none; margin-bottom: 0; padding-bottom: 0; }
.st-nar-h3 { margin: 0 0 10px; font-size: 32px; font-weight: 800; color: var(--ink, #1e293b); line-height: 1.28; }
.st-nar-p { margin: 0; font-size: 25px; line-height: 1.54; color: var(--ink-muted, #475569); }
.st-dir-editorial .st-nar-h3 { font-family: var(--font-display, serif); }
.st-dir-editorial .st-nar-copy-lead { border-top: 2px solid var(--ink, #100f0f); padding-top: 24px; }
.st-obs-head { margin: 0; padding-bottom: 12px; border-bottom: 2px solid var(--ink, #1e293b); font-family: var(--font-mono, ui-monospace, monospace); font-size: 20px; font-weight: 700; letter-spacing: 0.06em; color: var(--ink-muted, #475569); }
.st-obs-key-wrap, .st-obs-val-wrap { border-top: 1px solid var(--border, rgba(30,41,59,0.18)); padding-top: 18px; }
.st-obs-key { margin: 0; font-size: 27px; font-weight: 800; line-height: 1.32; color: var(--ink, #1e293b); }
.st-obs-val { margin: 0; font-size: 25px; line-height: 1.52; color: var(--ink-muted, #475569); }
.st-eng-index { margin: 0; text-align: right; font-family: var(--font-mono, ui-monospace, monospace); font-size: 21px; font-weight: 700; letter-spacing: 0.08em; color: var(--accent, #7aa2f7); }
.st-eng-card { position: absolute; box-sizing: border-box; padding: 20px 26px 20px 28px; background: var(--surface, rgba(255,255,255,0.04)); border: 1px solid var(--border, rgba(236,240,247,0.16)); border-left: 5px solid var(--accent, #7aa2f7); }
.st-eng-card-h3 { margin: 0 0 10px; font-size: 30px; font-weight: 800; line-height: 1.3; color: var(--accent, #7aa2f7); }
.st-eng-card-p { margin: 0; font-size: 25px; line-height: 1.5; color: var(--ink-muted, #9aa5b8); }
.st-nar-ev-title { position: absolute; margin: 0; font-family: var(--font-display, system-ui, 'Microsoft YaHei', sans-serif); font-weight: 800; color: var(--ink, #1e293b); letter-spacing: -0.02em; }
.st-nar-source-abs { position: absolute; margin: 0; font-size: 21px; line-height: 1.38; color: var(--ink-muted, #475569); }
.st-dual-note { position: absolute; box-sizing: border-box; border-top: 1.5px solid var(--border, rgba(30,41,59,0.22)); padding-top: 16px; }
.st-pause-rule { position: absolute; height: 2px; background: var(--border, rgba(30,41,59,0.22)); }
.st-pause-rule-strong { background: var(--ink, #100f0f); }
.st-pause-rule-accent { background: var(--accent, #57534e); }
.st-pause-eyebrow { position: absolute; margin: 0; font-family: var(--font-mono, ui-monospace, monospace); font-size: 21px; font-weight: 700; letter-spacing: 0.08em; color: var(--accent, #57534e); }
.st-pause-lead { position: absolute; margin: 0; font-size: 32px; line-height: 1.56; color: var(--ink-muted, #475569); }
.st-pause-col { position: absolute; box-sizing: border-box; }
.st-pause-eng-box { position: absolute; box-sizing: border-box; padding: 24px 28px; background: var(--surface, rgba(255,255,255,0.04)); border: 1px solid var(--border, rgba(236,240,247,0.16)); border-top: 3px solid var(--accent, #7aa2f7); }
""".strip()


def _check_static_text_overflow(
    text: str, *, font_px: float, line_height: float, box_w: float, box_y: float,
    max_bottom: float, pid: str, element: str, bold: bool = False,
) -> dict[str, Any] | None:
    """Conservative static height check so --no-browser mode blocks overflowing captions, bodies, and footers."""
    clean = (text or "").strip()
    if not clean:
        return None
    lines, _ = cf.wrap_semantic_lines(clean, float(font_px), max(40.0, float(box_w)), bold=bold)
    est_bottom = float(box_y) + len(lines) * float(font_px) * float(line_height)
    if est_bottom > float(max_bottom):
        return {
            "level": "blocking",
            "code": f"static_{element}_overflow",
            "page_id": pid,
            "element": element,
            "lines": len(lines),
            "estimated_bottom_px": round(est_bottom, 1),
            "max_bottom_px": round(float(max_bottom), 1),
            "reason": (
                f"Page {pid!r} {element} overflows vertical budget "
                f"({est_bottom:.1f}px > {max_bottom:.1f}px across {len(lines)} wrapped lines)."
            ),
            "suggestion": f"Shorten {element} text on page {pid!r} so it stays inside the slide frame.",
        }
    return None


def _map_dual_scenes_to_image_slots(
    sc1: dict[str, Any], sc2: dict[str, Any], vis_scenes: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Assign dual-comparison notes to left (sc1) and right (sc2) columns using explicit image ownership (BC-08 / R2-06)."""
    id1, id2 = str(sc1["id"]), str(sc2["id"])
    col1: list[dict[str, Any]] = []
    col2: list[dict[str, Any]] = []
    unowned: list[dict[str, Any]] = []
    for sc in vis_scenes:
        sid = str(sc.get("id") or "")
        cref = sc.get("callout_image_ref")
        owner = sid if sid in (id1, id2) else (str(cref) if cref in (id1, id2) else None)
        if owner == id1:
            col1.append(sc)
        elif owner == id2:
            col2.append(sc)
        else:
            unowned.append(sc)
    for sc in unowned:
        if not col1:
            col1.append(sc)
        elif not col2:
            col2.append(sc)
        else:
            col1.append(sc)
    return col1, col2


def _img_and_caption_html(
    img_scene: dict[str, Any], img_b: dict[str, Any], cap_txt: str, *,
    overlay_svg: str = "", fit_suffix: str = "", cap_w_override: float | None = None,
) -> tuple[str, dict[str, float]]:
    cap_x, cap_y = img_b["x"], round(img_b["y"] + img_b["h"] + 16.0, 3)
    cap_w = round(float(cap_w_override), 3) if cap_w_override is not None else max(img_b["w"], 360.0)
    m_tag, c_tag = f"media{fit_suffix}", f"caption{fit_suffix}"
    html = (
        f'<img class="st-nar-photo" data-fit-box="{m_tag}" style="left:{img_b["x"]:.3f}px;top:{img_b["y"]:.3f}px;width:{img_b["w"]:.3f}px;height:{img_b["h"]:.3f}px;" '
        f'src="{escape(img_scene["resolved_image"], quote=True)}" alt="{escape(img_scene["alt"], quote=True)}" />'
        f'{overlay_svg}'
        f'<p class="st-nar-caption" data-fit-box="{c_tag}" style="left:{cap_x:.3f}px;top:{cap_y:.3f}px;width:{cap_w:.3f}px;">{escape(cap_txt)}</p>'
    )
    return html, {"x": cap_x, "y": cap_y, "w": cap_w}


def _render_photo_callout_overlay_svg(
    img_scene: dict[str, Any], img_bounds: dict[str, Any],
    numbered_scenes: list[tuple[str, dict[str, Any]]], svg_prefix: str, *, zh: bool, pid: str,
) -> tuple[str, list[dict[str, Any]], list[dict[str, Any]]]:
    """Render Engineering callout overlay SVG strictly for callouts verified to belong to `img_scene`."""
    diags: list[dict[str, Any]] = []
    entries: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
    active_img_id = img_scene["id"]
    for disp_code, sc in numbered_scenes:
        co = sc.get("callout")
        if not co:
            continue
        owner_id = sc.get("callout_image_ref")
        if owner_id == active_img_id:
            entries.append((disp_code, sc, co))
        elif sc.get("callout_ownership") == "unverified":
            diags.append({
                "level": "warning", "code": "callout_image_ref_unverified", "page_id": pid, "element": "callout",
                "scene_id": sc["id"],
                "reason": f"Scene {sc['id']!r} defines callout coordinates without 'callout.image_ref' in a multi-image story; omitted from image {active_img_id!r} to prevent misattribution.",
                "suggestion": "Set scenes[].callout.image_ref explicitly to the scene ID of the photo those coordinates belong to.",
            })
    if not entries:
        return "", [], diags

    vw, vh = float(img_bounds["w"]), float(img_bounds["h"])
    r_badge, r_dot = 22.0, 6.5
    placed: list[tuple[str, float, float]] = []
    markers_meta: list[dict[str, Any]] = []
    body_parts: list[str] = []
    for code, sc, callout in entries:
        tx, ty = callout["target"][0] * vw, callout["target"][1] * vh
        lx = max(r_badge + 6.0, min(vw - r_badge - 6.0, callout["label"][0] * vw))
        ly = max(r_badge + 6.0, min(vh - r_badge - 6.0, callout["label"][1] * vh))
        collider = next((p_code for p_code, px, py in placed if math.hypot(lx - px, ly - py) < 58.0), None)
        if collider is not None:
            diags.append({
                "level": "warning", "code": "callout_label_collision", "page_id": pid, "element": "callout",
                "scene_id": sc["id"], "code_omitted": code, "collides_with": collider,
                "reason": f"Callout label {code} (scene {sc['id']!r}) is within 58px of label {collider}; omitted to avoid badge overlap.",
                "suggestion": "Separate callout.label normalized coordinates so badges sit at least 58px apart.",
            })
            continue
        placed.append((code, lx, ly))
        dx, dy = lx - tx, ly - ty
        dist = math.hypot(dx, dy)
        if dist > r_badge + r_dot + 8.0:
            ux, uy = dx / dist, dy / dist
            body_parts.append(f'<line x1="{tx + ux * (r_dot + 3.0):.1f}" y1="{ty + uy * (r_dot + 3.0):.1f}" x2="{lx - ux * (r_badge + 2.0):.1f}" y2="{ly - uy * (r_badge + 2.0):.1f}" stroke="#ffffff" stroke-width="2.6" />')
        body_parts.append(f'<circle cx="{tx:.1f}" cy="{ty:.1f}" r="{r_dot + 3.0:.1f}" fill="#0f172a" opacity="0.72" />')
        body_parts.append(f'<circle cx="{tx:.1f}" cy="{ty:.1f}" r="{r_dot:.1f}" fill="var(--accent, #7aa2f7)" stroke="#ffffff" stroke-width="2" />')
        body_parts.append(f'<circle cx="{lx:.1f}" cy="{ly:.1f}" r="{r_badge:.1f}" fill="#0f172a" stroke="var(--accent, #7aa2f7)" stroke-width="2.6" />')
        body_parts.append(f'<text x="{lx:.1f}" y="{ly + 7.0:.1f}" text-anchor="middle" fill="#f4f7fb" font-family="var(--font-mono, monospace)" font-size="20" font-weight="800">{escape(code)}</text>')
        markers_meta.append({
            "code": code, "scene_id": sc["id"], "image_ref": active_img_id, "heading": sc["heading"],
            "target": [round(tx, 1), round(ty, 1)], "label": [round(lx, 1), round(ly, 1)],
        })
    if not markers_meta:
        return "", [], diags
    tid, did = f"{svg_prefix}-co-t", f"{svg_prefix}-co-d"
    kept_n = len(markers_meta)
    title_txt = "画面可辨细节编号" if zh else "Observable figure detail markers"
    desc_txt = (
        f"标注 {kept_n} 处画面可辨细节编号，与右侧文字说明一一对应。"
        if zh else f"Maps {kept_n} numbered marker{'s' if kept_n != 1 else ''} to observable detail notes."
    )
    svg_html = (
        f'<svg class="st-nar-overlay" data-overlay="true" viewBox="0 0 {vw:.1f} {vh:.1f}" '
        f'style="left:{img_bounds["x"]:.3f}px;top:{img_bounds["y"]:.3f}px;width:{vw:.3f}px;height:{vh:.3f}px;" '
        f'role="img" aria-labelledby="{tid} {did}"><title id="{tid}">{escape(title_txt)}</title><desc id="{did}">{escape(desc_txt)}</desc>'
        f'{"".join(body_parts)}</svg>'
    )
    return svg_html, markers_meta, diags


def render_narrative_photo_cover(
    story: dict[str, Any], p_meta: dict[str, Any], img_scene: dict[str, Any], page_scenes: list[dict[str, Any]], *,
    direction: str, num_str: str, prot: list[str],
) -> tuple[str, dict[str, Any], cf.FitPlan, list[dict[str, Any]]]:
    pid, zh = p_meta["id"], story.get("lang") == "zh-CN"
    photo_policy = p_meta["photo_policy"]
    eff_mode, mode_diags, crop_info = _evaluate_photo_mode(img_scene, photo_policy, pid=pid)
    cap_txt = (p_meta.get("image_captions") or {}).get(img_scene["id"]) or img_scene["caption"] or img_scene["heading"]
    src_txt = story["source"]
    iw, ih = img_scene["dimensions"]
    portrait = ih > iw
    dir_border_cls = "editorial" if direction == "editorial" else ("swiss-research" if direction == "swiss-research" else "stage")

    # Honor explicit cover scene_refs in exact order; cap Engineering cover rows to fit safely
    cover_scenes = list(page_scenes)
    cap_diags: list[dict[str, Any]] = []
    if direction == "engineering" and len(cover_scenes) > 3:
        cover_scenes, cap_diags = cap_page_scenes_for_capacity(cover_scenes, max_items=3, pid=pid, layout_label="engineering cover")
    summary = " · ".join(sc["heading"] for sc in cover_scenes if sc.get("heading"))
    all_diags = mode_diags + cap_diags

    if eff_mode == "full-bleed":
        tz, copy_w = photo_policy["text_zone"], 840
        plan = cf.plan_headline_fit(
            p_meta["headline"], page_id=pid, role="cover", direction=direction,
            copy_policy=story.get("copy_policy", "strict"), protected_terms=prot,
            kicker=story["kicker"], subtitle=p_meta["takeaway"],
            box_w_override=copy_w - 40, max_h_override=260, font_ladder_override=(78, 72, 64, 56, 48, 44),
        )
        kicker_txt = plan.rewrite_diff["display_kicker"] if plan.rewrite_diff else story["kicker"]
        sub_txt = plan.rewrite_diff["display_subtitle"] if plan.rewrite_diff else p_meta["takeaway"]
        h_html = "<br>\n".join(escape(ln) for ln in plan.lines)
        title_h = len(plan.lines) * plan.font_size_px * plan.line_height
        sub_lines, _ = cf.wrap_semantic_lines(sub_txt, 30.0, float(copy_w - 36), bold=False)
        eyebrow_txt = (f"01 · {cap_txt}" if direction == "engineering" else ("观察记录 / 01" if zh else "FIELD NOTE / 01")) if direction != "editorial" else ""
        meta_txt = f"{cap_txt}  ·  {src_txt}" if cap_txt else src_txt
        meta_lines, _ = cf.wrap_semantic_lines(meta_txt, 20.0, float(copy_w - 36), bold=False)
        est_h = (42 if eyebrow_txt else 0) + title_h + 24 + len(sub_lines) * 45 + len(meta_lines) * 28 + 66
        copy_x = 112 if "left" in tz else (CANVAS_W - 112 - copy_w)
        copy_y = 168 if "top" in tz else max(576, int(1008 - est_h))
        if copy_y + est_h > 1044.0 or est_h > 480.0:
            all_diags.append({
                "level": "blocking", "code": "static_cover_copy_overflow", "page_id": pid, "element": "cover-copy",
                "reason": f"Page {pid!r} full-bleed cover subtitle/meta overflows quiet zone ({est_h:.1f}px height).",
                "suggestion": "Shorten cover subtitle or caption so it stays inside the quiet text zone.",
            })
        dir_cls = {"editorial": "st-bleed-editorial", "swiss-research": "st-bleed-research", "engineering": "st-bleed-engineering"}[direction]
        eyebrow_html = f'<p class="st-bleed-eyebrow">{escape(eyebrow_txt)}</p>' if eyebrow_txt else ""
        inner_html = (
            f'<div class="st-canvas st-canvas-bleed st-dir-{dir_border_cls}">'
            f'<div class="st-photo-scrim st-scrim-{tz}" aria-hidden="true"></div>'
            f'<div class="st-folio st-folio-photo" data-fit-box="folio"><span>{escape(kicker_txt)}</span><span class="st-folio-num">{num_str}</span></div>'
            f'<div class="st-bleed-copy {dir_cls}" data-fit-box="cover-copy" style="left:{copy_x}px;top:{copy_y}px;width:{copy_w}px;">'
            f'{eyebrow_html}<h1 class="st-h1" style="font-size:{plan.font_size_px}px;line-height:{plan.line_height};max-width:{copy_w}px;">{h_html}</h1>'
            f'<p class="st-sub">{escape(sub_txt)}</p><p class="st-bleed-meta">{escape(meta_txt)}</p></div></div>'
        )
        nat_r = iw / ih
        layout_geom = {
            "canvas": {"w": CANVAS_W, "h": CANVAS_H}, "mode": "full-bleed",
            "photo_frame": {"x": 0.0, "y": 0.0, "w": float(CANVAS_W), "h": float(CANVAS_H)},
            "image_bounds": {"x": 0.0, "y": 0.0, "w": float(CANVAS_W), "h": float(CANVAS_H), "natural_w": iw, "natural_h": ih,
                             "natural_ratio": round(nat_r, 6), "rendered_ratio": round(CANVAS_RATIO, 6), "ratio_rel_error": round(abs(CANVAS_RATIO - nat_r) / nat_r, 6)},
            "crop": crop_info,
            "title_box": {"x": copy_x, "y": copy_y, "w": copy_w, "font_size_px": plan.font_size_px, "line_height": plan.line_height, "lines": list(plan.lines)},
            "text_box": {"x": copy_x, "y": copy_y, "w": copy_w, "h": round(est_h, 1)}, "caption_box": None,
            "source_box": {"x": copy_x, "y": round(copy_y + est_h - 32, 1), "w": copy_w},
            "text_zone": tz, "subject_safe_zone": photo_policy["subject_safe_zone"],
        }
        return inner_html, {
            "layout_id": f"{direction}-full-bleed-cover", "chart_type": "narrative-full-bleed",
            "asset_status": "full-bleed-background", "layout_geom": layout_geom,
            "slide_meta": {"bg": "#0e1622", "bg_image_ref": img_scene["id"], "bg_alt": img_scene["alt"],
                           "polarity": "dark", "ink": "#f4f7fb", "ink_muted": "#ced8e5",
                           "accent": _BLEED_DARK_ACCENTS.get(direction, "#8ec5ff"), "border": "rgba(244, 247, 251, 0.24)"},
        }, plan, all_diags

    # Uncropped split photographic cover
    if direction == "engineering" and not portrait:
        plan = cf.plan_headline_fit(
            p_meta["headline"], page_id=pid, role="cover", direction=direction,
            copy_policy=story.get("copy_policy", "strict"), protected_terms=prot,
            kicker=story["kicker"], subtitle=p_meta["takeaway"],
            box_w_override=1580, max_h_override=150, font_ladder_override=(72, 64, 56, 48, 44),
        )
        kicker_txt = plan.rewrite_diff["display_kicker"] if plan.rewrite_diff else story["kicker"]
        sub_txt = plan.rewrite_diff["display_subtitle"] if plan.rewrite_diff else p_meta["takeaway"]
        h_html = "<br>\n".join(escape(ln) for ln in plan.lines)
        row_top = max(284, int(148 + len(plan.lines) * plan.font_size_px * plan.line_height + 40))
        frame = (112.0, float(row_top), 860.0, float(844 - row_top), "left", "top")
        copy_x, copy_y, copy_w, src_x, src_w = 1036, row_top, 772, 112, 1696
        img_b = _fit_contain_box(*frame[:4], iw, ih, align_x=frame[4], align_y=frame[5])
        media_html, cap_box = _img_and_caption_html(img_scene, img_b, cap_txt)
        eng_rows = "".join(
            f'<p class="st-cover-eng-row"><span class="st-cover-eng-code">{idx + 1:02d}</span>{escape(sc["heading"])}</p>'
            for idx, sc in enumerate(cover_scenes) if sc.get("heading")
        )
        list_html = f'<div class="st-cover-eng-list">{eng_rows}</div>' if eng_rows else ""
        body_html = (
            f'<h1 class="st-nar-ev-title" data-fit-box="headline" style="left:112px;top:148px;width:1696px;font-size:{plan.font_size_px}px;line-height:{plan.line_height};">{h_html}</h1>'
            f'{media_html}<div class="st-cover-split-copy st-cover-eng-panel" data-fit-box="cover-copy" style="left:{copy_x}px;top:{copy_y}px;width:{copy_w}px;">'
            f'<p class="st-sub" style="margin-top:0;">{escape(sub_txt)}</p>{list_html}</div>'
            f'<p class="st-nar-source-abs" data-fit-box="source" style="left:{src_x}px;top:976px;width:{src_w}px;">{escape(src_txt)}</p>'
        )
        title_box = {"x": 112, "y": 148, "w": 1696, "font_size_px": plan.font_size_px, "line_height": plan.line_height, "lines": list(plan.lines)}
        layout_id = "engineering-indexed-cover"
    else:
        if direction == "editorial":
            frame = (112.0, 152.0, 600.0, 720.0, "left", "top") if portrait else (112.0, 168.0, 940.0, 660.0, "left", "center")
            copy_x, copy_y, copy_w = (744, 212, 1064) if portrait else (1116, 228, 692)
            src_x, src_w = (744, 1064) if portrait else (112, 1696)
            layout_id = "editorial-portrait-split-cover" if portrait else "editorial-photo-split-cover"
            panel_cls, photo_first = "", True
        elif direction == "swiss-research":
            copy_x, copy_y, copy_w = (112, 224, 1040) if portrait else (112, 224, 780)
            frame = (1220.0, 152.0, 588.0, 720.0, "right", "top") if portrait else (952.0, 176.0, 856.0, 650.0, "right", "center")
            src_x, src_w = (112, 1040) if portrait else (112, 1696)
            layout_id = "research-portrait-split-cover" if portrait else "research-specimen-cover"
            panel_cls, photo_first = "", False
        else:
            copy_x, copy_y, copy_w, src_x, src_w = 112, 176, 1040, 112, 1040
            frame = (1220.0, 152.0, 588.0, 720.0, "right", "top")
            layout_id, panel_cls, photo_first = "engineering-portrait-split-cover", " st-cover-eng-panel", False

        plan = cf.plan_headline_fit(
            p_meta["headline"], page_id=pid, role="cover", direction=direction,
            copy_policy=story.get("copy_policy", "strict"), protected_terms=prot,
            kicker=story["kicker"], subtitle=p_meta["takeaway"],
            box_w_override=copy_w - 20, max_h_override=260, font_ladder_override=(76, 68, 60, 54, 48, 44),
        )
        kicker_txt = plan.rewrite_diff["display_kicker"] if plan.rewrite_diff else story["kicker"]
        sub_txt = plan.rewrite_diff["display_subtitle"] if plan.rewrite_diff else p_meta["takeaway"]
        h_html = "<br>\n".join(escape(ln) for ln in plan.lines)
        img_b = _fit_contain_box(*frame[:4], iw, ih, align_x=frame[4], align_y=frame[5])
        media_html, cap_box = _img_and_caption_html(img_scene, img_b, cap_txt)
        if direction == "engineering":
            rows = "".join(
                f'<p class="st-cover-eng-row"><span class="st-cover-eng-code">{idx + 1:02d}</span>{escape(sc["heading"])}</p>'
                for idx, sc in enumerate(cover_scenes) if sc.get("heading")
            )
            foot_html = f'<div class="st-cover-eng-list">{rows}</div>' if rows else ""
        else:
            foot_html = f'<p class="st-pathway-summary">{escape(summary)}</p>' if summary else ""
        copy_html = (
            f'<div class="st-cover-split-copy{panel_cls}" data-fit-box="cover-copy" style="left:{copy_x}px;top:{copy_y}px;width:{copy_w}px;">'
            f'<h1 class="st-h1" style="font-size:{plan.font_size_px}px;line-height:{plan.line_height};max-width:{copy_w - (40 if panel_cls else 0)}px;">{h_html}</h1>'
            f'<p class="st-sub">{escape(sub_txt)}</p>{foot_html}</div>'
        )
        body_html = (
            (media_html + copy_html if photo_first else copy_html + media_html)
            + f'<p class="st-nar-source-abs" data-fit-box="source" style="left:{src_x}px;top:976px;width:{src_w}px;">{escape(src_txt)}</p>'
        )
        title_box = {"x": copy_x, "y": copy_y, "w": copy_w, "font_size_px": plan.font_size_px, "line_height": plan.line_height, "lines": list(plan.lines)}

    if ov_cap := _check_static_text_overflow(cap_txt, font_px=20.0, line_height=1.35, box_w=cap_box["w"], box_y=cap_box["y"], max_bottom=962.0, pid=pid, element="caption"):
        all_diags.append(ov_cap)
    if ov_src := _check_static_text_overflow(src_txt, font_px=20.0, line_height=1.35, box_w=src_w, box_y=976.0, max_bottom=1058.0, pid=pid, element="source"):
        all_diags.append(ov_src)
    cover_copy_top = float(copy_y + (0 if (direction == "engineering" and not portrait) else int(len(plan.lines) * plan.font_size_px * plan.line_height + 28)))
    sub_lns, _ = cf.wrap_semantic_lines(sub_txt, 32.0, float(max(copy_w - 40, 120)), bold=False)
    cover_copy_bottom = cover_copy_top + len(sub_lns) * 46.0
    if direction == "engineering":
        for sc_c in cover_scenes:
            if sc_c.get("heading"):
                rl_c, _ = cf.wrap_semantic_lines(str(sc_c["heading"]), 23.0, float(max(copy_w - 96, 120)), bold=False)
                cover_copy_bottom += len(rl_c) * 34.0 + 18.0
    elif summary:
        sm_lns, _ = cf.wrap_semantic_lines(summary, 22.0, float(max(copy_w - 32, 120)), bold=False)
        cover_copy_bottom += len(sm_lns) * 34.0 + 24.0
    if cover_copy_bottom > 956.0:
        all_diags.append({
            "level": "blocking", "code": "static_cover_copy_overflow", "page_id": pid, "element": "cover-copy",
            "estimated_bottom_px": round(cover_copy_bottom, 1), "max_bottom_px": 956.0,
            "reason": f"Page {pid!r} cover subtitle/summary overflows vertical budget ({cover_copy_bottom:.1f}px > 956.0px).",
            "suggestion": f"Shorten cover subtitle or scene headings on page {pid!r}.",
        })

    inner_html = (
        f'<div class="st-canvas st-canvas-photo st-dir-{dir_border_cls}">'
        f'<div class="st-folio st-folio-photo" data-fit-box="folio"><span>{escape(kicker_txt)}</span><span class="st-folio-num">{num_str}</span></div>'
        f'{body_html}</div>'
    )
    layout_geom = {
        "canvas": {"w": CANVAS_W, "h": CANVAS_H}, "mode": "split-contain",
        "photo_frame": {"x": frame[0], "y": frame[1], "w": frame[2], "h": frame[3]}, "image_bounds": img_b,
        "crop": {"axis": "none", "crop_fraction_each_side": 0.0},
        "title_box": title_box, "text_box": {"x": copy_x, "y": copy_y, "w": copy_w},
        "caption_box": cap_box, "source_box": {"x": src_x, "y": 976, "w": src_w},
        "text_zone": None, "subject_safe_zone": photo_policy["subject_safe_zone"] or None,
    }
    return inner_html, {"layout_id": layout_id, "chart_type": "narrative-cover-figure", "asset_status": "embedded-safe-contain", "layout_geom": layout_geom}, plan, all_diags


def render_narrative_photo_evidence(
    story: dict[str, Any], p_meta: dict[str, Any], img_scene: dict[str, Any], page_scenes: list[dict[str, Any]], *,
    direction: str, num_str: str, svg_prefix: str, prot: list[str],
) -> tuple[str, dict[str, Any], cf.FitPlan, list[dict[str, Any]]]:
    pid, zh = p_meta["id"], story.get("lang") == "zh-CN"
    cap_txt = (p_meta.get("image_captions") or {}).get(img_scene["id"]) or img_scene["caption"] or img_scene["heading"]
    kicker_txt, src_txt = story["kicker"], p_meta["takeaway"]
    iw, ih = img_scene["dimensions"]
    portrait = ih > iw
    callouts_meta: list[dict[str, Any]] = []
    ev_diags: list[dict[str, Any]] = []

    if p_meta.get("photo_policy", {}).get("mode") == "full-bleed":
        ev_diags.append({
            "level": "warning", "code": "full_bleed_downgraded_to_split", "page_id": pid, "element": "media",
            "reason": "Full-bleed mode is only supported on cover pages; evidence page rendered in uncropped split-contain layout.",
            "suggestion": "Use photo.mode='contain' on evidence pages, or apply full-bleed framing on the cover slide.",
        })

    # Separate story scene pool (1-24) from single-page evidence display budget (max 3 scenes + height check)
    vis_scenes, cap_diags = cap_page_scenes_for_capacity(page_scenes, max_items=3, pid=pid, layout_label=f"{direction} photo evidence")
    ev_diags.extend(cap_diags)
    max_content_bottom = 944
    anchor = p_meta.get("photo_policy", {}).get("anchor", "auto")

    if direction == "editorial":
        right_anchor = (anchor == "right")
        if right_anchor and portrait:
            frame = (1208.0, 152.0, 600.0, 720.0, "right", "top")
            col_x, col_w, title_top = 112, 960, 212
            src_x, src_w = 112, 960
            layout_id = "editorial-portrait-right-breathing"
        elif right_anchor:
            frame = (836.0, 156.0, 972.0, 668.0, "right", "top")
            col_x, col_w, title_top = 112, 668, 156
            src_x, src_w = 112, 1696
            layout_id = "editorial-photo-right"
        else:
            frame = (112.0, 152.0, 600.0, 720.0, "left", "top") if portrait else (112.0, 156.0, 972.0, 668.0, "left", "top")
            col_x, col_w, title_top = (744, 1064, 156) if portrait else (1140, 668, 156)
            src_x, src_w = (744, 1064) if portrait else (112, 1696)
            layout_id = "editorial-portrait-lead" if portrait else "editorial-photo-lead"
        plan = cf.plan_headline_fit(
            p_meta["headline"], page_id=pid, role="evidence", direction=direction,
            copy_policy="strict", protected_terms=prot,
            box_w_override=col_w - 12, max_h_override=170,
            font_ladder_override=(56, 50, 46, 42, 38, 34) if portrait else (50, 46, 42, 38, 34),
        )
        h_html = "<br>\n".join(escape(ln) for ln in plan.lines)
        copy_top = max(title_top + 116, int(title_top + len(plan.lines) * plan.font_size_px * plan.line_height + 34))
        img_b = _fit_contain_box(*frame[:4], iw, ih, align_x=frame[4], align_y=frame[5])
        media_html, cap_box = _img_and_caption_html(img_scene, img_b, cap_txt)
        fitted_scenes: list[dict[str, Any]] = []
        overflow_bottom = 0
        omitted_overflow_ids: list[str] = []
        cur_y = copy_top + 24
        for sc in vis_scenes:
            h_lns, _ = cf.wrap_semantic_lines(sc["heading"], 32.0, float(col_w - 8), bold=True)
            b_lns, _ = cf.wrap_semantic_lines(sc["body"], 25.0, float(col_w - 8), bold=False)
            blk_h = int(len(h_lns) * 42 + len(b_lns) * 39 + 62)
            if fitted_scenes and cur_y + blk_h > max_content_bottom:
                overflow_bottom = max(overflow_bottom, cur_y + blk_h)
                omitted_overflow_ids.append(sc["id"])
                continue
            fitted_scenes.append(sc)
            cur_y += blk_h
        if len(fitted_scenes) < len(vis_scenes) and not any(d["code"] == "scene_refs_exceeds_page_capacity" for d in ev_diags):
            ev_diags.append({
                "level": "warning", "code": "scene_refs_exceeds_page_capacity", "page_id": pid, "element": "narrative",
                "requested_count": len(page_scenes), "rendered_count": len(fitted_scenes),
                "omitted_scene_ids": list(omitted_overflow_ids) or [s["id"] for s in page_scenes[len(fitted_scenes):]],
                "reason": f"Page {pid!r} scenes exceeded vertical budget; rendered first {len(fitted_scenes)} scenes.",
            })
        cards = "".join(f'<div class="st-nar-scene"><h3 class="st-nar-h3">{escape(sc["heading"])}</h3><p class="st-nar-p">{escape(sc["body"])}</p></div>' for sc in fitted_scenes)
        copy_block = f'<div class="st-nar-copy st-nar-copy-lead" data-fit-box="narrative" style="left:{col_x}px;top:{copy_top}px;width:{col_w}px;">{cards}</div>' if cards else ""
        head_html = f'<h2 class="st-nar-ev-title" data-fit-box="headline" style="left:{col_x}px;top:{title_top}px;width:{col_w}px;font-size:{plan.font_size_px}px;line-height:{plan.line_height};">{h_html}</h2>'
        body_html = (
            (f'{head_html}{copy_block}{media_html}' if right_anchor else f'{media_html}{head_html}{copy_block}')
            + f'<p class="st-nar-source-abs" data-fit-box="source" style="left:{src_x}px;top:976px;width:{src_w}px;">{escape(src_txt)}</p>'
        )
        title_box = {"x": col_x, "y": title_top, "w": col_w, "font_size_px": plan.font_size_px, "line_height": plan.line_height, "lines": list(plan.lines)}
        text_box = {"x": col_x, "y": copy_top, "w": col_w}
    elif direction == "swiss-research":
        title_w, key_x, key_w, val_x, val_w, src_x, src_w = (1080, 112, 240, 376, 800, 112, 1080) if portrait else (1696, 112, 224, 360, 636, 112, 1696)
        plan = cf.plan_headline_fit(
            p_meta["headline"], page_id=pid, role="evidence", direction=direction,
            copy_policy="strict", protected_terms=prot, box_w_override=title_w - 20, max_h_override=150,
        )
        h_html = "<br>\n".join(escape(ln) for ln in plan.lines)
        ledger_top = max(272, int(148 + len(plan.lines) * plan.font_size_px * plan.line_height + 40))
        frame = (1220.0, 152.0, 588.0, 720.0, "right", "top") if portrait else (1052.0, float(ledger_top), 756.0, float(844 - ledger_top), "right", "top")
        img_b = _fit_contain_box(*frame[:4], iw, ih, align_x=frame[4], align_y=frame[5])
        media_html, cap_box = _img_and_caption_html(img_scene, img_b, cap_txt)
        h_col1, h_col2 = ("观察维度", "画面记录") if zh else ("Dimension", "Observed Record")
        ledger_parts: list[str] = []
        if vis_scenes:
            ledger_parts = [
                f'<div class="st-obs-cell" data-fit-box="obs-h1" style="left:{key_x}px;top:{ledger_top}px;width:{key_w}px;"><p class="st-obs-head">{h_col1}</p></div>',
                f'<div class="st-obs-cell" data-fit-box="obs-h2" style="left:{val_x}px;top:{ledger_top}px;width:{val_w}px;"><p class="st-obs-head">{h_col2}</p></div>',
            ]
        cur_y = ledger_top + 60
        rendered_rows = 0
        overflow_bottom = 0
        omitted_overflow_ids: list[str] = []
        for r_idx, sc in enumerate(vis_scenes):
            k_lines, _ = cf.wrap_semantic_lines(sc["heading"], 27.0, float(key_w - 8), bold=True)
            v_lines, _ = cf.wrap_semantic_lines(sc["body"], 25.0, float(val_w - 8), bold=False)
            row_h = max(int(len(k_lines) * 38) + 28, int(len(v_lines) * 40) + 28, 128)
            if rendered_rows > 0 and cur_y + row_h > max_content_bottom:
                overflow_bottom = max(overflow_bottom, cur_y + row_h)
                omitted_overflow_ids.append(sc["id"])
                continue
            ledger_parts.append(f'<div class="st-obs-cell st-obs-key-wrap" data-fit-box="obs-k-{r_idx}" style="left:{key_x}px;top:{cur_y}px;width:{key_w}px;"><h3 class="st-obs-key">{escape(sc["heading"])}</h3></div>')
            ledger_parts.append(f'<div class="st-obs-cell st-obs-val-wrap" data-fit-box="obs-v-{r_idx}" style="left:{val_x}px;top:{cur_y}px;width:{val_w}px;"><p class="st-obs-val">{escape(sc["body"])}</p></div>')
            cur_y += row_h + 26
            rendered_rows += 1
        if rendered_rows < len(vis_scenes) and not any(d["code"] == "scene_refs_exceeds_page_capacity" for d in ev_diags):
            ev_diags.append({
                "level": "warning", "code": "scene_refs_exceeds_page_capacity", "page_id": pid, "element": "narrative",
                "requested_count": len(page_scenes), "rendered_count": rendered_rows,
                "omitted_scene_ids": list(omitted_overflow_ids) or [s["id"] for s in page_scenes[rendered_rows:]],
                "reason": f"Page {pid!r} observation rows exceeded vertical budget; rendered first {rendered_rows} rows.",
            })
        body_html = (
            f'<h2 class="st-nar-ev-title" data-fit-box="headline" style="left:112px;top:148px;width:{title_w}px;font-size:{plan.font_size_px}px;line-height:{plan.line_height};">{h_html}</h2>'
            f'{"".join(ledger_parts)}{media_html}'
            f'<p class="st-nar-source-abs" data-fit-box="source" style="left:{src_x}px;top:976px;width:{src_w}px;">{escape(src_txt)}</p>'
        )
        layout_id = "research-observation-ledger"
        title_box = {"x": 112, "y": 148, "w": title_w, "font_size_px": plan.font_size_px, "line_height": plan.line_height, "lines": list(plan.lines)}
        text_box = {"x": key_x, "y": ledger_top, "w": (val_x + val_w) - key_x}
    else:
        plan = cf.plan_headline_fit(
            p_meta["headline"], page_id=pid, role="evidence", direction=direction,
            copy_policy="strict", protected_terms=prot, box_w_override=1380, max_h_override=144,
        )
        h_html = "<br>\n".join(escape(ln) for ln in plan.lines)
        content_top = max(258, int(148 + len(plan.lines) * plan.font_size_px * plan.line_height + 34))
        eng_right = (anchor == "right")
        if eng_right and portrait:
            frame = (1280.0, float(content_top), 528.0, float(886 - content_top), "right", "top")
            card_x, card_w, src_x, src_w = 112, 1080, 112, 1080
        elif eng_right:
            frame = (928.0, float(content_top), 880.0, float(836 - content_top), "right", "top")
            card_x, card_w, src_x, src_w = 112, 760, 112, 1696
        else:
            frame = (112.0, float(content_top), 516.0, float(886 - content_top), "left", "top") if portrait else (112.0, float(content_top), 880.0, float(836 - content_top), "left", "top")
            card_x, card_w, src_x, src_w = (664, 1144, 664, 1144) if portrait else (1048, 760, 112, 1696)
        img_b = _fit_contain_box(*frame[:4], iw, ih, align_x=frame[4], align_y=frame[5])

        cards_html: list[str] = []
        numbered_rendered: list[tuple[str, dict[str, Any]]] = []
        overflow_bottom = 0
        omitted_overflow_ids: list[str] = []
        cur_y = content_top
        for c_idx, sc in enumerate(vis_scenes):
            disp_code = f"{c_idx + 1:02d}"
            h_lines, _ = cf.wrap_semantic_lines(f"{disp_code} · {sc['heading']}", 26.0, float(card_w - 64), bold=True)
            b_lines, _ = cf.wrap_semantic_lines(sc["body"], 25.0, float(card_w - 64), bold=False)
            card_h = max(int(len(h_lines) * 36) + int(len(b_lines) * 39) + 64, 164)
            if numbered_rendered and cur_y + card_h > max_content_bottom:
                overflow_bottom = max(overflow_bottom, cur_y + card_h)
                omitted_overflow_ids.append(sc["id"])
                continue
            numbered_rendered.append((disp_code, sc))
            cards_html.append(
                f'<div class="st-eng-card" data-fit-box="eng-detail-{c_idx}" style="left:{card_x}px;top:{cur_y}px;width:{card_w}px;min-height:{card_h}px;">'
                f'<h3 class="st-eng-card-h3">{escape(disp_code + " · " + sc["heading"])}</h3><p class="st-eng-card-p">{escape(sc["body"])}</p></div>'
            )
            cur_y += card_h + 24
        if len(numbered_rendered) < len(vis_scenes) and not any(d["code"] == "scene_refs_exceeds_page_capacity" for d in ev_diags):
            ev_diags.append({
                "level": "warning", "code": "scene_refs_exceeds_page_capacity", "page_id": pid, "element": "narrative",
                "requested_count": len(page_scenes), "rendered_count": len(numbered_rendered),
                "omitted_scene_ids": list(omitted_overflow_ids) or [s["id"] for s in page_scenes[len(numbered_rendered):]],
                "reason": f"Page {pid!r} detail cards exceeded vertical budget; rendered first {len(numbered_rendered)} cards.",
            })

        overlay_svg, callouts_meta, co_diags = _render_photo_callout_overlay_svg(
            img_scene, img_b, numbered_rendered, svg_prefix, zh=zh, pid=pid,
        )
        ev_diags.extend(co_diags)
        media_html, cap_box = _img_and_caption_html(img_scene, img_b, cap_txt, overlay_svg=overlay_svg)
        if numbered_rendered:
            c0, c1 = numbered_rendered[0][0], numbered_rendered[-1][0]
            idx_badge = (f"细节 {c0}—{c1}" if zh else f"DETAIL {c0}—{c1}") if len(numbered_rendered) > 1 else (f"细节 {c0}" if zh else f"DETAIL {c0}")
            badge_html = f'<p class="st-eng-index" data-fit-box="index-tag" style="left:1540px;top:164px;width:268px;">{escape(idx_badge)}</p>'
        else:
            badge_html = ""
        body_html = (
            f'<h2 class="st-nar-ev-title" data-fit-box="headline" style="left:112px;top:148px;width:1400px;font-size:{plan.font_size_px}px;line-height:{plan.line_height};">{h_html}</h2>'
            f'{badge_html}{("".join(cards_html) + media_html) if eng_right else (media_html + "".join(cards_html))}'
            f'<p class="st-nar-source-abs" data-fit-box="source" style="left:{src_x}px;top:976px;width:{src_w}px;">{escape(src_txt)}</p>'
        )
        layout_id = "engineering-right-specimen" if eng_right else "engineering-annotated-specimen"
        title_box = {"x": 112, "y": 148, "w": 1400, "font_size_px": plan.font_size_px, "line_height": plan.line_height, "lines": list(plan.lines)}
        text_box = {"x": card_x, "y": content_top, "w": card_w}

    dir_border_cls = "editorial" if direction == "editorial" else ("swiss-research" if direction == "swiss-research" else "stage")
    est_body_bottom = max(cur_y, overflow_bottom)
    if est_body_bottom > max_content_bottom + 24 or omitted_overflow_ids:
        om_note = f" (omitted overflowing scene(s): {omitted_overflow_ids})" if omitted_overflow_ids else ""
        ev_diags.append({
            "level": "blocking", "code": "static_body_overflow", "page_id": pid, "element": "narrative",
            "estimated_bottom_px": round(float(est_body_bottom), 1), "max_bottom_px": float(max_content_bottom),
            "omitted_scene_ids": list(omitted_overflow_ids),
            "reason": f"Page {pid!r} narrative body overflows vertical budget ({est_body_bottom}px > {max_content_bottom}px){om_note}.",
            "suggestion": f"Shorten scene heading/body copy on page {pid!r} or split across slides.",
        })
    if ov_cap := _check_static_text_overflow(cap_txt, font_px=20.0, line_height=1.35, box_w=cap_box["w"], box_y=cap_box["y"], max_bottom=962.0, pid=pid, element="caption"):
        ev_diags.append(ov_cap)
    if ov_src := _check_static_text_overflow(src_txt, font_px=20.0, line_height=1.35, box_w=src_w, box_y=976.0, max_bottom=1058.0, pid=pid, element="source"):
        ev_diags.append(ov_src)

    inner_html = (
        f'<div class="st-canvas st-canvas-photo st-dir-{dir_border_cls}">'
        f'<div class="st-folio st-folio-photo" data-fit-box="folio"><span>{escape(kicker_txt)}</span><span class="st-folio-num">{num_str}</span></div>'
        f'{body_html}</div>'
    )
    layout_geom = {
        "canvas": {"w": CANVAS_W, "h": CANVAS_H}, "mode": "split-contain",
        "photo_frame": {"x": frame[0], "y": frame[1], "w": frame[2], "h": frame[3]}, "image_bounds": img_b,
        "crop": {"axis": "none", "crop_fraction_each_side": 0.0},
        "title_box": title_box, "text_box": text_box, "caption_box": cap_box,
        "source_box": {"x": src_x, "y": 976, "w": src_w}, "callout_markers": callouts_meta,
    }
    return inner_html, {"layout_id": layout_id, "chart_type": "narrative-figure", "asset_status": "embedded-safe-contain", "layout_geom": layout_geom}, plan, ev_diags


def render_narrative_dual_photo_evidence(
    story: dict[str, Any], p_meta: dict[str, Any], img_scenes: list[dict[str, Any]], page_scenes: list[dict[str, Any]], *,
    direction: str, num_str: str, svg_prefix: str, prot: list[str],
) -> tuple[str, dict[str, Any], cf.FitPlan, list[dict[str, Any]]]:
    """Render side-by-side dual-image comparison with shared visual height/baseline & 3 grayscale-distinct directions."""
    pid, zh = p_meta["id"], story.get("lang") == "zh-CN"
    kicker_txt, src_txt = story["kicker"], p_meta["takeaway"]
    sc1, sc2 = img_scenes[0], img_scenes[1]
    cap_ov = p_meta.get("image_captions") or {}
    cap1_txt = cap_ov.get(sc1["id"]) or sc1["caption"] or sc1["heading"]
    cap2_txt = cap_ov.get(sc2["id"]) or sc2["caption"] or sc2["heading"]
    vis_scenes, cap_diags = cap_page_scenes_for_capacity(page_scenes, max_items=2, pid=pid, layout_label=f"{direction} dual photo comparison")
    col1_scenes, col2_scenes = _map_dual_scenes_to_image_slots(sc1, sc2, vis_scenes)
    vis_scenes = col1_scenes + col2_scenes
    ev_diags: list[dict[str, Any]] = list(cap_diags)
    callouts_meta: list[dict[str, Any]] = []
    cap_max_bottom = 962.0
    body_overflow_bottom = 0.0

    if direction == "editorial":
        # Asymmetric magazine diptych: left paired shared-height plates + right serif editorial column
        col_x, col_w = 1300, 508
        plan = cf.plan_headline_fit(
            p_meta["headline"], page_id=pid, role="evidence", direction=direction,
            copy_policy="strict", protected_terms=prot,
            box_w_override=col_w - 8, max_h_override=180, font_ladder_override=(44, 40, 36, 34),
        )
        h_html = "<br>\n".join(escape(ln) for ln in plan.lines)
        copy_top = max(284, int(168 + len(plan.lines) * plan.font_size_px * plan.line_height + 34))
        b1, b2, shared_h = _fit_dual_shared_height_boxes(112.0, 184.0, 1132.0, 540.0, 36.0, sc1["dimensions"], sc2["dimensions"])
        m1, cbox1 = _img_and_caption_html(sc1, b1, cap1_txt, fit_suffix="-1", cap_w_override=b1["w"])
        m2, cbox2 = _img_and_caption_html(sc2, b2, cap2_txt, fit_suffix="-2", cap_w_override=max(b2["w"], 340.0))
        cards = "".join(f'<div class="st-nar-scene"><h3 class="st-nar-h3">{escape(sc["heading"])}</h3><p class="st-nar-p">{escape(sc["body"])}</p></div>' for sc in vis_scenes)
        ed_cur_y = float(copy_top + 20)
        for sc in vis_scenes:
            hl_e, _ = cf.wrap_semantic_lines(sc["heading"], 32.0, float(col_w - 8), bold=True)
            bl_e, _ = cf.wrap_semantic_lines(sc["body"], 25.0, float(col_w - 8), bold=False)
            ed_cur_y += len(hl_e) * 42.0 + len(bl_e) * 39.0 + 56.0
        body_overflow_bottom = ed_cur_y
        copy_block = f'<div class="st-nar-copy st-nar-copy-lead" data-fit-box="narrative" style="left:{col_x}px;top:{copy_top}px;width:{col_w}px;">{cards}</div>' if cards else ""
        body_html = (
            f'{m1}{m2}'
            f'<h2 class="st-nar-ev-title" data-fit-box="headline" style="left:{col_x}px;top:168px;width:{col_w}px;font-size:{plan.font_size_px}px;line-height:{plan.line_height};">{h_html}</h2>'
            f'{copy_block}'
            f'<p class="st-nar-source-abs" data-fit-box="source" style="left:112px;top:976px;width:1696px;">{escape(src_txt)}</p>'
        )
        layout_id = "editorial-dual-gallery-spread"
        title_box = {"x": col_x, "y": 168, "w": col_w, "font_size_px": plan.font_size_px, "line_height": plan.line_height, "lines": list(plan.lines)}
        text_box = {"x": col_x, "y": copy_top, "w": col_w}
    elif direction == "swiss-research":
        # Structured 2-column analytical matrix: full-width top headline + shared-baseline plates above aligned notes
        plan = cf.plan_headline_fit(
            p_meta["headline"], page_id=pid, role="evidence", direction=direction,
            copy_policy="strict", protected_terms=prot, box_w_override=1680, max_h_override=112,
        )
        h_html = "<br>\n".join(escape(ln) for ln in plan.lines)
        grid_top = max(244, int(148 + len(plan.lines) * plan.font_size_px * plan.line_height + 24))
        r1 = sc1["dimensions"][0] / sc1["dimensions"][1]
        r2 = sc2["dimensions"][0] / sc2["dimensions"][1]
        if r1 > r2 * 1.35:
            col1_x, col1_w, col2_x, col2_w = 112.0, 912.0, 1080.0, 728.0
        elif r2 > r1 * 1.35:
            col1_x, col1_w, col2_x, col2_w = 112.0, 728.0, 896.0, 912.0
        else:
            col1_x, col1_w, col2_x, col2_w = 112.0, 820.0, 988.0, 820.0
        shared_h = round(min(468.0, col1_w / r1, col2_w / r2), 3)
        w1, w2 = round(shared_h * r1, 3), round(shared_h * r2, 3)
        b1 = {
            "x": col1_x, "y": float(grid_top), "w": w1, "h": shared_h,
            "natural_w": sc1["dimensions"][0], "natural_h": sc1["dimensions"][1],
            "natural_ratio": round(r1, 6), "rendered_ratio": round(w1 / shared_h, 6),
            "ratio_rel_error": round(abs((w1 / shared_h) - r1) / r1, 6),
        }
        b2 = {
            "x": col2_x, "y": float(grid_top), "w": w2, "h": shared_h,
            "natural_w": sc2["dimensions"][0], "natural_h": sc2["dimensions"][1],
            "natural_ratio": round(r2, 6), "rendered_ratio": round(w2 / shared_h, 6),
            "ratio_rel_error": round(abs((w2 / shared_h) - r2) / r2, 6),
        }
        m1, cbox1 = _img_and_caption_html(sc1, b1, cap1_txt, fit_suffix="-1", cap_w_override=col1_w)
        m2, cbox2 = _img_and_caption_html(sc2, b2, cap2_txt, fit_suffix="-2", cap_w_override=col2_w)
        note_top = int(round(grid_top + shared_h + 64.0))
        cap_max_bottom = float(note_top) - 6.0
        notes_html: list[str] = []
        for idx_n, ((nx, nw), slot_scenes) in enumerate((
            ((int(col1_x), int(col1_w)), col1_scenes),
            ((int(col2_x), int(col2_w)), col2_scenes),
        )):
            if not slot_scenes:
                continue
            slot_inner: list[str] = []
            col_bottom = float(note_top) + 18.0
            for s_i, sc_n in enumerate(slot_scenes):
                nh_l, _ = cf.wrap_semantic_lines(sc_n["heading"], 27.0, float(nw - 8), bold=True)
                nb_l, _ = cf.wrap_semantic_lines(sc_n["body"], 25.0, float(nw - 8), bold=False)
                col_bottom += (16.0 if s_i > 0 else 0.0) + len(nh_l) * 36.0 + 8.0 + len(nb_l) * 39.0
                mt = 'margin-top:16px;' if s_i > 0 else ''
                slot_inner.append(
                    f'<h3 class="st-obs-key" style="{mt}margin-bottom:8px;">{escape(sc_n["heading"])}</h3>'
                    f'<p class="st-obs-val">{escape(sc_n["body"])}</p>'
                )
            body_overflow_bottom = max(body_overflow_bottom, col_bottom)
            notes_html.append(
                f'<div class="st-dual-note" data-fit-box="dual-note-{idx_n + 1}" style="left:{nx}px;top:{note_top}px;width:{nw}px;">'
                f'{"".join(slot_inner)}</div>'
            )
        body_html = (
            f'<h2 class="st-nar-ev-title" data-fit-box="headline" style="left:112px;top:148px;width:1696px;font-size:{plan.font_size_px}px;line-height:{plan.line_height};">{h_html}</h2>'
            f'{m1}{m2}{"".join(notes_html)}'
            f'<p class="st-nar-source-abs" data-fit-box="source" style="left:112px;top:976px;width:1696px;">{escape(src_txt)}</p>'
        )
        layout_id = "research-dual-matrix"
        title_box = {"x": 112, "y": 148, "w": 1696, "font_size_px": plan.font_size_px, "line_height": plan.line_height, "lines": list(plan.lines)}
        text_box = {"x": int(col1_x), "y": note_top, "w": 1696}
    else:
        # Engineering specimen bench: paired shared-height plates with image-bound callouts on left + stacked cards on right
        plan = cf.plan_headline_fit(
            p_meta["headline"], page_id=pid, role="evidence", direction=direction,
            copy_policy="strict", protected_terms=prot, box_w_override=1380, max_h_override=120,
        )
        h_html = "<br>\n".join(escape(ln) for ln in plan.lines)
        content_top = max(256, int(148 + len(plan.lines) * plan.font_size_px * plan.line_height + 32))
        b1, b2, shared_h = _fit_dual_shared_height_boxes(112.0, float(content_top), 1008.0, 456.0, 36.0, sc1["dimensions"], sc2["dimensions"])
        card_x, card_w = 1172, 636
        cards_html: list[str] = []
        numbered_rendered: list[tuple[str, dict[str, Any]]] = []
        dual_overflow_bottom = 0
        cur_y = content_top
        for c_idx, sc in enumerate(vis_scenes):
            disp_code = f"{c_idx + 1:02d}"
            h_lines, _ = cf.wrap_semantic_lines(f"{disp_code} · {sc['heading']}", 26.0, float(card_w - 64), bold=True)
            b_lines, _ = cf.wrap_semantic_lines(sc["body"], 25.0, float(card_w - 64), bold=False)
            card_h = max(int(len(h_lines) * 36) + int(len(b_lines) * 39) + 64, 164)
            if numbered_rendered and cur_y + card_h > 944:
                dual_overflow_bottom = max(dual_overflow_bottom, cur_y + card_h)
                continue
            numbered_rendered.append((disp_code, sc))
            cards_html.append(
                f'<div class="st-eng-card" data-fit-box="eng-detail-{c_idx}" style="left:{card_x}px;top:{cur_y}px;width:{card_w}px;min-height:{card_h}px;">'
                f'<h3 class="st-eng-card-h3">{escape(disp_code + " · " + sc["heading"])}</h3><p class="st-eng-card-p">{escape(sc["body"])}</p></div>'
            )
            cur_y += card_h + 24
        body_overflow_bottom = max(float(cur_y - 24) if numbered_rendered else 0.0, float(dual_overflow_bottom))
        if len(numbered_rendered) < len(vis_scenes):
            body_overflow_bottom = max(body_overflow_bottom, 999.0)
        ov1, co1, d1 = _render_photo_callout_overlay_svg(sc1, b1, numbered_rendered, f"{svg_prefix}a", zh=zh, pid=pid)
        ov2, co2, d2 = _render_photo_callout_overlay_svg(sc2, b2, numbered_rendered, f"{svg_prefix}b", zh=zh, pid=pid)
        callouts_meta.extend(co1)
        callouts_meta.extend(co2)
        seen_unv: set[tuple[str, str]] = set()
        for diag in d1 + d2:
            key = (str(diag.get("code")), str(diag.get("scene_id")))
            if diag.get("code") == "callout_image_ref_unverified" and key in seen_unv:
                continue
            seen_unv.add(key)
            ev_diags.append(diag)
        m1, cbox1 = _img_and_caption_html(sc1, b1, cap1_txt, overlay_svg=ov1, fit_suffix="-1", cap_w_override=b1["w"])
        m2, cbox2 = _img_and_caption_html(sc2, b2, cap2_txt, overlay_svg=ov2, fit_suffix="-2", cap_w_override=max(b2["w"], 320.0))
        idx_badge = "对照 01—02" if zh else "COMPARE 01—02"
        body_html = (
            f'<h2 class="st-nar-ev-title" data-fit-box="headline" style="left:112px;top:148px;width:1400px;font-size:{plan.font_size_px}px;line-height:{plan.line_height};">{h_html}</h2>'
            f'<p class="st-eng-index" data-fit-box="index-tag" style="left:1540px;top:164px;width:268px;">{escape(idx_badge)}</p>'
            f'{m1}{m2}{"".join(cards_html)}'
            f'<p class="st-nar-source-abs" data-fit-box="source" style="left:112px;top:976px;width:1696px;">{escape(src_txt)}</p>'
        )
        layout_id = "engineering-dual-specimen"
        title_box = {"x": 112, "y": 148, "w": 1400, "font_size_px": plan.font_size_px, "line_height": plan.line_height, "lines": list(plan.lines)}
        text_box = {"x": card_x, "y": content_top, "w": card_w}

    dir_border_cls = "editorial" if direction == "editorial" else ("swiss-research" if direction == "swiss-research" else "stage")
    if body_overflow_bottom > 962.0:
        ev_diags.append({
            "level": "blocking", "code": "static_body_overflow", "page_id": pid, "element": "narrative",
            "estimated_bottom_px": round(body_overflow_bottom, 1), "max_bottom_px": 962.0,
            "reason": f"Page {pid!r} dual comparison copy overflows vertical budget ({body_overflow_bottom:.1f}px > 962.0px).",
            "suggestion": f"Shorten comparison scene copy on page {pid!r} so both notes fit above the footer.",
        })
    for c_idx, (c_txt, c_box) in enumerate(((cap1_txt, cbox1), (cap2_txt, cbox2)), start=1):
        if ov_c := _check_static_text_overflow(c_txt, font_px=20.0, line_height=1.35, box_w=c_box["w"], box_y=c_box["y"], max_bottom=cap_max_bottom, pid=pid, element=f"caption-{c_idx}"):
            ev_diags.append(ov_c)
    if ov_src := _check_static_text_overflow(src_txt, font_px=20.0, line_height=1.35, box_w=1696.0, box_y=976.0, max_bottom=1058.0, pid=pid, element="source"):
        ev_diags.append(ov_src)

    inner_html = (
        f'<div class="st-canvas st-canvas-photo st-dir-{dir_border_cls}">'
        f'<div class="st-folio st-folio-photo" data-fit-box="folio"><span>{escape(kicker_txt)}</span><span class="st-folio-num">{num_str}</span></div>'
        f'{body_html}</div>'
    )
    layout_geom = {
        "canvas": {"w": CANVAS_W, "h": CANVAS_H}, "mode": "dual-shared-height",
        "shared_height_px": shared_h, "shared_baseline_y": round(b1["y"] + b1["h"], 3),
        "photo_frame": {"x": b1["x"], "y": b1["y"], "w": round((b2["x"] + b2["w"]) - b1["x"], 3), "h": shared_h},
        "image_bounds": b1, "image_bounds_list": [b1, b2],
        "crop": {"axis": "none", "crop_fraction_each_side": 0.0},
        "title_box": title_box, "text_box": text_box,
        "caption_box": cbox1, "caption_boxes": [cbox1, cbox2],
        "source_box": {"x": 112, "y": 976, "w": 1696}, "callout_markers": callouts_meta,
    }
    return inner_html, {"layout_id": layout_id, "chart_type": "narrative-dual-figure", "asset_status": "embedded-dual-shared-height", "layout_geom": layout_geom}, plan, ev_diags


def render_narrative_interlude(
    story: dict[str, Any], p_meta: dict[str, Any], page_scenes: list[dict[str, Any]], *,
    direction: str, num_str: str, prot: list[str],
) -> tuple[str, dict[str, Any], cf.FitPlan, list[dict[str, Any]]]:
    """Render an intentional pure-text horizontal pacing/transition slide without image or fallback warning."""
    pid, zh = p_meta["id"], story.get("lang") == "zh-CN"
    kicker_txt, tk_txt = story["kicker"], p_meta["takeaway"]
    vis_scenes = list(page_scenes[:2])
    diags: list[dict[str, Any]] = []
    if len(page_scenes) > 2:
        diags.append({
            "level": "warning", "code": "scene_refs_exceeds_page_capacity", "page_id": pid, "element": "narrative",
            "requested_count": len(page_scenes), "rendered_count": 2,
            "omitted_scene_ids": [s["id"] for s in page_scenes[2:]],
            "reason": f"Interlude page {pid!r} displays at most 2 horizontal pacing beats; rendered first 2.",
        })

    if direction == "editorial":
        plan = cf.plan_headline_fit(
            p_meta["headline"], page_id=pid, role="evidence", direction=direction,
            copy_policy="strict", protected_terms=prot, box_w_override=1460, max_h_override=160,
            font_ladder_override=(64, 58, 52, 46, 40),
        )
        h_html = "<br>\n".join(escape(ln) for ln in plan.lines)
        rule_y = 472
        if vis_scenes:
            cols_html = "".join(
                f'<div class="st-pause-col" data-fit-box="pause-beat-{i + 1}" style="left:{112 + i * 876}px;top:{rule_y + 44}px;width:780px;">'
                f'<h3 class="st-nar-h3">{escape(sc["heading"])}</h3><p class="st-nar-p">{escape(sc["body"])}</p></div>'
                for i, sc in enumerate(vis_scenes)
            )
        else:
            cols_html = f'<p class="st-pause-lead" data-fit-box="pause-lead" style="left:112px;top:{rule_y + 44}px;width:1280px;">{escape(tk_txt)}</p>' if tk_txt else ""
        foot_html = f'<p class="st-nar-source-abs" data-fit-box="source" style="left:112px;top:976px;width:1696px;">{escape(tk_txt)}</p>' if (vis_scenes and tk_txt) else ""
        body_html = (
            f'<h2 class="st-nar-ev-title" data-fit-box="headline" style="left:112px;top:292px;width:1480px;font-size:{plan.font_size_px}px;line-height:{plan.line_height};">{h_html}</h2>'
            f'<div class="st-pause-rule st-pause-rule-strong" aria-hidden="true" style="left:112px;top:{rule_y}px;width:1696px;"></div>'
            f'{cols_html}{foot_html}'
        )
        layout_id = "editorial-horizontal-pause"
        title_box = {"x": 112, "y": 292, "w": 1480, "font_size_px": plan.font_size_px, "line_height": plan.line_height, "lines": list(plan.lines)}
    elif direction == "swiss-research":
        plan = cf.plan_headline_fit(
            p_meta["headline"], page_id=pid, role="evidence", direction=direction,
            copy_policy="strict", protected_terms=prot, box_w_override=1520, max_h_override=150,
            font_ladder_override=(62, 56, 50, 44, 38),
        )
        h_html = "<br>\n".join(escape(ln) for ln in plan.lines)
        rule_y = 436
        if vis_scenes:
            cols_html = "".join(
                f'<div class="st-pause-col" data-fit-box="pause-beat-{i + 1}" style="left:{112 + i * 868}px;top:{rule_y + 44}px;width:792px;">'
                f'<p class="st-obs-head" style="margin-bottom:16px;">{escape(f"0{i + 1} · " + sc["heading"])}</p>'
                f'<p class="st-obs-val">{escape(sc["body"])}</p></div>'
                for i, sc in enumerate(vis_scenes)
            )
        else:
            cols_html = f'<p class="st-pause-lead" data-fit-box="pause-lead" style="left:112px;top:{rule_y + 44}px;width:1320px;">{escape(tk_txt)}</p>' if tk_txt else ""
        foot_html = f'<p class="st-nar-source-abs" data-fit-box="source" style="left:112px;top:976px;width:1696px;">{escape(tk_txt)}</p>' if (vis_scenes and tk_txt) else ""
        body_html = (
            f'<h2 class="st-nar-ev-title" data-fit-box="headline" style="left:112px;top:264px;width:1540px;font-size:{plan.font_size_px}px;line-height:{plan.line_height};">{h_html}</h2>'
            f'<div class="st-pause-rule st-pause-rule-accent" aria-hidden="true" style="left:112px;top:{rule_y}px;width:1696px;"></div>'
            f'{cols_html}{foot_html}'
        )
        layout_id = "research-horizontal-pause"
        title_box = {"x": 112, "y": 264, "w": 1540, "font_size_px": plan.font_size_px, "line_height": plan.line_height, "lines": list(plan.lines)}
    else:
        plan = cf.plan_headline_fit(
            p_meta["headline"], page_id=pid, role="evidence", direction=direction,
            copy_policy="strict", protected_terms=prot, box_w_override=1520, max_h_override=150,
            font_ladder_override=(62, 56, 50, 44, 38),
        )
        h_html = "<br>\n".join(escape(ln) for ln in plan.lines)
        eyebrow = f"{num_str.split('/')[0].strip()} · 视线过渡" if zh else f"{num_str.split('/')[0].strip()} · TRANSITION"
        if vis_scenes:
            cols_html = "".join(
                f'<div class="st-pause-eng-box" data-fit-box="pause-beat-{i + 1}" style="left:{112 + i * 880}px;top:468px;width:816px;">'
                f'<h3 class="st-eng-card-h3">{escape(f"0{i + 1} · " + sc["heading"])}</h3><p class="st-eng-card-p">{escape(sc["body"])}</p></div>'
                for i, sc in enumerate(vis_scenes)
            )
        else:
            cols_html = f'<p class="st-pause-lead" data-fit-box="pause-lead" style="left:112px;top:468px;width:1360px;">{escape(tk_txt)}</p>' if tk_txt else ""
        foot_html = f'<p class="st-nar-source-abs" data-fit-box="source" style="left:112px;top:976px;width:1696px;">{escape(tk_txt)}</p>' if (vis_scenes and tk_txt) else ""
        body_html = (
            f'<p class="st-pause-eyebrow" data-fit-box="eyebrow" style="left:112px;top:216px;width:520px;">{escape(eyebrow)}</p>'
            f'<h2 class="st-nar-ev-title" data-fit-box="headline" style="left:112px;top:264px;width:1540px;font-size:{plan.font_size_px}px;line-height:{plan.line_height};">{h_html}</h2>'
            f'{cols_html}{foot_html}'
        )
        layout_id = "engineering-horizontal-pause"
        title_box = {"x": 112, "y": 264, "w": 1540, "font_size_px": plan.font_size_px, "line_height": plan.line_height, "lines": list(plan.lines)}

    dir_border_cls = "editorial" if direction == "editorial" else ("swiss-research" if direction == "swiss-research" else "stage")
    beat_top = 516.0 if direction == "editorial" else (480.0 if direction == "swiss-research" else 492.0)
    beat_w = 780.0 if direction == "editorial" else (792.0 if direction == "swiss-research" else 760.0)
    for b_idx, sc in enumerate(vis_scenes, start=1):
        hl_b, _ = cf.wrap_semantic_lines(sc["heading"], 30.0, beat_w, bold=True)
        bl_b, _ = cf.wrap_semantic_lines(sc["body"], 25.0, beat_w, bold=False)
        est_b = beat_top + len(hl_b) * 40.0 + len(bl_b) * 39.0 + 48.0
        if est_b > 956.0:
            diags.append({
                "level": "blocking", "code": "static_body_overflow", "page_id": pid, "element": f"pause-beat-{b_idx}",
                "estimated_bottom_px": round(est_b, 1), "max_bottom_px": 956.0,
                "reason": f"Page {pid!r} interlude beat {b_idx} overflows vertical budget ({est_b:.1f}px > 956.0px).",
                "suggestion": f"Shorten interlude scene {sc['id']!r} copy on page {pid!r}.",
            })
    if tk_txt:
        if vis_scenes:
            if ov_src := _check_static_text_overflow(tk_txt, font_px=20.0, line_height=1.35, box_w=1696.0, box_y=976.0, max_bottom=1058.0, pid=pid, element="source"):
                diags.append(ov_src)
        else:
            if ov_lead := _check_static_text_overflow(tk_txt, font_px=34.0, line_height=1.55, box_w=1280.0, box_y=beat_top, max_bottom=956.0, pid=pid, element="pause-lead"):
                diags.append(ov_lead)

    inner_html = (
        f'<div class="st-canvas st-canvas-photo st-dir-{dir_border_cls}">'
        f'<div class="st-folio st-folio-photo" data-fit-box="folio"><span>{escape(kicker_txt)}</span><span class="st-folio-num">{num_str}</span></div>'
        f'{body_html}</div>'
    )
    layout_geom = {
        "canvas": {"w": CANVAS_W, "h": CANVAS_H}, "mode": "horizontal-pause",
        "photo_frame": None, "image_bounds": None, "image_bounds_list": [],
        "title_box": title_box, "text_box": {"x": 112, "y": 468, "w": 1696},
        "caption_box": None, "source_box": {"x": 112, "y": 976, "w": 1696} if tk_txt else None,
    }
    return inner_html, {"layout_id": layout_id, "chart_type": "narrative-interlude", "asset_status": "typographic-pause", "layout_geom": layout_geom}, plan, diags
