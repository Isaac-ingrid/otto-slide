"""Compare extracted PPTX content against a plan derived from source slides."""
from __future__ import annotations

from collections import Counter, defaultdict, deque
from pathlib import Path
from typing import Any

from _pptx_morph import plan_slide_morphs
from _pptx_parts import px_emu
from html_to_pptx import measure_source_dom

_STATIC_MODES = {'static-ooxml', 'static-ooxml-fallback'}
_DOM_MODES = {'dom-playwright', 'dom-cdp'}


def replay_parity_source(
    path: Path, slides: list[dict[str, Any]], width: int, height: int, *,
    mode: str, grouping: Any, expanded_html: str | None,
    lint_failed: bool, skip_render: bool, has_selection: bool,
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
    if grouping not in ('line', 'block'):
        return False, 'missing_source_dom_text_grouping', None
    engine, error = measure_source_dom(path, slides, width, height, modes=(mode,),
                                       text_grouping=grouping, expanded_html=expanded_html)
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
        elif followup or request in ('none', 'push'):
            expected = 'none'
        elif request == 'fade':
            expected = 'fade'
        elif index == 0:
            expected = 'fade' if request == 'morph' else 'none'
        else:
            # The output can identify the capture mode, but cannot tell us which
            # source objects *should* have survived live DOM measurement.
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
    # Find a one-to-one match; a greedy choice can strand another occurrence of the same image.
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


def check_media(number: int, source: dict[str, Any], actual: dict[str, Any], *, canvas: tuple[int, int] | None = None) -> list[str]:
    """Check embedded identities, optionally match picture origins, and compare backgrounds separately."""
    pictures = [e for e in source['elements'] if e.get('_media_rec') is not None]
    expected = Counter(pic['_media_rec']['sha256'] for pic in pictures)
    observed = Counter(rec['content_sha256'] for rec in actual['images'])
    issues = []
    if len(actual['images']) < len(pictures):
        issues.append(f"slide {number}: pptx-missing-image (HTML has {len(pictures)}, PPTX has {len(actual['images'])})")
    elif expected != observed:
        missing = sum((expected - observed).values())
        extra = sum((observed - expected).values())
        issues.append(f'slide {number}: pptx-image-identity-mismatch ({missing} missing, {extra} unexpected picture occurrences)')
    elif canvas is not None and min(canvas) > 0:
        issues.extend(_check_picture_positions(number, pictures, actual['images'], canvas))
    bg_expected = (source.get('_bg_media_rec') or {}).get('sha256')
    bg_observed = (actual.get('bg_image') or {}).get('content_sha256')
    if bg_expected and not bg_observed:
        issues.append(f"slide {number}: pptx-missing-bg-image ({source['bg_image']!r})")
    elif bg_expected != bg_observed:
        issues.append(f'slide {number}: pptx-bg-image-identity-mismatch')
    return issues
