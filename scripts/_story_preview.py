"""Render the three-direction story comparison board using the shared 1920x1080 page renderer."""
from __future__ import annotations

from html import escape
from pathlib import Path
from string import Template
from typing import Any

import _cjk_fit as cf
import _color_oklch as okc
import verify_contrast as vc
from _story_kinds import (
    LAUNCH_V060_SPECS,
    extract_narrative_photo_seed_hex,
    resolve_slide_runtime_meta,
    select_board_page_indices,
)
from _story_renderers import (
    DIRECTION_SPECS,
    SHARED_STORY_SLIDE_CSS,
    atomic_publish_files,
    compute_page_fingerprints,
    compute_story_digest,
    compute_story_image_digests,
    load_and_normalize_story,
    render_story_page,
)
from deck_shell import _build_font_faces

_ASSETS = Path(__file__).resolve().parents[1] / "assets" / "previews"
DIRECTION_NAMES = tuple(spec["badge"] for spec in DIRECTION_SPECS)


def load_story(path: Path) -> dict[str, Any]:
    """Validate author-provided copy and return normalized story payload."""
    return load_and_normalize_story(path)


def prepare_story_directions(
    story: dict[str, Any] | None, directions: list[dict[str, Any]], *, brand_color: str | None, presets: list[str] | None,
) -> str | None:
    """Apply story-kind skin/palette defaults and return an optional photo-derived accent seed."""
    if story and story["kind"] != "comparison":
        for d, spec in zip(directions, LAUNCH_V060_SPECS):
            d.update({key: spec[key] for key in ("skin", "palette", "font_style")})
        if story["kind"] == "narrative" and story.get("has_images"):
            directions[1]["skin"] = "silk"
    if story is not None and story["kind"] == "narrative" and story.get("has_images") and not brand_color and not presets:
        return extract_narrative_photo_seed_hex(story)
    return None


def apply_photo_accent_harmonization(resolved: dict[str, Any], photo_seed_hex: str | None, idx: int) -> None:
    """Calibrate Swiss Research / Engineering accents to harmonize with photographic narrative assets."""
    if not photo_seed_hex or idx not in (2, 3):
        return
    min_cr = 5.0 if resolved["polarity"] == "light" else 5.8
    fb_acc = "#57534e" if resolved["polarity"] == "light" else "#9aa5ce"
    cal_hex, cal_ratio, _ = okc.calibrate_brand_accent_oklch(photo_seed_hex, resolved["bg"], fb_acc, min_ratio=min_cr)
    resolved["accent"] = cal_hex
    resolved["tokens"]["--well-accent"] = cal_hex
    resolved["tokens"]["--well-on-accent"] = "#14191f" if vc.relative_luminance(cal_hex) > 0.36 else "#ffffff"
    resolved["photo_accent_contrast"] = cal_ratio


