#!/usr/bin/env python3
"""Canonical 1920x1080 story validation and page renderers shared by preview and deck assembly.

Pure Python 3.10+ standard library. Ensures 1:1 composition, chart orientation, highlight index,
and headline line-break parity between `preview_styles.py --story` and `deck_shell.py`.
"""
from __future__ import annotations

import hashlib
from html import escape
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
from typing import Any
import uuid

import _cjk_fit as cf
import _story_kinds as kinds

_SAFE_PAGE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,95}$")

STORY_TEXT_FIELDS = (
    "kicker", "title", "subtitle", "metric", "metric_label",
    "evidence_title", "unit", "source", "conclusion", "takeaway",
)
DIRECTION_SPECS: tuple[dict[str, str], ...] = (
    {
        "option_id": "option-a",
        "direction": "editorial",
        "css_class": "editorial",
        "badge": "Editorial / 编辑出版",
        "caption_zh": "暖纸衬线、对齐细线表；适合精读简报，弱化暗场远投冲击",
        "caption_en": "Warm paper, serif type, ruled table; built for close reading over dark-room drama",
    },
    {
        "option_id": "option-b",
        "direction": "swiss-research",
        "css_class": "research",
        "badge": "Research / 研究简报",
        "caption_zh": "稳定左轴、共同零基线横条直标；适合决策汇报，克制装饰",
        "caption_en": "Left axis, zero-baseline horizontal bars; built for fast executive comparison",
    },
    {
        "option_id": "option-c",
        "direction": "stage",
        "css_class": "stage",
        "badge": "Stage / 产品发布",
        "caption_zh": "暗场高对比数字、纵向柱图；适合现场投影，打印耗墨较高",
        "caption_en": "Dark stage, high-contrast numerals, vertical columns; built for live projection",
    },
)
DIRECTION_BY_ID = {spec["option_id"]: spec for spec in DIRECTION_SPECS}

SHARED_STORY_SLIDE_CSS = """
.st-canvas {
  box-sizing: border-box;
  width: 100%;
  height: 100%;
  padding: 72px 112px 68px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  color: var(--ink, #1e293b);
  font-family: var(--font-sans, system-ui, 'Microsoft YaHei', sans-serif);
}
.st-dir-editorial { border-top: 12px solid var(--ink, #100f0f); }
.st-dir-swiss-research { border-left: 14px solid var(--accent, #1d4ed8); }
.st-folio {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 32px;
  padding-bottom: 18px;
  border-bottom: 1.5px solid var(--border, rgba(30,41,59,0.18));
  font-size: 22px;
  font-weight: 700;
  color: var(--accent, #1d4ed8);
}
.st-folio-num { font-family: var(--font-mono, ui-monospace, monospace); color: var(--ink-muted, #475569); flex: none; }
.st-h1, .st-h2 {
  margin: 0;
  font-family: var(--font-display, system-ui, 'Microsoft YaHei', sans-serif);
  font-weight: 800;
  color: var(--ink, #1e293b);
  letter-spacing: -0.02em;
}
.st-sub { margin: 24px 0 0; font-size: 36px; line-height: 1.48; color: var(--ink-muted, #475569); max-width: 1380px; }
.cover-grid { flex: 1; display: grid; grid-template-columns: 1.32fr 0.68fr; gap: 64px; align-items: end; padding-top: 36px; }
.st-cover-wide { flex: 1; display: flex; flex-direction: column; justify-content: space-between; padding-top: 36px; }
.st-cover-wide > div:first-child { margin: auto 0; padding-bottom: 36px; }
.st-dir-stage .st-metric-bar { border-top: none; }
.st-dir-stage .st-metric-lbl { color: var(--ink); }
.st-stat { border-left: 1.5px solid var(--border, rgba(30,41,59,0.18)); padding-left: 48px; }
.st-metric-bar { display: flex; align-items: baseline; gap: 32px; border-top: 1.5px solid var(--border, rgba(30,41,59,0.18)); padding-top: 28px; }
.st-metric-val { font-family: var(--font-num, system-ui, sans-serif); font-weight: 850; line-height: 1.02; color: var(--accent, #1d4ed8); white-space: nowrap; }
.st-metric-lbl { font-size: 28px; font-weight: 650; color: var(--ink-muted, #475569); }
.st-ev-head { display: flex; justify-content: space-between; align-items: baseline; gap: 28px; margin-top: 24px; }
.st-unit { font-family: var(--font-mono, ui-monospace, monospace); font-size: 24px; font-weight: 700; color: var(--ink-muted, #475569); flex: none; }
.st-ev-body { flex: 1; display: flex; flex-direction: column; justify-content: center; min-height: 0; margin: 20px 0; }
.st-table { width: 100%; border-collapse: collapse; border-top: 2px solid var(--ink, #1e293b); border-bottom: 2px solid var(--ink, #1e293b); }
.st-table th { text-align: left; font-size: 22px; font-family: var(--font-mono, ui-monospace, monospace); color: var(--ink-muted, #475569); padding: 18px 20px; border-bottom: 1.5px solid var(--ink, #1e293b); }
.st-table td { font-size: 38px; line-height: 1.35; padding: 24px 20px; border-bottom: 1px solid var(--border, rgba(30,41,59,0.18)); }
.st-table tr:last-child td { border-bottom: none; }
.st-table .st-num { text-align: right; font-family: var(--font-num, system-ui, sans-serif); font-weight: 750; }
.st-table tr.is-featured td { color: var(--accent, #1d4ed8); font-weight: 850; }
.st-source { margin: 0; font-size: 22px; line-height: 1.4; color: var(--ink-muted, #475569); }
.st-conc-ed { margin: auto 0; display: grid; grid-template-columns: 1.08fr 0.92fr; gap: 64px; align-items: end; padding: 48px 0; border-top: 1.5px solid var(--border, rgba(30,41,59,0.18)); border-bottom: 1.5px solid var(--border, rgba(30,41,59,0.18)); }
.st-conc-res { margin: auto 0; border-left: 10px solid var(--accent, #1d4ed8); padding-left: 44px; max-width: 1460px; }
.st-conc-stg { margin: auto; text-align: center; border-top: 6px solid var(--accent, #1d4ed8); padding-top: 44px; max-width: 1380px; }
.st-takeaway { margin: 28px 0 0; font-size: 36px; line-height: 1.54; text-wrap: pretty; color: var(--ink-muted, #475569); }
.st-conc-res .st-takeaway { max-width: 1080px; }
.st-conc-stg .st-takeaway { max-width: 1120px; margin-inline: auto; }
.st-conc-ed .st-takeaway { margin-top: 0; }
""".strip() + "\n" + kinds.EXTRA_STORY_KINDS_CSS


