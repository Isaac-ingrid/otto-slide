#!/usr/bin/env python3
"""M3/Stage-A non-numeric story kinds (`process`, `narrative`) and 3-launch-direction page renderers.

Pure Python 3.10+ standard library. Extends v0.6.0 story previews and materialization to:
  - `process`: ordered mechanism/architecture steps (`steps[]` with stable `id`, `label`, `detail`)
    with zero fabricated numbers or automatic causal claims (T03).
  - `narrative`: brand/product/editorial scenes (`scenes[]` + explicit `scene_refs` / `image_ref` /
    `photo` framing policy) delegated to `_story_narrative.py` with typographic fallback (T04 / Stage A).
"""
from __future__ import annotations

from html import escape
from typing import Any

import _cjk_fit as cf
from _story_narrative import (
    CANVAS_H,
    CANVAS_W,
    NARRATIVE_PHOTO_CSS,
    _check_static_text_overflow,
    cap_page_scenes_for_capacity,
    extract_narrative_photo_seed_hex,
    missing_asset_brief,
    normalize_narrative_fields,
    render_narrative_dual_photo_evidence,
    render_narrative_interlude,
    render_narrative_photo_cover,
    render_narrative_photo_evidence,
    resolve_narrative_pages,
    resolve_slide_runtime_meta,
    select_board_page_indices,
)

__all__ = [
    "EXTRA_STORY_KINDS_CSS",
    "LAUNCH_V060_SPECS",
    "extract_narrative_photo_seed_hex",
    "normalize_narrative_fields",
    "normalize_process_fields",
    "render_non_comparison_page",
    "resolve_narrative_pages",
    "resolve_slide_runtime_meta",
    "select_board_page_indices",
]

LAUNCH_V060_SPECS: tuple[dict[str, str], ...] = (
    {
        "option_id": "option-a",
        "direction": "editorial",
        "css_class": "editorial",
        "skin": "flexoki",
        "palette": "observable",
        "font_style": "editorial",
        "badge": "Editorial / 编辑出版",
        "caption_zh": "衬线标题与非对称双栏，适合品牌叙事和精读",
        "caption_en": "Serif display, asymmetric columns, fine rules & captions; built for editorial storytelling",
        "narrative_caption_zh": "大图与图注起笔，衬线标题配非对称分栏，适合影像随笔与精读",
        "narrative_caption_en": "Leads with large photography and caption beside serif prose; built for visual essays",
    },
    {
        "option_id": "option-b",
        "direction": "swiss-research",
        "css_class": "research",
        "skin": "corporate",
        "palette": "paired",
        "font_style": "sans",
        "badge": "Swiss Research / 研究简报",
        "caption_zh": "按统一左轴对齐，适合正式汇报和独立阅读",
        "caption_en": "Sans-serif left axis and aligned matrix; built for structured analytical review",
        "narrative_caption_zh": "观点先行与双栏对齐观察记录，稳定左轴配独立原比例图框",
        "narrative_caption_en": "Thesis-first left axis and aligned observation ledger paired with an uncropped specimen",
    },
    {
        "option_id": "option-c",
        "direction": "engineering",
        "css_class": "stage",
        "skin": "tokyo",
        "palette": "cyber",
        "font_style": "tech",
        "badge": "Engineering / 工程架构",
        "caption_zh": "等宽编号串联流程，适合技术分享和现场讲解",
        "caption_en": "Bold sans headings, monospace IDs, continuous architecture path; built for technical talks",
        "narrative_caption_zh": "编号细节卡片对应画面可辨特征，暗场高对比适合现场投影",
        "narrative_caption_en": "Numbered detail modules paired with verifiable figure features on a high-contrast dark stage",
    },
)

