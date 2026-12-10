#!/usr/bin/env python3
"""Optional progressive click-step (`data-anim-trigger="click"`) & focus-step (`data-focus-step`) HTML expander."""
from __future__ import annotations

import html as html_lib
import re
from typing import Any

_ATTR_RE = re.compile(r'([a-zA-Z0-9_:-]+)\s*(?:=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s"\'=<>`]+)))?')
_SECTION_SLIDE_RE = re.compile(
    r'(<section\b[^>]*\bclass\s*=\s*["\'][^"\']*\bslide\b[^"\']*["\'][^>]*>)(.*?)(</section>)',
    re.IGNORECASE | re.DOTALL,
)
_OPEN_TAG_RE = re.compile(r"<([a-zA-Z][a-zA-Z0-9_:-]*)(\s[^>]*?)?(\s*/?)>", re.DOTALL)
_STYLE_BLOCK_RE = re.compile(r"(<style\b[^>]*>)(.*?)(</style>)", re.IGNORECASE | re.DOTALL)
_SCOPED_SEL_ITEM_RE = re.compile(r'(\.slide\[data-slide="(\d+)"\])([^,{}\n]*)')
_ID_ATTR_RE = re.compile(r'(?<![a-zA-Z0-9_:-])(id|aria-labelledby)\s*=\s*(["\'])([^"\']+)\2', re.IGNORECASE)


