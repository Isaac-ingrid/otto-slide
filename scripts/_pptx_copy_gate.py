"""Browser-independent comparison of authored slide copy against editable OOXML text."""
from __future__ import annotations

from collections import Counter
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
import re
from typing import Any
import unicodedata

_VOID = frozenset('area base br col embed hr img input link meta param source track wbr'.split())
_TEXT_BLOCK = frozenset('h1 h2 h3 h4 h5 h6 p li dt dd pre figcaption caption blockquote td th text'.split())
_LAYOUT = frozenset('address article aside div dl figure footer header main nav section ol ul table tr svg'.split())
_IGNORE = frozenset('script style template noscript title desc defs metadata'.split())
_HIDDEN_STYLE = re.compile(r'(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden)\s*(?:!important\s*)?(?:;|$)', re.I)


class _SlideCopy(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.slides: list[list[tuple[str, str]]] = []
        self.stack: list[tuple[str, bool, bool]] = []  # tag, excluded, split boundary
        self._minimal_stack: list[bool] = []
        self.chunks: list[str] = []

    def _flush(self) -> None:
        text = ' '.join(''.join(self.chunks).split())
        self.chunks.clear()
        if text:
            kind = 'table' if any(tag in ('td', 'th') for tag, _, _ in self.stack) else 'slide'
            self.slides[-1].append((kind, text))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        fields = {key: value or '' for key, value in attrs}
        classes = set(fields.get('class', '').split())
        is_min_self = fields.get('data-chrome', '').strip().lower() == 'minimal' or 'vs-chrome-minimal' in classes
        if not self.stack:
            if tag == 'section' and ('slide' in classes or 'data-slide' in fields):
                self.slides.append([])
                self.stack.append((tag, False, True))
                self._minimal_stack.append(is_min_self)
            return
        in_minimal = self._minimal_stack[-1] or is_min_self
        excluded = (self.stack[-1][1] or tag in _IGNORE or 'hidden' in fields
                    or fields.get('aria-hidden', '').lower() == 'true'
                    or _HIDDEN_STYLE.search(fields.get('style', '')) is not None
                    or (tag == 'aside' and 'notes' in classes)
                    or (in_minimal and bool(classes & {'vs-mast', 'vs-rail'}))
                    or (len(self.stack) == 1 and tag == 'header' and 'slide-header' in classes))
        if tag in _VOID:
            if tag in ('br', 'wbr') and not excluded:
                self.chunks.append(' ')
            return
        # Preserve inline emphasis inside semantic text, but split standalone labels
        # in a generic layout (siblings in a flex/grid row may be exported separately).
        boundary = not excluded and (tag in _TEXT_BLOCK or tag in _LAYOUT
                                     or not any(t in _TEXT_BLOCK for t, _, _ in self.stack))
        if boundary:
            self._flush()
        self.stack.append((tag, excluded, boundary))
        self._minimal_stack.append(in_minimal)

    def handle_endtag(self, tag: str) -> None:
        for idx in range(len(self.stack) - 1, -1, -1):
            if self.stack[idx][0] == tag:
                if any(boundary for _, _, boundary in self.stack[idx:]):
                    self._flush()
                del self.stack[idx:]
                del self._minimal_stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if self.stack and not self.stack[-1][1]:
            self.chunks.append(data)

    def close(self) -> None:
        super().close()
        if self.stack:
            self._flush()


def _compact(text: str) -> str:
    return unicodedata.normalize('NFC', ''.join(text.split()))


def _code_is_percent(code: str, negative: bool = False) -> bool:
    parts = code.split(";")
    section = parts[1] if negative and len(parts) > 1 and parts[1].strip() else parts[0]
    cleaned = re.sub(r'"[^"]*"|\\.', "", section)
    return "%" in cleaned


def _chart_key(text: str, code: str | None = None):
    """Compare exact values, preserving percentage semantics and ignoring only display precision."""
    if code is None:  # visible HTML label
        if not re.fullmatch(r"[+\-−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?[%％]?", text):
            return text
        percent = text.endswith(("%", "％"))
        text = text.rstrip("%％").replace(",", "").replace("−", "-")
    try:
        value = Decimal(text)
        if not value.is_finite():
            return text
        if code is not None:  # cached chart value, never a body text or category
            percent = _code_is_percent(code, value < 0)
        elif percent:
            sign, digits, exponent = value.as_tuple()
            value = Decimal((sign, digits, exponent-2))
        return value, percent
    except (InvalidOperation, ValueError):
        return text


def check_copy(
    html: str,
    pptx_slides: list[dict],
    slides_filter: set[int] | None,
    *,
    frames_plan: list[dict[str, Any]] | None = None,
) -> dict:
    """Check author copy slide by slide, consuming expected units and flagging unrevealed step leaks."""
    source = _SlideCopy()
    source.feed(html)
    source.close()

    frames_by_source: dict[int, list[int]] = {}
    if frames_plan:
        for fp in frames_plan:
            src_num = int(fp["source_slide"])
            f_num = int(fp["frame_number"])
            frames_by_source.setdefault(src_num, []).append(f_num)

    checked_slides, missing, premature = [], [], []
    checked_units = 0
    for number, units in enumerate(source.slides, 1):
        if slides_filter is not None and number not in slides_filter:
            continue
        checked_slides.append(number)
        checked_units += len(units)
        slide = pptx_slides[number - 1] if number <= len(pptx_slides) else {}
        pools = {
            'slide': _compact(''.join([slide.get('title', ''), *slide.get('texts', [])])),
            'table': '\0'.join(_compact(cell) for table in slide.get('tables', []) for row in table for cell in row),
        }
        # Consume each chart point at most once. Never search within a larger value.
        formats = slide.get("chart_label_formats", [])
        labels = Counter()
        for pos, raw in enumerate(slide.get("chart_labels", [])):
            code = formats[pos] if pos < len(formats) else None
            labels[_compact(raw) if code is None else _chart_key(raw, code)] += 1

        def consume_label(kind, needle):
            if kind != "slide" or not labels:
                return False
            key = needle if labels[needle] else _chart_key(needle)
            if labels[key] <= 0:
                return False
            labels[key] -= 1
            return True

        unmatched: set[int] = set()
        needles = [_compact(text) for _, text in units]
        for idx in sorted(range(len(units)), key=lambda i: -len(needles[i])):
            kind, _ = units[idx]
            needle = needles[idx]
            if consume_label(kind, needle):
                continue
            start = pools[kind].find(needle)
            if start < 0:
                unmatched.add(idx)
                continue
            end = start + len(needle)
            pools[kind] = pools[kind][:start] + '\0' + pools[kind][end:]
        missing.extend({'slide': number, 'kind': kind, 'text': text}
                       for idx, (kind, text) in enumerate(units) if idx in unmatched)

        if frames_plan and number <= len(frames_plan):
            fp = frames_plan[number - 1]
            sib_frames = [f for f in frames_by_source.get(int(fp["source_slide"]), []) if 1 <= f <= len(source.slides)]
            if len(sib_frames) > 1:
                superset_counts: Counter[tuple[str, str]] = Counter()
                for sf in sib_frames:
                    for u_key, u_cnt in Counter(source.slides[sf - 1]).items():
                        if u_cnt > superset_counts[u_key]:
                            superset_counts[u_key] = u_cnt
                unrevealed_counts = superset_counts - Counter(units)
                forbidden_units = [u for u, cnt in unrevealed_counts.items() for _ in range(cnt)]
                f_needles = [_compact(text) for _, text in forbidden_units]
                for f_idx in sorted(range(len(forbidden_units)), key=lambda i: -len(f_needles[i])):
                    f_kind, f_text = forbidden_units[f_idx]
                    f_needle = f_needles[f_idx]
                    if not f_needle:
                        continue
                    if consume_label(f_kind, f_needle):
                        premature.append({'slide': number, 'kind': f_kind, 'text': f_text})
                        continue
                    hit = pools[f_kind].find(f_needle)
                    if hit >= 0:
                        end = hit + len(f_needle)
                        pools[f_kind] = pools[f_kind][:hit] + '\0' + pools[f_kind][end:]
                        premature.append({'slide': number, 'kind': f_kind, 'text': f_text})

    return {
        'ok': not missing and not premature,
        'checked_slides': checked_slides,
        'checked_units': checked_units,
        'missing': missing,
        'premature': premature,
    }
