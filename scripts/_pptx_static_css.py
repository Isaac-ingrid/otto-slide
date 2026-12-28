#!/usr/bin/env python3
"""CSS cascade, percentage dimension, inline run, and layout placement helpers for `_pptx_static.py`."""
from __future__ import annotations

import re
from typing import Any

import _layout_guards as lg
from _pptx_parts import (
    _parse_inline_style,
    _parse_num,
    resolve_css_paint,
    resolve_css_vars,
)
from _pptx_surfaces import make_static_surface
from _pptx_svg_path import blend_hex6


def is_hidden_attrs(amap: dict[str, str], props: dict[str, str], *, allow_aria_hidden: bool = False) -> bool:
    return (
        "hidden" in amap
        or (not allow_aria_hidden and amap.get("aria-hidden", "").strip().lower() == "true")
        or props.get("display", "").strip().lower() == "none"
        or props.get("visibility", "").strip().lower() == "hidden"
        or ("opacity" in props and _parse_num(props.get("opacity"), 1.0) <= 0.01)
    )


def parse_dim(val: str | None, span: float, default: float, tokens: dict[str, str] | None = None) -> float:
    if not val:
        return default
    exp = resolve_css_vars(str(val), tokens).strip()
    return (span * (_parse_num(exp, 0.0) / 100.0)) if "%" in exp else _parse_num(exp, default, tokens)


def icon_box_size(classes: list[str], props: dict[str, str], attr_w: str, attr_h: str) -> tuple[float, float]:
    cls_set = set(classes)
    preset = (
        92.0 if "vs-symbol" in cls_set else (
            24.0 if "icon-sm" in cls_set else (
                32.0 if "icon-md" in cls_set else (48.0 if "icon-lg" in cls_set else (64.0 if "icon-xl" in cls_set else 0.0))
            )
        )
    )
    iw = _parse_num(props.get("width") or attr_w, preset or 36.0)
    ih = _parse_num(props.get("height") or attr_h, preset or iw)
    return max(12.0, iw), max(12.0, ih)


def lookup_static_props(
    rules: dict[tuple[int | None, str], dict[str, str]],
    div_stack: list[dict[str, Any]],
    slide_num: int,
    tag: str,
    classes: list[str],
    inline_style: str,
) -> dict[str, str]:
    merged: dict[str, str] = {}
    for scope in (None, slide_num):
        if (scope, tag) in rules:
            merged.update(rules[(scope, tag)])
        for parent in div_stack:
            for pcls in parent["classes"]:
                if (scope, f".{pcls} {tag}") in rules:
                    merged.update(rules[(scope, f".{pcls} {tag}")])
        for cls in classes:
            if (scope, f".{cls}") in rules:
                merged.update(rules[(scope, f".{cls}")])
            for parent in div_stack:
                for pcls in parent["classes"]:
                    if (scope, f".{pcls} .{cls}") in rules:
                        merged.update(rules[(scope, f".{pcls} .{cls}")])
        for i, cls in enumerate(classes):
            for c2 in classes[i + 1 :]:
                for comp in (f".{cls}.{c2}", f".{c2}.{cls}"):
                    if (scope, comp) in rules:
                        merged.update(rules[(scope, comp)])
    merged.update(_parse_inline_style(inline_style))
    return merged