def _require_text(obj: dict[str, Any], key: str) -> str:
    val = obj.get(key)
    if not isinstance(val, str) or not val.strip():
        raise ValueError(f"Story field {key!r} must be nonempty text")
    return val.strip()


def _validate_comparison(story: dict[str, Any]) -> None:
    for key in STORY_TEXT_FIELDS:
        _require_text(story, key)
    obs = story.get("observations")
    if not isinstance(obs, list) or not 2 <= len(obs) <= 4:
        raise ValueError("Story must include 2–4 observations")
    for row in obs:
        if not isinstance(row, dict):
            raise ValueError("Each observation must be an object")
        _require_text(row, "label")
        _require_text(row, "display")
        val = row.get("value")
        if not (type(val) in (int, float) and math.isfinite(val) and val >= 0):
            raise ValueError("Observation value must be a finite nonnegative number")
    if not any(row["value"] > 0 for row in obs):
        raise ValueError("At least one observation value must be positive")
    hl = story.get("highlight")
    if type(hl) is not int or not 0 <= hl < len(obs):
        raise ValueError("Story highlight must be a zero-based observation index")


def load_and_normalize_story(path: Path) -> dict[str, Any]:
    try:
        story = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read story: {exc}") from exc
    if not isinstance(story, dict):
        raise ValueError("Story must be a JSON object")
    lang = story.get("lang", "en")
    if lang not in ("en", "zh-CN"):
        raise ValueError("Story lang must be en or zh-CN")
    kind = str(story.get("kind", "comparison") or "comparison").strip()
    if kind not in ("comparison", "process", "narrative"):
        raise ValueError(f"Unsupported story kind {kind!r} in current slice (expected comparison, process or narrative)")
    copy_policy = str(story.get("copy_policy", "strict") or "strict").strip()
    if copy_policy not in ("strict", "editable"):
        raise ValueError("Story copy_policy must be 'strict' or 'editable'")
    raw_prot = story.get("protected_terms", [])
    if not isinstance(raw_prot, list) or any(not isinstance(x, str) for x in raw_prot):
        raise ValueError("Story protected_terms must be a list of strings")

    if kind == "comparison":
        _validate_comparison(story)
    else:
        raw_pages_pre = story.get("pages")
        multi_narrative_pages = kind == "narrative" and isinstance(raw_pages_pre, list) and len(raw_pages_pre) > 3
        for key in STORY_TEXT_FIELDS:
            if key in ("metric", "metric_label", "unit"):
                continue
            if key == "evidence_title" and multi_narrative_pages and not str(story.get("evidence_title") or "").strip():
                continue
            _require_text(story, key)
        if story.get("metric") or story.get("metric_label"):
            _require_text(story, "metric")
            _require_text(story, "metric_label")
        if kind == "process":
            story.update(kinds.normalize_process_fields(story, _require_text))
        else:
            story.update(kinds.normalize_narrative_fields(story, path.parent, _require_text))

    source_map: dict[str, str] = {"src-primary": story["source"]}
    if (raw_src := story.get("sources")) is not None:
        if isinstance(raw_src, dict):
            for sk, sv in raw_src.items():
                if not isinstance(sk, str) or not sk.strip() or not isinstance(sv, str) or not sv.strip():
                    raise ValueError("Story sources mapping requires nonempty string keys and values")
                source_map[sk.strip()] = sv.strip()
        elif isinstance(raw_src, list):
            for item in raw_src:
                if not isinstance(item, dict):
                    raise ValueError("Each source entry must be an object")
                source_map[_require_text(item, "id")] = _require_text(item, "label")
        else:
            raise ValueError("Story sources must be an object or array")

    defaults = [
        {"id": "cover-01", "role": "cover", "headline": story["title"], "takeaway": story["subtitle"], "source_refs": [], "notes": ""},
        {"id": "evidence-01", "role": "evidence", "headline": str(story.get("evidence_title") or "").strip(), "takeaway": story["source"], "source_refs": ["src-primary"], "notes": ""},
        {"id": "conclusion-01", "role": "conclusion", "headline": story["conclusion"], "takeaway": story["takeaway"], "source_refs": ["src-primary"], "notes": ""},
    ]
    if (raw_pages := story.get("pages")) is None:
        pages_norm = defaults
    else:
        if not isinstance(raw_pages, list):
            raise ValueError("Story pages must be an array of page records")
        if kind == "narrative":
            if not 3 <= len(raw_pages) <= 12:
                raise ValueError(f"Narrative story pages must contain 3–12 page records (got {len(raw_pages)})")
        elif len(raw_pages) != 3:
            raise ValueError("Story pages must contain 3 page records (cover, evidence, conclusion)")
        total_p = len(raw_pages)
        seen: set[str] = set()
        pages_norm = []
        for idx, p_obj in enumerate(raw_pages):
            if not isinstance(p_obj, dict):
                raise ValueError(f"Story pages[{idx}] must be an object")
            pid = _require_text(p_obj, "id")
            if not _SAFE_PAGE_ID_RE.match(pid) or ".." in pid:
                raise ValueError(
                    f"Page {pid!r} field 'id': invalid page id (only ASCII letters, digits, '.', '_' and '-' allowed; "
                    "no path separators, '..', or leading dots)"
                )
            if pid in seen:
                raise ValueError(f"Page {pid!r} field 'id': duplicate page id in story pages")
            seen.add(pid)
            if idx == 0:
                exp_role = "cover"
                raw_role = str(p_obj.get("role") or exp_role).strip().lower()
                if raw_role != exp_role:
                    raise ValueError(f"Page {pid!r} field 'role': story page 1 role must be 'cover' (got {raw_role!r})")
                role = exp_role
                def_hl, def_tk, def_sr = story["title"], story["subtitle"], []
            elif idx == total_p - 1:
                exp_role = "conclusion"
                raw_role = str(p_obj.get("role") or exp_role).strip().lower()
                if raw_role != exp_role:
                    raise ValueError(f"Page {pid!r} field 'role': final story page {total_p} role must be 'conclusion' (got {raw_role!r})")
                role = exp_role
                def_hl, def_tk, def_sr = story["conclusion"], story["takeaway"], ["src-primary"]
            else:
                raw_role = str(p_obj.get("role") or "evidence").strip().lower()
                if kind == "narrative":
                    if raw_role == "pause":
                        raw_role = "interlude"
                    if raw_role not in ("evidence", "interlude"):
                        raise ValueError(f"Page {pid!r} field 'role': inner narrative page {idx + 1} role must be 'evidence' or 'interlude' (got {raw_role!r})")
                    role = raw_role
                else:
                    if raw_role != "evidence":
                        raise ValueError(f"Page {pid!r} field 'role': story page {idx + 1} role must be 'evidence' (got {raw_role!r})")
                    role = "evidence"
                def_hl = str(story.get("evidence_title") or "").strip() if total_p == 3 else ""
                def_tk = "" if role == "interlude" else story["source"]
                def_sr = ["src-primary"]
            srefs = p_obj.get("source_refs", def_sr)
            if not isinstance(srefs, list) or any(not isinstance(r, str) or r not in source_map for r in srefs):
                raise ValueError(f"Page {pid!r} field 'source_refs': unresolvable source_refs")
            hl_txt = str(p_obj.get("headline") or def_hl).strip()
            if not hl_txt:
                raise ValueError(f"Page {pid!r} field 'headline': inner page requires a nonempty headline")
            tk_val = p_obj.get("takeaway")
            tk_txt = (str(tk_val).strip() if tk_val is not None else def_tk)
            pages_norm.append({
                "id": pid, "role": role,
                "headline": hl_txt,
                "takeaway": tk_txt,
                "source_refs": list(srefs), "notes": str(p_obj.get("notes") or "").strip(),
            })

    extra_narrative: dict[str, Any] = {}
    if kind == "narrative":
        extra_narrative = kinds.resolve_narrative_pages(story, pages_norm, raw_pages if isinstance(raw_pages, list) else None)

    out = dict(story)
    out.update(
        lang=lang, schema_version=str(story.get("schema_version") or "0.6.0"), kind=kind,
        copy_policy=copy_policy, protected_terms=[t.strip() for t in raw_prot if t.strip()],
        sources_resolved=source_map, pages_resolved=pages_norm, **extra_narrative,
    )
    return out


