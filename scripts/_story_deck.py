#!/usr/bin/env python3
"""Preview-to-deck materializer and stable-page-ID incremental updater for v0.6.0 story decks.

Pure Python 3.10+ standard library. Consumes preview JSON + story JSON to write editable
`web/slides/*.html`, `web/theme.json`, `web/story-lock.json`, and assembled `web/index.html`.
Enforces preview-to-deck geometry/input consistency, locked fragment-set integrity, shared-scene
stale tracking, manual-edit conflict protection, full-deck fit verification, and atomic rollback.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import tempfile
from typing import Any

import _cjk_fit as cf
import _color_oklch as okc
import _runtime_utils as ru
from _story_kinds import resolve_slide_runtime_meta
from _story_renderers import (
    DIRECTION_BY_ID,
    DIRECTION_SPECS,
    SHARED_STORY_SLIDE_CSS,
    _assert_no_ancestor_links,
    _is_link_or_reparse_point,
    atomic_publish_files,
    build_slide_fragment_text,
    compute_page_fingerprints,
    compute_story_digest,
    compute_story_image_digests,
    load_and_normalize_story,
    render_story_page,
)
import verify_contrast as vc


def _is_valid_sha256_hex(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdefABCDEF" for c in value)


def _validate_slide_fragment_path(
    slides_dir: Path, fname: str, *, ctx: str, allowed_suffixes: tuple[str, ...] = (".html", ".htm", ".json"),
) -> Path:
    """Strictly ensure a slide fragment filename is a single basename whose direct parent is slides_dir (P1-01)."""
    if (
        not isinstance(fname, str)
        or not fname
        or fname in (".", "..")
        or any(ch in fname for ch in ("/", "\\", ":", "\x00"))
        or Path(fname).name != fname
        or len(Path(fname).parts) != 1
        or Path(fname).suffix.lower() not in allowed_suffixes
    ):
        raise ValueError(
            f"Invalid slide fragment filename {fname!r} for {ctx}: "
            f"must be a single filename inside {slides_dir} ending with one of {list(allowed_suffixes)}"
        )
    slides_lex = Path(os.path.abspath(str(slides_dir)))
    frag_lex = Path(os.path.abspath(str(slides_lex / fname)))
    if os.path.normcase(str(frag_lex.parent)) != os.path.normcase(str(slides_lex)):
        raise ValueError(f"Slide fragment path {frag_lex} escapes slides directory {slides_lex}")
    return frag_lex


def _assert_distinct_output_paths(
    role_paths: list[tuple[str, Path]], *, slides_dir: Path, non_slide_roles: set[str],
) -> None:
    """Refuse any cross-role output path collision or non-slide output placed inside slides_dir (P0-01)."""
    slides_lex = Path(os.path.abspath(str(slides_dir)))
    slides_norm = os.path.normcase(str(slides_lex))
    seen_lex: dict[str, tuple[str, Path]] = {}
    seen_res: dict[str, tuple[str, Path]] = {}
    for role, raw_p in role_paths:
        p_lex = Path(os.path.abspath(str(raw_p)))
        lex_key = os.path.normcase(str(p_lex))
        if role in non_slide_roles:
            if lex_key == slides_norm:
                raise ValueError(f"Output path collision: {role} ({p_lex}) equals slides directory ({slides_lex})")
            try:
                Path(lex_key).relative_to(Path(slides_norm))
                raise ValueError(
                    f"Output path collision: {role} ({p_lex}) must not reside inside slides directory ({slides_lex})"
                )
            except ValueError as exc:
                if "Output path collision:" in str(exc):
                    raise
        if lex_key in seen_lex:
            prev_role, _ = seen_lex[lex_key]
            raise ValueError(
                f"Output path collision between {prev_role} and {role} at {p_lex}; "
                "refusing to overwrite protected slide, theme, or lockfile."
            )
        seen_lex[lex_key] = (role, p_lex)
        if p_lex.parent.exists():
            res_key = os.path.normcase(str(p_lex.parent.resolve() / p_lex.name))
            if res_key in seen_res:
                prev_role, _ = seen_res[res_key]
                raise ValueError(
                    f"Output path collision between {prev_role} and {role} at {p_lex}; "
                    "refusing to overwrite protected slide, theme, or lockfile."
                )
            seen_res[res_key] = (role, p_lex)


def parse_page_overrides(specs: list[str] | None) -> dict[str, str]:
    overrides: dict[str, str] = {}
    for raw in specs or []:
        parts = [item.strip() for item in raw.split(",")]
        if not any(parts):
            raise ValueError(f"Invalid empty --page-override {raw!r} (expected '<page_id_or_role>=<option_id>')")
        for tok in parts:
            if not tok:
                continue
            if "=" not in tok:
                raise ValueError(f"Invalid --page-override {tok!r} (expected '<page_id_or_role>=<option_id>')")
            lhs, rhs = (x.strip() for x in tok.split("=", 1))
            if not lhs or not rhs:
                raise ValueError(f"Invalid --page-override {tok!r}")
            overrides[lhs] = rhs
    return overrides


def _apply_brand_to_theme(theme: dict[str, Any], brand_color: str | None) -> dict[str, Any]:
    out = json.loads(json.dumps(theme))
    if not brand_color:
        return out
    cal_hex, cal_ratio, _ = okc.calibrate_brand_accent_oklch(brand_color, out["bg"], out["accent"], min_ratio=4.5)
    out["accent"] = cal_hex
    out.setdefault("tokens", {})["--well-accent"] = cal_hex
    out["tokens"]["--well-on-accent"] = "#14191f" if vc.relative_luminance(cal_hex) > 0.36 else "#ffffff"
    out["brand_accent_contrast"] = cal_ratio
    return out


def _build_deck_verification_layers(
    *, preview_consistency: dict[str, Any], fit_meas: dict[str, Any],
    stale_pages: list[str] | None = None,
) -> dict[str, Any]:
    meas = {k: fit_meas[k] for k in ("mode", "browser", "viewports_checked", "skipped_checks")}
    dom_skipped = meas["mode"] == "estimated"
    stale_list = list(stale_pages or [])
    if stale_list:
        pv_status = "failed"
    elif preview_consistency.get("verified"):
        pv_status = "passed"
    else:
        pv_status = "skipped"
    return {
        "preview": {
            "status": pv_status,
            "consistency": preview_consistency.get("status"),
            "initial_preview_verified": bool(
                preview_consistency.get("initial_preview_verified", preview_consistency.get("verified", False))
            ),
            "diverged_pages": list(preview_consistency.get("diverged_pages") or []),
            "stale_pages": stale_list,
            "unverified_parts": list(preview_consistency.get("unverified_parts") or []),
            "reason": None if pv_status == "passed" else preview_consistency.get("message"),
        },
        "html_stage": {
            "status": "degraded_static_only" if dom_skipped else "passed",
            "mode": meas["mode"],
            "browser": meas["browser"],
            "static_fit": "passed",
            "dom_fit": "skipped" if dom_skipped else "passed",
            "skipped_checks": list(meas["skipped_checks"]),
        },
        "pptx_structure": {"status": "skipped", "reason": "not_compiled_by_deck_shell"},
        "office_render": {"status": "skipped", "reason": "native_office_slideshow_not_rendered"},
    }


def _values_equal_with_tol(a: Any, b: Any, *, tol: float = 0.05) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) <= tol
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a.keys()) != set(b.keys()):
            return False
        return all(_values_equal_with_tol(a[k], b[k], tol=tol) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return False
        return all(_values_equal_with_tol(x, y, tol=tol) for x, y in zip(a, b))
    return a == b


def _diff_layout_geom(prev_g: Any, cur_g: Any) -> list[str]:
    if prev_g is None and cur_g is None:
        return []
    if not isinstance(prev_g, dict) or not isinstance(cur_g, dict):
        return ["layout_geom presence mismatch"]
    keys = sorted(set(prev_g.keys()) | set(cur_g.keys()))
    diffs: list[str] = []
    for k in keys:
        if not _values_equal_with_tol(prev_g.get(k), cur_g.get(k), tol=0.05):
            diffs.append(f"layout_geom.{k}")
    return diffs


def _check_preview_consistency(
    manifest: dict[str, Any],
    story: dict[str, Any],
    base_opt: dict[str, Any],
    preview_json_path: Path,
) -> dict[str, Any]:
    """Compare current story & image bytes against preview manifest digests; disclose unverified parts honestly."""
    legacy_theme_only = "pages" not in base_opt
    cur_digest = compute_story_digest(story)
    cur_imgs = compute_story_image_digests(story)
    cur_fps = compute_page_fingerprints(story)
    prev_digest = manifest.get("story_digest")

    if not prev_digest:
        unverified = ["story_digest", "image_digests", "page_order_and_copy", "page_layouts", "page_geometry"]
        return {
            "status": "unverified_legacy_manifest",
            "verified": False,
            "initial_preview_verified": False,
            "legacy_theme_only": legacy_theme_only,
            "unverified_parts": unverified,
            "diverged_pages": [],
            "stale_pages": [],
            "story_digest": cur_digest,
            "message": (
                "Preview manifest lacks story_digest/image_digests (legacy format); "
                f"proceeded with legacy path; unverified parts: {', '.join(unverified)}."
            ),
        }

    diffs: list[str] = []
    missing_parts: list[str] = []
    prev_imgs = manifest.get("image_digests")
    if isinstance(prev_imgs, dict):
        for sid in sorted(set(prev_imgs) - set(cur_imgs)):
            diffs.append(f"image removed from scene {sid!r} ({prev_imgs[sid].get('image', '')})")
        for sid in sorted(set(cur_imgs) - set(prev_imgs)):
            diffs.append(f"image added to scene {sid!r} ({cur_imgs[sid].get('image', '')})")
        for sid in sorted(set(prev_imgs) & set(cur_imgs)):
            old_m, new_m = prev_imgs[sid], cur_imgs[sid]
            old_sha, new_sha = str(old_m.get("sha256") or ""), str(new_m.get("sha256") or "")
            if old_sha != new_sha:
                old_lbl, new_lbl = str(old_m.get("image") or ""), str(new_m.get("image") or "")
                if old_lbl == new_lbl:
                    diffs.append(
                        f"image content changed under same filename for scene {sid!r} "
                        f"({new_lbl}: sha256 {old_sha[:12]} -> {new_sha[:12]})"
                    )
                else:
                    diffs.append(
                        f"image replaced for scene {sid!r} ({old_lbl} [{old_sha[:12]}] -> {new_lbl} [{new_sha[:12]}])"
                    )
    else:
        missing_parts.append("image_digests")

    prev_fps = manifest.get("page_fingerprints")
    if isinstance(prev_fps, list) and len(prev_fps) > 0:
        prev_ids = [str(p.get("id")) for p in prev_fps]
        cur_ids = [str(p["id"]) for p in cur_fps]
        if prev_ids != cur_ids:
            if set(prev_ids) == set(cur_ids):
                diffs.append(f"page order changed ({prev_ids} -> {cur_ids})")
            else:
                removed = sorted(set(prev_ids) - set(cur_ids))
                added = sorted(set(cur_ids) - set(prev_ids))
                diffs.append(f"page list changed (removed={removed}, added={added})")
        prev_by_id = {str(p.get("id")): p for p in prev_fps}
        for cfp in cur_fps:
            pid = str(cfp["id"])
            pfp = prev_by_id.get(pid)
            if pfp is None:
                continue
            page_notes: list[str] = []
            if pfp.get("role") != cfp.get("role"):
                page_notes.append(f"role {pfp.get('role')!r} -> {cfp.get('role')!r}")
            if pfp.get("image_ref") != cfp.get("image_ref"):
                page_notes.append(f"image_ref {pfp.get('image_ref')!r} -> {cfp.get('image_ref')!r}")
            old_irs, new_irs = list(pfp.get("image_refs") or []), list(cfp.get("image_refs") or [])
            if old_irs != new_irs:
                if sorted(old_irs) == sorted(new_irs) and len(old_irs) == 2:
                    page_notes.append(f"image_refs order swapped ({old_irs} -> {new_irs})")
                else:
                    page_notes.append(f"image_refs {old_irs} -> {new_irs}")
            if (pfp.get("image_captions") or {}) != (cfp.get("image_captions") or {}):
                page_notes.append("image_captions changed")
            if pfp.get("headline") != cfp.get("headline"):
                page_notes.append("headline changed")
            if pfp.get("takeaway") != cfp.get("takeaway"):
                page_notes.append("takeaway/source changed")
            if pfp.get("notes") != cfp.get("notes"):
                page_notes.append("notes changed")
            if list(pfp.get("scene_refs") or []) != list(cfp.get("scene_refs") or []):
                page_notes.append(f"scene_refs {pfp.get('scene_refs')} -> {cfp.get('scene_refs')}")
            if not page_notes and pfp.get("page_input_sha256") != cfp.get("page_input_sha256"):
                page_notes.append("referenced scene copy, caption, callout, or photo policy changed")
            if page_notes:
                diffs.append(f"page {pid!r}: {', '.join(page_notes)}")
    else:
        missing_parts.append("page_fingerprints")

    if not isinstance(base_opt.get("pages"), list) or len(base_opt.get("pages") or []) != len(cur_fps):
        missing_parts.extend(["page_layouts", "page_geometry"])

    if str(prev_digest) != cur_digest and not diffs:
        diffs.append(f"story input digest changed ({str(prev_digest)[:12]} -> {cur_digest[:12]})")

    if diffs:
        raise ValueError(
            f"Stale story preview ({preview_json_path}): current story differs from previewed inputs — "
            f"{'; '.join(diffs)}. Re-run preview_styles.py --story to refresh the preview before materializing."
        )

    if missing_parts:
        dedup_missing = list(dict.fromkeys(missing_parts))
        return {
            "status": "unverified_partial_manifest",
            "verified": False,
            "initial_preview_verified": False,
            "legacy_theme_only": legacy_theme_only,
            "unverified_parts": dedup_missing,
            "diverged_pages": [],
            "stale_pages": [],
            "story_digest": cur_digest,
            "message": (
                f"Preview manifest matched story_digest but omitted required verification section(s): "
                f"{', '.join(dedup_missing)}; cannot claim full preview parity."
            ),
        }

    return {
        "status": "verified",
        "verified": True,
        "initial_preview_verified": True,
        "legacy_theme_only": legacy_theme_only,
        "unverified_parts": [],
        "diverged_pages": [],
        "stale_pages": [],
        "story_digest": cur_digest,
        "message": "Preview story_digest, image_digests, page order, layouts, and layout_geom match current story.",
    }


def _verify_rendered_matches_preview(rec: dict[str, Any], chosen_opt: dict[str, Any], idx: int) -> None:
    """Confirm materialized layout, image selection, font size, line-breaks, and layout_geom match preview (BC-06)."""
    prev_pages = chosen_opt.get("pages")
    if not isinstance(prev_pages, list) or idx >= len(prev_pages):
        raise ValueError(
            f"Preview-to-deck parity error: preview option {chosen_opt.get('id')!r} lacks page record for index {idx} ({rec['id']!r})."
        )
    prev = prev_pages[idx]
    mismatches: list[str] = []
    for fld in (
        "id", "role", "slide_number", "direction", "layout_id", "chart_type",
        "highlight_index", "font_size_px", "title_lines", "image_ref", "image_refs", "asset_status",
    ):
        if (fld in prev or fld in rec) and not _values_equal_with_tol(prev.get(fld), rec.get(fld), tol=0.05):
            mismatches.append(f"{fld} ({prev.get(fld)!r} -> {rec.get(fld)!r})")
    mismatches.extend(_diff_layout_geom(prev.get("layout_geom"), rec.get("layout_geom")))
    if mismatches:
        raise ValueError(
            f"Preview-to-deck parity mismatch on page {rec['id']!r}: {', '.join(mismatches)}. "
            "Refresh preview_styles.py --story before materializing."
        )


def _resolve_parse_slide_fn(parse_slide_fn: Any) -> Any:
    if parse_slide_fn is not None:
        return parse_slide_fn
    import deck_shell as ds_mod  # local import avoids circular import at module load time

    return ds_mod.parse_slide_fragment_html


def materialize_story_deck(
    *,
    preview_json_path: Path,
    story_path: Path,
    select_option: str,
    slides_out_dir: Path,
    theme_out_path: Path,
    deck_out_path: Path,
    compose_fn: Any,
    page_overrides: dict[str, str] | None = None,
    brand_color: str | None = None,
    use_browser: bool = True,
) -> dict[str, Any]:
    manifest = ru.load_json_file(preview_json_path, label="Story preview JSON")
    if not isinstance(manifest, dict) or not isinstance(manifest.get("options"), list):
        raise ValueError(f"Preview JSON ({preview_json_path}) must contain an 'options' array")
    story = load_and_normalize_story(story_path)
    opt_by_id: dict[str, dict[str, Any]] = {}
    for opt in manifest["options"]:
        if isinstance(opt, dict) and opt.get("id"):
            opt_by_id[str(opt["id"])] = opt
            if opt.get("direction"):
                opt_by_id[str(opt["direction"])] = opt
    if select_option not in opt_by_id:
        raise ValueError(f"Unknown --select option {select_option!r} (available: {sorted(opt_by_id)})")
    base_opt = opt_by_id[select_option]
    if base_opt.get("selectable") is False:
        raise ValueError(f"Selected option {select_option!r} has blocking fit errors and cannot be materialized")

    preview_consistency = _check_preview_consistency(manifest, story, base_opt, preview_json_path)
    legacy_theme_only = bool(preview_consistency["legacy_theme_only"])
    base_dir_key = str(base_opt.get("direction") or DIRECTION_BY_ID.get(str(base_opt["id"]), DIRECTION_SPECS[1])["direction"])
    theme_cfg = _apply_brand_to_theme(dict(base_opt["theme"]), brand_color)

    cur_fps = compute_page_fingerprints(story)
    cur_img_digests = compute_story_image_digests(story)
    cur_digest = compute_story_digest(story)

    overrides = dict(page_overrides or {})
    valid_page_ids = {str(p["id"]) for p in story["pages_resolved"]}
    valid_roles = {str(p["role"]) for p in story["pages_resolved"]}
    valid_targets = valid_page_ids | valid_roles
    if unknown_ov := sorted(k for k in overrides if k not in valid_targets):
        raise ValueError(
            f"Unknown --page-override target(s) {unknown_ov} "
            f"(valid page IDs: {sorted(valid_page_ids)}; valid roles: {sorted(valid_roles)})"
        )
    for ov_k, ov_v in sorted(overrides.items()):
        if ov_v not in opt_by_id:
            raise ValueError(
                f"Unknown --page-override option {ov_v!r} for target {ov_k!r} (available: {sorted(opt_by_id)})"
            )
        if opt_by_id[ov_v].get("selectable") is False:
            raise ValueError(f"Override option {ov_v!r} for target {ov_k!r} has blocking fit errors")
    staged_fragments: list[tuple[str, str, dict[str, Any]]] = []
    slide_objs: list[dict[str, Any]] = []
    for idx, p_meta in enumerate(story["pages_resolved"]):
        ov_target = overrides.get(p_meta["id"]) or overrides.get(p_meta["role"])
        chosen_opt = base_opt
        if ov_target:
            if ov_target not in opt_by_id:
                raise ValueError(f"Unknown override option {ov_target!r} for page {p_meta['id']!r}")
            chosen_opt = opt_by_id[ov_target]
            if chosen_opt.get("selectable") is False:
                raise ValueError(f"Override option {ov_target!r} for page {p_meta['id']!r} has blocking fit errors")
        dir_key = str(chosen_opt.get("direction") or DIRECTION_BY_ID.get(str(chosen_opt["id"]), {"direction": base_dir_key})["direction"])
        inner_html, rec = render_story_page(story, direction=dir_key, page_index=idx, svg_prefix=f"s{idx + 1:02d}")
        if rec["fit_status"] == "blocked":
            diag = rec["diagnostics"][0]["reason"] if rec["diagnostics"] else "headline_overflow"
            raise ValueError(f"Page {rec['id']} (slide {idx + 1}) blocked: {diag}")
        if preview_consistency["verified"]:
            _verify_rendered_matches_preview(rec, chosen_opt, idx)
        fname = f"s{idx + 1:02d}-{rec['id']}.html"
        rt_meta = resolve_slide_runtime_meta(story, rec)
        frag_txt = build_slide_fragment_text(inner_html, rec, notes=p_meta["notes"], slide_meta=rt_meta)
        rec["fragment_file"] = fname
        rec["fragment_sha256"] = hashlib.sha256(frag_txt.encode("utf-8")).hexdigest()
        rec["page_input_sha256"] = cur_fps[idx]["page_input_sha256"]
        rec["referenced_scene_ids"] = list(cur_fps[idx]["referenced_scene_ids"])
        rec["scene_digests"] = dict(cur_fps[idx]["scene_digests"])
        rec["sync_status"] = "synced"
        staged_fragments.append((fname, frag_txt, rec))
        slide_objs.append({
            **rt_meta,
            "slide_number": rec["slide_number"], "id": rec["id"], "include_header": False,
            "visual_role": rec["role"], "css": SHARED_STORY_SLIDE_CSS, "html": inner_html, "notes": p_meta["notes"],
        })

    # Assemble and verify the complete candidate deck in an isolated temp dir before touching any output path
    expected_mat_ids = [str(p["id"]) for p in story["pages_resolved"]]
    with tempfile.TemporaryDirectory(prefix="otto-mat-") as td:
        tmp_check = Path(td) / "index.html"
        compose_res = compose_fn(slides=slide_objs, out_path=tmp_check, theme=theme_cfg, title=story["title"], ratio="16:9", lang=story["lang"])
        deck_html_bytes = tmp_check.read_bytes()
        fit_meas = cf.measure_html_fit(deck_html_bytes.decode("utf-8"), use_browser=use_browser, viewports=((1920, 1080),), check_zoom_dialog=False)
    if dom_missing := cf.verify_dom_measurement_completeness(fit_meas, expected_page_ids=expected_mat_ids, context="materialize_story_deck"):
        raise ValueError(f"Deck DOM verification incomplete; refusing to report passed or publish: {'; '.join(dom_missing)}")
    for v in fit_meas.get("views") or []:
        for sl in v.get("slides") or []:
            if sl.get("overflows") or sl.get("overlaps"):
                raise ValueError(f"Page {sl.get('page_id')} failed stage DOM fit check: overflows={sl.get('overflows')} overlaps={sl.get('overlaps')}")

    slides_out_lex = Path(os.path.abspath(str(slides_out_dir)))
    theme_out_lex = Path(os.path.abspath(str(theme_out_path)))
    deck_out_lex = Path(os.path.abspath(str(deck_out_path)))
    lock_path = slides_out_lex.parent / "story-lock.json"
    for p_chk, lbl in ((slides_out_lex, "slides_out_dir"), (theme_out_lex, "theme_out_path"), (deck_out_lex, "deck_out_path"), (lock_path, "story-lock.json")):
        _assert_no_ancestor_links(p_chk, action=f"publish {lbl}")
    deck_out_abs = deck_out_lex
    deck_html_sha = hashlib.sha256(deck_html_bytes).hexdigest()
    theme_json_txt = json.dumps(theme_cfg, ensure_ascii=False, indent=2) + "\n"
    verification_layers = _build_deck_verification_layers(preview_consistency=preview_consistency, fit_meas=fit_meas)
    lock_payload = {
        "layout_contract_version": "0.6.0",
        "legacy_theme_only": legacy_theme_only,
        "deck_html_file": deck_out_abs.name,
        "deck_html_sha256": deck_html_sha,
        "initial_preview_consistency": preview_consistency,
        "preview_consistency": preview_consistency,
        "diverged_from_preview_pages": [],
        "selected_option": str(base_opt["id"]),
        "default_direction": base_dir_key,
        "copy_policy": story["copy_policy"],
        "story_digest": cur_digest,
        "latest_input_story_digest": cur_digest,
        "story_sync_status": "synced",
        "stale_pages": [],
        "image_digests": cur_img_digests,
        "theme_sha256": hashlib.sha256(theme_json_txt.encode("utf-8")).hexdigest(),
        "font_style": theme_cfg.get("font_style", "sans"),
        "measurement": {k: fit_meas[k] for k in ("mode", "browser", "viewports_checked", "skipped_checks", "dom_completeness") if k in fit_meas},
        "verification_layers": verification_layers,
        "pages": [rec for _, _, rec in staged_fragments],
    }
    lock_bytes = (json.dumps(lock_payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

    # Validate every generated slide fragment filename stays strictly inside slides_out_lex (P1-01)
    # and ensure zero cross-role output collisions across deck/theme/lock/slides (P0-01)
    publish_map: dict[Path, bytes] = {}
    path_roots: dict[Path, Path] = {}
    role_paths: list[tuple[str, Path]] = [
        ("deck_out_path", deck_out_abs),
        ("theme_out_path", theme_out_lex),
        ("story-lock.json", lock_path),
    ]
    for fname, frag_txt, rec in staged_fragments:
        frag_lex = _validate_slide_fragment_path(slides_out_lex, fname, ctx=f"page {rec['id']!r}", allowed_suffixes=(".html",))
        publish_map[frag_lex] = frag_txt.encode("utf-8")
        path_roots[frag_lex] = slides_out_lex
        role_paths.append((f"slide fragment {fname}", frag_lex))
    publish_map[theme_out_lex] = theme_json_txt.encode("utf-8")
    publish_map[deck_out_abs] = deck_html_bytes
    publish_map[lock_path] = lock_bytes
    path_roots[theme_out_lex] = theme_out_lex.parent
    path_roots[deck_out_abs] = deck_out_abs.parent
    path_roots[lock_path] = lock_path.parent
    _assert_distinct_output_paths(
        role_paths, slides_dir=slides_out_lex, non_slide_roles={"deck_out_path", "theme_out_path", "story-lock.json"},
    )

    # Enforce strict file ownership before mutating slides_out_dir (R2-03 / BC-04 / BC-05 / P0 / P1):
    # Only replace or remove regular files explicitly registered in the prior story-lock.json
    # whose valid 64-hex fragment_sha256 still matches disk bytes. Never follow symlinks/junctions
    # or delete untracked user files (e.g. my-notes.json, backup.html) or user-modified fragments.
    prior_locked_shas: dict[str, str] = {}
    prior_missing_sha: set[str] = set()
    if lock_path.is_file():
        try:
            prior_lock = ru.load_json_file(lock_path, label="Existing story lock JSON")
            if isinstance(prior_lock, dict):
                for pr in prior_lock.get("pages") or []:
                    if isinstance(pr, dict) and pr.get("fragment_file"):
                        ff = str(pr["fragment_file"])
                        _validate_slide_fragment_path(slides_out_lex, ff, ctx="prior story-lock.json entry")
                        sha_val = pr.get("fragment_sha256")
                        if _is_valid_sha256_hex(sha_val):
                            prior_locked_shas[ff] = str(sha_val)
                        else:
                            prior_missing_sha.add(ff)
        except Exception as exc:
            raise ValueError(
                f"Existing story lockfile {lock_path} is unreadable or invalid; refusing to overwrite or clean {slides_out_lex}: {exc}"
            ) from exc

    keep_names = {fname for fname, _, _ in staged_fragments}
    stale_files_to_remove: list[Path] = []
    ownership_conflicts: list[str] = []
    if slides_out_lex.is_dir():
        for existing in sorted(slides_out_lex.iterdir(), key=lambda p: p.name):
            if _is_link_or_reparse_point(existing):
                ownership_conflicts.append(f"symlink/reparse point {existing.name!r} (refusing to follow or remove)")
                continue
            if not existing.is_file() or existing.suffix.lower() not in {".html", ".htm", ".json"}:
                continue
            ename = existing.name
            if ename in prior_missing_sha:
                ownership_conflicts.append(
                    f"locked fragment {ename!r} is missing valid fragment_sha256 in {lock_path.name} "
                    "(cannot verify manual edits; restore story-lock.json or materialize to a clean output directory)"
                )
                continue
            locked_sha = prior_locked_shas.get(ename)
            if locked_sha is None:
                ownership_conflicts.append(f"untracked file {ename!r}")
                continue
            raw_b = existing.read_bytes()
            d_sha = hashlib.sha256(raw_b).hexdigest()
            n_sha = hashlib.sha256(raw_b.replace(b"\r\n", b"\n")).hexdigest()
            if d_sha != locked_sha and n_sha != locked_sha:
                ownership_conflicts.append(
                    f"user-modified locked fragment {ename!r} (expected {locked_sha[:12]}, found {d_sha[:12]})"
                )
                continue
            if ename not in keep_names:
                rem_lex = _validate_slide_fragment_path(slides_out_lex, ename, ctx="obsolete locked fragment")
                stale_files_to_remove.append(rem_lex)
                path_roots[rem_lex] = slides_out_lex
    if ownership_conflicts:
        raise ValueError(
            f"Refusing to overwrite or delete unmanaged/user-modified/unsafe file(s) in {slides_out_lex}: "
            f"{'; '.join(ownership_conflicts)}. Move or remove them, restore story-lock.json, or choose a clean output directory."
        )
    atomic_publish_files(publish_map, remove_paths=stale_files_to_remove, path_roots=path_roots)

    final_compose = {**compose_res, "out": str(deck_out_abs)}
    return {
        **final_compose,
        "selected_option": str(base_opt["id"]),
        "legacy_theme_only": legacy_theme_only,
        "initial_preview_consistency": preview_consistency,
        "preview_consistency": preview_consistency,
        "lock_file": str(lock_path.resolve()),
        "measurement": lock_payload["measurement"],
        "verification_layers": verification_layers,
        "pages": lock_payload["pages"],
    }


def update_story_deck_pages(
    *,
    slides_dir: Path,
    theme_path: Path,
    story_path: Path,
    page_ids: list[str],
    deck_out_path: Path,
    load_slides_fn: Any,
    compose_fn: Any,
    use_browser: bool = True,
    parse_slide_fn: Any = None,
) -> dict[str, Any]:
    slides_dir_lex = Path(os.path.abspath(str(slides_dir)))
    theme_lex = Path(os.path.abspath(str(theme_path)))
    deck_out_lex = Path(os.path.abspath(str(deck_out_path)))
    lock_path = slides_dir_lex.parent / "story-lock.json"
    for p_chk, lbl in ((slides_dir_lex, "slides_dir"), (deck_out_lex, "deck_out_path"), (lock_path, "story-lock.json")):
        _assert_no_ancestor_links(p_chk, action=f"update {lbl}")
    if not lock_path.is_file():
        raise ValueError(f"Missing story lockfile {lock_path} (materialize with --from-story-preview first)")
    if not slides_dir_lex.is_dir():
        raise ValueError(f"Slides directory not found: {slides_dir}")
    slides_dir = slides_dir_lex
    lock_data = ru.load_json_file(lock_path, label="Story lock JSON")
    theme_cfg = ru.load_json_file(theme_path, label="Theme JSON")
    new_theme_sha = hashlib.sha256((json.dumps(theme_cfg, ensure_ascii=False, indent=2) + "\n").encode("utf-8")).hexdigest()
    theme_changed = (new_theme_sha != lock_data.get("theme_sha256")) or (theme_cfg.get("font_style") != lock_data.get("font_style"))

    story = load_and_normalize_story(story_path)
    locked_pages = [dict(p) for p in (lock_data.get("pages") or [])]
    locked_by_id = {str(p["id"]): p for p in locked_pages}
    if not page_ids:
        raise ValueError("--update-page requires at least one stable page ID")
    if unknown := [pid for pid in page_ids if pid not in locked_by_id]:
        raise ValueError(f"Unknown --update-page id(s) {unknown} (known page IDs: {sorted(locked_by_id)})")

    locked_order = [str(p["id"]) for p in locked_pages]
    cur_order = [str(p["id"]) for p in story["pages_resolved"]]
    if locked_order != cur_order:
        raise ValueError(
            f"Story page order or set changed since materialization ({locked_order} -> {cur_order}); "
            "--update-page updates existing pages in place. Re-run preview_styles.py and --from-story-preview."
        )

    # Strict locked fragment-set integrity verification (BC-04 / P1-01 / P0-01):
    # no missing, empty, mismatched, escaping, symlinked, or stray files; reject cross-role output path collisions
    parse_fn = _resolve_parse_slide_fn(parse_slide_fn)
    expected_fnames: list[str] = []
    locked_frag_paths: dict[str, Path] = {}
    disk_raw_by_pid: dict[str, bytes] = {}
    parsed_disk_by_pid: dict[str, dict[str, Any]] = {}
    for idx, prev_rec in enumerate(locked_pages):
        pid = str(prev_rec["id"])
        fname = str(prev_rec.get("fragment_file") or "").strip()
        if not fname:
            raise ValueError(f"Story lockfile missing fragment_file for page {pid!r} (slide {idx + 1})")
        frag_path = _validate_slide_fragment_path(slides_dir, fname, ctx=f"locked page {pid!r} (slide {idx + 1})")
        expected_fnames.append(fname)
        locked_frag_paths[pid] = frag_path
        if _is_link_or_reparse_point(frag_path):
            raise ValueError(
                f"Locked slide fragment for page {pid!r} is a symlink/reparse point ({frag_path}); "
                "refusing to follow or overwrite target."
            )
        if not frag_path.is_file():
            raise ValueError(
                f"Locked slide fragment missing for page {pid!r} (slide {idx + 1}): expected {frag_path}. "
                "Restore missing fragment or re-materialize the deck."
            )
        raw_bytes = frag_path.read_bytes()
        if not raw_bytes.strip():
            raise ValueError(f"Locked slide fragment is empty for page {pid!r} (slide {idx + 1}): {frag_path}")
        try:
            parsed = parse_fn(raw_bytes.decode("utf-8"), default_slide_number=idx + 1, source_name=fname)
        except Exception as exc:
            raise ValueError(f"Locked slide fragment unreadable for page {pid!r} ({fname}): {exc}") from exc
        if int(parsed.get("slide_number") or 0) != idx + 1:
            raise ValueError(
                f"Locked slide fragment {fname!r} slide_number mismatch for page {pid!r} "
                f"(expected {idx + 1}, found {parsed.get('slide_number')!r})"
            )
        if str(parsed.get("id") or "") != pid:
            raise ValueError(
                f"Locked slide fragment {fname!r} stable id mismatch (expected {pid!r}, found {parsed.get('id')!r})"
            )
        if not str(parsed.get("html") or "").strip():
            raise ValueError(f"Locked slide fragment {fname!r} for page {pid!r} has empty slide HTML")
        disk_raw_by_pid[pid] = raw_bytes
        parsed_disk_by_pid[pid] = parsed

    if len(set(expected_fnames)) != len(expected_fnames):
        raise ValueError(f"Story lockfile contains duplicate fragment_file entries: {expected_fnames}")
    upd_role_paths: list[tuple[str, Path]] = [
        ("deck_out_path", deck_out_lex),
        ("theme_path", theme_lex),
        ("story-lock.json", lock_path),
    ] + [(f"locked slide fragment {pid} ({locked_frag_paths[pid].name})", locked_frag_paths[pid]) for pid in locked_order]
    _assert_distinct_output_paths(
        upd_role_paths, slides_dir=slides_dir, non_slide_roles={"deck_out_path", "theme_path", "story-lock.json"},
    )
    expected_set = set(expected_fnames)
    stray_symlinks = sorted(p.name for p in slides_dir.iterdir() if _is_link_or_reparse_point(p))
    if stray_symlinks:
        raise ValueError(
            f"Symlink/reparse entry/entries found in {slides_dir}: {stray_symlinks}. "
            "Remove symlinks so assembled slides stay safely inside slides_dir."
        )
    stray_files = sorted(
        p.name for p in slides_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".html", ".htm", ".json"} and p.name not in expected_set
    )
    if stray_files:
        raise ValueError(
            f"Untracked or duplicate slide fragment file(s) found in {slides_dir}: {stray_files}. "
            "Remove stray files so assembled slides match story-lock.json exactly."
        )

    target_set = set(locked_by_id) if theme_changed else set(page_ids)

    # Guard manual fragment edits AND missing/invalid fragment_sha256 in target_set before staging (P0)
    missing_sha_errors: list[str] = []
    conflicts: list[str] = []
    for pid in locked_order:
        if pid not in target_set:
            continue
        prev_rec = locked_by_id[pid]
        fname = str(prev_rec["fragment_file"])
        raw_sha = prev_rec.get("fragment_sha256")
        if not _is_valid_sha256_hex(raw_sha):
            missing_sha_errors.append(f"page {pid!r} ({fname}: missing or invalid fragment_sha256 in story-lock.json)")
            continue
        locked_sha = str(raw_sha)
        raw_bytes = disk_raw_by_pid[pid]
        disk_sha = hashlib.sha256(raw_bytes).hexdigest()
        norm_sha = hashlib.sha256(raw_bytes.replace(b"\r\n", b"\n")).hexdigest()
        if disk_sha != locked_sha and norm_sha != locked_sha:
            conflicts.append(
                f"page {pid!r} ({fname}: expected locked sha256 {locked_sha[:12]}, found manual edit {disk_sha[:12]})"
            )
    if missing_sha_errors:
        reason_ctx = "full recheck triggered by theme change" if theme_changed else "targeted --update-page"
        raise ValueError(
            f"Incomplete story-lock.json during {reason_ctx}; refusing to overwrite fragment(s) because manual edits cannot be verified: "
            f"{'; '.join(missing_sha_errors)}. Restore story-lock.json from backup, or re-materialize into a clean output directory "
            "via `deck_shell.py --from-story-preview ... --out <new-dir>/index.html`."
        )
    if conflicts:
        reason_ctx = "full recheck triggered by theme change" if theme_changed else "targeted --update-page"
        raise ValueError(
            f"Manual-edit conflict during {reason_ctx}; preserved existing user-edited fragment file(s) untouched: "
            f"{'; '.join(conflicts)}. Keep your edits via `deck_shell.py --slides-dir ... --theme ...`, "
            "or restore the locked fragment before re-running --update-page."
        )

    cur_fps = compute_page_fingerprints(story)
    cur_digest = compute_story_digest(story)
    cur_img_digests = compute_story_image_digests(story)

    # Identify every page affected by current story changes (including shared scenes)
    affected_pages: list[str] = []
    changed_scenes_by_page: dict[str, list[str]] = {}
    for idx, p_meta in enumerate(story["pages_resolved"]):
        pid = str(p_meta["id"])
        prev_rec = locked_by_id[pid]
        cfp = cur_fps[idx]
        prev_in_sha = prev_rec.get("page_input_sha256")
        prev_scene_digests = prev_rec.get("scene_digests") if isinstance(prev_rec.get("scene_digests"), dict) else {}
        changed_sids = [
            sid for sid, dg in cfp["scene_digests"].items()
            if sid in prev_scene_digests and prev_scene_digests.get(sid) != dg
        ]
        if prev_in_sha is not None:
            input_changed = cfp["page_input_sha256"] != prev_in_sha
            if input_changed and pid not in target_set:
                dir_key_chk = str(prev_rec.get("direction") or lock_data.get("default_direction") or "swiss-research")
                chk_html, chk_rec = render_story_page(story, direction=dir_key_chk, page_index=idx, svg_prefix=f"s{idx + 1:02d}")
                chk_frag = build_slide_fragment_text(chk_html, chk_rec, notes=p_meta["notes"], slide_meta=resolve_slide_runtime_meta(story, chk_rec))
                if hashlib.sha256(chk_frag.encode("utf-8")).hexdigest() == str(prev_rec.get("fragment_sha256") or ""):
                    input_changed = False
        else:
            dir_key_chk = str(prev_rec.get("direction") or lock_data.get("default_direction") or "swiss-research")
            chk_html, chk_rec = render_story_page(story, direction=dir_key_chk, page_index=idx, svg_prefix=f"s{idx + 1:02d}")
            chk_frag = build_slide_fragment_text(chk_html, chk_rec, notes=p_meta["notes"], slide_meta=resolve_slide_runtime_meta(story, chk_rec))
            input_changed = hashlib.sha256(chk_frag.encode("utf-8")).hexdigest() != str(prev_rec.get("fragment_sha256") or "")
        if input_changed or theme_changed:
            affected_pages.append(pid)
            if changed_sids:
                changed_scenes_by_page[pid] = changed_sids

    staged_writes: dict[Path, bytes] = {}
    cand_slides: list[dict[str, Any]] = []
    updated_records: list[dict[str, Any]] = []
    page_diffs: list[dict[str, Any]] = []
    stale_affected_pages: list[str] = []
    updated_pages: list[str] = []
    warnings: list[str] = []

    for idx, p_meta in enumerate(story["pages_resolved"]):
        pid = str(p_meta["id"])
        prev_rec = dict(locked_by_id[pid])
        cfp = cur_fps[idx]
        fname = str(prev_rec["fragment_file"])
        frag_path = slides_dir / fname
        raw_disk = disk_raw_by_pid[pid]
        before_sha = hashlib.sha256(raw_disk).hexdigest()
        before_norm_sha = hashlib.sha256(raw_disk.replace(b"\r\n", b"\n")).hexdigest()
        if pid not in target_set:
            locked_sha_p = prev_rec.get("fragment_sha256")
            has_valid_sha = _is_valid_sha256_hex(locked_sha_p)
            manual_edited = bool(has_valid_sha and before_sha != locked_sha_p and before_norm_sha != locked_sha_p)
            cand_slides.append(parsed_disk_by_pid[pid])
            if pid in affected_pages:
                prev_rec["sync_status"] = "stale"
                stale_affected_pages.append(pid)
                changed_sids = changed_scenes_by_page.get(pid, [])
                updated_records.append(prev_rec)
                page_diffs.append({
                    "id": pid, "slide_number": idx + 1, "action": "stale_preserved", "up_to_date": False,
                    "before_sha256": before_sha, "after_sha256": before_sha,
                    "changed_scene_ids": changed_sids,
                    "reason": "Affected by story or shared-scene change but excluded from --update-page; kept prior fragment.",
                })
            elif not has_valid_sha:
                prev_rec["sync_status"] = "unverified_missing_sha256"
                warnings.append(
                    f"Untouched page {pid!r} ({fname}) is missing valid fragment_sha256 in story-lock.json; "
                    "preserved untouched without overwriting."
                )
                updated_records.append(prev_rec)
                page_diffs.append({
                    "id": pid, "slide_number": idx + 1, "action": "preserved_unverified", "up_to_date": False,
                    "before_sha256": before_sha, "after_sha256": before_sha,
                })
            else:
                prev_rec["sync_status"] = "manual_edit" if manual_edited else "synced"
                updated_records.append(prev_rec)
                page_diffs.append({
                    "id": pid, "slide_number": idx + 1,
                    "action": "preserved_manual_edit" if manual_edited else "preserved",
                    "up_to_date": not manual_edited,
                    "before_sha256": before_sha, "after_sha256": before_sha,
                })
            continue

        dir_key = str(prev_rec.get("direction") or lock_data.get("default_direction") or "swiss-research")
        inner_html, new_rec = render_story_page(story, direction=dir_key, page_index=idx, svg_prefix=f"s{idx + 1:02d}")
        if new_rec["fit_status"] == "blocked":
            diag = new_rec["diagnostics"][0] if new_rec["diagnostics"] else {"reason": "headline_overflow", "suggestion": "Shorten copy or split slide."}
            raise ValueError(f"Page {pid} (slide {idx + 1}) failed fit check ({diag['reason']}); repair: {diag.get('suggestion', '')}")
        rt_meta = resolve_slide_runtime_meta(story, new_rec)
        frag_txt = build_slide_fragment_text(inner_html, new_rec, notes=p_meta["notes"], slide_meta=rt_meta)
        frag_bytes = frag_txt.encode("utf-8")
        after_sha = hashlib.sha256(frag_bytes).hexdigest()
        new_rec["fragment_file"] = fname
        new_rec["fragment_sha256"] = after_sha
        new_rec["page_input_sha256"] = cfp["page_input_sha256"]
        new_rec["referenced_scene_ids"] = list(cfp["referenced_scene_ids"])
        new_rec["scene_digests"] = dict(cfp["scene_digests"])
        new_rec["sync_status"] = "synced"
        staged_writes[frag_path] = frag_bytes
        cand_slides.append(parse_fn(frag_txt, default_slide_number=idx + 1, source_name=fname))
        updated_records.append(new_rec)
        updated_pages.append(pid)
        page_diffs.append({
            "id": pid, "slide_number": idx + 1, "action": "updated", "up_to_date": True,
            "before_sha256": before_sha, "after_sha256": after_sha,
            "before_title_lines": prev_rec.get("title_lines"), "after_title_lines": new_rec["title_lines"],
        })

    # Assert controlled slide count, IDs, and numbering match lockfile exactly before assembly (BC-04)
    if (
        len(cand_slides) != len(locked_pages)
        or [str(s.get("id") or "") for s in cand_slides] != locked_order
        or [int(s.get("slide_number") or 0) for s in cand_slides] != list(range(1, len(locked_pages) + 1))
    ):
        raise ValueError("Assembled candidate slide set does not match locked page IDs and ordering")

    # Assemble candidate deck in TemporaryDirectory and check ALL pages for DOM completeness & overflow/overlap (BC-11 / Item 6)
    with tempfile.TemporaryDirectory(prefix="otto-upd-") as td:
        cand_deck = Path(td) / "index.html"
        compose_res = compose_fn(slides=cand_slides, out_path=cand_deck, theme=theme_cfg, title=story["title"], ratio="16:9", lang=story["lang"])
        deck_html_bytes = cand_deck.read_bytes()
        fit_meas = cf.measure_html_fit(deck_html_bytes.decode("utf-8"), use_browser=use_browser, viewports=((1920, 1080),), check_zoom_dialog=False)
    if dom_missing := cf.verify_dom_measurement_completeness(fit_meas, expected_page_ids=locked_order, context="update_story_deck_pages"):
        raise ValueError(
            f"Deck DOM verification incomplete before publish; preserved prior delivered files and any manual edits: "
            f"{'; '.join(dom_missing)}"
        )
    failing_dom_pages: list[str] = []
    for v in fit_meas.get("views") or []:
        for sl in v.get("slides") or []:
            if sl.get("overflows") or sl.get("overlaps"):
                failing_dom_pages.append(f"{sl.get('page_id')} ({sl.get('overflows') or sl.get('overlaps')})")
    if failing_dom_pages:
        raise ValueError(
            f"Deck failed full-deck DOM fit check before publish; preserved prior delivered files and any manual edits: "
            f"{'; '.join(failing_dom_pages)}"
        )

    deck_out_abs = deck_out_lex
    deck_html_sha = hashlib.sha256(deck_html_bytes).hexdigest()
    init_pc = dict(
        lock_data.get("initial_preview_consistency")
        or lock_data.get("preview_consistency")
        or {
            "status": "unverified_legacy_manifest", "verified": False,
            "initial_preview_verified": False,
            "unverified_parts": ["story_digest", "image_digests", "page_order_and_copy", "page_layouts", "page_geometry"],
            "message": "Pre-Stage-C lockfile without initial_preview_consistency.",
        }
    )
    prev_diverged = set(lock_data.get("diverged_from_preview_pages") or [])
    diverged_set = prev_diverged | {
        d["id"] for d in page_diffs
        if (d["action"] == "updated" and d["before_sha256"] != d["after_sha256"]) or d["action"] == "preserved_manual_edit"
    }
    if theme_changed:
        diverged_set |= set(locked_order)
    diverged_pages = [pid for pid in locked_order if pid in diverged_set]

    if stale_affected_pages:
        shared_sids = sorted({sid for pid in stale_affected_pages for sid in changed_scenes_by_page.get(pid, [])})
        scene_note = f" via shared scene(s) {shared_sids}" if shared_sids else ""
        warnings.append(
            f"Partial update left affected page(s) {stale_affected_pages} stale{scene_note}; "
            f"fragments were preserved untouched and NOT marked up-to-date. "
            f"Run --update-page {','.join(stale_affected_pages)} to sync them."
        )
        lock_data["story_sync_status"] = "partial_stale"
        lock_data["stale_pages"] = list(stale_affected_pages)
        lock_data["latest_input_story_digest"] = cur_digest
    else:
        lock_data["story_sync_status"] = "synced"
        lock_data["stale_pages"] = []
        lock_data["story_digest"] = cur_digest
        lock_data["latest_input_story_digest"] = cur_digest
        lock_data["image_digests"] = cur_img_digests

    # Separate historical initial preview verification from current post-edit alignment (BC-06)
    if stale_affected_pages:
        cur_pc: dict[str, Any] = {
            "status": "partial_stale",
            "verified": False,
            "initial_preview_verified": bool(init_pc.get("verified")),
            "initial_story_digest": init_pc.get("story_digest"),
            "current_story_digest": cur_digest,
            "diverged_pages": diverged_pages,
            "stale_pages": list(stale_affected_pages),
            "unverified_parts": list(init_pc.get("unverified_parts") or []),
            "message": f"Deck has unupdated stale page(s) {stale_affected_pages} and diverged from initial preview.",
        }
    elif diverged_pages or (init_pc.get("story_digest") and cur_digest != init_pc.get("story_digest")):
        cur_pc = {
            "status": "diverged_after_local_edit",
            "verified": False,
            "initial_preview_verified": bool(init_pc.get("verified")),
            "initial_story_digest": init_pc.get("story_digest"),
            "current_story_digest": cur_digest,
            "diverged_pages": diverged_pages,
            "stale_pages": [],
            "unverified_parts": list(init_pc.get("unverified_parts") or []),
            "message": (
                f"Page(s) {diverged_pages} were modified via --update-page after initial preview; "
                "re-run preview_styles.py if you want fresh preview parity."
            ),
        }
    else:
        cur_pc = dict(init_pc)

    verification_layers = _build_deck_verification_layers(
        preview_consistency=cur_pc, fit_meas=fit_meas, stale_pages=stale_affected_pages,
    )
    lock_data["deck_html_file"] = deck_out_abs.name
    lock_data["deck_html_sha256"] = deck_html_sha
    lock_data["initial_preview_consistency"] = init_pc
    lock_data["preview_consistency"] = cur_pc
    lock_data["diverged_from_preview_pages"] = diverged_pages
    lock_data["theme_sha256"] = new_theme_sha
    lock_data["font_style"] = theme_cfg.get("font_style", "sans")
    lock_data["measurement"] = {k: fit_meas[k] for k in ("mode", "browser", "viewports_checked", "skipped_checks", "dom_completeness") if k in fit_meas}
    lock_data["verification_layers"] = verification_layers
    lock_data["pages"] = updated_records
    lock_bytes = (json.dumps(lock_data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

    # Transactional publish of updated fragments, deck HTML, and lockfile with per-path root & symlink guards (BC-05 / P0-01 / P1-01 / P1-02)
    publish_map: dict[Path, bytes] = dict(staged_writes)
    publish_map[deck_out_abs] = deck_html_bytes
    publish_map[lock_path] = lock_bytes
    upd_path_roots: dict[Path, Path] = {fp: slides_dir for fp in staged_writes}
    upd_path_roots[deck_out_abs] = deck_out_abs.parent
    upd_path_roots[lock_path] = lock_path.parent
    atomic_publish_files(publish_map, path_roots=upd_path_roots)

    final_compose = {**compose_res, "out": str(deck_out_abs)}
    return {
        **final_compose,
        "full_recheck_triggered": theme_changed,
        "story_sync_status": lock_data["story_sync_status"],
        "initial_preview_consistency": init_pc,
        "preview_consistency": cur_pc,
        "diverged_from_preview_pages": diverged_pages,
        "affected_pages": affected_pages,
        "updated_pages": updated_pages,
        "stale_affected_pages": stale_affected_pages,
        "changed_scenes_by_page": changed_scenes_by_page,
        "warnings": warnings,
        "measurement": lock_data["measurement"],
        "verification_layers": verification_layers,
        "page_diffs": page_diffs,
        "pages": updated_records,
    }