def build_story_preview_manifest_fields(
    story: dict[str, Any], options_summary: list[dict[str, Any]], story_measurement: dict[str, Any],
) -> dict[str, Any]:
    """Build base64-free preview manifest metadata, input/image digests, and 4-layer status."""
    meas_summary = {k: story_measurement[k] for k in ("mode", "browser", "viewports_checked", "skipped_checks")}
    if "dom_completeness" in story_measurement:
        meas_summary["dom_completeness"] = story_measurement["dom_completeness"]
    dom_skipped = meas_summary["mode"] == "estimated"
    dom_codes = {"dom_box_overflow", "dom_measurement_incomplete"}
    dom_incomplete = bool((story_measurement.get("dom_completeness") or {}).get("errors"))
    passed_options = [str(o.get("id") or o.get("direction") or "") for o in options_summary if o.get("selectable", True)]
    blocked_options = [str(o.get("id") or o.get("direction") or "") for o in options_summary if not o.get("selectable", True)]
    static_blocked_options: list[str] = []
    dom_blocked_options: list[str] = []
    for o in options_summary:
        oid = str(o.get("id") or o.get("direction") or "")
        diags = o.get("diagnostics") or []
        has_dom_blk = any(d.get("code") in dom_codes for d in diags)
        if has_dom_blk:
            dom_blocked_options.append(oid)
        pages_o = o.get("pages")
        if isinstance(pages_o, list) and pages_o:
            has_static_blk = any(
                d.get("level") == "blocking" and d.get("code") not in dom_codes
                for pg in pages_o for d in (pg.get("diagnostics") or [])
            )
            if has_static_blk or (not o.get("selectable", True) and not has_dom_blk):
                static_blocked_options.append(oid)
        elif not o.get("selectable", True) and not has_dom_blk:
            static_blocked_options.append(oid)

    any_blocked = bool(blocked_options)
    all_blocked = bool(options_summary) and not passed_options
    if options_summary and len(static_blocked_options) == len(options_summary):
        static_fit = "blocked"
    elif static_blocked_options:
        static_fit = "partial_blocked"
    else:
        static_fit = "passed"

    if dom_skipped:
        dom_fit = "skipped"
    elif dom_incomplete:
        dom_fit = "failed"
    elif options_summary and len(dom_blocked_options) == len(options_summary):
        dom_fit = "blocked"
    elif dom_blocked_options:
        dom_fit = "partial_blocked"
    else:
        dom_fit = "passed"

    if all_blocked:
        preview_status = "blocked"
    elif dom_incomplete:
        preview_status = "failed"
    elif any_blocked:
        preview_status = "degraded_partial_blocked" if dom_skipped else "partial_blocked"
    else:
        preview_status = "degraded_static_only" if dom_skipped else "passed"
    return {
        "layout_contract_version": "0.6.0",
        "copy_policy": story.get("copy_policy", "strict"),
        "story_digest": compute_story_digest(story),
        "image_digests": compute_story_image_digests(story),
        "total_pages": len(story["pages_resolved"]),
        "board_page_ids": list(options_summary[0].get("board_page_ids") or []) if options_summary else [],
        "page_fingerprints": compute_page_fingerprints(story),
        "measurement": meas_summary,
        "verification_layers": {
            "preview": {
                "status": preview_status,
                "mode": meas_summary["mode"],
                "browser": meas_summary["browser"],
                "static_fit": static_fit,
                "dom_fit": dom_fit,
                "any_option_blocked": any_blocked,
                "passed_options": passed_options,
                "blocked_options": blocked_options,
                "static_blocked_options": static_blocked_options,
                "dom_blocked_options": dom_blocked_options,
                "skipped_checks": list(meas_summary["skipped_checks"]),
            },
            "html_stage": {"status": "skipped", "reason": "not_assembled_at_preview_stage"},
            "pptx_structure": {"status": "skipped", "reason": "not_compiled_at_preview_stage"},
            "office_render": {"status": "skipped", "reason": "native_office_slideshow_not_rendered"},
        },
    }


def _page_role_label(rec: dict[str, Any], *, zh: bool) -> str:
    role = rec["role"]
    if role == "cover":
        return "封面" if zh else "Cover"
    if role == "conclusion":
        return "结论" if zh else "Conclusion"
    if role == "interlude":
        return "过渡停顿" if zh else "Pause"
    if len(rec.get("image_refs") or []) >= 2:
        return "双图对照" if zh else "Dual Comparison"
    return "核心证据" if zh else "Evidence"