def build_div_stack_entry(
    amap: dict[str, str],
    classes: list[str],
    toks: set[str],
    props: dict[str, str],
    cur_slide: dict[str, Any],
    canvas_w: int,
    canvas_h: int,
    s_toks: dict[str, str],
) -> tuple[dict[str, Any], bool, bool]:
    if "split" in toks:
        cur_slide["_has_split"] = True
    col_role = amap.get("data-col", "").strip().lower() or ("left" if "col-before" in classes else ("right" if "col-after" in classes else ""))
    if col_role in ("left", "right") and cur_slide.get(f"_col_{col_role}_y") is None:
        cur_slide[f"_col_{col_role}_y"] = float(cur_slide["_cursor_y"])
    is_metric = "vs-metric" in classes
    is_kpi = (("kpi" in toks) and not (toks & {"split", "box", "stat", "stats", "grid", "chart"})) or ("chap-num" in classes)
    is_space_bar = props.get("display", "").strip().lower() in ("flex", "inline-flex") and "space-between" in props.get("justify-content", "").lower()
    is_abs_slot = (
        not is_metric and not is_kpi and not is_space_bar and props.get("position", "").strip().lower() == "absolute"
        and any(k in props for k in ("left", "top", "width"))
    )
    abs_box = (
        {
            "x": parse_dim(props.get("left"), canvas_w, 112.0, s_toks) + _parse_num(props.get("padding-left"), 0.0, s_toks),
            "y": parse_dim(props.get("top"), canvas_h, float(cur_slide["_cursor_y"]), s_toks) + _parse_num(props.get("padding-top"), 0.0, s_toks),
            "w": max(
                120.0,
                parse_dim(props.get("width"), canvas_w, float(canvas_w - 224), s_toks)
                - _parse_num(props.get("padding-left"), 0.0, s_toks)
                - _parse_num(props.get("padding-right"), 0.0, s_toks),
            ),
            "raw_x": parse_dim(props.get("left"), canvas_w, 112.0, s_toks),
            "raw_y": parse_dim(props.get("top"), canvas_h, float(cur_slide["_cursor_y"]), s_toks),
            "raw_w": parse_dim(props.get("width"), canvas_w, float(canvas_w - 224), s_toks),
            "min_h": parse_dim(props.get("height") or props.get("min-height"), canvas_h, 0.0, s_toks),
            "pad_b": _parse_num(props.get("padding-bottom"), 28.0, s_toks),
        }
        if is_abs_slot else None
    )
    surf_role = ""
    if "vs-panel" in classes:
        surf_role = "panel"
    elif "vs-seam" in classes:
        surf_role = "seam"
    elif amap.get("data-pptx-surface", "").strip().lower() == "true":
        surf_role = amap.get("data-pptx-surface-role", "panel").strip().lower() or "panel"
    entry = {
        "classes": classes, "tokens": toks, "props": props, "morph_id": amap.get("data-morph-id", "").strip(),
        "space_bar": is_space_bar, "bar_items": 0, "bar_y": None, "col_role": col_role,
        "rail": "chap-rail" in classes, "rail_items": 0, "rail_y": None, "abs_box": abs_box,
        "surface_role": surf_role, "start_y": float(cur_slide["_cursor_y"]),
    }
    return entry, is_kpi, is_metric


def emit_static_div_surface(
    popped_div: dict[str, Any], cur_slide: dict[str, Any], canvas_w: int, canvas_h: int, s_toks: dict[str, str], div_opacity: float,
) -> None:
    role = str(popped_div.get("surface_role") or "")
    if not role:
        return
    props = popped_div["props"]
    op = div_opacity * (_parse_num(props.get("opacity"), 1.0, s_toks) if "opacity" in props else 1.0)
    if op <= 0.01:
        return
    ab = popped_div.get("abs_box")
    if ab is not None:
        sx, sy, sw = float(ab["raw_x"]), float(ab["raw_y"]), float(ab["raw_w"])
        content_bottom = max(sy + 44.0, float(ab["y"]) + float(ab.get("pad_b", 24.0)) - 16.0)
        sh = max(float(ab.get("min_h") or 0.0), content_bottom - sy)
    else:
        sx = parse_dim(props.get("left"), canvas_w, 112.0, s_toks)
        sy = parse_dim(props.get("top"), canvas_h, float(popped_div.get("start_y", 180.0)), s_toks)
        sw = parse_dim(props.get("width"), canvas_w, float(canvas_w - 224), s_toks)
        sh = max(parse_dim(props.get("height") or props.get("min-height"), canvas_h, 0.0, s_toks), max(48.0, float(cur_slide["_cursor_y"]) - sy))
    rx = _parse_num(props.get("border-radius"), 20.0, s_toks)
    cur_slide["elements"].append(make_static_surface(
        role, x=sx, y=sy, w=sw, h=sh, rx=rx, opacity=op,
        tokens=s_toks, bg_hex=cur_slide["bg_hex"], polarity=cur_slide.get("polarity", "light"),
    ))


