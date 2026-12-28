#!/usr/bin/env python3
"""Single-anchor Morph validation (text boxes, pictures, and SVG primitives) & transition planner."""
from __future__ import annotations

from typing import Any


def _svg_prim_morph_kind(p_type: str) -> str:
    if p_type == "text":
        return "text"
    if p_type == "line":
        return "svg_line"
    return "svg_shape"


def plan_slide_morphs(slides_ir: list[dict[str, Any]]) -> tuple[list[set[str]], list[str], list[dict[str, Any]]]:
    """Validate single-anchor morph targets across HTML & SVG primitives and resolve slide transitions."""
    diagnostics: list[dict[str, Any]] = []
    valid_maps: list[dict[str, str]] = []
    attempted_sets: list[set[str]] = []

    for idx, sl in enumerate(slides_ir):
        s_num = idx + 1
        slide_diags = [dict(d) for d in (sl.get("_morph_diagnostics") or [])]
        diagnosed_ids = {str(d.get("morph_id") or "").strip() for d in slide_diags if str(d.get("morph_id") or "").strip()}
        attempted = {str(m).strip() for m in (sl.get("_attempted_morph_ids") or []) if str(m).strip()}
        candidates_by_id: dict[str, list[tuple[dict[str, Any], str]]] = {}

        for bad_mid, bad_tag in (sl.get("_svg_invalid_morphs") or []):
            b_id = str(bad_mid or "").strip()
            if not b_id:
                continue
            attempted.add(b_id)
            if b_id not in diagnosed_ids:
                diagnosed_ids.add(b_id)
                reason = "multiple_candidates" if bad_tag == "g" else "no_editable_textbox"
                slide_diags.append({
                    "slide": s_num, "morph_id": b_id, "reason": reason,
                    "message": f"slide {s_num}: data-morph-id '{b_id}' on SVG <{bad_tag}> does not map to a single shape; morph anchor skipped",
                })

        for el in sl["elements"]:
            ekind = el.get("kind")
            if ekind == "svg":
                if root_mid := str(el.get("morph_id") or "").strip():
                    attempted.add(root_mid)
                    el["morph_id"] = ""
                    if root_mid not in diagnosed_ids:
                        diagnosed_ids.add(root_mid)
                        slide_diags.append({
                            "slide": s_num, "morph_id": root_mid, "reason": "no_editable_textbox",
                            "message": f"slide {s_num}: data-morph-id '{root_mid}' on <svg> container does not map to a single shape; put data-morph-id on a child <rect>/<path>/<text> instead",
                        })
                for prim in el.get("primitives") or []:
                    if p_mid := str(prim.get("morph_id") or "").strip():
                        attempted.add(p_mid)
                        candidates_by_id.setdefault(p_mid, []).append((prim, _svg_prim_morph_kind(str(prim.get("p") or ""))))
                continue

            mid = str(el.get("morph_id") or "").strip()
            if not mid:
                continue
            attempted.add(mid)
            if ekind == "text":
                candidates_by_id.setdefault(mid, []).append((el, "text"))
            elif ekind == "image":
                if "_media_rec" in el and el.get("_media_rec") is None:
                    el["morph_id"] = ""
                    if mid not in diagnosed_ids:
                        diagnosed_ids.add(mid)
                        slide_diags.append({
                            "slide": s_num, "morph_id": mid, "reason": "missing_morph_image",
                            "message": f"slide {s_num}: image with data-morph-id '{mid}' could not be embedded; morph anchor skipped",
                        })
                    continue
                candidates_by_id.setdefault(mid, []).append((el, "image"))
            else:
                el["morph_id"] = ""
                if mid not in diagnosed_ids:
                    diagnosed_ids.add(mid)
                    slide_diags.append({
                        "slide": s_num, "morph_id": mid, "reason": "no_editable_textbox",
                        "message": f"slide {s_num}: data-morph-id '{mid}' on {ekind} does not map to a single editable text box or picture; morph anchor skipped",
                    })

        vmap: dict[str, str] = {}
        for mid, items in candidates_by_id.items():
            if len(items) > 1:
                for it_obj, _ in items:
                    it_obj["morph_id"] = ""
                if mid not in diagnosed_ids:
                    diagnosed_ids.add(mid)
                    slide_diags.append({
                        "slide": s_num, "morph_id": mid, "reason": "duplicate_morph_id",
                        "message": f"slide {s_num}: duplicate data-morph-id '{mid}' appears {len(items)} times on the same slide; morph anchor skipped",
                    })
            else:
                vmap[mid] = items[0][1]

        valid_maps.append(vmap)
        attempted_sets.append(attempted)
        diagnostics.extend(slide_diags)

    active_morphs: list[set[str]] = [set() for _ in slides_ir]
    transitions: list[str] = ["none" for _ in slides_ir]
    suppressed_by_none: list[set[str]] = [set() for _ in slides_ir]
    reported_unpaired: set[tuple[int, str]] = set()

    for idx, sl in enumerate(slides_ir):
        s_num = idx + 1
        raw_trans = str(sl.get("transition") or "auto").strip().lower()
        if idx > 0:
            prev_map, curr_map = valid_maps[idx - 1], valid_maps[idx]
            common_ids = set(prev_map) & set(curr_map)
            shared = {m for m in common_ids if prev_map[m] == curr_map[m]}
            mismatched = sorted(common_ids - shared)
        else:
            prev_map, curr_map, shared, mismatched = {}, (valid_maps[0] if valid_maps else {}), set(), []

        if raw_trans == "none":
            transitions[idx] = "none"
            if idx > 0:
                suppressed_by_none[idx] |= shared
                suppressed_by_none[idx - 1] |= shared
        elif raw_trans in ("fade", "push"):
            transitions[idx] = raw_trans
        elif raw_trans == "morph":
            for m in mismatched:
                reported_unpaired.add((idx - 1, m))
                reported_unpaired.add((idx, m))
                diagnostics.append({
                    "slide": s_num, "morph_id": m, "reason": "mismatched_morph_kind",
                    "message": f"slide {s_num}: data-morph-id '{m}' pairs {prev_map[m]} on slide {s_num - 1} with {curr_map[m]} on slide {s_num}; morph anchor skipped",
                })
            if idx == 0:
                transitions[idx] = "fade"
                cand = sorted(attempted_sets[0])
                mid_str = cand[0] if len(cand) == 1 else ",".join(cand)
                for m in cand:
                    reported_unpaired.add((0, m))
                diagnostics.append({
                    "slide": s_num, "morph_id": mid_str, "reason": "no_previous_slide",
                    "message": f"slide {s_num}: explicit transition='morph' has no previous slide to pair with; degraded to fade",
                })
            elif shared:
                transitions[idx] = "morph"
                active_morphs[idx - 1] |= shared
                active_morphs[idx] |= shared
            else:
                transitions[idx] = "fade"
                only_prev = sorted(set(prev_map) - set(curr_map))
                only_curr = sorted(set(curr_map) - set(prev_map))
                unpaired = only_prev + [m for m in only_curr if m not in only_prev]
                if unpaired:
                    for m in only_prev:
                        reported_unpaired.add((idx - 1, m))
                    for m in only_curr:
                        reported_unpaired.add((idx, m))
                    mid_str = unpaired[0] if len(unpaired) == 1 else ",".join(unpaired)
                    parts = []
                    if only_prev:
                        parts.append(f"slide {s_num - 1} only has {only_prev}")
                    if only_curr:
                        parts.append(f"slide {s_num} only has {only_curr}")
                    diagnostics.append({
                        "slide": s_num, "morph_id": mid_str, "reason": "unpaired_morph_id",
                        "message": f"slide {s_num}: explicit transition='morph' found no valid adjacent pair ({'; '.join(parts)}); degraded to fade",
                    })
                else:
                    cand = sorted(attempted_sets[idx - 1] | attempted_sets[idx])
                    mid_str = cand[0] if len(cand) == 1 else ",".join(cand)
                    reason = "no_valid_morph_pair" if cand else "no_morph_anchors"
                    detail = f"for data-morph-id {cand}" if cand else f"on slides {s_num - 1}..{s_num}"
                    diagnostics.append({
                        "slide": s_num, "morph_id": mid_str, "reason": reason,
                        "message": f"slide {s_num}: explicit transition='morph' found no valid adjacent pair {detail}; degraded to fade",
                    })
        elif raw_trans in ("auto", "") and idx > 0:
            for m in mismatched:
                reported_unpaired.add((idx - 1, m))
                reported_unpaired.add((idx, m))
                diagnostics.append({
                    "slide": s_num, "morph_id": m, "reason": "mismatched_morph_kind",
                    "message": f"slide {s_num}: data-morph-id '{m}' pairs {prev_map[m]} on slide {s_num - 1} with {curr_map[m]} on slide {s_num}; morph anchor skipped",
                })
            if shared:
                transitions[idx] = "morph"
                active_morphs[idx - 1] |= shared
                active_morphs[idx] |= shared

    for idx, vmap in enumerate(valid_maps):
        s_num = idx + 1
        for mid in sorted(vmap):
            if mid in active_morphs[idx] or mid in suppressed_by_none[idx] or (idx, mid) in reported_unpaired:
                continue
            diagnostics.append({
                "slide": s_num, "morph_id": mid, "reason": "unpaired_morph_id",
                "message": f"slide {s_num}: data-morph-id '{mid}' has no valid adjacent pair; morph anchor skipped",
            })

    return active_morphs, transitions, diagnostics
