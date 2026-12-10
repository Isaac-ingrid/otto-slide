"""Browser-independent comparison of authored slide copy against editable OOXML text."""
from __future__ import annotations

from html.parser import HTMLParser
import re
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
        if not self.stack:
            if tag == 'section' and ('slide' in classes or 'data-slide' in fields):
                self.slides.append([])
                self.stack.append((tag, False, True))
            return
        excluded = (self.stack[-1][1] or tag in _IGNORE or 'hidden' in fields
                    or fields.get('aria-hidden', '').lower() == 'true'
                    or _HIDDEN_STYLE.search(fields.get('style', '')) is not None
                    or (tag == 'aside' and 'notes' in classes)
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

    def handle_endtag(self, tag: str) -> None:
        for idx in range(len(self.stack) - 1, -1, -1):
            if self.stack[idx][0] == tag:
                if any(boundary for _, _, boundary in self.stack[idx:]):
                    self._flush()
                del self.stack[idx:]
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


def check_copy(html: str, pptx_slides: list[dict], slides_filter: set[int] | None) -> dict:
    """Check author copy slide by slide, consuming each matching occurrence once."""
    source = _SlideCopy()
    source.feed(html)
    source.close()
    checked_slides, missing = [], []
    checked_units = 0
    for number, units in enumerate(source.slides, 1):
        if slides_filter and number not in slides_filter:
            continue
        checked_slides.append(number)
        checked_units += len(units)
        slide = pptx_slides[number - 1] if number <= len(pptx_slides) else {}
        # OOXML may split logical text across paragraphs/shapes; ignore wrap spacing.
        # Keep table and non-table text separate so a caption cannot stand in for a cell.
        pools = {
            'slide': _compact(''.join([slide.get('title', ''), *slide.get('texts', [])])),
            'table': '\0'.join(_compact(cell) for table in slide.get('tables', []) for row in table for cell in row),
        }
        unmatched: set[int] = set()
        needles = [_compact(text) for _, text in units]
        for idx in sorted(range(len(units)), key=lambda i: -len(needles[i])):
            kind, _ = units[idx]
            needle = needles[idx]
            start = pools[kind].find(needle)
            if start < 0:
                unmatched.add(idx)
                continue
            end = start + len(needle)
            pools[kind] = pools[kind][:start] + '\0' + pools[kind][end:]
        missing.extend({'slide': number, 'kind': kind, 'text': text}
                       for idx, (kind, text) in enumerate(units) if idx in unmatched)
    return {'ok': not missing, 'checked_slides': checked_slides, 'checked_units': checked_units, 'missing': missing}