def open_inline_run(
    blk: dict[str, Any], tag_l: str, props: dict[str, str], s_toks: dict[str, str], bg_hex: str, div_opacity: float,
) -> None:
    base_st = blk["run_stack"][-1] if blk.get("run_stack") else blk
    r_fs = _parse_num(props.get("font-size"), float(base_st["fs"]), s_toks)
    r_fw = props.get("font-weight", "")
    r_bold = (r_fw in ("bold", "700", "800", "900") or _parse_num(r_fw, 0.0, s_toks) >= 650) if r_fw else (tag_l in ("strong", "b") or bool(base_st["bold"]))
    r_ff = (props.get("font-family") or "").lower()
    r_mono = tag_l == "code" or "mono" in r_ff or "consolas" in r_ff or bool(base_st.get("mono"))
    r_col = str(base_st["color"])
    if "color" in props:
        ck, chx = resolve_css_paint(props.get("color"), s_toks, bg_hex)
        if ck == "color" and chx:
            r_col = blend_hex6(chx, bg_hex, div_opacity) or r_col
    if blk["tag"] == "vs-metric" and blk["chunks"] and not blk["chunks"][-1].endswith(" "):
        blk["chunks"].append(" ")
        blk["runs"].append({"text": " ", "fs": r_fs, "bold": r_bold, "mono": r_mono, "color": r_col})
    is_pill = "padding" in props and _parse_num(props.get("border-radius"), 0.0, s_toks) >= 100.0
    blk.setdefault("run_stack", []).append({"tag": tag_l, "fs": r_fs, "bold": r_bold, "mono": r_mono, "color": r_col, "pill": is_pill})


def append_block_text(blk: dict[str, Any], data: str) -> None:
    blk["chunks"].append(data)
    norm = data if blk["tag"] == "pre" else re.sub(r"\s+", " ", data)
    if norm:
        st = blk["run_stack"][-1] if blk.get("run_stack") else blk
        blk.setdefault("runs", []).append({
            "text": norm, "fs": st["fs"], "bold": st["bold"], "mono": bool(st.get("mono")),
            "color": st["color"], "pill": bool(st.get("pill")),
        })