def _build_slide_card_html(
    story: dict[str, Any], option: dict[str, Any], inner_html: str, rec: dict[str, Any], *,
    total_pages: int, zoom_lbl: str, zh: bool, card_cls: str = "specimen", include_title: bool = False,
) -> str:
    s_num = int(rec["slide_number"])
    num_s = f"{s_num:02d} / {total_pages:02d}" if total_pages > 3 else f"{s_num:02d}"
    role_lbl = _page_role_label(rec, zh=zh)
    cap_label = f"{role_lbl} · {''.join(rec.get('title_lines') or [])}" if include_title else role_lbl
    zoom_data_lbl = f"{num_s} · {role_lbl}" if total_pages > 3 else role_lbl
    btn_lbl = escape(f"{zoom_lbl} · {option['badge']} · {zoom_data_lbl}", quote=True)
    diff_note = ""
    if card_cls == "specimen" and (diff := rec.get("rewrite_diff")):
        tag_txt = "改写对照" if zh else "Editable split"
        orig_len, disp_len = len(diff["original_title"]), len(diff["display_title"])
        eyebrow_info = f"眉题+{diff['extracted_eyebrow']}" if (zh and diff.get("extracted_eyebrow")) else (diff.get("extracted_eyebrow") or "")
        diff_note = f'<div class="rewrite-note"><strong>{tag_txt}</strong><span>{orig_len}→{disp_len} chars {escape(eyebrow_info)}</span></div>'
    rt_meta = resolve_slide_runtime_meta(story, rec)
    slide_style_parts: list[str] = []
    if rt_meta:
        bg_c = str(rt_meta.get("bg") or "#0e1622")
        if bg_img := str(rt_meta.get("bg_image") or "").strip():
            safe_u = bg_img.replace("\\", "\\\\").replace("'", "%27").replace('"', "%22")
            slide_style_parts.append(f"background:{bg_c} url('{safe_u}') center / cover no-repeat")
        elif rt_meta.get("bg"):
            slide_style_parts.append(f"background:{bg_c}")
        for mk, tk in (("bg", "--bg"), ("ink", "--ink"), ("ink_muted", "--ink-muted"), ("accent", "--accent"), ("surface", "--surface"), ("border", "--border")):
            if rt_meta.get(mk):
                slide_style_parts.append(f"{tk}:{rt_meta[mk]}")
        if rt_meta.get("ink"):
            slide_style_parts.append(f"color:{rt_meta['ink']}")
    slide_style_attr = f' style="{escape(";".join(slide_style_parts), quote=True)}"' if slide_style_parts else ""
    bg_alt_attr = f' data-bg-alt="{escape(str(rt_meta["bg_alt"]), quote=True)}"' if (rt_meta and rt_meta.get("bg_image") and rt_meta.get("bg_alt")) else ""
    return (
        f'<figure class="{card_cls}" data-page-id="{escape(rec["id"], quote=True)}">'
        f'<figcaption><span>{escape(num_s)}</span> {escape(cap_label)}</figcaption>'
        f'<div class="viewport">'
        f'<div class="slide-scale">'
        f'<article class="slide {rec["role"]}" data-page="{rec["role"]}" data-page-id="{escape(rec["id"], quote=True)}"{bg_alt_attr}{slide_style_attr}>{inner_html}</article>'
        f'</div>'
        f'<button type="button" class="open" aria-label="{btn_lbl}" aria-haspopup="dialog" data-label="{escape(zoom_data_lbl, quote=True)}"><span aria-hidden="true">↗</span></button>'
        f'</div>{diff_note}</figure>'
    )


def _render_direction_column(
    story: dict[str, Any], option: dict[str, Any], idx: int, labels: tuple[str, ...], *,
    showcase_indices: list[int],
) -> tuple[str, str]:
    _, _, _, zoom_lbl, blocked_lbl = labels
    zh = story.get("lang") == "zh-CN"
    spec = (DIRECTION_SPECS if story["kind"] == "comparison" else LAUNCH_V060_SPECS)[idx]
    option["badge"] = spec["badge"]
    dir_key = spec["direction"]
    title = escape(option["badge"])
    theme = option["theme"]
    _, disp_stack, body_stack, num_stack, mono_stack = _build_font_faces(option["font_style"])
    tokens = {
        "--surface": theme["surface"], "--bg": theme["bg"], "--ink": theme["ink"], "--ink-muted": theme["ink_muted"],
        "--accent": theme["accent"], "--border": theme["border"],
        "--font-display": disp_stack, "--font-sans": body_stack,
        "--font-num": num_stack, "--font-mono": mono_stack,
    }
    style_attr = escape(";".join(f"{k}:{v}" for k, v in tokens.items()), quote=True)

    pages_resolved = story["pages_resolved"]
    total_pages = len(pages_resolved)
    fps = compute_page_fingerprints(story)
    page_records: list[dict[str, Any]] = []
    rendered_htmls: list[str] = []
    diags: list[dict[str, Any]] = []
    for p_idx in range(total_pages):
        inner_html, rec = render_story_page(
            story, direction=dir_key, page_index=p_idx, svg_prefix=f"opt{idx + 1}p{p_idx + 1}"
        )
        rec["page_input_sha256"] = fps[p_idx]["page_input_sha256"]
        rec["referenced_scene_ids"] = list(fps[p_idx]["referenced_scene_ids"])
        page_records.append(rec)
        rendered_htmls.append(inner_html)
        diags.extend(rec["diagnostics"])

    specimens = [
        _build_slide_card_html(
            story, option, rendered_htmls[p_idx], page_records[p_idx],
            total_pages=total_pages, zoom_lbl=zoom_lbl, zh=zh, card_cls="specimen",
        )
        for p_idx in showcase_indices
    ]

    blocked = any(r["fit_status"] == "blocked" for r in page_records)
    has_warn = any(r["fit_status"] == "warning" for r in page_records)
    option["direction"] = dir_key
    option["selectable"] = not blocked
    option["fit_status"] = "blocked" if blocked else ("warning" if has_warn else "passed")
    option["total_pages"] = total_pages
    option["board_page_indices"] = list(showcase_indices)
    option["board_page_ids"] = [page_records[i]["id"] for i in showcase_indices]
    option["pages"] = page_records
    option["diagnostics"] = diags

    cap_key = ("narrative_caption_zh" if zh else "narrative_caption_en") if story["kind"] == "narrative" else ("caption_zh" if zh else "caption_en")
    caption = escape(spec.get(cap_key) or spec["caption_zh" if zh else "caption_en"])
    status_pill = f'<span class="status-pill is-blocked">{escape(blocked_lbl)}</span>' if blocked else ""
    sel_attr = "false" if blocked else "true"
    col_html = (
        f'<section class="direction {spec["css_class"]}" data-opt="{escape(option["id"], quote=True)}" data-selectable="{sel_attr}" style="{style_attr}">'
        f'<header class="direction-head"><span class="index">{chr(65 + idx)}</span><div class="head-copy"><h2>{title}{status_pill}</h2><p>{caption}</p></div></header>'
        f'{"".join(specimens)}</section>'
    )
    overview_dir_html = ""
    if total_pages > 3:
        ov_cards = [
            _build_slide_card_html(
                story, option, rendered_htmls[p_idx], page_records[p_idx],
                total_pages=total_pages, zoom_lbl=zoom_lbl, zh=zh, card_cls="overview-card", include_title=True,
            )
            for p_idx in range(total_pages)
        ]
        overview_dir_html = (
            f'<section class="overview-dir direction {spec["css_class"]}" data-opt="{escape(option["id"], quote=True)}" style="{style_attr}">'
            f'<h2>{title} · {total_pages}{" 页完整序列" if zh else "-Slide Full Sequence"}</h2>'
            f'<div class="overview-grid">{"".join(ov_cards)}</div></section>'
        )
    return col_html, overview_dir_html