EXTRA_STORY_KINDS_CSS = (
    """
.st-canvas { position: relative; }
.st-ev-body > svg { width: 100%; height: auto; display: block; }
.st-table .st-step-heading { width: 32%; }
.st-pathway-summary {
  margin: 0;
  padding-top: 24px;
  border-top: 1.5px solid var(--border, rgba(30,41,59,0.18));
  font-size: 25px;
  font-weight: 650;
  color: var(--ink, #1e293b);
}
.st-nar-typo-grid {
  flex: 1; display: grid; grid-template-columns: 0.86fr 1.14fr; gap: 64px; align-items: start; padding-top: 24px;
}
.st-conc-eng {
  margin: auto 0; padding: 36px 44px; border-left: 8px solid var(--accent, #7aa2f7);
  border-top: 1.5px solid var(--border, rgba(236,240,247,0.18)); max-width: 1520px;
}
""".strip()
    + "\n"
    + NARRATIVE_PHOTO_CSS
)


def normalize_process_fields(story: dict[str, Any], require_text: Any) -> dict[str, Any]:
    steps_raw = story.get("steps")
    if not isinstance(steps_raw, list) or not 3 <= len(steps_raw) <= 5:
        raise ValueError("Process story must include 3–5 ordered steps")
    seen_ids: set[str] = set()
    steps_norm: list[dict[str, str]] = []
    for idx, item in enumerate(steps_raw):
        if not isinstance(item, dict):
            raise ValueError("Each process step must be an object")
        sid = require_text(item, "id")
        if sid in seen_ids:
            raise ValueError(f"Duplicate process step id {sid!r}")
        seen_ids.add(sid)
        lbl = require_text(item, "label")
        det = require_text(item, "detail")
        code = str(item.get("code") or item.get("phase") or f"S{idx + 1:02d}").strip()
        steps_norm.append({"id": sid, "code": code, "label": lbl, "detail": det})
    hl = story.get("highlight")
    if hl is not None and (type(hl) is not int or not 0 <= hl < len(steps_norm)):
        raise ValueError("Process story highlight must be null or a valid zero-based step index")
    return {"steps_resolved": steps_norm, "highlight": hl}


