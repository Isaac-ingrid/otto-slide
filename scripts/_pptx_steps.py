#!/usr/bin/env python3
"""Optional progressive click-step (`data-anim-trigger="click"`) & focus-step (`data-focus-step`) HTML expander."""
from __future__ import annotations

import html as html_lib
from html.parser import HTMLParser
import re
from typing import Any

from _deck_css import STAGE_CHROME_IDS, _NESTABLE_AT_RULE_RE, _split_css_top_level, extract_and_strip_notes

_ATTR_RE = re.compile(r'([a-zA-Z0-9_:-]+)\s*(?:=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s"\'=<>`]+)))?')
_VOID_TAGS = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"})
_OPEN_TAG_RE = re.compile(r"<([a-zA-Z][a-zA-Z0-9_:-]*)(\s(?:(?:\"[^\"]*\"|'[^']*'|[^>\"'])*))?(\s*/?)>", re.DOTALL)
_STYLE_BLOCK_RE = re.compile(r"(<style\b[^>]*>)(.*?)(</style>)", re.IGNORECASE | re.DOTALL)
_SCOPED_SEL_PREFIX_RE = re.compile(r'^\s*\.slide\[data-slide="(\d+)"\](.*)$', re.DOTALL)
_ANY_ID_DECL_RE = re.compile(r'(?<![a-zA-Z0-9_:-])id\s*=\s*(?:"([^"]+)"|\'([^\']+)\'|([^\s"\'=<>`]+))', re.IGNORECASE)
_URL_FRAG_RE = re.compile(r"""url\(\s*(['"]?)#([a-zA-Z0-9_.:-]+)\1\s*\)""", re.IGNORECASE)
_CSS_ID_SEL_RE = re.compile(r"#([a-zA-Z_][a-zA-Z0-9_-]*)")
_IDREF_LIST_ATTRS = frozenset({"aria-labelledby", "aria-describedby", "aria-controls", "aria-owns", "headers"})
_IDREF_SINGLE_ATTRS = frozenset({"for", "aria-activedescendant", "data-pulse-dot"})


class _SlideSectionLocator(HTMLParser):
    """Depth-aware HTML slide `<section>` locator immune to nested `<section>` tags."""

    def __init__(self, src: str) -> None:
        super().__init__(convert_charrefs=False)
        self.src = src
        self._line_offsets: list[int] = [0]
        for idx, ch in enumerate(src):
            if ch == "\n":
                self._line_offsets.append(idx + 1)
        self.in_overview = 0
        self.cur: dict[str, Any] | None = None
        self.sections: list[dict[str, Any]] = []

    def _abs_offset(self) -> int:
        line_no, col = self.getpos()
        return self._line_offsets[line_no - 1] + col

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        amap = {k.lower(): (v or "") for k, v in attrs}
        cls_set = set(amap.get("class", "").split())
        if self.in_overview > 0:
            if tag_l not in _VOID_TAGS:
                self.in_overview += 1
            return
        if "deck-overview" in cls_set or amap.get("id") in STAGE_CHROME_IDS:
            if tag_l not in _VOID_TAGS:
                self.in_overview = 1
            return
        if self.cur is None:
            if tag_l == "section" and ("slide" in cls_set or "data-slide" in amap):
                open_start = self._abs_offset()
                raw_open = self.get_starttag_text() or ""
                self.cur = {"open_start": open_start, "open_end": open_start + len(raw_open), "open_tag": raw_open, "depth": 1}
        elif tag_l == "section":
            self.cur["depth"] += 1

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if self.in_overview > 0:
            if tag_l not in _VOID_TAGS:
                self.in_overview -= 1
            return
        if self.cur is not None and tag_l == "section":
            self.cur["depth"] -= 1
            if self.cur["depth"] <= 0:
                close_start = self._abs_offset()
                gt = self.src.find(">", close_start)
                close_end = (gt + 1) if gt >= 0 else len(self.src)
                self.sections.append({
                    "span": (self.cur["open_start"], close_end),
                    "open_tag": self.cur["open_tag"],
                    "body_html": self.src[self.cur["open_end"] : close_start],
                    "close_tag": self.src[close_start:close_end],
                })
                self.cur = None


