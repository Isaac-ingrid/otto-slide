"""Compare extracted PPTX content against a plan derived from source slides."""
from __future__ import annotations

from collections import Counter, defaultdict, deque
import hashlib
import io
from pathlib import Path
from typing import Any
import zipfile

from _pptx_morph import plan_slide_morphs
from _pptx_parts import BoundedOpcReader, HAS_PILLOW, Image, bind_slide_media, px_emu
from _visual_styles import is_otto_style_plate_url
from html_to_pptx import measure_source_dom

_STATIC_MODES = {'static-ooxml', 'static-ooxml-fallback'}
_DOM_MODES = {'dom-playwright', 'dom-cdp'}


def replay_parity_source(
    path: Path, slides: list[dict[str, Any]], width: int, height: int, *,
    mode: str, grouping: Any, expanded_html: str | None,
    lint_failed: bool, skip_render: bool, has_selection: bool,
    bake_ambient_bg: bool = False, source_slide_by_frame: dict[int, int] | None = None,
) -> tuple[bool, str | None, str | None]:
    """Return measured, skip reason, optional warning; never substitute another engine."""
    if mode not in _DOM_MODES:
        return False, None, None
    if lint_failed:
        return False, 'html_lint_failed', None
    if skip_render:
        return False, 'skip_render_flag', None
    if not has_selection:
        return False, 'no_matching_slides', None
    if grouping not in ('line', 'block', 'auto'):
        return False, 'missing_source_dom_text_grouping', None
    engine, error = measure_source_dom(
        path, slides, width, height, modes=(mode,),
        text_grouping=grouping, expanded_html=expanded_html,
        bake_ambient_bg=bake_ambient_bg, source_slide_by_frame=source_slide_by_frame,
    )
    for sl in slides:
        baked_blob = sl.pop('_baked_bg_bytes', None)
        sl.pop('_baked_bg_ext', None)
        if engine == mode and isinstance(baked_blob, (bytes, bytearray)) and baked_blob:
            raw_b = bytes(baked_blob)
            sl['_replayed_baked_bytes'] = raw_b
            sl['_replayed_baked_sha256'] = hashlib.sha256(raw_b).hexdigest()
    if engine == mode:
        return True, None, None
    return False, 'source_dom_engine_unavailable', f'PPTX source DOM replay skipped ({mode}): {error}'


class TransitionParity:
    """Use the writer's source planner, never the output's names as expectations."""

    def __init__(self, source: list[dict[str, Any]], mode: str | None, *, measured: bool = False) -> None:
        self.plan = plan_slide_morphs(source) if measured or mode in _STATIC_MODES else None
        self.mode = mode
        self.incomplete = mode in _DOM_MODES and not measured
        self.checked = False
        self.failed = False

    def check(self, index: int, request: str, actual: dict[str, Any], *, followup: bool) -> list[str]:
        expected_names: Counter[str] | None = None
        if self.plan is not None:
            names, transitions, _ = self.plan
            expected = transitions[index]
            expected_names = Counter(f'!!{name}' for name in names[index])
        elif followup or request == 'none':
            expected = 'none'
        elif request in ('fade', 'push'):
            expected = request
        elif index == 0:
            expected = 'fade' if request == 'morph' else 'none'
        else:
            self.incomplete = True
            return []

        self.checked = True
        observed = str(actual.get('transition_kind') or 'none')
        issues = []
        if observed != expected:
            if followup:
                issues.append(f'slide {index + 1}: followup step frame must not carry a slide transition (got {observed!r})')
            else:
                issues.append(f'slide {index + 1}: pptx-transition-mismatch (expected {expected!r} for transition={request!r}, got {observed!r})')
        if expected_names is not None:
            actual_names = Counter(actual.get('morph_anchors') or ())
            if actual_names != expected_names:
                issues.append(f'slide {index + 1}: pptx-morph-anchor-mismatch (expected {sorted(expected_names.elements())!r}, got {sorted(actual_names.elements())!r})')
        self.failed |= bool(issues)
        return issues

    def status(self) -> dict[str, str | None]:
        if self.failed:
            return {'status': 'failed', 'reason': 'transition_or_anchor_mismatch'}
        if self.incomplete:
            reason = 'source_dom_measurement_required' if str(self.mode).startswith('dom-') else 'no_matching_source_compile_mode'
            return {'status': 'skipped', 'reason': reason}
        if not self.checked:
            return {'status': 'skipped', 'reason': 'no_matching_slides'}
        return {'status': 'passed', 'reason': None}