def _parse_attrs(raw: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for k, v1, v2, v3 in _ATTR_RE.findall(raw or ""):
        out.append((k, v1 if v1 != "" else (v2 if v2 != "" else v3)))
    return out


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


def _rewrite_section_open_tag(open_tag: str, new_slide_num: int, *, is_followup_frame: bool) -> str:
    attrs = _parse_attrs(open_tag[len("<section") : -1])
    rebuilt: list[tuple[str, str]] = []
    saw_slide = False
    saw_trans = False
    for k, v in attrs:
        kl = k.lower()
        if kl == "class" and is_followup_frame:
            v = " ".join(c for c in v.split() if c != "is-active")
        elif kl == "data-slide":
            v = str(new_slide_num)
            saw_slide = True
        elif kl == "data-notes" and is_followup_frame:
            continue
        elif kl == "data-transition" and is_followup_frame:
            v = "none"
            saw_trans = True
        rebuilt.append((k, v))
    if not saw_slide:
        rebuilt.append(("data-slide", str(new_slide_num)))
    if is_followup_frame and not saw_trans:
        rebuilt.append(("data-transition", "none"))
    attr_s = " ".join(f'{k}="{html_lib.escape(html_lib.unescape(v), quote=True)}"' for k, v in rebuilt)
    return f"<section {attr_s}>"


def _suffix_ids_for_clone(inner_html: str, step_idx: int) -> str:
    def _repl(match: re.Match[str]) -> str:
        attr_name, quote, val = match.group(1), match.group(2), match.group(3)
        if attr_name.lower() == "id":
            return f'{attr_name}={quote}{val}-step{step_idx}{quote}'
        parts = [f"{tok}-step{step_idx}" for tok in val.split() if tok]
        return f'{attr_name}={quote}{" ".join(parts)}{quote}'

    return _ID_ATTR_RE.sub(_repl, inner_html)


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
        hide = item["click_order"] is not None and (active_order is None or item["click_order"] > active_order)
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
    matches = list(_SECTION_SLIDE_RE.finditer(raw_html))
    if not matches:
        return raw_html, {"original_slide_count": 0, "expanded_slide_count": 0, "expanded_slides_added": 0, "slide_map": {}}

    orig_to_new: dict[int, list[int]] = {}
    rebuilt_sections: list[tuple[tuple[int, int], str]] = []
    next_slide_num = 1

    for idx, m_sec in enumerate(matches, start=1):
        open_tag, body_html, close_tag = m_sec.group(1), m_sec.group(2), m_sec.group(3)
        sec_attrs = {k.lower(): v for k, v in _parse_attrs(open_tag[len("<section") : -1])}
        orig_num = int(sec_attrs["data-slide"]) if sec_attrs.get("data-slide", "").isdigit() else idx

        step_items: list[dict[str, Any]] = []
        all_orders: set[int] = set()
        focus_orders: set[int] = set()
        click_seq = 0
        for m_tag in _OPEN_TAG_RE.finditer(body_html):
            attrs_raw = m_tag.group(2) or ""
            if "data-anim-trigger" not in attrs_raw.lower() and "data-focus-step" not in attrs_raw.lower():
                continue
            amap = {k.lower(): v for k, v in _parse_attrs(attrs_raw)}
            click_ord: int | None = None
            if amap.get("data-anim-trigger", "").strip().lower() == "click" and amap.get("data-anim", "float-up").strip().lower() != "none":
                click_seq += 1
                raw_ord = amap.get("data-anim-order", "").strip()
                click_ord = int(raw_ord) if (raw_ord.lstrip("+-").isdigit() and int(raw_ord) > 0) else click_seq
                all_orders.add(click_ord)
            f_steps = _parse_focus_steps(amap.get("data-focus-step", ""))
            if f_steps:
                all_orders |= f_steps
                focus_orders |= f_steps
            if click_ord is not None or f_steps:
                step_items.append({"span": m_tag.span(), "click_order": click_ord, "focus_steps": f_steps})

        sorted_orders = sorted(all_orders)
        if not sorted_orders:
            new_open = _rewrite_section_open_tag(open_tag, next_slide_num, is_followup_frame=False)
            rebuilt_sections.append((m_sec.span(), f"{new_open}{body_html}{close_tag}"))
            orig_to_new[orig_num] = [next_slide_num]
            next_slide_num += 1
            continue

        frame_nums: list[int] = []
        frames_html: list[str] = []
        frame_orders: list[int | None] = [None, *sorted_orders]
        active_focus_carry: int | None = None
        for f_idx, ord_val in enumerate(frame_orders):
            if ord_val is not None and ord_val in focus_orders:
                active_focus_carry = ord_val
            rendered_body = _render_slide_step_body(
                body_html,
                step_items,
                active_order=ord_val,
                has_focus_at_order=(active_focus_carry is not None and ord_val is not None),
            )
            if ord_val is not None and ord_val not in focus_orders and active_focus_carry is not None:
                # Re-render focus dimming against carried focus order while keeping click reveals at ord_val
                rendered_body = _render_slide_step_body_split(body_html, step_items, click_cutoff=ord_val, focus_order=active_focus_carry)
            if f_idx > 0:
                rendered_body = _suffix_ids_for_clone(rendered_body, f_idx)
            new_open = _rewrite_section_open_tag(open_tag, next_slide_num, is_followup_frame=(f_idx > 0))
            frames_html.append(f"{new_open}{rendered_body}{close_tag}")
            frame_nums.append(next_slide_num)
            next_slide_num += 1

        orig_to_new[orig_num] = frame_nums
        rebuilt_sections.append((m_sec.span(), "\n".join(frames_html)))

    added = (next_slide_num - 1) - len(matches)
    if added == 0:
        return raw_html, {
            "original_slide_count": len(matches),
            "expanded_slide_count": len(matches),
            "expanded_slides_added": 0,
            "slide_map": {str(k): v for k, v in orig_to_new.items()},
        }

    chunks: list[str] = []
    pos = 0
    for (s0, s1), rep_html in rebuilt_sections:
        chunks.append(raw_html[pos:s0])
        chunks.append(rep_html)
        pos = s1
    chunks.append(raw_html[pos:])
    assembled = "".join(chunks)

    def _remap_style(m_st: re.Match[str]) -> str:
        css_body = m_st.group(2)

        def _remap_sel(m_sel: re.Match[str]) -> str:
            orig_id = int(m_sel.group(2))
            rest = m_sel.group(3)
            mapped = orig_to_new.get(orig_id)
            if not mapped:
                return m_sel.group(0)
            return ", ".join(f'.slide[data-slide="{n}"]{rest}' for n in mapped)

        return f"{m_st.group(1)}{_SCOPED_SEL_ITEM_RE.sub(_remap_sel, css_body)}{m_st.group(3)}"

    assembled = _STYLE_BLOCK_RE.sub(_remap_style, assembled)
    return assembled, {
        "original_slide_count": len(matches),
        "expanded_slide_count": next_slide_num - 1,
        "expanded_slides_added": added,
        "slide_map": {str(k): v for k, v in orig_to_new.items()},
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
        hide = item["click_order"] is not None and item["click_order"] > click_cutoff
        dim = not hide and bool(item["focus_steps"]) and (focus_order not in item["focus_steps"])
        if hide:
            tag_txt = _append_inline_style(tag_txt, "visibility: hidden; opacity: 0;")
        elif dim:
            tag_txt = _append_inline_style(tag_txt, "opacity: 0.26;")
        out_parts.append(tag_txt)
        cursor = end
    out_parts.append(body_html[cursor:])
    return "".join(out_parts)