def locate_slide_sections(raw_html: str) -> list[dict[str, Any]]:
    loc = _SlideSectionLocator(raw_html)
    loc.feed(raw_html)
    loc.close()
    return loc.sections


def _parse_attrs(raw: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for k, v1, v2, v3 in _ATTR_RE.findall(raw or ""):
        out.append((k, v1 if v1 != "" else (v2 if v2 != "" else v3)))
    return out


def _collect_declared_ids(html_text: str) -> set[str]:
    out: set[str] = set()
    for m in _ANY_ID_DECL_RE.finditer(html_text or ""):
        val = (m.group(1) or m.group(2) or m.group(3) or "").strip()
        if val:
            out.add(val)
    return out


def _build_frame_id_map(slide_ids: set[str], step_idx: int, reserved_ids: set[str]) -> dict[str, str]:
    id_map: dict[str, str] = {}
    for oid in sorted(slide_ids):
        cand = f"{oid}-step{step_idx}"
        seq = 2
        while cand in reserved_ids:
            cand = f"{oid}-step{step_idx}-{seq}"
            seq += 1
        reserved_ids.add(cand)
        id_map[oid] = cand
    return id_map


def _rewrite_css_urls(text: str, id_map: dict[str, str]) -> str:
    if not id_map or "url(" not in text.lower():
        return text
    return _URL_FRAG_RE.sub(
        lambda m: f"url({m.group(1)}#{id_map.get(m.group(2), m.group(2))}{m.group(1)})",
        text,
    )


def _rewrite_html_id_refs(fragment_html: str, id_map: dict[str, str]) -> str:
    """Rewrite declared IDs and local HTML/SVG/ARIA/CSS `url(#...)` references inside a cloned frame."""
    if not id_map:
        return fragment_html

    def _repl_tag(m_tag: re.Match[str]) -> str:
        tag_name, attrs_raw, self_close = m_tag.group(1), m_tag.group(2) or "", m_tag.group(3) or ""
        if not attrs_raw.strip():
            return m_tag.group(0)
        changed = False
        rebuilt: list[str] = []
        last_end = 0
        for ma in _ATTR_RE.finditer(attrs_raw):
            rebuilt.append(attrs_raw[last_end : ma.start()])
            last_end = ma.end()
            k = ma.group(1)
            kl = k.lower()
            has_eq = "=" in ma.group(0)
            if not has_eq:
                rebuilt.append(ma.group(0))
                continue
            raw_val = ma.group(2) if ma.group(2) != "" else (ma.group(3) if ma.group(3) != "" else ma.group(4))
            val = html_lib.unescape(raw_val)
            new_val = val
            if kl == "id" and val in id_map:
                new_val = id_map[val]
            elif kl in _IDREF_SINGLE_ATTRS and val in id_map:
                new_val = id_map[val]
            elif kl in _IDREF_LIST_ATTRS:
                toks = [id_map.get(tok, tok) for tok in val.split() if tok]
                new_val = " ".join(toks)
            elif kl in ("href", "xlink:href") and val.strip().startswith("#"):
                frag = val.strip()[1:]
                if frag in id_map:
                    new_val = f"#{id_map[frag]}"
            if "url(" in new_val.lower():
                new_val = _rewrite_css_urls(new_val, id_map)
            if new_val != val:
                changed = True
                rebuilt.append(f'{k}="{html_lib.escape(new_val, quote=True)}"')
            else:
                rebuilt.append(ma.group(0))
        if not changed:
            return m_tag.group(0)
        rebuilt.append(attrs_raw[last_end:])
        return f"<{tag_name}{''.join(rebuilt)}{self_close}>"

    return _OPEN_TAG_RE.sub(_repl_tag, fragment_html)


def _remap_css_rules_for_frames(
    css_text: str,
    orig_frame_maps: dict[int, list[tuple[int, dict[str, str]]]],
) -> str:
    """Expand `.slide[data-slide=\"N\"]` rules across cloned frames while rewriting `#id` and `url(#id)`."""
    n = len(css_text)
    i = 0
    out: list[str] = []
    while i < n:
        ws_start = i
        while i < n and css_text[i].isspace():
            i += 1
        if i > ws_start:
            out.append(css_text[ws_start:i])
        if i >= n:
            break
        if css_text[i : i + 2] == "/*":
            end = css_text.find("*/", i + 2)
            if end == -1:
                out.append(css_text[i:])
                break
            out.append(css_text[i : end + 2])
            i = end + 2
            continue
        prelude_start, quote, brace_pos, semi_pos = i, None, -1, -1
        while i < n:
            ch = css_text[i]
            if quote:
                i += 2 if (ch == "\\" and i + 1 < n) else 1
                if ch == quote:
                    quote = None
                continue
            if css_text[i : i + 2] == "/*":
                end = css_text.find("*/", i + 2)
                i = n if end == -1 else end + 2
                continue
            if ch in ("'", '"'):
                quote = ch
            elif ch == "{":
                brace_pos = i
                i += 1
                break
            elif ch == ";":
                semi_pos = i
                i += 1
                break
            i += 1
        if semi_pos != -1:
            out.append(css_text[prelude_start : semi_pos + 1])
            continue
        if brace_pos == -1:
            out.append(css_text[prelude_start:])
            break
        prelude = css_text[prelude_start:brace_pos].strip()
        depth, body_start, quote = 1, brace_pos + 1, None
        while i < n and depth > 0:
            ch = css_text[i]
            if quote:
                i += 2 if (ch == "\\" and i + 1 < n) else 1
                if ch == quote:
                    quote = None
                continue
            if css_text[i : i + 2] == "/*":
                end = css_text.find("*/", i + 2)
                i = n if end == -1 else end + 2
                continue
            if ch in ("'", '"'):
                quote = ch
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    break
            i += 1
        body_end = i
        if i < n and css_text[i] == "}":
            i += 1
        body = css_text[body_start:body_end]
        if prelude.startswith("@"):
            inner = _remap_css_rules_for_frames(body, orig_frame_maps) if _NESTABLE_AT_RULE_RE.match(prelude) else body
            out.append(f"{prelude} {{{inner}}}")
            continue

        grouped_by_body: list[tuple[str, list[str]]] = []
        body_index: dict[str, int] = {}

        def _add_sel_for_body(sel_s: str, body_s: str) -> None:
            if body_s in body_index:
                grouped_by_body[body_index[body_s]][1].append(sel_s)
            else:
                body_index[body_s] = len(grouped_by_body)
                grouped_by_body.append((body_s, [sel_s]))

        for raw_sel in _split_css_top_level(prelude, ","):
            sel = raw_sel.strip()
            if not sel:
                continue
            m_sc = _SCOPED_SEL_PREFIX_RE.match(sel)
            if not m_sc:
                _add_sel_for_body(sel, body)
                continue
            orig_id = int(m_sc.group(1))
            rest = m_sc.group(2)
            frames_for_orig = orig_frame_maps.get(orig_id)
            if not frames_for_orig:
                _add_sel_for_body(sel, body)
                continue
            for frame_num, fmap in frames_for_orig:
                rest_mapped = _CSS_ID_SEL_RE.sub(lambda m: f"#{fmap.get(m.group(1), m.group(1))}", rest) if fmap else rest
                body_mapped = _rewrite_css_urls(body, fmap) if fmap else body
                _add_sel_for_body(f'.slide[data-slide="{frame_num}"]{rest_mapped}', body_mapped)

        out.append("\n".join(f"{', '.join(sels)} {{{b_txt}}}" for b_txt, sels in grouped_by_body))
    return "".join(out)


def _parse_focus_steps(raw: str) -> set[int]:
    out: set[int] = set()
    for tok in re.split(r"[,\s]+", (raw or "").strip()):
        if tok.isdigit() and int(tok) > 0:
            out.add(int(tok))
    return out


def _append_inline_style(open_tag: str, extra_css: str) -> str:
    m_st = re.search(r'(?<![a-zA-Z0-9_:-])style\s*=\s*(["\'])(.*?)\1', open_tag, re.IGNORECASE | re.DOTALL)
    if m_st:
        q, existing = m_st.group(1), m_st.group(2).rstrip().rstrip(";")
        merged = f"{existing}; {extra_css}" if existing else extra_css
        return open_tag[: m_st.start()] + f"style={q}{merged}{q}" + open_tag[m_st.end() :]
    if open_tag.endswith("/>"):
        return open_tag[:-2] + f' style="{extra_css}"/>'
    return open_tag[:-1] + f' style="{extra_css}">'


def _rewrite_section_open_tag(
    open_tag: str,
    new_slide_num: int,
    *,
    is_followup_frame: bool,
    id_map: dict[str, str] | None = None,
) -> str:
    attrs = _parse_attrs(open_tag[len("<section") : -1])
    rebuilt: list[tuple[str, str]] = []
    saw_slide = False
    saw_source_slide = False
    orig_slide_val = ""
    saw_trans = False
    for k, v in attrs:
        kl = k.lower()
        if kl == "id" and id_map and html_lib.unescape(v) in id_map:
            v = id_map[html_lib.unescape(v)]
        elif kl == "class" and is_followup_frame:
            v = " ".join(c for c in v.split() if c != "is-active")
        elif kl == "data-slide":
            orig_slide_val = v
            v = str(new_slide_num)
            saw_slide = True
        elif kl == "data-source-slide":
            saw_source_slide = True
        elif kl == "data-notes" and is_followup_frame:
            continue
        elif kl == "data-transition" and is_followup_frame:
            v = "none"
            saw_trans = True
        elif id_map and kl in _IDREF_LIST_ATTRS:
            v = " ".join(id_map.get(tok, tok) for tok in html_lib.unescape(v).split() if tok)
        if id_map and "url(" in v.lower():
            v = _rewrite_css_urls(html_lib.unescape(v), id_map)
        rebuilt.append((k, v))
    if not saw_slide:
        rebuilt.append(("data-slide", str(new_slide_num)))
    if orig_slide_val and not saw_source_slide:
        rebuilt.append(("data-source-slide", orig_slide_val))
    if is_followup_frame and not saw_trans:
        rebuilt.append(("data-transition", "none"))
    attr_s = " ".join(f'{k}="{html_lib.escape(html_lib.unescape(v), quote=True)}"' for k, v in rebuilt)
    return f"<section {attr_s}>"


def map_source_slide_filter_to_frames(slides_filter: set[int] | None, step_meta: dict[str, Any] | None) -> set[int] | None:
    """Map 1-based source HTML slide numbers (`--slides`) onto expanded PPTX frame numbers (preserving empty sets)."""
    if slides_filter is None:
        return None
    if not step_meta or not step_meta.get("slide_map"):
        return set(slides_filter)
    smap = step_meta["slide_map"]
    expanded: set[int] = set()
    for src_num in slides_filter:
        for f_num in smap.get(str(src_num), []):
            expanded.add(int(f_num))
    return expanded


def _render_slide_step_body(
    body_html: str,
    step_items: list[dict[str, Any]],
    *,
    active_order: int | None,
    has_focus_at_order: bool,
) -> str:
    out_parts: list[str] = []
    cursor = 0
    for item in step_items:
        start, end = item["span"]
        out_parts.append(body_html[cursor:start])
        tag_txt = body_html[start:end]
        c_steps = item.get("callout_steps") or set()
        hide_click = item["click_order"] is not None and (active_order is None or item["click_order"] > active_order)
        hide_callout = bool(c_steps) and (active_order is None or active_order not in c_steps)
        hide = hide_click or hide_callout
        dim = (
            not hide
            and bool(item["focus_steps"])
            and active_order is not None
            and has_focus_at_order
            and (active_order not in item["focus_steps"])
        )
        if hide:
            tag_txt = _append_inline_style(tag_txt, "visibility: hidden; opacity: 0;")
        elif dim:
            tag_txt = _append_inline_style(tag_txt, "opacity: 0.26;")
        out_parts.append(tag_txt)
        cursor = end
    out_parts.append(body_html[cursor:])
    return "".join(out_parts)


def expand_html_click_steps(raw_html: str) -> tuple[str, dict[str, Any]]:
    """Expand `<section class="slide">` progressive click/focus steps into sequential slides."""
    matches = locate_slide_sections(raw_html)
    if not matches:
        return raw_html, {"original_slide_count": 0, "expanded_slide_count": 0, "expanded_slides_added": 0, "slide_map": {}, "frames": []}

    reserved_ids = _collect_declared_ids(raw_html)
    orig_to_new: dict[int, list[int]] = {}
    orig_frame_maps: dict[int, list[tuple[int, dict[str, str]]]] = {}
    frames_plan: list[dict[str, Any]] = []
    rebuilt_sections: list[tuple[tuple[int, int], str]] = []
    next_slide_num = 1

    for idx, m_sec in enumerate(matches, start=1):
        open_tag, body_html, close_tag = m_sec["open_tag"], m_sec["body_html"], m_sec["close_tag"]
        sec_span = m_sec["span"]
        sec_attrs = {k.lower(): v for k, v in _parse_attrs(open_tag[len("<section") : -1])}
        orig_num = int(sec_attrs["data-slide"]) if sec_attrs.get("data-slide", "").isdigit() else idx
        orig_trans = (sec_attrs.get("data-transition") or "auto").strip().lower() or "auto"
        attr_notes = html_lib.unescape(sec_attrs.get("data-notes") or "").strip()
        body_without_notes, extracted_notes = extract_and_strip_notes(body_html, attr_notes)
        orig_has_notes = bool(extracted_notes)

        step_items: list[dict[str, Any]] = []
        all_orders: set[int] = set()
        focus_orders: set[int] = set()
        click_seq = 0
        for m_tag in _OPEN_TAG_RE.finditer(body_html):
            attrs_raw = m_tag.group(2) or ""
            low_attrs = attrs_raw.lower()
            if "data-anim-trigger" not in low_attrs and "data-focus-step" not in low_attrs and "data-step-callout" not in low_attrs:
                continue
            amap = {k.lower(): v for k, v in _parse_attrs(attrs_raw)}
            click_ord: int | None = None
            if amap.get("data-anim-trigger", "").strip().lower() == "click" and amap.get("data-anim", "float-up").strip().lower() != "none":
                click_seq += 1
                raw_ord = amap.get("data-anim-order", "").strip()
                click_ord = int(raw_ord) if (raw_ord.lstrip("+-").isdigit() and int(raw_ord) > 0) else click_seq
                all_orders.add(click_ord)
            f_steps = _parse_focus_steps(amap.get("data-focus-step", ""))
            c_steps = _parse_focus_steps(amap.get("data-step-callout", ""))
            if f_steps or c_steps:
                all_orders |= f_steps | c_steps
                focus_orders |= f_steps | c_steps
            if click_ord is not None or f_steps or c_steps:
                step_items.append({"span": m_tag.span(), "click_order": click_ord, "focus_steps": f_steps, "callout_steps": c_steps})

        sorted_orders = sorted(all_orders)
        if not sorted_orders:
            new_open = _rewrite_section_open_tag(open_tag, next_slide_num, is_followup_frame=False)
            rebuilt_sections.append((sec_span, f"{new_open}{body_html}{close_tag}"))
            orig_to_new[orig_num] = [next_slide_num]
            orig_frame_maps[orig_num] = [(next_slide_num, {})]
            frames_plan.append({
                "frame_number": next_slide_num, "source_slide": orig_num, "frame_index": 0, "frame_count": 1,
                "step_order": None, "is_followup_frame": False, "expect_notes": orig_has_notes,
                "expected_notes": extracted_notes, "expected_transition": orig_trans,
            })
            next_slide_num += 1
            continue

        slide_declared_ids = _collect_declared_ids(open_tag) | _collect_declared_ids(body_html)
        frame_nums: list[int] = []
        frame_map_entries: list[tuple[int, dict[str, str]]] = []
        frames_html: list[str] = []
        frame_orders: list[int | None] = [None, *sorted_orders]
        active_focus_carry: int | None = None
        for f_idx, ord_val in enumerate(frame_orders):
            if ord_val is not None and ord_val in focus_orders:
                active_focus_carry = ord_val
            rendered_body = _render_slide_step_body(
                body_html, step_items, active_order=ord_val,
                has_focus_at_order=(active_focus_carry is not None and ord_val is not None),
            )
            if ord_val is not None and ord_val not in focus_orders and active_focus_carry is not None:
                rendered_body = _render_slide_step_body_split(body_html, step_items, click_cutoff=ord_val, focus_order=active_focus_carry)
            f_id_map: dict[str, str] = {}
            if f_idx > 0:
                rendered_body, _ = extract_and_strip_notes(rendered_body, None)
                f_id_map = _build_frame_id_map(slide_declared_ids, f_idx, reserved_ids)
                rendered_body = _rewrite_html_id_refs(rendered_body, f_id_map)
            new_open = _rewrite_section_open_tag(open_tag, next_slide_num, is_followup_frame=(f_idx > 0), id_map=f_id_map)
            frames_html.append(f"{new_open}{rendered_body}{close_tag}")
            frame_nums.append(next_slide_num)
            frame_map_entries.append((next_slide_num, f_id_map))
            frames_plan.append({
                "frame_number": next_slide_num, "source_slide": orig_num, "frame_index": f_idx, "frame_count": len(frame_orders),
                "step_order": ord_val, "is_followup_frame": f_idx > 0,
                "expect_notes": orig_has_notes if f_idx == 0 else False,
                "expected_notes": extracted_notes if f_idx == 0 else "",
                "expected_transition": "none" if f_idx > 0 else orig_trans,
            })
            next_slide_num += 1

        orig_to_new[orig_num] = frame_nums
        orig_frame_maps[orig_num] = frame_map_entries
        rebuilt_sections.append((sec_span, "\n".join(frames_html)))

    added = (next_slide_num - 1) - len(matches)
    if added == 0:
        return raw_html, {
            "original_slide_count": len(matches), "expanded_slide_count": len(matches),
            "expanded_slides_added": 0, "slide_map": {str(k): v for k, v in orig_to_new.items()}, "frames": frames_plan,
        }

    chunks: list[str] = []
    pos = 0
    for (s0, s1), rep_html in rebuilt_sections:
        chunks.append(raw_html[pos:s0])
        chunks.append(rep_html)
        pos = s1
    chunks.append(raw_html[pos:])
    assembled = _STYLE_BLOCK_RE.sub(
        lambda m_st: f"{m_st.group(1)}{_remap_css_rules_for_frames(m_st.group(2), orig_frame_maps)}{m_st.group(3)}",
        "".join(chunks),
    )
    return assembled, {
        "original_slide_count": len(matches), "expanded_slide_count": next_slide_num - 1,
        "expanded_slides_added": added, "slide_map": {str(k): v for k, v in orig_to_new.items()}, "frames": frames_plan,
    }


def _render_slide_step_body_split(
    body_html: str,
    step_items: list[dict[str, Any]],
    *,
    click_cutoff: int,
    focus_order: int,
) -> str:
    out_parts: list[str] = []
    cursor = 0
    for item in step_items:
        start, end = item["span"]
        out_parts.append(body_html[cursor:start])
        tag_txt = body_html[start:end]
        c_steps = item.get("callout_steps") or set()
        hide = (item["click_order"] is not None and item["click_order"] > click_cutoff) or (bool(c_steps) and focus_order not in c_steps)
        dim = not hide and bool(item["focus_steps"]) and (focus_order not in item["focus_steps"])
        if hide:
            tag_txt = _append_inline_style(tag_txt, "visibility: hidden; opacity: 0;")
        elif dim:
            tag_txt = _append_inline_style(tag_txt, "opacity: 0.26;")
        out_parts.append(tag_txt)
        cursor = end
    out_parts.append(body_html[cursor:])
    return "".join(out_parts)
