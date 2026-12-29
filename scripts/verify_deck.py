#!/usr/bin/env python3
"""Structural, parity, and optional visual verification gate for otto-slide deliverables.

Verifies `web/index.html` and optional `dist/deck.pptx` (plus optional `--ref-dir` Stage-1
reference drafts) and writes a structured `verify/verification-report.json`:
  1. HTML static & accessibility audit via `lint_deck.py` (offline safety, contrast, SVG
     viewBox/a11y, anti-slop rules, floating bleed cutout heuristic).
  2. HTML <-> PPTX structural & copy parity via `extract_pptx_lite.py` + `html_to_pptx.audit_compiled_pptx`:
     checks slide count, editable slide text, table count, and image structure.
  3. Reference layout polarity & background parity via `measure_slide_layout.py` when
     `--ref-dir` and `Pillow` are present.
  4. Honest verification tier reporting (`structural_html`, `structural_pptx`, `ref_parity`,
     `browser_screenshots`), capturing Playwright screenshots when available unless `--skip-render` is set.

Usage:
  python scripts/verify_deck.py --html web/index.html [--pptx dist/deck.pptx] [--ref-dir assets/reference] [--out-dir verify] [--slides 1,2] [--skip-pptx] [--json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any
import zipfile

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
import _cdp_dom as cdp_dom
import _layout_guards as lg
import _pptx_copy_gate as copy_gate
from _pptx_parity import TransitionParity, replay_parity_source, verify_pptx_media
from _pptx_steps import expand_html_click_steps, map_source_slide_filter_to_frames
import _runtime_utils as ru
import extract_pptx_lite as epl
import html_to_pptx as h2p
import lint_deck as ld
import measure_slide_layout as msl
import media_tools as mt


def _parse_slide_filter(raw: str | None) -> set[int] | None:
    if not raw or not raw.strip():
        return None
    out: set[int] = set()
    for part in re.split(r"[,\s]+", raw.strip()):
        if not part:
            continue
        if "-" in part:
            lo, hi = part.split("-", 1)
            for k in range(int(lo), int(hi) + 1):
                out.add(k)
        else:
            out.add(int(part))
    return out or None


def _verify_slide_notes(
    *,
    s_num: int,
    h_sl: dict[str, Any],
    p_sl: dict[str, Any],
    fp: dict[str, Any] | None,
    strict_notes: bool,
    issues: list[str],
    warnings: list[str],
) -> None:
    is_followup = bool(fp and fp.get("is_followup_frame"))
    exp_notes = " ".join(str((fp.get("expected_notes") if fp else h_sl.get("notes")) or "").split())
    act_notes = " ".join(str(p_sl.get("notes") or "").split())
    if is_followup:
        if act_notes:
            issues.append(f"slide {s_num}: followup step frame duplicated speaker notes")
    elif strict_notes:
        if exp_notes and not act_notes:
            issues.append(f"slide {s_num}: pptx-missing-notes (HTML expects speaker notes, PPTX has none)")
        elif exp_notes and act_notes != exp_notes:
            issues.append(f"slide {s_num}: pptx-notes-mismatch (expected {exp_notes[:80]!r}, got {act_notes[:80]!r})")
        elif not exp_notes and act_notes:
            issues.append(f"slide {s_num}: pptx-unexpected-notes (HTML has no speaker notes, PPTX has {act_notes[:80]!r})")
    elif exp_notes and not act_notes:
        warnings.append(f"slide {s_num}: manifest PPTX omitted speaker notes present in HTML")


def _check_floating_bleed_cutouts(html_text: str) -> list[str]:
    """Flag cropped assets with 'bleed' in filename/class that lack edge anchoring (top/bottom/left/right: 0)."""
    issues: list[str] = []
    for m in re.finditer(r"<img\b([^>]+)>", html_text, re.I):
        attrs = m.group(1)
        if "bleed" not in attrs.lower():
            continue
        if not re.search(r"\b(?:top|bottom|left|right)\s*:\s*0(?:px|%)?\b", attrs, re.I):
            issues.append("floating-bleed-cutout: <img> marked as bleed lacks inline edge anchor (top/bottom/left/right: 0)")
    return issues


def verify_deliverables(
    html_path: Path,
    *,
    pptx_path: Path | None = None,
    ref_dir: Path | None = None,
    out_dir: Path | None = None,
    slides_filter: set[int] | None = None,
    skip_pptx: bool = False,
    skip_render: bool = False,
    offline: bool = True,
    expand_click_steps: bool | None = None,
) -> dict[str, Any]:
    html_abs = html_path.resolve()
    if not html_abs.is_file():
        raise FileNotFoundError(f"HTML file not found: {html_abs}")

    issues: list[str] = []
    warnings: list[str] = []
    verified_tiers: list[str] = ["structural_html"]
    tier_status: dict[str, dict[str, Any]] = {}

    # 1. Static HTML/SVG/WCAG lint
    lint_rep = ld.lint_deck_file(html_abs, offline=offline, strict_svg=True)
    html_static_errors = list(lint_rep["errors"])
    warnings.extend(lint_rep["warnings"])

    raw_html = html_abs.read_text(encoding="utf-8-sig", errors="replace")
    html_static_errors.extend(_check_floating_bleed_cutouts(raw_html))
    issues.extend(html_static_errors)
    tier_status["structural_html"] = {
        "status": "passed" if not html_static_errors else "failed",
        "reason": None if not html_static_errors else f"{len(html_static_errors)} static HTML/SVG/offline lint error(s)",
    }

    cw, ch = h2p.detect_canvas_size(raw_html)
    tokens, rules = h2p.parse_css_tokens_and_rules(raw_html)
    static_parser = h2p._StaticDeckParser(tokens, rules, cw, ch)
    static_parser.feed(raw_html)
    static_parser.close()
    html_slides = static_parser.slides
    if slides_filter is not None:
        unknown_slides = sorted(s for s in slides_filter if s < 1 or s > len(html_slides))
        if unknown_slides:
            issues.append(
                f"invalid --slides filter: slide(s) {unknown_slides} out of range (deck has {len(html_slides)} source slide(s))"
            )

    # 2. Optional Reference Draft Parity
    ref_summary: dict[str, Any] | None = None
    if ref_dir is None:
        tier_status["ref_parity"] = {"status": "skipped", "reason": "no_ref_dir"}
    elif not ref_dir.is_dir():
        tier_status["ref_parity"] = {"status": "skipped", "reason": "ref_dir_not_found"}
    elif not msl.HAS_PILLOW:
        tier_status["ref_parity"] = {"status": "skipped", "reason": "pillow_not_installed"}
    else:
        ref_imgs = msl.find_reference_slides(ref_dir)
        if not ref_imgs:
            tier_status["ref_parity"] = {"status": "skipped", "reason": "no_reference_slides"}
        else:
            verified_tiers.append("ref_parity")
            skel = msl.measure_deck_layout(ref_imgs)
            ref_summary = skel["deck_summary"]
            ref_errs_before = len(issues)
            for idx, r_sl in enumerate(skel["slides"]):
                s_num = idx + 1
                if slides_filter is not None and s_num not in slides_filter:
                    continue
                if idx < len(html_slides):
                    h_sl = html_slides[idx]
                    if r_sl["backdrop_recommendation"] == "clean_backdrop_plate" and not h_sl.get("bg_image"):
                        issues.append(
                            f"slide {s_num}: background-mismatch (reference requires clean_backdrop_plate bg_image)"
                        )
            tier_status["ref_parity"] = {
                "status": "passed" if len(issues) == ref_errs_before else "failed",
                "reason": None if len(issues) == ref_errs_before else "reference backdrop mismatch",
            }

    # 3. Optional Native PPTX Parity Audit (1:1 or progressive --expand-click-steps frame plan)
    pptx_report: dict[str, Any] | None = None
    text_parity: dict[str, Any] | None = None
    step_expansion_meta: dict[str, Any] | None = None
    predicted_pptx_mode = h2p._predict_dom_mode(no_browser=False)
    actual_pptx_mode: str | None = None
    if pptx_path is None or skip_pptx:
        reason = "skip_pptx_flag" if skip_pptx else "no_pptx_provided"
        tier_status["structural_pptx"] = {"status": "skipped", "reason": reason}
        tier_status["pptx_text_parity"] = {"status": "skipped", "reason": reason}
        tier_status["pptx_transition_parity"] = {"status": "skipped", "reason": reason}
    else:
        p_abs = pptx_path.resolve()
        if not p_abs.is_file():
            issues.append(f"PPTX file not found: {p_abs}")
            tier_status["structural_pptx"] = {"status": "failed", "reason": "pptx_file_not_found"}
            tier_status["pptx_text_parity"] = {"status": "skipped", "reason": "pptx_file_not_found"}
            tier_status["pptx_transition_parity"] = {"status": "skipped", "reason": "pptx_file_not_found"}
        else:
            verified_tiers.append("structural_pptx")
            app_meta = lg.read_pptx_app_metadata(p_abs)
            actual_pptx_mode = str(app_meta["compile_mode"] or "unknown")
            if actual_pptx_mode == "static-ooxml-fallback":
                warnings.append(
                    "degraded-to-static-ooxml: PPTX was compiled without live browser DOM measurement; "
                    "install 'playwright' or local Chrome/Edge for exact line-break geometry, or pass --no-browser if intentional"
                )
            eff_expand = expand_click_steps if expand_click_steps is not None else bool(app_meta["step_expanded"])
            parity_html = raw_html
            parity_slides = html_slides
            parity_filter = slides_filter
            frames_plan: list[dict[str, Any]] | None = None
            if eff_expand:
                parity_html, step_expansion_meta = expand_html_click_steps(raw_html)
                exp_toks, exp_rules = h2p.parse_css_tokens_and_rules(parity_html)
                exp_parser = h2p._StaticDeckParser(exp_toks, exp_rules, cw, ch)
                exp_parser.feed(parity_html)
                exp_parser.close()
                parity_slides = exp_parser.slides
                parity_filter = map_source_slide_filter_to_frames(slides_filter, step_expansion_meta)
                frames_plan = step_expansion_meta.get("frames") or None

            pptx_errs_before = len(issues)
            audit = h2p.audit_compiled_pptx(
                p_abs,
                expected_slides=len(parity_slides),
                expected_w_emu=h2p.px_emu(cw),
                expected_h_emu=h2p.px_emu(ch),
            )
            if app_meta.get("error"):
                audit["issues"].append(f"Invalid docProps/app.xml: {app_meta['error']}")
                audit["fatal_package_error"] = True
                audit["ok"] = False
            issues.extend(audit["issues"])
            pptx_report = audit

            extracted: dict[str, Any] | None = None
            if not audit.get("fatal_package_error"):
                try:
                    extracted = epl.extract_pptx_package(p_abs)
                except (OSError, zipfile.BadZipFile, ValueError) as exc:
                    issues.append(f"PPTX extraction aborted due to malformed or over-budget package: {exc}")
                    audit["fatal_package_error"] = True
                    audit["ok"] = False

            if extracted is None:
                tier_status["pptx_text_parity"] = {"status": "skipped", "reason": "malformed_or_over_budget_pptx"}
                tier_status["pptx_transition_parity"] = {"status": "skipped", "reason": "malformed_or_over_budget_pptx"}
            else:
                for brk in extracted.get("broken_images") or []:
                    b_sl = int(brk.get("slide") or 0)
                    if parity_filter is not None and b_sl not in parity_filter:
                        continue
                    issues.append(
                        f"slide {b_sl}: pptx-broken-image ({brk.get('role')}: {brk.get('reason')} rid={brk.get('rid')!r})"
                    )

                text_parity = copy_gate.check_copy(parity_html, extracted["slides"], parity_filter, frames_plan=frames_plan)
                if text_parity["checked_slides"]:
                    verified_tiers.append("pptx_text_parity")
                for missing in text_parity["missing"]:
                    text = missing["text"]
                    excerpt = text if len(text) <= 120 else text[:117] + "…"
                    src_note = ""
                    if frames_plan and 1 <= missing["slide"] <= len(frames_plan):
                        fp = frames_plan[missing["slide"] - 1]
                        src_note = f" [source slide {fp['source_slide']} frame {fp['frame_index'] + 1}/{fp['frame_count']}]"
                    issues.append(f"slide {missing['slide']}{src_note}: pptx-missing-text ({missing['kind']}) {excerpt!r}")
                for prem in text_parity.get("premature") or []:
                    text = prem["text"]
                    excerpt = text if len(text) <= 120 else text[:117] + "…"
                    src_note = ""
                    if frames_plan and 1 <= prem["slide"] <= len(frames_plan):
                        fp = frames_plan[prem["slide"] - 1]
                        src_note = f" [source slide {fp['source_slide']} frame {fp['frame_index'] + 1}/{fp['frame_count']}]"
                    issues.append(f"slide {prem['slide']}{src_note}: pptx-premature-text ({prem['kind']}) {excerpt!r}")

                if not text_parity["checked_slides"]:
                    skip_why = "no_matching_slides_in_filter" if parity_filter is not None else "no_slides"
                    tier_status["pptx_text_parity"] = {"status": "skipped", "reason": skip_why}
                elif text_parity["ok"]:
                    tier_status["pptx_text_parity"] = {"status": "passed", "reason": None}
                else:
                    tier_status["pptx_text_parity"] = {
                        "status": "failed",
                        "reason": f"{len(text_parity['missing'])} missing, {len(text_parity.get('premature') or [])} premature copy unit(s)",
                    }

                strict_notes = bool(eff_expand or actual_pptx_mode != "manifest")
                src_by_frame = (
                    {int(fp["frame_number"]): int(fp["source_slide"]) for fp in frames_plan}
                    if frames_plan else None
                )
                has_baked_meta = bool(app_meta.get("ambient_bg_baked")) or any(
                    v.get("source") == "baked" for v in (app_meta.get("slide_bg_map") or {}).values()
                )
                dom_measured, skip_reason, replay_warning = replay_parity_source(
                    html_abs, parity_slides, cw, ch, mode=actual_pptx_mode, grouping=app_meta.get("dom_text_grouping"),
                    expanded_html=parity_html if step_expansion_meta and step_expansion_meta.get("expanded_slides_added") else None,
                    lint_failed=bool(html_static_errors), skip_render=skip_render,
                    has_selection=bool(parity_slides) and (parity_filter is None or bool(parity_filter)),
                    bake_ambient_bg=has_baked_meta,
                    source_slide_by_frame=src_by_frame,
                )
                if replay_warning:
                    warnings.append(replay_warning)
                if app_meta.get("static_trails"):
                    for slide in parity_slides:
                        for element in slide["elements"]:
                            element.pop("light_trail",None)
                transitions = TransitionParity(parity_slides, actual_pptx_mode, measured=dom_measured)
                position_canvas = (cw, ch) if dom_measured or actual_pptx_mode in ('static-ooxml', 'static-ooxml-fallback') else None
                for idx, h_sl in enumerate(parity_slides):
                    s_num = idx + 1
                    if parity_filter is not None and s_num not in parity_filter:
                        continue
                    if idx >= len(extracted["slides"]):
                        break
                    p_sl = extracted["slides"][idx]
                    html_tbls = [e for e in h_sl["elements"] if e["kind"] == "table"]
                    if len(html_tbls) != len(p_sl["tables"]):
                        issues.append(
                            f"slide {s_num}: pptx-table-mismatch (HTML has {len(html_tbls)}, PPTX has {len(p_sl['tables'])})"
                        )
                    fp_cur = frames_plan[idx] if (frames_plan and idx < len(frames_plan)) else None
                    _verify_slide_notes(
                        s_num=s_num, h_sl=h_sl, p_sl=p_sl, fp=fp_cur,
                        strict_notes=strict_notes, issues=issues, warnings=warnings,
                    )
                    request = str(h_sl.get('transition') or 'auto').strip().lower()
                    issues.extend(transitions.check(idx, request, p_sl, followup=bool(fp_cur and fp_cur.get('is_followup_frame'))))
                media_issues, media_tier = verify_pptx_media(
                    p_abs, html_abs.parent, parity_slides, extracted["slides"],
                    parity_filter=parity_filter, frames_plan=frames_plan, app_meta=app_meta,
                    dom_measured=dom_measured, skip_reason=skip_reason, position_canvas=position_canvas,
                )
                issues.extend(media_issues)
                if fb_frames := media_tier.get("ambient_fallback_frames"):
                    warnings.append(
                        f"PPTX ambient bake partial fallback: {len(fb_frames)} eligible ambient frame(s) {fb_frames} used static fallback instead of baked WebGL capture"
                    )
                tier_status['pptx_media_parity'] = media_tier
                tier_status['pptx_transition_parity'] = transitions.status()
                if skip_reason and tier_status['pptx_transition_parity']['status'] == 'skipped':
                    tier_status['pptx_transition_parity']['reason'] = skip_reason
                if dom_measured:
                    for tier in ('pptx_media_parity', 'pptx_transition_parity'):
                        tier_status[tier]['engine'] = actual_pptx_mode
                for tier in ('pptx_media_parity', 'pptx_transition_parity'):
                    if tier_status[tier]['status'] == 'passed':
                        verified_tiers.append(tier)

            tier_status["structural_pptx"] = {
                "status": "passed" if len(issues) == pptx_errs_before else "failed",
                "reason": None if len(issues) == pptx_errs_before else "PPTX structure, geometry, or parity mismatch",
            }

    tier_status.setdefault('pptx_media_parity', dict(tier_status['pptx_transition_parity']))

    # 4. Optional Headless Browser Screenshot Capture (Playwright or zero-dep CDP + Pillow)
    rendered_shots: list[str] = []
    contact_sheet: str | None = None
    render_engine: str | None = None
    if out_dir is None:
        tier_status["browser_screenshots"] = {"status": "skipped", "reason": "no_out_dir"}
    else:
        out_abs = out_dir.resolve()
        out_abs.mkdir(parents=True, exist_ok=True)
        if skip_render:
            tier_status["browser_screenshots"] = {"status": "skipped", "reason": "skip_render_flag"}
        elif html_static_errors:
            tier_status["browser_screenshots"] = {"status": "skipped", "reason": "html_lint_failed"}
            warnings.append("headless screenshot capture skipped: static HTML/offline lint failed")
        elif not mt.HAS_PILLOW:
            tier_status["browser_screenshots"] = {"status": "skipped", "reason": "pillow_not_installed"}
        elif not h2p.HAS_PLAYWRIGHT and not ru.find_browser():
            tier_status["browser_screenshots"] = {"status": "skipped", "reason": "no_local_browser"}
        else:
            uri = html_abs.as_uri()
            shot_paths: list[Path] = []
            last_render_err: Exception | None = None
            if h2p.HAS_PLAYWRIGHT and h2p.pw_sync is not None:
                try:
                    with h2p.pw_sync.sync_playwright() as p:
                        browser = ru.launch_chromium(p, headless=True)
                        ctx = browser.new_context(
                            viewport={"width": cw, "height": ch},
                            device_scale_factor=1,
                            offline=offline,
                            reduced_motion="reduce",
                        )
                        page = ctx.new_page()
                        for idx in range(1, len(html_slides) + 1):
                            if slides_filter is not None and idx not in slides_filter:
                                continue
                            h2p._pw_goto_slide(page, uri, idx, reload=not shot_paths)
                            sp = out_abs / f"html-s{idx:02d}.png"
                            page.screenshot(path=str(sp))
                            shot_paths.append(sp)
                        ctx.close()
                        browser.close()
                    if shot_paths:
                        render_engine = "playwright"
                except Exception as exc:
                    last_render_err = exc
                    shot_paths.clear()
            if not shot_paths and ru.find_browser():
                try:
                    with cdp_dom.CdpBrowserSession(cw, ch, offline=offline) as sess:
                        for idx in range(1, len(html_slides) + 1):
                            if slides_filter is not None and idx not in slides_filter:
                                continue
                            sess.goto_slide(uri, idx)
                            sp = out_abs / f"html-s{idx:02d}.png"
                            sp.write_bytes(sess.screenshot_png())
                            shot_paths.append(sp)
                    warnings.extend(sess.cleanup_warnings)
                    if shot_paths:
                        render_engine = "cdp"
                except Exception as exc:
                    last_render_err = exc
                    shot_paths.clear()
            if shot_paths:
                rendered_shots.extend(str(sp) for sp in shot_paths)
                verified_tiers.append("browser_screenshots")
                sheet_p = out_abs / "html-overview.png"
                mt.stitch_contact_sheet(shot_paths, sheet_p, cols=min(2, len(shot_paths)))
                contact_sheet = str(sheet_p)
                tier_status["browser_screenshots"] = {"status": "passed", "engine": render_engine, "reason": None}
            else:
                err_msg = str(last_render_err) if last_render_err is not None else "no slides matched filter"
                tier_status["browser_screenshots"] = {"status": "skipped", "reason": f"browser_launch_or_capture_failed: {err_msg}"}
                if last_render_err is not None:
                    warnings.append(f"headless screenshot capture skipped: {last_render_err}")

    tier_status["soffice_pptx_render"] = {
        "status": "skipped",
        "reason": "native_office_slideshow_not_rendered_by_verify_deck",
    }

    pptx_fidelity: dict[str, Any] | None = None
    if actual_pptx_mode:
        is_dom_compiled = actual_pptx_mode in ("dom-playwright", "dom-cdp")
        pptx_fidelity = {
            "exact_dom_geometry": is_dom_compiled,
            "compile_mode": actual_pptx_mode,
            "approximations": (
                []
                if is_dom_compiled
                else [
                    "Compiled without live browser DOM measurement; text wrapping/heights and CSS gradient scrims are approximated statically while foreground picture aspect ratios and full-bleed backgrounds are preserved."
                ]
            ),
        }

    # Explicit 4-layer delivery verification report (preview / html_stage / pptx_structure / office_render)
    preview_layer: dict[str, Any] = {"status": "skipped", "reason": "no_story_lock_adjacent_to_html"}
    lock_cand = html_abs.parent / "story-lock.json"
    if lock_cand.is_file():
        try:
            lock_obj = json.loads(lock_cand.read_text(encoding="utf-8"))
            if isinstance(lock_obj, dict):
                actual_html_sha = hashlib.sha256(html_abs.read_bytes()).hexdigest()
                locked_html_sha = str(lock_obj.get("deck_html_sha256") or "")
                locked_html_name = str(lock_obj.get("deck_html_file") or "")
                if not locked_html_sha or locked_html_sha != actual_html_sha or (locked_html_name and locked_html_name != html_abs.name):
                    preview_layer = {
                        "status": "skipped",
                        "consistency": "unmatched_lockfile",
                        "reason": "adjacent_story_lock_does_not_match_verified_html",
                        "expected_html_file": locked_html_name or None,
                        "expected_html_sha256": locked_html_sha or None,
                        "actual_html_sha256": actual_html_sha,
                    }
                else:
                    init_pc = lock_obj.get("initial_preview_consistency") or lock_obj.get("preview_consistency") or {}
                    pc = lock_obj.get("preview_consistency") or {}
                    stale_pgs = list(lock_obj.get("stale_pages") or [])
                    diverged_pgs = list(lock_obj.get("diverged_from_preview_pages") or pc.get("diverged_pages") or [])
                    sync_st = str(lock_obj.get("story_sync_status") or "synced")
                    if stale_pgs or sync_st == "partial_stale":
                        preview_layer = {
                            "status": "failed",
                            "consistency": "partial_stale",
                            "initial_preview_verified": bool(init_pc.get("verified")),
                            "diverged_pages": diverged_pgs,
                            "story_sync_status": sync_st,
                            "stale_pages": stale_pgs,
                            "reason": f"stale_unupdated_pages: {stale_pgs}",
                        }
                        issues.append(
                            f"story-lock.json reports partial_stale deck with unupdated stale page(s): {stale_pgs}"
                        )
                    elif diverged_pgs or pc.get("status") == "diverged_after_local_edit":
                        preview_layer = {
                            "status": "skipped",
                            "consistency": "diverged_after_local_edit",
                            "initial_preview_verified": bool(init_pc.get("verified")),
                            "diverged_pages": diverged_pgs,
                            "story_sync_status": sync_st,
                            "stale_pages": [],
                            "reason": "deck_modified_via_update_page_since_initial_preview",
                        }
                    elif isinstance(pc, dict) and pc.get("verified") is True:
                        preview_layer = {
                            "status": "passed",
                            "consistency": pc.get("status", "verified"),
                            "initial_preview_verified": True,
                            "diverged_pages": [],
                            "story_sync_status": sync_st,
                            "stale_pages": [],
                            "reason": None,
                        }
                    elif isinstance(pc, dict) and pc:
                        preview_layer = {
                            "status": "skipped",
                            "consistency": pc.get("status", "unverified_legacy_manifest"),
                            "initial_preview_verified": False,
                            "unverified_parts": list(pc.get("unverified_parts") or []),
                            "story_sync_status": sync_st,
                            "stale_pages": [],
                            "reason": pc.get("message") or "legacy_preview_missing_digests",
                        }
                    else:
                        preview_layer = {"status": "skipped", "reason": "story_lock_missing_preview_consistency"}
        except (OSError, ValueError):
            preview_layer = {"status": "skipped", "reason": "unreadable_story_lock"}

    st_html = tier_status["structural_html"]
    st_shot = tier_status["browser_screenshots"]
    html_skipped = [f"browser_screenshots({st_shot.get('reason')})"] if st_shot["status"] == "skipped" else []
    if st_html["status"] == "failed" or st_shot["status"] == "failed":
        html_layer_status = "failed"
    elif st_shot["status"] == "skipped":
        html_layer_status = "degraded_static_only"
    else:
        html_layer_status = st_html["status"]
    html_stage_layer: dict[str, Any] = {
        "status": html_layer_status,
        "mode": f"browser-{st_shot.get('engine') or 'cdp'}" if st_shot["status"] == "passed" else "static-only",
        "structural_html": st_html["status"],
        "browser_screenshots": st_shot["status"],
        "skipped_checks": html_skipped,
    }

    pptx_subkeys = ("structural_pptx", "pptx_text_parity", "pptx_media_parity", "pptx_transition_parity")
    pptx_skipped = [f"{k}({tier_status[k].get('reason')})" for k in pptx_subkeys if k in tier_status and tier_status[k]["status"] == "skipped"]
    st_pptx = tier_status["structural_pptx"]
    if st_pptx["status"] == "skipped":
        pptx_layer: dict[str, Any] = {
            "status": "skipped",
            "compile_mode": None,
            "exact_dom_geometry": False,
            "reason": st_pptx.get("reason"),
            "skipped_checks": pptx_skipped,
        }
    else:
        any_pptx_fail = any(tier_status.get(k, {}).get("status") == "failed" for k in pptx_subkeys)
        pptx_layer = {
            "status": "failed" if any_pptx_fail else "passed",
            "compile_mode": actual_pptx_mode,
            "exact_dom_geometry": bool(pptx_fidelity and pptx_fidelity.get("exact_dom_geometry")),
            "reason": None if not any_pptx_fail else "pptx_audit_or_parity_failed",
            "skipped_checks": pptx_skipped,
        }

    verification_layers: dict[str, Any] = {
        "preview": preview_layer,
        "html_stage": html_stage_layer,
        "pptx_structure": pptx_layer,
        "office_render": dict(tier_status["soffice_pptx_render"]),
    }

    if preview_layer.get("status") == "failed" and not any("partial_stale" in i or "preview" in i.lower() for i in issues):
        issues.append(f"preview verification layer failed: {preview_layer.get('reason') or preview_layer.get('consistency')}")
    ok = len(issues) == 0
    passed_list = [k for k, v in tier_status.items() if v["status"] == "passed"]
    skipped_list = [f"{k}({v['reason']})" for k, v in tier_status.items() if v["status"] == "skipped"]
    delivery_summary = (
        f"status={'OK' if ok else 'FAIL'}; pptx_mode={actual_pptx_mode or 'none'} "
        f"(predicted={predicted_pptx_mode}); passed=[{', '.join(passed_list)}]; "
        f"skipped=[{', '.join(skipped_list)}]; note=browser_screenshots render HTML stage, not native PowerPoint/WPS slideshow."
    )
    report: dict[str, Any] = {
        "verification_ok": ok,
        "status": "OK" if ok else "FAIL",
        "html": str(html_abs),
        "pptx": str(pptx_path.resolve()) if (pptx_path and not skip_pptx) else None,
        "slide_count": len(html_slides),
        "pptx_slide_count": pptx_report["slide_count"] if pptx_report else None,
        "predicted_pptx_mode": predicted_pptx_mode,
        "actual_pptx_mode": actual_pptx_mode,
        "pptx_fidelity": pptx_fidelity,
        "step_expansion": step_expansion_meta,
        "canvas": {"width": cw, "height": ch},
        "verified_tiers": verified_tiers,
        "unverified_tiers": [
            t for t in ("browser_screenshots", "soffice_pptx_render", "pptx_transition_parity", "pptx_media_parity")
            if t in tier_status and tier_status[t]['status'] == 'skipped'
        ],
        "tier_status": tier_status,
        "verification_layers": verification_layers,
        "delivery_summary": delivery_summary,
        "pptx_audit": pptx_report,
        "pptx_text_parity": text_parity,
        "ref_summary": ref_summary,
        "screenshots": rendered_shots,
        "contact_sheet": contact_sheet,
        "issues": issues,
        "warnings": warnings,
    }
    if out_dir is not None:
        rep_file = out_dir.resolve() / "verification-report.json"
        rep_file.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        report["report_path"] = str(rep_file)
    return report


def main(argv: list[str] | None = None) -> int:
    ru.configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Verify otto-slide HTML deck and native .pptx deliverables.")
    parser.add_argument("--html", type=Path, required=True, help="Assembled web/index.html")
    parser.add_argument("--pptx", type=Path, default=None, help="Optional compiled dist/deck.pptx")
    parser.add_argument("--ref-dir", type=Path, default=None, help="Optional Stage-1 assets/reference directory")
    parser.add_argument("--out-dir", type=Path, default=None, help="Directory for verification report and screenshots")
    parser.add_argument("--slides", type=str, default=None, help="Comma/range filter of 1-based source HTML slides (auto-maps to expanded frames when --expand-click-steps is active)")
    step_grp = parser.add_mutually_exclusive_group()
    step_grp.add_argument("--expand-click-steps", dest="expand_click_steps", action="store_true", default=None, help="Verify PPTX against progressive click/focus step-expanded frames (auto-detected from PPTX metadata by default)")
    step_grp.add_argument("--no-expand-click-steps", dest="expand_click_steps", action="store_false", help="Force 1:1 slide count parity even if PPTX metadata marks step expansion")
    parser.add_argument("--skip-pptx", action="store_true", help="Verify HTML only")
    parser.add_argument("--skip-render", action="store_true", help="Skip browser screenshots and source DOM replay for PPTX parity")
    parser.add_argument("--allow-remote", action="store_true", help="Allow external HTTP(S) font/media links")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    args = parser.parse_args(argv)

    try:
        rep = verify_deliverables(
            args.html,
            pptx_path=args.pptx,
            ref_dir=args.ref_dir,
            out_dir=args.out_dir,
            slides_filter=_parse_slide_filter(args.slides),
            skip_pptx=args.skip_pptx,
            skip_render=args.skip_render,
            offline=not args.allow_remote,
            expand_click_steps=args.expand_click_steps,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        vl = rep.get("verification_layers") or {}
        l_str = ",".join(f"{k}:{(vl.get(k) or {}).get('status', 'unknown')}" for k in ("preview", "html_stage", "pptx_structure", "office_render"))
        print(
            f"verify_deck: verification_ok={rep['verification_ok']} slides={rep['slide_count']} "
            f"layers=[{l_str}] tiers={','.join(rep['verified_tiers'])} issues={len(rep['issues'])}"
        )
        for iss in rep["issues"]:
            print(f"  [ISSUE] {iss}", file=sys.stderr)
        for wrn in rep["warnings"]:
            print(f"  [WARN] {wrn}", file=sys.stderr)
    return 0 if rep["verification_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