_POSITION_TOLERANCE_PCT = 1.0


def _match_positions(expected: list[tuple[float, float]], observed: list[tuple[float, float]]) -> bool:
    matched: dict[int, int] = {}
    for start in range(len(expected)):
        queue = deque([start])
        visited_left = {start}
        from_left: dict[int, int] = {}
        reverse = {left: right for right, left in matched.items()}
        free = None
        while queue and free is None:
            left = queue.popleft()
            x, y = expected[left]
            for right, (ox, oy) in enumerate(observed):
                if right in from_left or not (abs(x - ox) <= _POSITION_TOLERANCE_PCT and abs(y - oy) <= _POSITION_TOLERANCE_PCT):
                    continue
                from_left[right] = left
                if right not in matched:
                    free = right
                    break
                other = matched[right]
                if other not in visited_left:
                    visited_left.add(other)
                    queue.append(other)
        if free is None:
            return False
        while free is not None:
            left = from_left[free]
            matched[free] = left
            free = reverse.get(left)
    return True


def _check_picture_positions(
    number: int, pictures: list[dict[str, Any]], actual: list[dict[str, Any]], canvas: tuple[int, int],
) -> list[str]:
    width, height = map(px_emu, canvas)
    expected = defaultdict(list)
    observed = defaultdict(list)
    for pic in pictures:
        expected[pic['_media_rec']['sha256']].append((100 * px_emu(pic['x']) / width, 100 * px_emu(pic['y']) / height))
    for pic in actual:
        bbox = pic.get('bbox_pct')
        if bbox is not None:
            observed[pic['content_sha256']].append((bbox[0], bbox[1]))
    return [
        f'slide {number}: pptx-image-position-mismatch ({digest[:12]}: expected top-left % {sorted((round(x, 1), round(y, 1)) for x, y in positions)}, '
        f'got {sorted(observed[digest])}; tolerance {_POSITION_TOLERANCE_PCT:g}% of each canvas axis)'
        for digest, positions in expected.items() if not _match_positions(positions, observed[digest])
    ]


def _check_foreground_pictures(
    number: int, source: dict[str, Any], actual: dict[str, Any], *, canvas: tuple[int, int] | None = None,
) -> list[str]:
    pictures = [e for e in source['elements'] if e.get('_media_rec') is not None]
    expected = Counter(pic['_media_rec']['sha256'] for pic in pictures)
    observed = Counter(rec['content_sha256'] for rec in actual['images'])
    issues: list[str] = []
    if len(actual['images']) < len(pictures):
        issues.append(f"slide {number}: pptx-missing-image (HTML has {len(pictures)}, PPTX has {len(actual['images'])})")
    elif expected != observed:
        missing = sum((expected - observed).values())
        extra = sum((observed - expected).values())
        issues.append(f'slide {number}: pptx-image-identity-mismatch ({missing} missing, {extra} unexpected picture occurrences)')
    elif canvas is not None and min(canvas) > 0:
        issues.extend(_check_picture_positions(number, pictures, actual['images'], canvas))
    return issues


def check_media(
    number: int, source: dict[str, Any], actual: dict[str, Any], *,
    canvas: tuple[int, int] | None = None,
) -> list[str]:
    """Compare foreground pictures and direct static/user background digests for a single slide."""
    issues = _check_foreground_pictures(number, source, actual, canvas=canvas)
    bg_expected = (source.get('_bg_media_rec') or {}).get('sha256')
    bg_observed = (actual.get('bg_image') or {}).get('content_sha256')
    if bg_expected and not bg_observed:
        issues.append(f"slide {number}: pptx-missing-bg-image ({source['bg_image']!r})")
    elif bg_expected != bg_observed:
        issues.append(f'slide {number}: pptx-bg-image-identity-mismatch')
    return issues


