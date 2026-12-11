"""Compare extracted PPTX content against a plan derived from source slides."""
from __future__ import annotations

from collections import Counter
from typing import Any

from _pptx_morph import plan_slide_morphs

_STATIC_MODES = {'static-ooxml', 'static-ooxml-fallback'}


class TransitionParity:
    """Use the same static planner as the writer, never the output's names as expectations."""

    def __init__(self, source: list[dict[str, Any]], mode: str | None) -> None:
        self.plan = plan_slide_morphs(source) if mode in _STATIC_MODES else None
        self.mode = mode
        self.incomplete = False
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


def check_media(number: int, source: dict[str, Any], actual: dict[str, Any]) -> list[str]:
    """Check embedded identities (including repeats) and background independently."""
    pictures = [e['_media_rec'] for e in source['elements'] if e.get('_media_rec') is not None]
    expected = Counter(rec['sha256'] for rec in pictures)
    observed = Counter(rec['content_sha256'] for rec in actual['images'])
    issues = []
    if len(actual['images']) < len(pictures):
        issues.append(f"slide {number}: pptx-missing-image (HTML has {len(pictures)}, PPTX has {len(actual['images'])})")
    elif expected != observed:
        missing = sum((expected - observed).values())
        extra = sum((observed - expected).values())
        issues.append(f'slide {number}: pptx-image-identity-mismatch ({missing} missing, {extra} unexpected picture occurrences)')
    bg_expected = (source.get('_bg_media_rec') or {}).get('sha256')
    bg_observed = (actual.get('bg_image') or {}).get('content_sha256')
    if bg_expected and not bg_observed:
        issues.append(f"slide {number}: pptx-missing-bg-image ({source['bg_image']!r})")
    elif bg_expected != bg_observed:
        issues.append(f'slide {number}: pptx-bg-image-identity-mismatch')
    return issues