def place_root_svg(
    root_svg: dict[str, Any], cur_slide: dict[str, Any], div_stack: list[dict[str, Any]],
    classes: list[str], props: dict[str, str], attr_w: str, attr_h: str, inline_p: bool,
    canvas_w: int, canvas_h: int, s_toks: dict[str, str],
) -> None:
    abs_div = next((d for d in reversed(div_stack) if d.get("abs_box")), None)
    if root_svg.get("is_icon"):
        iw, ih = icon_box_size(classes, props, attr_w, attr_h)
        if inline_p:
            ix, iy = max(24.0, 112.0 - iw - 14.0), float(cur_slide["_cursor_y"]) + 4.0
        elif abs_div is not None:
            ab = abs_div["abs_box"]
            ix, iy = float(ab["x"]), float(ab["y"])
            ab["y"] = iy + ih + 22.0
        else:
            slot = int(cur_slide.get("_icon_slot", 0))
            cur_slide["_icon_slot"] = slot + 1
            if slot == 0:
                cur_slide["_icon_row_y"] = float(cur_slide["_cursor_y"])
            ix = 112.0 + (slot % 12) * (iw + 20.0)
            iy = float(cur_slide.get("_icon_row_y", cur_slide["_cursor_y"])) + (slot // 12) * (ih + 16.0)
            cur_slide["_cursor_y"] = max(float(cur_slide["_cursor_y"]), iy + ih + 18.0)
        root_svg.update({"x": ix, "y": iy, "w": iw, "h": ih})
    elif props.get("position", "").strip().lower() == "absolute" and any(k in props for k in ("left", "top", "width", "height")):
        sx = parse_dim(props.get("left"), canvas_w, 112.0, s_toks)
        sy = parse_dim(props.get("top"), canvas_h, 180.0, s_toks)
        sw = parse_dim(props.get("width"), canvas_w, 480.0, s_toks)
        sh = parse_dim(props.get("height"), canvas_h, 300.0, s_toks)
        root_svg.update({"x": sx, "y": sy, "w": sw, "h": sh})
    elif abs_div is not None:
        ab = abs_div["abs_box"]
        sx, sy = float(ab["x"]), float(ab["y"])
        sw = parse_dim(props.get("width") or attr_w, float(ab["w"]), float(ab["w"]), s_toks)
        max_avail_h = max(80.0, float(canvas_h) - sy - 92.0)
        def_h = min(max_avail_h, max(160.0, float(ab.get("min_h") or 0.0) - (sy - float(ab.get("raw_y", sy))) - float(ab.get("pad_b", 24.0))))
        sh = min(max_avail_h, parse_dim(props.get("height") or attr_h, max_avail_h, def_h, s_toks))
        root_svg.update({"x": sx, "y": sy, "w": sw, "h": sh})
        ab["y"] = sy + sh + 16.0
    else:
        cy = max(240.0, cur_slide["_cursor_y"])
        avail_h = max(300.0, canvas_h - cy - 120.0)
        has_left_kpi = any(e.get("tag") == "kpi" for e in cur_slide["elements"]) or bool(cur_slide.get("_has_split"))
        sx = float(canvas_w * 0.48) if has_left_kpi else 112.0
        sw = float(canvas_w - sx - 112.0)
        if has_left_kpi:
            cy, avail_h = 180.0, float(canvas_h - 270.0)
        root_svg.update({"x": sx, "y": cy, "w": sw, "h": avail_h})
        cur_slide["_cursor_y"] = min(float(canvas_h - 90), cy + avail_h + 24.0)
    cur_slide["elements"].append(root_svg)


def commit_static_text_block(
    blk: dict[str, Any] | None, cur_slide: dict[str, Any] | None, div_stack: list[dict[str, Any]],
    canvas_w: int, canvas_h: int, s_toks: dict[str, str],
) -> None:
    if not blk or cur_slide is None:
        return
    raw_joined = "".join(blk["chunks"])
    txt = "\n".join(" ".join(ln.split()) for ln in raw_joined.splitlines() if ln.strip()).strip()
    if not txt:
        return
    props, fs, align = blk["props"], blk["fs"], "l"
    raw_runs = list(blk.get("runs") or [])
    while raw_runs and (raw_runs[0].get("br") or not str(raw_runs[0].get("text", "")).strip()):
        if not raw_runs[0].get("br"):
            raw_runs[0]["text"] = str(raw_runs[0]["text"]).lstrip()
            if raw_runs[0]["text"]:
                break
        raw_runs.pop(0)
    while raw_runs and (raw_runs[-1].get("br") or not str(raw_runs[-1].get("text", "")).strip()):
        if not raw_runs[-1].get("br"):
            raw_runs[-1]["text"] = str(raw_runs[-1]["text"]).rstrip()
            if raw_runs[-1]["text"]:
                break
        raw_runs.pop()
    has_rich_runs = any(
        r.get("br") or r.get("color") != blk["color"] or abs(float(r.get("fs", fs)) - fs) > 0.5 or bool(r.get("mono")) != bool(blk.get("mono"))
        for r in raw_runs
    )
    max_fs = max([fs] + [float(r.get("fs", fs)) for r in raw_runs if not r.get("br")])
    anc_toks = {t for d in div_stack for t in d.get("tokens", set())}
    anc_cls = {c.lower() for d in div_stack for c in d["classes"]}
    parent_div = div_stack[-1] if div_stack else None
    col_div = next((d for d in reversed(div_stack) if d.get("col_role") in ("left", "right")), None)
    rail_div = next((d for d in reversed(div_stack) if d.get("rail")), None)
    abs_div = next((d for d in reversed(div_stack) if d.get("abs_box")), None)

    if abs_div is not None:
        ab = abs_div["abs_box"]
        x, w, y = float(ab["x"]), float(ab["w"]), float(ab["y"])
        n_lines = sum(max(1, len(lg.estimate_wrapped_lines(ln, max_fs, w, bold=blk["bold"]))) for ln in (txt.splitlines() or [txt]))
        h = max(max_fs * 1.28 * n_lines, 42.0)
        ab["y"] = y + h + 16.0
    elif anc_toks & {"stat", "stats"}:
        x, w = float(canvas_w * 0.60), float(canvas_w * 0.40 - 112.0)
        y = float(cur_slide.get("_stat_cursor_y", 420.0))
        h = max(fs * 1.32 * max(1, len(lg.estimate_wrapped_lines(txt, fs, w, bold=blk["bold"]))), 48.0)
        cur_slide["_stat_cursor_y"] = y + h + 22.0
    elif col_div is not None:
        is_left = col_div["col_role"] == "left"
        x, w = (112.0, float(canvas_w * 0.38)) if is_left else (float(canvas_w * 0.52), float(canvas_w * 0.48 - 112.0))
        ky = "_col_left_y" if is_left else "_col_right_y"
        y = float(cur_slide.get(ky) or cur_slide["_cursor_y"])
        h = max(fs * 1.36 * max(1, len(lg.estimate_wrapped_lines(txt, fs, w, bold=blk["bold"]))), 44.0)
        cur_slide[ky] = y + h + 18.0
    elif rail_div is not None:
        idx_r = int(rail_div["rail_items"])
        rail_div["rail_items"] = idx_r + 1
        col_w = float((canvas_w - 224.0 - 72.0) / 3.0)
        if rail_div["rail_y"] is None:
            rail_div["rail_y"] = max(float(cur_slide["_cursor_y"]) + 16.0, float(canvas_h - 140.0))
        x, y, w, h = 112.0 + (idx_r % 3) * (col_w + 36.0), float(rail_div["rail_y"]), col_w, max(fs * 1.38, 44.0)
        cur_slide["_cursor_y"] = max(float(cur_slide["_cursor_y"]), y + h + 16.0)
    elif parent_div and parent_div.get("space_bar") and blk.get("inline"):
        idx_in_bar = int(parent_div["bar_items"])
        parent_div["bar_items"] = idx_in_bar + 1
        half_w, h = float(canvas_w * 0.44 - 112.0), max(fs * 1.38, 42.0)
        if idx_in_bar == 0:
            x, w, y = 112.0, half_w, _parse_num(props.get("top") or parent_div["props"].get("top"), cur_slide["_cursor_y"])
            parent_div["bar_y"], cur_slide["_cursor_y"] = y, y + h + 22.0
        else:
            x, w, align = float(canvas_w - 112.0 - half_w), half_w, "r"
            y = float(parent_div["bar_y"] if parent_div["bar_y"] is not None else cur_slide["_cursor_y"])
    elif "chap-num" in anc_cls or ("chap-main" in anc_cls and blk["tag"] == "kpi"):
        x, w, y, h = 112.0, float(canvas_w * 0.24), float(cur_slide["_cursor_y"] + 36.0), max(fs * 1.05, 160.0)
        cur_slide["_chap_right_y"], cur_slide["_cursor_y"] = y, y + h + 28.0
    elif "chap-main" in anc_cls:
        x, w = float(canvas_w * 0.34), float(canvas_w * 0.66 - 112.0)
        y = float(cur_slide.get("_chap_right_y", cur_slide["_cursor_y"]))
        h = max(fs * 1.34 * max(1, len(lg.estimate_wrapped_lines(txt, fs, w, bold=blk["bold"]))), 48.0)
        cur_slide["_chap_right_y"] = y + h + 20.0
        cur_slide["_cursor_y"] = max(float(cur_slide["_cursor_y"]), cur_slide["_chap_right_y"])
    else:
        x = parse_dim(props.get("left"), canvas_w, 112.0, s_toks)
        in_split = "split" in anc_toks
        in_cover_grid = bool(anc_cls & {"ed-grid", "cover-grid", "hero-grid", "asymmetric-grid"})
        def_w = float(canvas_w * 0.40) if in_split else (float(canvas_w * 0.50) if in_cover_grid else float(canvas_w - 224))
        w = parse_dim(props.get("width"), canvas_w, def_w, s_toks) if "width" in props else def_w
        n_lines = sum(max(1, len(lg.estimate_wrapped_lines(ln, max_fs, w, bold=blk["bold"]))) for ln in (txt.splitlines() or [txt]))
        h = max(max_fs * 1.34 * n_lines, 44.0 if blk.get("inline") else 48.0)
        if "top" in props:
            y = parse_dim(props.get("top"), canvas_h, cur_slide["_cursor_y"], s_toks)
        elif "bottom" in props:
            y = max(24.0, float(canvas_h) - parse_dim(props.get("bottom"), canvas_h, 64.0, s_toks) - h)
        else:
            y = float(cur_slide["_cursor_y"])
        if props.get("position", "").strip().lower() != "absolute" or "bottom" not in props:
            cur_slide["_cursor_y"] = max(float(cur_slide["_cursor_y"]), y + h + (26.0 if blk["tag"] in ("h1", "h2") else (12.0 if blk.get("inline") else 18.0)))

    is_title = blk["tag"] in ("h1", "h2") and not any(e.get("is_title") for e in cur_slide["elements"])
    el_out: dict[str, Any] = {
        "kind": "text", "tag": blk["tag"], "is_title": is_title, "text": txt,
        "x": x, "y": y, "w": w, "h": h, "fs": fs, "bold": blk["bold"], "mono": bool(blk.get("mono")),
        "color": blk["color"], "align": align, "morph_id": blk["morph_id"],
    }
    if has_rich_runs:
        el_out["runs"] = raw_runs
    blk_cls = set(blk.get("classes") or [])
    blk_op = float(blk.get("opacity", 1.0))
    if "vs-seam" in blk_cls:
        cur_slide["elements"].append(make_static_surface(
            "seam", x=x, y=y, w=w, h=max(4.0, h), opacity=blk_op,
            tokens=s_toks, bg_hex=cur_slide["bg_hex"], polarity=cur_slide.get("polarity", "light"),
        ))
    elif "vs-rail" in blk_cls:
        cur_slide["elements"].append(make_static_surface(
            "rule", x=x, y=y, w=w, h=2.0, opacity=blk_op,
            tokens=s_toks, bg_hex=cur_slide["bg_hex"], polarity=cur_slide.get("polarity", "light"),
        ))
    elif "vs-metric-pill" in blk_cls:
        pw = max(68.0, lg.estimate_text_width_px(txt, fs, bold=blk["bold"]) + 28.0)
        cur_slide["elements"].append(make_static_surface(
            "pill", x=max(0.0, x - 12.0), y=max(0.0, y - 4.0), w=pw, h=max(32.0, fs * 1.65), rx=999.0, opacity=blk_op,
            tokens=s_toks, bg_hex=cur_slide["bg_hex"], polarity=cur_slide.get("polarity", "light"),
        ))
    if blk["tag"] == "vs-metric" and raw_runs:
        cx_off = x
        for r_it in raw_runs:
            if r_it.get("br"):
                continue
            r_txt = str(r_it.get("text") or "")
            r_fs = float(r_it.get("fs") or fs)
            rw_est = lg.estimate_text_width_px(r_txt, r_fs, bold=bool(r_it.get("bold", True)))
            if r_it.get("pill") and r_txt.strip():
                ph = max(32.0, r_fs * 1.65)
                py = y + max(0.0, (h - ph) * 0.5)
                cur_slide["elements"].append(make_static_surface(
                    "pill", x=cx_off, y=py, w=max(68.0, rw_est + 26.0), h=ph, rx=999.0, opacity=blk_op,
                    tokens=s_toks, bg_hex=cur_slide["bg_hex"], polarity=cur_slide.get("polarity", "light"),
                ))
            cx_off += rw_est + 4.0
    cur_slide["elements"].append(el_out)