def _images_within_gpu_tolerance(actual_blob: bytes, replayed_blob: bytes, *, max_mae: float = 1.8) -> bool:
    if actual_blob == replayed_blob:
        return True
    if not HAS_PILLOW or Image is None or not actual_blob or not replayed_blob:
        return False
    try:
        with Image.open(io.BytesIO(actual_blob)) as im_a, Image.open(io.BytesIO(replayed_blob)) as im_b:
            if im_a.size != im_b.size:
                return False
            a_s = im_a.convert('RGB').resize((160, 90))
            b_s = im_b.convert('RGB').resize((160, 90))
            ga = getattr(a_s, 'get_flattened_data', a_s.getdata)
            gb = getattr(b_s, 'get_flattened_data', b_s.getdata)
            pa, pb = list(ga()), list(gb())
            diff = sum(abs(x[0] - y[0]) + abs(x[1] - y[1]) + abs(x[2] - y[2]) for x, y in zip(pa, pb))
            return (diff / max(1, len(pa) * 3)) <= max_mae
    except Exception:
        return False


def _read_opc_part_bytes(pptx_path: Path, part_name: str) -> bytes:
    try:
        with zipfile.ZipFile(pptx_path, 'r') as zf:
            opc = BoundedOpcReader(zf)
            if part_name in opc.names:
                return opc.read_bytes(part_name, part_limit=opc.max_media_part_bytes, is_media=False)
    except Exception:
        return b''
    return b''