def _render_process_swimlane_svg(steps: list[dict[str, str]], highlight: int | None, svg_prefix: str) -> str:
    n = len(steps)
    step_y, box_h = {1: (124, 102), 2: (124, 102), 3: (124, 102), 4: (96, 78), 5: (82, 68)}[n]
    start_y = 18
    end_y = start_y + (n - 1) * step_y + box_h + 10
    tid, did = f"{svg_prefix}-ps-t", f"{svg_prefix}-ps-d"
    parts = [
        f'<svg viewBox="0 0 1696 440" role="img" aria-labelledby="{tid} {did}">',
        f'<title id="{tid}">Ordered technical mechanism stages</title>',
        f'<desc id="{did}">Left-aligned {n}-step mechanism sequence preserving authored order without fabricated metrics.</desc>',
        f'<line x1="204" y1="12" x2="204" y2="{end_y}" stroke="var(--ink, #1e293b)" stroke-width="2" />',
    ]
    for idx, st in enumerate(steps):
        feat = highlight is not None and idx == highlight
        y = start_y + idx * step_y
        cy = y + box_h // 2 + 8
        col = "var(--accent, #1d4ed8)" if feat else "var(--ink, #1e293b)"
        stroke_col = "var(--accent, #1d4ed8)" if feat else "var(--border, #cbd5e1)"
        sw = "2.5" if feat else "1.5"
        parts.append(
            f'<text x="178" y="{cy}" text-anchor="end" fill="{col}" font-family="var(--font-mono, monospace)" font-size="22" font-weight="700">{escape(st["code"])}</text>'
        )
        parts.append(
            f'<rect x="232" y="{y}" width="1428" height="{box_h}" rx="6" fill="var(--surface, #ffffff)" stroke="{stroke_col}" stroke-width="{sw}" />'
        )
        parts.append(
            f'<text x="262" y="{cy}" text-anchor="start" fill="{col}" font-size="25" font-weight="800">{escape(st["label"])}</text>'
        )
        lbl_w = cf.estimate_span_px(st["label"], 25.0, bold=True)
        det_x = max(610, min(920, int(262 + lbl_w + 48)))
        det_lines, _ = cf.wrap_semantic_lines(st["detail"], 21.0, float(1632 - det_x), bold=False)
        if len(det_lines) == 1:
            parts.append(f'<text x="{det_x}" y="{cy}" text-anchor="start" fill="var(--ink-muted, #475569)" font-size="21">{escape(det_lines[0])}</text>')
        else:
            y1 = y + max(26, box_h // 2 - 6)
            y2 = y1 + 26
            parts.append(f'<text x="{det_x}" y="{y1}" text-anchor="start" fill="var(--ink-muted, #475569)" font-size="20">{escape(det_lines[0])}</text>')
            parts.append(f'<text x="{det_x}" y="{y2}" text-anchor="start" fill="var(--ink-muted, #475569)" font-size="20">{escape(" ".join(det_lines[1:]))}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _render_process_pipeline_svg(steps: list[dict[str, str]], highlight: int | None, svg_prefix: str) -> str:
    n = len(steps)
    gap, left_0, total_w = 40, 36, 1624
    sw = int((total_w - (n - 1) * gap) // n)
    tid, did = f"{svg_prefix}-pp-t", f"{svg_prefix}-pp-d"
    parts = [
        f'<svg viewBox="0 0 1696 420" role="img" aria-labelledby="{tid} {did}">',
        f'<title id="{tid}">End-to-end engineering pipeline</title>',
        f'<desc id="{did}">Continuous {n}-stage architecture path from input to verified outcome.</desc>',
    ]
    for idx, st in enumerate(steps):
        feat = (highlight == idx) if highlight is not None else (idx == n - 1)
        sx = left_0 + idx * (sw + gap)
        stroke_col = "var(--accent, #7aa2f7)" if feat else "var(--border, #475569)"
        head_col = "var(--accent, #7aa2f7)" if feat else "var(--ink, #1e293b)"
        parts.append(f'<rect x="{sx}" y="34" width="{sw}" height="340" rx="8" fill="var(--surface, #171c24)" stroke="{stroke_col}" stroke-width="{2.6 if feat else 1.5}" />')
        parts.append(f'<text x="{sx + 22}" y="76" fill="{head_col}" font-family="var(--font-mono, monospace)" font-size="20" font-weight="700">{escape(st["code"])}</text>')
        lbl_lines, _ = cf.wrap_semantic_lines(st["label"], 25.0, float(sw - 44), bold=True)
        cur_y = 120
        if len(lbl_lines) > 2:
            raise ValueError(f"Process heading exceeds two lines at {st['code']}")
        for ln in lbl_lines:
            parts.append(f'<text x="{sx + 22}" y="{cur_y}" fill="var(--ink, #ecf0f7)" font-size="25" font-weight="800">{escape(ln)}</text>')
            cur_y += 32
        det_lines, _ = cf.wrap_semantic_lines(st["detail"], 20.0, float(sw - 44), bold=False)
        det_y = max(cur_y + 16, 196)
        if len(det_lines) > 5:
            raise ValueError(f"Process detail exceeds five lines at {st['code']}")
        for ln in det_lines:
            parts.append(f'<text x="{sx + 22}" y="{det_y}" fill="var(--ink-muted, #9aa5b8)" font-size="20">{escape(ln)}</text>')
            det_y += 29
        if idx < n - 1:
            nx = sx + sw + gap
            parts.append(f'<line x1="{sx + sw + 6}" y1="204" x2="{nx - 14}" y2="204" stroke="var(--accent, #7aa2f7)" stroke-width="3" />')
            parts.append(f'<polygon points="{nx - 5},204 {nx - 16},197 {nx - 16},211" fill="var(--accent, #7aa2f7)" />')
    parts.append("</svg>")
    return "".join(parts)


def render_non_comparison_page(
    story: dict[str, Any], *, direction: str, page_index: int, svg_prefix: str,
) -> tuple[str, dict[str, Any]]:
    kind = story["kind"]
    pages = story["pages_resolved"]
    p_meta = pages[page_index]
    pid, role = p_meta["id"], p_meta["role"]
    num_str = f"{page_index + 1:02d} / {len(pages):02d}"
    prot = story.get("protected_terms") or []
    extra_diags: list[dict[str, Any]] = []
    asset_status: str | None = None
    layout_geom: dict[str, Any] | None = None
    slide_meta: dict[str, Any] | None = None
    img_scene: dict[str, Any] | None = None
    img_scenes: list[dict[str, Any]] = []
    page_scenes: list[dict[str, Any]] = []

    if kind == "narrative":
        scenes_by_id = {sc["id"]: sc for sc in story["scenes_resolved"]}
        page_scenes = [scenes_by_id[sid] for sid in (p_meta.get("scene_refs") or []) if sid in scenes_by_id]
        if irefs := p_meta.get("image_refs"):
            img_scenes = [scenes_by_id[sid] for sid in irefs if sid in scenes_by_id]
        elif iref := p_meta.get("image_ref"):
            img_scene = scenes_by_id.get(iref)

    if role == "cover" and kind == "narrative" and img_scene is not None:
        inner_html, meta_out, plan, cover_diags = render_narrative_photo_cover(
            story, p_meta, img_scene, page_scenes, direction=direction, num_str=num_str, prot=prot,
        )
        layout_id, chart_type = meta_out["layout_id"], meta_out["chart_type"]
        asset_status, layout_geom, slide_meta = meta_out["asset_status"], meta_out["layout_geom"], meta_out.get("slide_meta")
        hl_idx = None
        extra_diags.extend(cover_diags)
    elif role == "evidence" and kind == "narrative" and len(img_scenes) == 2:
        inner_html, meta_out, plan, ev_diags = render_narrative_dual_photo_evidence(
            story, p_meta, img_scenes, page_scenes, direction=direction, num_str=num_str, svg_prefix=svg_prefix, prot=prot,
        )
        layout_id, chart_type = meta_out["layout_id"], meta_out["chart_type"]
        asset_status, layout_geom = meta_out["asset_status"], meta_out["layout_geom"]
        hl_idx = None
        extra_diags.extend(ev_diags)
    elif role == "evidence" and kind == "narrative" and img_scene is not None:
        inner_html, meta_out, plan, ev_diags = render_narrative_photo_evidence(
            story, p_meta, img_scene, page_scenes, direction=direction, num_str=num_str, svg_prefix=svg_prefix, prot=prot,
        )
        layout_id, chart_type = meta_out["layout_id"], meta_out["chart_type"]
        asset_status, layout_geom = meta_out["asset_status"], meta_out["layout_geom"]
        hl_idx = None
        extra_diags.extend(ev_diags)
    elif role == "interlude" and kind == "narrative":
        inner_html, meta_out, plan, int_diags = render_narrative_interlude(
            story, p_meta, page_scenes, direction=direction, num_str=num_str, prot=prot,
        )
        layout_id, chart_type = meta_out["layout_id"], meta_out["chart_type"]
        asset_status, layout_geom = meta_out["asset_status"], meta_out["layout_geom"]
        hl_idx = None
        extra_diags.extend(int_diags)
    else:
        if role == "cover":
            plan = cf.plan_headline_fit(
                p_meta["headline"], page_id=pid, role="cover", direction=direction,
                copy_policy=story.get("copy_policy", "strict"), protected_terms=prot,
                kicker=story["kicker"], subtitle=p_meta["takeaway"],
            )
            kicker_txt = plan.rewrite_diff["display_kicker"] if plan.rewrite_diff else story["kicker"]
            sub_txt = plan.rewrite_diff["display_subtitle"] if plan.rewrite_diff else p_meta["takeaway"]
            h_html = "<br>\n".join(escape(ln) for ln in plan.lines)
            layout_id, chart_type, hl_idx = f"{direction}-{kind}-cover", None, None
            metric_val, metric_lbl = str(story.get("metric") or "").strip(), str(story.get("metric_label") or "").strip()
            if metric_val and metric_lbl:
                m_fs = cf.fit_single_line_font_px(metric_val, 88, 46, 960.0)
                foot_html = (
                    f'<div class="st-metric-bar" data-fit-box="metric">'
                    f'<strong class="st-metric-val" style="font-size:{m_fs}px;">{escape(metric_val)}</strong>'
                    f'<span class="st-metric-lbl">{escape(metric_lbl)}</span></div>'
                )
            else:
                summary = (
                    " → ".join(f'{s["code"]} {s["label"]}' for s in story["steps_resolved"])
                    if kind == "process" else " · ".join(s["heading"] for s in page_scenes if s.get("heading"))
                )
                foot_html = f'<p class="st-pathway-summary" data-fit-box="pathway">{escape(summary)}</p>' if summary else ""
            body_html = (
                f'<div class="st-cover-wide"><div>'
                f'<h1 class="st-h1" data-fit-box="headline" style="font-size:{plan.font_size_px}px;line-height:{plan.line_height};max-width:{plan.max_width_px}px;">{h_html}</h1>'
                f'<p class="st-sub" data-fit-box="subtitle">{escape(sub_txt)}</p></div>{foot_html}</div>'
            )
        elif role == "evidence" and kind == "process":
            plan = cf.plan_headline_fit(p_meta["headline"], page_id=pid, role="evidence", direction=direction, copy_policy="strict", protected_terms=prot)
            kicker_txt, h_html = story["kicker"], "<br>\n".join(escape(ln) for ln in plan.lines)
            steps, hl_idx, zh = story["steps_resolved"], story.get("highlight"), story.get("lang") == "zh-CN"
            if direction == "editorial":
                layout_id, chart_type = "editorial-process-ledger", "process-table"
                c1, c2 = ("阶段编号与环节", "机制说明与边界") if zh else ("Stage", "Mechanism & Scope")
                featured = ' class="is-featured"'
                rows = "".join(f'<tr{featured if hl_idx == i else ""}><td><strong>{escape(s["code"])} · {escape(s["label"])}</strong></td><td>{escape(s["detail"])}</td></tr>' for i, s in enumerate(steps))
                vis = f'<table class="st-table"><thead><tr><th class="st-step-heading">{c1}</th><th>{c2}</th></tr></thead><tbody>{rows}</tbody></table>'
            elif direction == "swiss-research":
                layout_id, chart_type, vis = "research-process-rail", "process-swimlane-svg", _render_process_swimlane_svg(steps, hl_idx, svg_prefix)
            else:
                layout_id, chart_type, vis = "engineering-architecture-path", "process-pipeline-svg", _render_process_pipeline_svg(steps, hl_idx, svg_prefix)
            unit_txt = str(story.get("unit") or (f"{len(steps)} 步有序机制" if zh else f"{len(steps)} Ordered Stages")).strip()
            body_html = (
                f'<div class="st-ev-head"><h2 class="st-h2" data-fit-box="headline" style="font-size:{plan.font_size_px}px;line-height:{plan.line_height};">{h_html}</h2>'
                f'<span class="st-unit" data-fit-box="unit">{escape(unit_txt)}</span></div>'
                f'<div class="st-ev-body" data-fit-box="chart">{vis}</div>'
                f'<p class="st-source" data-fit-box="source">{escape(p_meta["takeaway"])}</p>'
            )
        elif role == "evidence" and kind == "narrative":
            plan = cf.plan_headline_fit(p_meta["headline"], page_id=pid, role="evidence", direction=direction, copy_policy="strict", protected_terms=prot)
            kicker_txt, h_html, hl_idx = story["kicker"], "<br>\n".join(escape(ln) for ln in plan.lines), None
            asset_status, chart_type = "fallback-typographic", "typographic-fallback"
            vis_scenes, cap_diags = cap_page_scenes_for_capacity(
                page_scenes, max_items=4, pid=pid, layout_label=f"{direction} typographic evidence",
            )
            extra_diags.append({
                "level": "info", "code": "missing_image_typographic_fallback", "page_id": pid, "element": "media",
                "reason": "No scene image supplied; switched to typographic composition without placeholder or fabricated logo.",
                "asset_brief": missing_asset_brief(story, p_meta, vis_scenes),
            })
            extra_diags.extend(cap_diags)
            if ov_tk := _check_static_text_overflow(p_meta["takeaway"], font_px=22.0, line_height=1.4, box_w=1696.0, box_y=972.0, max_bottom=1058.0, pid=pid, element="source"):
                extra_diags.append(ov_tk)
            if vis_scenes:
                est_typo_h = sum(
                    len(cf.wrap_semantic_lines(sc["heading"], 28.0, 900.0, bold=True)[0]) * 38.0
                    + len(cf.wrap_semantic_lines(sc["body"], 25.0, 900.0, bold=False)[0]) * 38.0 + 48.0
                    for sc in vis_scenes
                )
                if est_typo_h > 680.0:
                    extra_diags.append({
                        "level": "blocking", "code": "static_body_overflow", "page_id": pid, "element": "narrative",
                        "estimated_height_px": round(est_typo_h, 1), "max_height_px": 680.0,
                        "reason": f"Page {pid!r} typographic fallback body overflows vertical budget ({est_typo_h:.1f}px > 680.0px).",
                        "suggestion": f"Shorten scene copy on page {pid!r} or split across slides.",
                    })
            if not vis_scenes:
                layout_id = f"{direction}-typographic-fallback"
                body_html = (
                    f'<div class="st-ev-head"><h2 class="st-h2" data-fit-box="headline" style="font-size:{plan.font_size_px}px;line-height:{plan.line_height};">{h_html}</h2></div>'
                    f'<div class="st-ev-body" data-fit-box="narrative"><p class="st-sub" style="font-size:28px;">{escape(story["subtitle"])}</p></div>'
                    f'<p class="st-source" data-fit-box="source">{escape(p_meta["takeaway"])}</p>'
                )
            elif direction == "swiss-research":
                layout_id = "research-typographic-fallback"
                c1, c2 = ("叙事焦点", "核实事实与表达要点") if story.get("lang") == "zh-CN" else ("Focus", "Verified Narrative Detail")
                rows = "".join(f'<tr><td><strong>{escape(sc["heading"])}</strong></td><td>{escape(sc["body"])}</td></tr>' for sc in vis_scenes)
                vis = f'<table class="st-table"><thead><tr><th style="width:30%;">{c1}</th><th>{c2}</th></tr></thead><tbody>{rows}</tbody></table>'
                body_html = (
                    f'<div class="st-ev-head"><h2 class="st-h2" data-fit-box="headline" style="font-size:{plan.font_size_px}px;line-height:{plan.line_height};">{h_html}</h2></div>'
                    f'<div class="st-ev-body" data-fit-box="narrative">{vis}</div>'
                    f'<p class="st-source" data-fit-box="source">{escape(p_meta["takeaway"])}</p>'
                )
            elif direction == "engineering":
                layout_id = "engineering-typographic-fallback"
                as_steps = [{"code": f"N{i + 1:02d}", "label": sc["heading"], "detail": sc["body"]} for i, sc in enumerate(vis_scenes)]
                vis = _render_process_swimlane_svg(as_steps, 0, svg_prefix)
                body_html = (
                    f'<div class="st-ev-head"><h2 class="st-h2" data-fit-box="headline" style="font-size:{plan.font_size_px}px;line-height:{plan.line_height};">{h_html}</h2></div>'
                    f'<div class="st-ev-body" data-fit-box="narrative">{vis}</div>'
                    f'<p class="st-source" data-fit-box="source">{escape(p_meta["takeaway"])}</p>'
                )
            else:
                layout_id = "editorial-typographic-fallback"
                right_items = "".join(f'<div class="st-nar-scene"><h3 class="st-nar-h3">{escape(sc["heading"])}</h3><p class="st-nar-p">{escape(sc["body"])}</p></div>' for sc in vis_scenes)
                body_html = (
                    f'<div class="st-nar-typo-grid">'
                    f'<div data-col="left"><h2 class="st-h2" data-fit-box="headline" style="font-size:{plan.font_size_px}px;line-height:{plan.line_height};">{h_html}</h2>'
                    f'<p class="st-sub" style="font-size:25px;">{escape(story["subtitle"])}</p></div>'
                    f'<div data-col="right" data-fit-box="narrative">{right_items}</div></div>'
                    f'<p class="st-source" data-fit-box="source">{escape(p_meta["takeaway"])}</p>'
                )
            layout_geom = {
                "canvas": {"w": CANVAS_W, "h": CANVAS_H}, "mode": "typographic-fallback",
                "photo_frame": None, "image_bounds": None,
                "title_box": {"font_size_px": plan.font_size_px, "line_height": plan.line_height, "lines": list(plan.lines)},
                "text_box": None, "caption_box": None, "source_box": None,
            }
        else:
            plan = cf.plan_headline_fit(p_meta["headline"], page_id=pid, role="conclusion", direction=direction, copy_policy="strict", protected_terms=prot)
            kicker_txt, h_html, chart_type, hl_idx = story["kicker"], "<br>\n".join(escape(ln) for ln in plan.lines), None, None
            cls, layout_id = {
                "editorial": ("st-conc-ed", "editorial-marginal-thesis"),
                "swiss-research": ("st-conc-res", "research-callout-thesis"),
                "engineering": ("st-conc-eng", "engineering-action-thesis"),
            }.get(direction, ("st-conc-stg", "stage-centered-thesis"))
            if ov_tk := _check_static_text_overflow(
                p_meta["takeaway"], font_px=36.0, line_height=1.54, box_w=1080.0, box_y=360.0, max_bottom=940.0, pid=pid, element="takeaway",
            ):
                extra_diags.append(ov_tk)
            body_html = (
                f'<div class="{cls}"><h2 class="st-h2" data-fit-box="headline" style="font-size:{plan.font_size_px}px;line-height:{plan.line_height};">{h_html}</h2>'
                f'<p class="st-takeaway" data-fit-box="takeaway">{escape(p_meta["takeaway"])}</p></div>'
            )

        dir_border_cls = "editorial" if direction == "editorial" else ("swiss-research" if direction == "swiss-research" else "stage")
        nar_cls = " st-canvas-nar" if kind == "narrative" else ""
        inner_html = (
            f'<div class="st-canvas{nar_cls} st-dir-{dir_border_cls}">'
            f'<div class="st-folio" data-fit-box="folio"><span>{escape(kicker_txt)}</span><span class="st-folio-num">{num_str}</span></div>'
            f'{body_html}</div>'
        )

    all_diags = list(plan.diagnostics) + extra_diags
    eff_fit_status = "blocked" if any(d.get("level") == "blocking" for d in all_diags) else plan.fit_status
    rec: dict[str, Any] = {
        "id": pid, "role": role, "slide_number": page_index + 1, "direction": direction,
        "layout_id": layout_id, "chart_type": chart_type, "highlight_index": hl_idx,
        "title_lines": list(plan.lines), "font_size_px": plan.font_size_px,
        "source_refs": list(p_meta["source_refs"]), "fit_status": eff_fit_status,
        "attempted_fixes": list(plan.attempted_fixes), "diagnostics": all_diags,
    }
    if kind == "narrative":
        rec["scene_refs"] = list(p_meta.get("scene_refs") or [])
        rec["image_ref"] = p_meta.get("image_ref")
        rec["image_refs"] = list(p_meta.get("image_refs") or [])
        rec["image_binding"] = p_meta.get("image_binding")
        cap_ov = p_meta.get("image_captions") or {}
        if len(img_scenes) == 2:
            rec["image_sources"] = [
                {
                    "scene_id": sc["id"], "image": sc["image_label"],
                    "source_kind": sc["image_source_kind"], "mime": sc["image_mime"],
                    "image_sha256": sc["image_sha256"], "dimensions": list(sc["dimensions"]),
                    "caption": cap_ov.get(sc["id"]) or sc["caption"], "alt": sc["alt"],
                }
                for sc in img_scenes
            ]
        elif img_scene is not None:
            rec["image_source"] = {
                "scene_id": img_scene["id"], "image": img_scene["image_label"],
                "source_kind": img_scene["image_source_kind"], "mime": img_scene["image_mime"],
                "image_sha256": img_scene["image_sha256"], "dimensions": list(img_scene["dimensions"]),
                "caption": cap_ov.get(img_scene["id"]) or img_scene["caption"], "alt": img_scene["alt"],
            }
        if story.get("unused_image_scene_ids") and page_index == 0:
            rec["unused_image_scene_ids"] = list(story["unused_image_scene_ids"])
    if asset_status:
        rec["asset_status"] = asset_status
    if layout_geom is not None:
        rec["layout_geom"] = layout_geom
    if slide_meta is not None:
        rec["slide_meta"] = slide_meta
    if plan.rewrite_diff:
        rec["rewrite_diff"] = plan.rewrite_diff
    return inner_html, rec