def render_story_with_audit(
    story: dict[str, Any], options: list[dict[str, Any]], *,
    use_browser: bool = True, board_pages: list[str] | None = None,
) -> tuple[str, dict[str, Any]]:
    zh = story.get("lang") == "zh-CN"
    labels = ("封面", "核心证据", "结论", "放大", "存在阻断，不可选") if zh else (
        "Cover", "Evidence", "Conclusion", "Enlarge", "Blocked"
    )
    showcase_indices = select_board_page_indices(story, explicit_ids=board_pages)
    total_pages = len(story["pages_resolved"])
    rendered_pairs = [_render_direction_column(story, opt, i, labels, showcase_indices=showcase_indices) for i, opt in enumerate(options)]
    columns = [p[0] for p in rendered_pairs]
    overview_dirs = [p[1] for p in rendered_pairs if p[1]]
    cols = "".join(columns)
    if overview_dirs:
        shown_nums = "、".join(f"{i + 1:02d}" for i in showcase_indices)
        ov_title = f"整稿总览（共 {total_pages} 页 · 看板精选第 {shown_nums} 页）" if zh else f"Full Deck Overview ({total_pages} slides · Board features {', '.join(f'{i + 1:02d}' for i in showcase_indices)})"
        ov_note = "所有页面（含看板未重点展示的内页）均参与 1920×1080 正式版心渲染与越界检查，点击任意缩略图可放大核对。" if zh else "All pages (including inner slides not featured in the 3x3 board) are rendered and audited for overflow/overlap. Click any thumbnail to inspect."
        overview_html = f'<section class="board-overview"><div class="overview-head"><div class="eyebrow">FULL DECK OVERVIEW · {total_pages} SLIDES</div><h2>{escape(ov_title)}</h2><p>{escape(ov_note)}</p></div>{"".join(overview_dirs)}</section>'
    else:
        overview_html = ""
    intro_txt = (
        (f"精选第 {shown_nums} 页，下方可查看全部 {total_pages} 页。" if total_pages > 3 else "点击缩略图，查看文字大小与留白。")
        if zh else
        (f"Showing slides {', '.join(f'{i + 1:02d}' for i in showcase_indices)}. See all {total_pages} below." if total_pages > 3 else "Click a slide to inspect its type and spacing.")
    )
    tmpl = Template((_ASSETS / "story-board.html").read_text(encoding="utf-8"))
    html_text = tmpl.substitute(
        lang="zh-CN" if zh else "en",
        title=escape(story["title"]),
        shared_slide_css=SHARED_STORY_SLIDE_CSS,
        directions=cols,
        overview=overview_html,
        font_faces=_build_font_faces("sans")[0],
        heading="同题，三种讲法" if zh else "One story, three visual directions",
        intro=intro_txt + (" 放大后用 ← → 翻页，按 A / B / C 对照同一页，在底栏选稿。" if zh else " In preview, browse with ← →, compare with A / B / C and choose styles below the slide."),
        prev="上一页" if zh else "Previous slide",
        next="下一页" if zh else "Next slide",
        base_label="整稿风格" if zh else "Deck style",
        page_label="本页风格" if zh else "Slide style",
        inherit="跟随整稿" if zh else "Match deck",
        copy="复制选稿参数" if zh else "Copy selection flags",
        copied="已复制" if zh else "Copied",
        close="关闭预览" if zh else "Close preview",
    )
    measurement = cf.measure_html_fit(html_text, use_browser=use_browser)
    expected_page_ids = [str(p["id"]) for p in story["pages_resolved"]]
    expected_opt_ids = [str(o["id"]) for o in options]
    dom_incomplete_errs = cf.verify_dom_measurement_completeness(
        measurement, expected_page_ids=expected_page_ids, expected_option_ids=expected_opt_ids, context="preview_board",
    )
    if dom_incomplete_errs:
        for idx, opt in enumerate(options):
            opt_errs = [e for e in dom_incomplete_errs if f"option {opt['id']!r}" in e] or (
                dom_incomplete_errs if not any(f"option {o['id']!r}" in e for o in options for e in dom_incomplete_errs) else []
            )
            if not opt_errs:
                continue
            if opt["selectable"]:
                pill = f'<span class="status-pill is-blocked">{escape(labels[-1])}</span>'
                blocked = columns[idx].replace('data-selectable="true"', 'data-selectable="false"', 1)
                html_text = html_text.replace(columns[idx], blocked.replace("</h2>", pill + "</h2>", 1), 1)
            opt["selectable"] = False
            opt["fit_status"] = "blocked"
            opt.setdefault("diagnostics", []).append({
                "level": "blocking", "code": "dom_measurement_incomplete",
                "reason": "; ".join(opt_errs),
                "suggestion": "Verify every slide renders with non-zero geometry and matching data-page-id before selecting this direction.",
            })
    for view in measurement.get("views") or []:
        for sl in view.get("slides") or []:
            if not (sl.get("overflows") or sl.get("overlaps")):
                continue
            for idx, opt in enumerate(options):
                if opt["id"] == sl.get("opt"):
                    if opt["selectable"]:
                        pill = f'<span class="status-pill is-blocked">{escape(labels[-1])}</span>'
                        blocked = columns[idx].replace('data-selectable="true"', 'data-selectable="false"', 1)
                        html_text = html_text.replace(columns[idx], blocked.replace("</h2>", pill + "</h2>", 1), 1)
                    for page in opt["pages"]:
                        if page["id"] == sl.get("page_id"):
                            page["fit_status"] = "blocked"
                    opt["selectable"] = False
                    opt["fit_status"] = "blocked"
                    opt.setdefault("diagnostics", []).append({
                        "level": "blocking", "code": "dom_box_overflow", "page_id": sl.get("page_id"),
                        "view": view.get("view"), "overflows": sl.get("overflows"), "overlaps": sl.get("overlaps"),
                        "suggestion": "Allow copy_policy='editable' or shorten overflowing copy.",
                    })
    if not any(opt.get("selectable", True) for opt in options):
        reasons = "; ".join(
            f"{opt['id']}:{opt['diagnostics'][0].get('reason') or opt['diagnostics'][0].get('code')}"
            for opt in options if opt.get("diagnostics")
        )
        raise ValueError(f"All 3 story candidates failed blocking fit checks ({reasons})")
    return html_text, measurement


def render_story(story: dict[str, Any], options: list[dict[str, Any]], *, board_pages: list[str] | None = None) -> str:
    html_text, _ = render_story_with_audit(story, options, use_browser=False, board_pages=board_pages)
    return html_text