def verify_pptx_media(
    pptx_path: Path,
    assets_root: Path,
    parity_slides: list[dict[str, Any]],
    extracted_slides: list[dict[str, Any]],
    *,
    parity_filter: set[int] | None,
    frames_plan: list[dict[str, Any]] | None,
    app_meta: dict[str, Any],
    dom_measured: bool,
    skip_reason: str | None,
    position_canvas: tuple[int, int] | None,
) -> tuple[list[str], dict[str, Any]]:
    """Verify foreground pictures and per-slide background provenance (baked vs static_plate vs user_bg vs solid)."""
    media = bind_slide_media(parity_slides, assets_root)
    issues: list[str] = []
    if skip_reason is None:
        for item in media.dropped:
            if parity_filter is None or item['slide'] in parity_filter:
                issues.append(f"slide {item['slide']}: source-image-unavailable ({item['src']!r})")

    slide_bg_map: dict[int, dict[str, str]] = dict(app_meta.get('slide_bg_map') or {})
    has_bg_map = bool(app_meta.get('has_bg_map'))
    pkg_claims_baked = bool(app_meta.get('ambient_bg_baked'))
    compile_mode = str(app_meta.get('compile_mode') or '').strip()
    has_any_baked = any(v.get('source') == 'baked' for v in slide_bg_map.values())
    if pkg_claims_baked and not has_bg_map:
        issues.append('PPTX metadata claims ambient_bg_baked without per-slide otto-slide:bg-map provenance')
    elif pkg_claims_baked and not has_any_baked:
        issues.append('PPTX metadata claims ambient_bg_baked but otto-slide:bg-map records zero baked frames')
    elif has_any_baked and not pkg_claims_baked:
        issues.append('PPTX otto-slide:bg-map records baked frames without otto-slide:ambient-bg-baked flag')
    if (pkg_claims_baked or has_any_baked) and compile_mode not in _DOM_MODES:
        issues.append(f'PPTX claims baked WebGL backgrounds with non-DOM compile_mode {compile_mode!r}')

    n_frames = min(len(parity_slides), len(extracted_slides))
    if has_bg_map:
        expected_keys = set(range(1, len(parity_slides) + 1))
        actual_keys = set(slide_bg_map.keys())
        if extra_keys := sorted(actual_keys - expected_keys):
            issues.append(f'PPTX otto-slide:bg-map has out-of-range frame key(s) {extra_keys} (expected 1..{len(parity_slides)})')
        for miss_k in sorted(expected_keys - actual_keys):
            issues.append(f'slide {miss_k}: pptx-missing-bg-provenance-record')

    # Package-wide cross-source-slide baked digest ownership check (deterministic & never weakened by --slides filter)
    rec_baked_owner: dict[str, int] = {}
    obs_baked_owner: dict[str, int] = {}
    dup_frames_reported: set[int] = set()
    for g_idx in range(n_frames):
        f_num = g_idx + 1
        rec_g = slide_bg_map.get(f_num)
        if not rec_g or rec_g['source'] != 'baked':
            continue
        fp_g = frames_plan[g_idx] if (frames_plan and g_idx < len(frames_plan)) else None
        src_g = int(fp_g['source_slide']) if fp_g else f_num
        rec_sha_g = rec_g['sha256']
        obs_g = ((extracted_slides[g_idx].get('bg_image') or {}).get('content_sha256')) or ''
        if rec_sha_g:
            prev_rec = rec_baked_owner.get(rec_sha_g)
            if prev_rec is None:
                rec_baked_owner[rec_sha_g] = src_g
            elif prev_rec != src_g and f_num not in dup_frames_reported:
                issues.append(f'slide {f_num}: pptx-baked-bg-swapped-or-duplicated (matches source slide {prev_rec})')
                dup_frames_reported.add(f_num)
        if obs_g and obs_g == rec_sha_g:
            prev_obs = obs_baked_owner.get(obs_g)
            if prev_obs is None:
                obs_baked_owner[obs_g] = src_g
            elif prev_obs != src_g and f_num not in dup_frames_reported:
                issues.append(f'slide {f_num}: pptx-baked-bg-swapped-or-duplicated (matches source slide {prev_obs})')
                dup_frames_reported.add(f_num)

    fg_checked = False
    baked_checked = 0
    baked_record_matched = 0
    baked_source_reverified = 0
    baked_source_unreplayed = 0
    ambient_fallback_frames: list[int] = []
    unverified_bg_slides: list[str] = []

    for idx, h_sl in enumerate(parity_slides):
        s_num = idx + 1
        if parity_filter is not None and s_num not in parity_filter:
            continue
        if idx >= len(extracted_slides):
            break
        p_sl = extracted_slides[idx]

        if skip_reason is None:
            fg_checked = True
            issues.extend(_check_foreground_pictures(s_num, h_sl, p_sl, canvas=position_canvas))

        rec_entry = slide_bg_map.get(s_num)
        rec_source = rec_entry['source'] if rec_entry else None
        rec_sha = rec_entry['sha256'] if rec_entry else ''

        bg_actual = p_sl.get('bg_image')
        bg_observed = (bg_actual or {}).get('content_sha256')
        bg_fill = p_sl.get('bg_fill') or {'kind': 'inherited', 'srgb_hex': None}
        bg_static_expected = (h_sl.get('_bg_media_rec') or {}).get('sha256')
        source_allows_bake = (h_sl.get('ambient_slide') == 'webgl-silk')

        if rec_source == 'baked':
            baked_checked += 1
            if not source_allows_bake:
                issues.append(f'slide {s_num}: pptx-unexpected-baked-bg (source slide preserves explicit/light background)')
            elif not bg_observed:
                issues.append(f'slide {s_num}: pptx-missing-baked-ambient-bg')
            elif bg_observed != rec_sha:
                issues.append(
                    f'slide {s_num}: pptx-baked-bg-record-mismatch (recorded {rec_sha[:12]}, got {bg_observed[:12]})'
                )
            elif s_num not in dup_frames_reported:
                baked_record_matched += 1
                replayed_sha = h_sl.get('_replayed_baked_sha256')
                replayed_bytes = h_sl.get('_replayed_baked_bytes') or b''
                if replayed_sha:
                    matched_live = (bg_observed == replayed_sha)
                    if not matched_live and replayed_bytes and bg_actual and bg_actual.get('part'):
                        actual_blob = _read_opc_part_bytes(pptx_path, str(bg_actual['part']))
                        matched_live = _images_within_gpu_tolerance(actual_blob, replayed_bytes)
                    if matched_live:
                        baked_source_reverified += 1
                    else:
                        issues.append(
                            f'slide {s_num}: pptx-baked-bg-source-mismatch (PPTX background differs from live source WebGL render)'
                        )
                else:
                    baked_source_unreplayed += 1
        else:
            if pkg_claims_baked and source_allows_bake:
                ambient_fallback_frames.append(s_num)
            exp_kind = 'solid' if not h_sl.get('bg_image') else (
                'static_plate' if is_otto_style_plate_url(h_sl['bg_image']) else 'user_bg'
            )
            if rec_source is not None and rec_source != exp_kind:
                issues.append(f'slide {s_num}: pptx-bg-provenance-mismatch (HTML expects {exp_kind}, PPTX recorded {rec_source})')
            if skip_reason is not None and h_sl.get('bg_image') and bg_static_expected is None:
                issues.append(f"slide {s_num}: source-image-unavailable ({h_sl['bg_image']!r})")
            elif bg_static_expected and not bg_observed:
                issues.append(f"slide {s_num}: pptx-missing-bg-image ({h_sl['bg_image']!r})")
            elif bg_static_expected != bg_observed:
                issues.append(f'slide {s_num}: pptx-bg-image-identity-mismatch')
            elif rec_source in ('static_plate', 'user_bg') and rec_sha and bg_observed and rec_sha != bg_observed:
                issues.append(f'slide {s_num}: pptx-bg-record-mismatch (recorded {rec_sha[:12]}, got {bg_observed[:12]})')
            elif exp_kind == 'solid':
                exp_bg_hex = str(h_sl.get('bg_hex') or 'FFFFFF').strip().lstrip('#').upper()
                fill_kind = str(bg_fill.get('kind') or 'inherited')
                fill_hex = str(bg_fill.get('srgb_hex') or '').strip().upper()
                if fill_kind == 'solid' and fill_hex:
                    if fill_hex != exp_bg_hex:
                        issues.append(
                            f'slide {s_num}: pptx-bg-solid-color-mismatch (HTML expects #{exp_bg_hex}, PPTX has #{fill_hex})'
                        )
                else:
                    unverified_bg_slides.append(f'slide {s_num}:{fill_kind}')

    has_selected_ambient = baked_checked > 0 or bool(ambient_fallback_frames)
    all_records_matched = baked_checked > 0 and baked_record_matched == baked_checked
    all_replayed = bool(fg_checked and baked_checked > 0 and baked_source_unreplayed == 0 and baked_source_reverified == baked_checked)
    bake_counts = (
        {
            'baked_count': baked_checked,
            'baked_replayed_count': baked_source_reverified,
            'ambient_fallback_count': len(ambient_fallback_frames),
            'ambient_fallback_frames': ambient_fallback_frames,
        }
        if has_selected_ambient
        else {}
    )

    if issues:
        status_obj: dict[str, Any] = {'status': 'failed', 'reason': 'media_mismatch'}
        if has_selected_ambient or pkg_claims_baked:
            status_obj.update({
                'ambient_bg_baked': True,
                'export_record_matched': all_records_matched,
                'source_reverified': all_replayed,
                **bake_counts,
            })
        return issues, status_obj

    if unverified_bg_slides:
        status_obj = {
            'status': 'skipped',
            'reason': f"unverified_pptx_bg_fill ({', '.join(unverified_bg_slides)})",
            'unverified_bg_slides': unverified_bg_slides,
        }
        if has_selected_ambient:
            status_obj.update({
                'ambient_bg_baked': True,
                'verification_level': ('source_replayed' if all_replayed else 'export_record_only') if baked_checked > 0 else 'static_fallback_only',
                'export_record_matched': all_records_matched,
                'source_reverified': all_replayed,
                **bake_counts,
            })
        return issues, status_obj

    if not fg_checked:
        if baked_checked > 0:
            return issues, {
                'status': 'skipped',
                'reason': f"baked_bg_export_record_only ({skip_reason or 'no_matching_slides'})",
                'ambient_bg_baked': True,
                'verification_level': 'export_record_only',
                'export_record_matched': all_records_matched,
                'source_reverified': False,
                **bake_counts,
            }
        return issues, {'status': 'skipped', 'reason': skip_reason or 'no_matching_slides'}

    if baked_checked > 0 and baked_source_unreplayed > 0:
        return issues, {
            'status': 'skipped',
            'reason': 'baked_bg_export_record_only (source_webgl_unavailable)',
            'ambient_bg_baked': True,
            'verification_level': 'export_record_only',
            'export_record_matched': all_records_matched,
            'source_reverified': False,
            **bake_counts,
        }

    status_obj = {'status': 'passed', 'reason': None}
    if has_selected_ambient:
        status_obj.update({
            'ambient_bg_baked': True,
            'verification_level': 'source_replayed' if baked_checked > 0 else 'static_fallback_only',
            'export_record_matched': all_records_matched,
            'source_reverified': all_replayed,
            **bake_counts,
        })
    return issues, status_obj