def _canonical_scene_for_digest(sc: dict[str, Any]) -> dict[str, Any]:
    """Strip raw base64 data URIs while preserving exact image content hash, dimensions, and copy."""
    return {
        "id": sc.get("id"),
        "code": sc.get("code"),
        "heading": sc.get("heading"),
        "body": sc.get("body"),
        "caption": sc.get("caption"),
        "alt": sc.get("alt"),
        "image_label": sc.get("image_label"),
        "image_sha256": sc.get("image_sha256"),
        "image_mime": sc.get("image_mime"),
        "image_source_kind": sc.get("image_source_kind"),
        "dimensions": sc.get("dimensions"),
        "callout": sc.get("callout"),
        "callout_image_ref": sc.get("callout_image_ref"),
        "callout_ownership": sc.get("callout_ownership"),
    }


def compute_story_image_digests(story: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Return base64-free content digest metadata for every image scene in a story."""
    out: dict[str, dict[str, Any]] = {}
    for sc in story.get("scenes_resolved") or []:
        if sc.get("image_sha256"):
            out[str(sc["id"])] = {
                "image": str(sc.get("image_label") or ""),
                "source_kind": str(sc.get("image_source_kind") or ""),
                "mime": str(sc.get("image_mime") or ""),
                "sha256": str(sc["image_sha256"]),
                "dimensions": list(sc["dimensions"]) if sc.get("dimensions") else None,
            }
    return out


def compute_story_digest(story: dict[str, Any]) -> str:
    payload = {k: story[k] for k in STORY_TEXT_FIELDS if k in story}
    scenes_clean = [_canonical_scene_for_digest(sc) for sc in (story.get("scenes_resolved") or [])] or None
    payload.update(
        lang=story.get("lang"),
        kind=story["kind"],
        steps=story.get("steps_resolved"),
        scenes=scenes_clean,
        sources=story.get("sources_resolved"),
        protected_terms=story.get("protected_terms"),
        observations=story.get("observations"),
        highlight=story.get("highlight"),
        copy_policy=story.get("copy_policy", "strict"),
        board_pages=story.get("board_pages_resolved"),
        pages=story.get("pages_resolved") or [],
    )
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def compute_page_fingerprints(story: dict[str, Any]) -> list[dict[str, Any]]:
    """Compute base64-free per-page dependency fingerprints separating copy refs from image refs."""
    pages = story.get("pages_resolved") or []
    total = len(pages)
    scenes_by_id = {str(sc["id"]): _canonical_scene_for_digest(sc) for sc in (story.get("scenes_resolved") or [])}
    sources_map = story.get("sources_resolved") or {}
    kind = story["kind"]
    out: list[dict[str, Any]] = []
    for idx, p_meta in enumerate(pages):
        pid, role = str(p_meta["id"]), str(p_meta["role"])
        copy_sids = [sid for sid in (p_meta.get("scene_refs") or []) if sid in scenes_by_id]
        img_sids: list[str] = []
        for sid in ([p_meta["image_ref"]] if p_meta.get("image_ref") else []) + list(p_meta.get("image_refs") or []):
            if sid and sid in scenes_by_id and sid not in img_sids:
                img_sids.append(sid)
        ref_sids: list[str] = []
        for sid in copy_sids + img_sids:
            if sid not in ref_sids:
                ref_sids.append(sid)
        scene_objs: dict[str, dict[str, Any]] = {}
        for sid in ref_sids:
            full_sc = scenes_by_id[sid]
            entry: dict[str, Any] = {"id": full_sc["id"]}
            if sid in copy_sids:
                for ck in ("code", "heading", "body", "callout", "callout_image_ref", "callout_ownership"):
                    entry[ck] = full_sc.get(ck)
            if sid in img_sids:
                for ik in ("heading", "caption", "alt", "image_label", "image_sha256", "image_mime", "image_source_kind", "dimensions"):
                    entry[ik] = full_sc.get(ik)
            scene_objs[sid] = entry
        scene_digests = {
            sid: hashlib.sha256(json.dumps(sc_obj, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
            for sid, sc_obj in scene_objs.items()
        }
        src_subset = {sr: sources_map.get(sr) for sr in (p_meta.get("source_refs") or [])}
        dep_payload: dict[str, Any] = {
            "kind": kind,
            "lang": story.get("lang"),
            "copy_policy": story.get("copy_policy", "strict"),
            "protected_terms": story.get("protected_terms") or [],
            "kicker": story.get("kicker"),
            "slide_number": idx + 1,
            "total_pages": total,
            "page": p_meta,
            "sources": src_subset,
            "scenes": scene_objs,
        }
        if role == "cover":
            for k in ("title", "subtitle", "metric", "metric_label", "source"):
                if k in story:
                    dep_payload[k] = story[k]
            if kind == "process":
                dep_payload["cover_steps"] = [
                    {"code": s.get("code"), "label": s.get("label")}
                    for s in (story.get("steps_resolved") or [])
                ]
        elif role == "evidence":
            if kind == "comparison":
                dep_payload["observations"] = story.get("observations")
                dep_payload["highlight"] = story.get("highlight")
                dep_payload["unit"] = story.get("unit")
            elif kind == "process":
                dep_payload["steps"] = story.get("steps_resolved")
                dep_payload["highlight"] = story.get("highlight")
                dep_payload["unit"] = story.get("unit")
            elif kind == "narrative" and not img_sids:
                dep_payload["title"] = story.get("title")
                dep_payload["subtitle"] = story.get("subtitle")
        page_sha = hashlib.sha256(json.dumps(dep_payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()
        out.append({
            "id": pid,
            "slide_number": idx + 1,
            "role": role,
            "headline": p_meta.get("headline"),
            "takeaway": p_meta.get("takeaway"),
            "notes": p_meta.get("notes"),
            "image_ref": p_meta.get("image_ref"),
            "image_refs": list(p_meta.get("image_refs") or []),
            "image_captions": dict(p_meta.get("image_captions") or {}),
            "scene_refs": copy_sids,
            "referenced_scene_ids": ref_sids,
            "scene_digests": scene_digests,
            "page_input_sha256": page_sha,
        })
    return out


def _render_hbar_svg(story: dict[str, Any], svg_prefix: str) -> str:
    obs = story["observations"]
    max_val = max(float(r["value"]) for r in obs)
    n = len(obs)
    step_y, start_y, bar_h = (88, 24, 42) if n == 4 else (108, 38, 46)
    end_y = start_y + (n - 1) * step_y + bar_h + 18
    tid, did = f"{svg_prefix}-hb-t", f"{svg_prefix}-hb-d"
    parts = [
        f'<svg viewBox="0 0 1696 410" role="img" aria-labelledby="{tid} {did}" style="width:100%;height:auto;display:block;">',
        f'<title id="{tid}">Horizontal baseline comparison</title>',
        f'<desc id="{did}">Zero-baseline horizontal bars across {n} periods with direct readings.</desc>',
        f'<line x1="260" y1="14" x2="260" y2="{end_y}" stroke="var(--ink, #1e293b)" stroke-width="2" />',
    ]
    for idx, row in enumerate(obs):
        feat = idx == story["highlight"]
        y = start_y + idx * step_y
        cy = y + bar_h // 2 + 10
        bw = max(6.0, round(980.0 * (float(row["value"]) / max_val), 1)) if row["value"] > 0 else 0.0
        col = "var(--accent, #1d4ed8)" if feat else "var(--ink, #1e293b)"
        parts.append(f'<text x="236" y="{cy}" text-anchor="end" fill="{col}" font-size="34" font-weight="{800 if feat else 650}">{escape(row["label"])}</text>')
        if bw > 0:
            fill = 'fill="var(--accent, #1d4ed8)"' if feat else 'fill="var(--ink-muted, #475569)" opacity="0.46"'
            parts.append(f'<rect x="268" y="{y}" width="{bw}" height="{bar_h}" rx="4" {fill} />')
        rx = round(268.0 + bw + 24.0, 1)
        parts.append(f'<text x="{rx}" y="{cy}" text-anchor="start" fill="{col}" font-size="38" font-weight="{850 if feat else 700}">{escape(row["display"])}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _render_vbar_svg(story: dict[str, Any], svg_prefix: str) -> str:
    obs = story["observations"]
    max_val = max(float(r["value"]) for r in obs)
    n = len(obs)
    base_line_y, bar_bottom_y, max_h = 348, 342.0, 264.0
    col_w = 152 if n == 4 else 180
    span_x = 1200.0
    left_x, step_x = 248.0 + (span_x / (2 * n)), span_x / n
    tid, did = f"{svg_prefix}-vb-t", f"{svg_prefix}-vb-d"
    parts = [
        f'<svg viewBox="0 0 1696 424" role="img" aria-labelledby="{tid} {did}" style="width:100%;height:auto;display:block;">',
        f'<title id="{tid}">Vertical column comparison</title>',
        f'<desc id="{did}">Zero-baseline vertical columns across {n} periods with direct top labels.</desc>',
    ]
    for idx, row in enumerate(obs):
        feat = idx == story["highlight"]
        cx = round(left_x + idx * step_x, 1)
        bh = max(6.0, round(max_h * (float(row["value"]) / max_val), 1)) if row["value"] > 0 else 0.0
        bx, by = round(cx - col_w / 2.0, 1), round(bar_bottom_y - bh, 1)
        col = "var(--accent, #1d4ed8)" if feat else "var(--ink, #1e293b)"
        if bh > 0:
            fill = 'fill="var(--accent, #1d4ed8)"' if feat else 'fill="var(--ink-muted, #9aa5b8)" opacity="0.52"'
            parts.append(f'<rect x="{bx}" y="{by}" width="{col_w}" height="{bh}" rx="6" {fill} />')
        parts.append(f'<text x="{cx}" y="{round(by - 20.0, 1)}" text-anchor="middle" fill="{col}" font-size="38" font-weight="{850 if feat else 700}">{escape(row["display"])}</text>')
        parts.append(f'<text x="{cx}" y="396" text-anchor="middle" fill="{col}" font-size="34" font-weight="{800 if feat else 650}">{escape(row["label"])}</text>')
    parts.append(f'<line x1="148" y1="{base_line_y}" x2="1548" y2="{base_line_y}" stroke="var(--ink-muted, #9aa5b8)" stroke-width="2" /></svg>')
    return "".join(parts)


def _render_editorial_table(story: dict[str, Any]) -> str:
    col1 = "阶段 / 年份" if story.get("lang") == "zh-CN" else "Period"
    featured = ' class="is-featured"'
    rows = [
        f'<tr{featured if i == story["highlight"] else ""}><td>{escape(r["label"])}</td><td class="st-num">{escape(r["display"])}</td></tr>'
        for i, r in enumerate(story["observations"])
    ]
    return f'<table class="st-table"><thead><tr><th>{col1}</th><th style="text-align:right;">{escape(story["unit"])}</th></tr></thead><tbody>{"".join(rows)}</tbody></table>'


def render_story_page(story: dict[str, Any], *, direction: str, page_index: int, svg_prefix: str) -> tuple[str, dict[str, Any]]:
    if story["kind"] != "comparison":
        return kinds.render_non_comparison_page(story, direction=direction, page_index=page_index, svg_prefix=svg_prefix)
    pages = story["pages_resolved"]
    p_meta = pages[page_index]
    pid, role = p_meta["id"], p_meta["role"]
    num_str = f"{page_index + 1:02d} / {len(pages):02d}"
    prot = story.get("protected_terms") or []

    if role == "cover":
        plan = cf.plan_headline_fit(
            p_meta["headline"], page_id=pid, role="cover", direction=direction,
            copy_policy=story.get("copy_policy", "strict"), protected_terms=prot,
            kicker=story["kicker"], subtitle=p_meta["takeaway"],
        )
        kicker_txt = plan.rewrite_diff["display_kicker"] if plan.rewrite_diff else story["kicker"]
        sub_txt = plan.rewrite_diff["display_subtitle"] if plan.rewrite_diff else p_meta["takeaway"]
        h_html = "<br>\n".join(escape(ln) for ln in plan.lines)
        use_wide = plan.layout_variant == "wide-stacked" or direction != "editorial"
        layout_id = f"{direction}-cover-{'wide' if plan.layout_variant == 'wide-stacked' else 'standard'}"
        m_fs = cf.fit_single_line_font_px(story["metric"], 148 if direction == "stage" else (88 if use_wide else 80), 46, 960.0 if use_wide else 500.0)
        if use_wide:
            body_html = (
                f'<div class="st-cover-wide"><div><h1 class="st-h1" data-fit-box="headline" style="font-size:{plan.font_size_px}px;line-height:{plan.line_height};max-width:{plan.max_width_px}px;">{h_html}</h1>'
                f'<p class="st-sub" data-fit-box="subtitle">{escape(sub_txt)}</p></div>'
                f'<div class="st-metric-bar" data-fit-box="metric"><strong class="st-metric-val" style="font-size:{m_fs}px;">{escape(story["metric"])}</strong>'
                f'<span class="st-metric-lbl">{escape(story["metric_label"])}</span></div></div>'
            )
        else:
            body_html = (
                f'<div class="cover-grid"><div><h1 class="st-h1" data-fit-box="headline" style="font-size:{plan.font_size_px}px;line-height:{plan.line_height};max-width:{plan.max_width_px}px;">{h_html}</h1>'
                f'<p class="st-sub" data-fit-box="subtitle">{escape(sub_txt)}</p></div>'
                f'<div class="st-stat" data-fit-box="metric"><strong class="st-metric-val" style="display:block;font-size:{m_fs}px;">{escape(story["metric"])}</strong>'
                f'<span class="st-metric-lbl" style="display:block;margin-top:16px;">{escape(story["metric_label"])}</span></div></div>'
            )
        chart_type, hl_idx = None, None
    elif role == "evidence":
        plan = cf.plan_headline_fit(p_meta["headline"], page_id=pid, role="evidence", direction=direction, copy_policy="strict", protected_terms=prot)
        kicker_txt, h_html, hl_idx = story["kicker"], "<br>\n".join(escape(ln) for ln in plan.lines), story["highlight"]
        if direction == "editorial":
            layout_id, chart_type, vis = "editorial-ruled-table", "swiss-table", _render_editorial_table(story)
        elif direction == "swiss-research":
            layout_id, chart_type, vis = "comparison-horizontal", "bar-horizontal", _render_hbar_svg(story, svg_prefix)
        else:
            layout_id, chart_type, vis = "comparison-vertical", "bar-vertical", _render_vbar_svg(story, svg_prefix)
        body_html = (
            f'<div class="st-ev-head"><h2 class="st-h2" data-fit-box="headline" style="font-size:{plan.font_size_px}px;line-height:{plan.line_height};">{h_html}</h2>'
            f'<span class="st-unit" data-fit-box="unit">{escape(story["unit"])}</span></div>'
            f'<div class="st-ev-body" data-fit-box="chart">{vis}</div>'
            f'<p class="st-source" data-fit-box="source">{escape(p_meta["takeaway"])}</p>'
        )
    else:
        plan = cf.plan_headline_fit(p_meta["headline"], page_id=pid, role="conclusion", direction=direction, copy_policy="strict", protected_terms=prot)
        kicker_txt, h_html, chart_type, hl_idx = story["kicker"], "<br>\n".join(escape(ln) for ln in plan.lines), None, None
        cls, layout_id = {
            "editorial": ("st-conc-ed", "editorial-marginal-thesis"),
            "swiss-research": ("st-conc-res", "research-callout-thesis"),
        }.get(direction, ("st-conc-stg", "stage-centered-thesis"))
        body_html = (
            f'<div class="{cls}"><h2 class="st-h2" data-fit-box="headline" style="font-size:{plan.font_size_px}px;line-height:{plan.line_height};">{h_html}</h2>'
            f'<p class="st-takeaway" data-fit-box="takeaway">{escape(p_meta["takeaway"])}</p></div>'
        )

    inner_html = (
        f'<div class="st-canvas st-dir-{direction}">'
        f'<div class="st-folio" data-fit-box="folio"><span>{escape(kicker_txt)}</span><span class="st-folio-num">{num_str}</span></div>'
        f'{body_html}</div>'
    )
    rec: dict[str, Any] = {
        "id": pid, "role": role, "slide_number": page_index + 1, "direction": direction,
        "layout_id": layout_id, "chart_type": chart_type, "highlight_index": hl_idx,
        "title_lines": list(plan.lines), "font_size_px": plan.font_size_px,
        "source_refs": list(p_meta["source_refs"]), "fit_status": plan.fit_status,
        "attempted_fixes": list(plan.attempted_fixes), "diagnostics": list(plan.diagnostics),
    }
    if plan.rewrite_diff:
        rec["rewrite_diff"] = plan.rewrite_diff
    return inner_html, rec


def _is_link_or_reparse_point(path: Path) -> bool:
    """Return True if path is a symlink, Windows directory junction, or NTFS reparse point (P1-02)."""
    if os.path.islink(path):
        return True
    if hasattr(os.path, "isjunction") and os.path.isjunction(path):
        return True
    if os.name == "nt":
        try:
            st = os.lstat(path)
            if getattr(st, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
                return True
        except OSError:
            pass
    return False


def _assert_no_ancestor_links(abs_p: Path, *, action: str) -> None:
    """Inspect the ENTIRE ancestor chain from root down to abs_p for symlinks, junctions, or redirected paths (P1-02)."""
    anchor_str = abs_p.anchor
    darwin_sys_aliases = {"/var", "/tmp", "/etc"} if sys.platform == "darwin" else set()
    chain = list(reversed(abs_p.parents)) + [abs_p]
    for anc in chain:
        anc_str = str(anc)
        if anc_str == anchor_str or anc_str in darwin_sys_aliases:
            continue
        if _is_link_or_reparse_point(anc):
            raise ValueError(f"Refusing to {action} through symlink/reparse point: {anc} (target: {abs_p})")
    # Also verify deepest existing parent does not resolve to a different location than its lexical path
    cur = abs_p.parent
    while str(cur) != anchor_str and not cur.exists():
        cur = cur.parent
    if str(cur) != anchor_str and cur.exists():
        lex_norm = os.path.normcase(str(cur))
        res_norm = os.path.normcase(str(cur.resolve()))
        if sys.platform == "darwin":
            for alias in ("/var", "/tmp", "/etc"):
                if lex_norm == alias or lex_norm.startswith(alias + "/"):
                    lex_norm = "/private" + lex_norm
                    break
        if res_norm != lex_norm:
            raise ValueError(f"Refusing to {action} through redirected ancestor directory {cur} -> {cur.resolve()}")


def _validate_safe_publish_path(
    raw_path: Path, *, allowed_roots: list[Path] | None, action: str,
) -> Path:
    """Validate a publish/remove path lexically across its full ancestor chain without following symlinks (P1-01 / P1-02)."""
    abs_p = Path(os.path.abspath(str(raw_path)))
    _assert_no_ancestor_links(abs_p, action=action)
    if allowed_roots is not None:
        matched_root: Path | None = None
        for r in allowed_roots:
            root_lex = Path(os.path.abspath(str(r)))
            _assert_no_ancestor_links(root_lex, action=action)
            try:
                Path(os.path.normcase(str(abs_p))).relative_to(Path(os.path.normcase(str(root_lex))))
            except ValueError:
                continue
            if abs_p.parent.exists() and root_lex.exists():
                try:
                    Path(os.path.normcase(str(abs_p.parent.resolve()))).relative_to(Path(os.path.normcase(str(root_lex.resolve()))))
                except ValueError as exc:
                    raise ValueError(f"Refusing to {action} path escaping allowed root {root_lex}: {abs_p}") from exc
            matched_root = root_lex
            break
        if matched_root is None:
            raise ValueError(f"Refusing to {action} path outside allowed root(s): {abs_p}")
    return abs_p


def atomic_publish_files(
    file_map: dict[Path, bytes], *, remove_paths: list[Path] | None = None,
    allowed_roots: list[Path] | None = None,
    path_roots: dict[Path, Path] | None = None,
) -> None:
    """Best-effort two-phase multi-file publish with full-ancestor symlink/reparse & per-path root guards (BC-05 / R2-05 / P1-01 / P1-02)."""
    norm_path_roots: dict[str, Path] = {
        os.path.normcase(os.path.abspath(str(k))): Path(v)
        for k, v in (path_roots or {}).items()
    }
    norm_map: dict[Path, bytes] = {}
    for raw_p, data in file_map.items():
        lex_key = os.path.normcase(os.path.abspath(str(raw_p)))
        eff_roots = [norm_path_roots[lex_key]] if lex_key in norm_path_roots else allowed_roots
        safe_p = _validate_safe_publish_path(Path(raw_p), allowed_roots=eff_roots, action="publish")
        norm_map[safe_p] = data
    norm_remove: list[Path] = []
    for raw_r in remove_paths or []:
        lex_key = os.path.normcase(os.path.abspath(str(raw_r)))
        eff_roots = [norm_path_roots[lex_key]] if lex_key in norm_path_roots else allowed_roots
        safe_r = _validate_safe_publish_path(Path(raw_r), allowed_roots=eff_roots, action="remove")
        if safe_r not in norm_map and safe_r not in norm_remove:
            norm_remove.append(safe_r)
    staged: dict[Path, Path] = {}
    all_staged_tmps: list[Path] = []
    backups: dict[Path, bytes] = {}
    committed: list[Path] = []
    removed: list[Path] = []
    token = f"{os.getpid()}.{uuid.uuid4().hex[:8]}"
    try:
        # Phase 1: register each sibling temp path BEFORE writing so partial write failures always clean up
        for dest, payload in norm_map.items():
            dest.parent.mkdir(parents=True, exist_ok=True)
            _assert_no_ancestor_links(dest, action="publish")
            tmp_p = dest.parent / f".{dest.name}.tmp.{token}"
            _assert_no_ancestor_links(tmp_p, action="stage")
            all_staged_tmps.append(tmp_p)
            tmp_p.write_bytes(payload)
            staged[dest] = tmp_p
        # Phase 2: snapshot pre-existing contents before mutating any destination
        for target in list(norm_map.keys()) + norm_remove:
            _assert_no_ancestor_links(target, action="backup")
            if target.is_file() and target not in backups:
                backups[target] = target.read_bytes()
        # Phase 3: commit replacements and clean removals (re-verify full ancestor chain before every op)
        for dest, tmp_p in staged.items():
            _assert_no_ancestor_links(tmp_p, action="commit")
            _assert_no_ancestor_links(dest, action="replace")
            os.replace(tmp_p, dest)
            committed.append(dest)
        for rem_p in norm_remove:
            _assert_no_ancestor_links(rem_p, action="remove")
            if rem_p.is_file():
                rem_p.unlink()
                removed.append(rem_p)
    except BaseException as exc:
        cleanup_errors: list[str] = []
        rollback_errors: list[str] = []
        for tmp_p in all_staged_tmps:
            try:
                _assert_no_ancestor_links(tmp_p, action="cleanup")
                if tmp_p.exists():
                    tmp_p.unlink()
            except (OSError, ValueError) as c_exc:
                cleanup_errors.append(f"failed to remove staging temp {tmp_p}: {c_exc}")
        for dest in reversed(committed):
            if dest in backups:
                rb_tmp = dest.parent / f".{dest.name}.rb.{token}"
                rb_written = False
                try:
                    _assert_no_ancestor_links(dest, action="rollback")
                    _assert_no_ancestor_links(rb_tmp, action="rollback")
                    rb_tmp.write_bytes(backups[dest])
                    rb_written = True
                    _assert_no_ancestor_links(dest, action="rollback-replace")
                    os.replace(rb_tmp, dest)
                except (OSError, ValueError) as rb_exc:
                    if not rb_written:
                        try:
                            _assert_no_ancestor_links(rb_tmp, action="rollback-cleanup")
                            if rb_tmp.exists():
                                rb_tmp.unlink()
                        except (OSError, ValueError) as rbc_exc:
                            cleanup_errors.append(f"failed to remove rollback temp {rb_tmp}: {rbc_exc}")
                    try:
                        _assert_no_ancestor_links(dest, action="rollback-write")
                        dest.write_bytes(backups[dest])
                        if rb_written and rb_tmp.exists():
                            try:
                                _assert_no_ancestor_links(rb_tmp, action="rollback-cleanup")
                                rb_tmp.unlink()
                            except (OSError, ValueError) as rbc_exc:
                                cleanup_errors.append(f"failed to remove rollback temp {rb_tmp}: {rbc_exc}")
                    except (OSError, ValueError) as fb_exc:
                        backup_note = f" (recovery backup preserved at {rb_tmp})" if (rb_written and rb_tmp.exists()) else ""
                        rollback_errors.append(
                            f"failed to restore {dest}: replace={rb_exc}; direct_write={fb_exc}{backup_note}"
                        )
            else:
                try:
                    _assert_no_ancestor_links(dest, action="rollback-unlink")
                    dest.unlink(missing_ok=True)
                except (OSError, ValueError) as rb_exc:
                    rollback_errors.append(f"failed to remove newly created {dest}: {rb_exc}")
        for rem_p in reversed(removed):
            if rem_p in backups:
                try:
                    _assert_no_ancestor_links(rem_p, action="rollback-restore")
                    rem_p.write_bytes(backups[rem_p])
                except (OSError, ValueError) as rb_exc:
                    rollback_errors.append(f"failed to restore removed {rem_p}: {rb_exc}")
        if rollback_errors or cleanup_errors:
            details = "; ".join(rollback_errors + cleanup_errors)
            raise OSError(f"Publish failed ({exc}); rollback/cleanup incomplete: {details}") from exc
        raise


def build_slide_fragment_text(
    inner_html: str, page_record: dict[str, Any], notes: str = "", *, slide_meta: dict[str, Any] | None = None,
) -> str:
    meta: dict[str, Any] = {
        "slide_number": int(page_record["slide_number"]),
        "id": str(page_record["id"]),
        "include_header": False,
        "visual_role": str(page_record["role"]),
    }
    if slide_meta:
        for k in ("bg", "bg_image", "bg_alt", "polarity", "ink", "ink_muted", "accent", "accent_2", "surface", "border"):
            if slide_meta.get(k) is not None and str(slide_meta[k]).strip():
                meta[k] = str(slide_meta[k]).strip()
    parts = [f"<!-- slide: {json.dumps(meta, ensure_ascii=False)} -->", f"<style>\n{SHARED_STORY_SLIDE_CSS}\n</style>", inner_html]
    if notes.strip():
        parts.append(f'<aside class="notes">{escape(notes.strip())}</aside>')
    return "\n".join(parts) + "\n"
