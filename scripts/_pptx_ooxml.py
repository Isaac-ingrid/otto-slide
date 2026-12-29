#!/usr/bin/env python3
"""Pure-stdlib OOXML (.pptx) DrawingML serializer, curved SVG path compiler, and package auditor."""
from __future__ import annotations

from datetime import datetime, timezone
import io
import os
from pathlib import Path
import re
from typing import Any
import xml.etree.ElementTree as ET
import zipfile

import _layout_guards as lg
from _pptx_morph import plan_slide_morphs
from _pptx_parts import (
    DEFAULT_MAX_MEDIA_PART_BYTES,
    DEFAULT_MAX_MEDIA_PARTS,
    DEFAULT_MAX_TOTAL_BYTES,
    DEFAULT_MAX_XML_PART_BYTES,
    EMU_PER_PX,
    HAS_PILLOW,
    PRES_PROPS_XML,
    ROOT_RELS_XML,
    SLIDE_LAYOUT_RELS_XML,
    SLIDE_LAYOUT_XML,
    SLIDE_MASTER_RELS_XML,
    SLIDE_MASTER_XML,
    TABLE_STYLES_XML,
    VIEW_PROPS_XML,
    BoundedOpcReader,
    bind_slide_media,
    _parse_num,
    _xml_esc,
    _xml_text_esc,
    build_theme_xml,
    build_txbody_paras_xml,
    px_emu,
    px_sz_hundredths,
    resolve_color_hex,
    resolve_pptx_font_scheme,
    sanitize_xml10_text,
)
from _pptx_surfaces import compile_surface_xml
from _pptx_svg_path import compile_path_primitive_xml
from extract_pptx_lite import sniff_image_dimensions


def _bg_cover_src_rect_xml(blob: bytes | None, canvas_w: int, canvas_h: int) -> str:
    """Compute DrawingML `<a:srcRect>` center-crop when background aspect ratio differs from slide canvas."""
    if not blob or canvas_w <= 0 or canvas_h <= 0:
        return ""
    dims = sniff_image_dimensions(blob)
    if not dims or dims[0] <= 0 or dims[1] <= 0:
        return ""
    if dims[0] * canvas_h == dims[1] * canvas_w:
        return ""
    img_r, cnv_r = dims[0] / dims[1], canvas_w / canvas_h
    if img_r < cnv_r:
        crop = max(1, min(49000, round((1.0 - img_r / cnv_r) * 50000.0)))
        return f'<a:srcRect l="0" t="{crop}" r="0" b="{crop}"/>'
    crop = max(1, min(49000, round((1.0 - cnv_r / img_r) * 50000.0)))
    return f'<a:srcRect l="{crop}" t="0" r="{crop}" b="0"/>'


def _pick_typefaces(*, font_scheme: dict[str, str], latin_font: str, is_major: bool, is_mono: bool) -> tuple[str, str]:
    lf_low = (latin_font or "").strip().lower()
    if is_mono or any(m in lf_low for m in ("mono", "consolas", "menlo", "courier")):
        lat = latin_font if (latin_font and lf_low not in {"monospace", "ui-monospace"}) else font_scheme["mono_latin"]
        return lat, font_scheme["minor_ea"]
    if latin_font and lf_low not in {"", "serif", "sans-serif", "monospace", "system-ui"}:
        return latin_font, (font_scheme["major_ea"] if is_major else font_scheme["minor_ea"])
    return (font_scheme["major_latin"], font_scheme["major_ea"]) if is_major else (font_scheme["minor_latin"], font_scheme["minor_ea"])


def _make_text_sp_xml(
    shape_id: int, name: str, text: str, *, x: float, y: float, w: float, h: float, fs_px: float,
    bold: bool, color_hex: str, align: str = "l", is_title: bool = False, is_major: bool = False,
    is_mono: bool = False, latin_font: str = "", font_scheme: dict[str, str] | None = None, single_line: bool = False,
    runs: list[dict[str, Any]] | None = None,
) -> str:
    f_scheme = font_scheme or resolve_pptx_font_scheme("sans")
    maj_flag = is_title or is_major or fs_px >= 48.0
    lat_face, ea_face = _pick_typefaces(font_scheme=f_scheme, latin_font=latin_font, is_major=maj_flag, is_mono=is_mono)
    ph_xml = '<p:ph type="title"/>' if is_title else ""
    b_attr = ' b="1"' if bold else ' b="0"'
    wrap = "none" if single_line else "square"
    sz = px_sz_hundredths(fs_px)
    algn = {"c": "ctr", "ctr": "ctr", "middle": "ctr", "r": "r", "end": "r"}.get(align, "l")
    rpr_xml = (
        f'<a:rPr lang="zh-CN" altLang="en-US" sz="{sz}"{b_attr} spc="0" dirty="0">'
        f'<a:solidFill><a:srgbClr val="{color_hex}"/></a:solidFill>'
        f'<a:latin typeface="{_xml_esc(lat_face)}"/><a:ea typeface="{_xml_esc(ea_face)}"/></a:rPr>'
    )
    if runs:
        r_nodes: list[str] = []
        for r_it in runs:
            if r_it.get("br"):
                r_nodes.append(f"<a:br>{rpr_xml}</a:br>")
                continue
            r_txt = sanitize_xml10_text(r_it.get("text", ""))
            if not r_txt:
                continue
            r_fs = float(r_it.get("fs") or fs_px)
            r_sz = px_sz_hundredths(r_fs)
            r_b = ' b="1"' if r_it.get("bold", bold) else ' b="0"'
            r_col = str(r_it.get("color") or color_hex)
            r_lat, r_ea = _pick_typefaces(
                font_scheme=f_scheme,
                latin_font=str(r_it.get("latin_font") or latin_font),
                is_major=(is_title or is_major or r_fs >= 48.0),
                is_mono=bool(r_it.get("mono", is_mono)),
            )
            rr_pr = (
                f'<a:rPr lang="zh-CN" altLang="en-US" sz="{r_sz}"{r_b} spc="0" dirty="0">'
                f'<a:solidFill><a:srgbClr val="{r_col}"/></a:solidFill>'
                f'<a:latin typeface="{_xml_esc(r_lat)}"/><a:ea typeface="{_xml_esc(r_ea)}"/></a:rPr>'
            )
            sp_attr = ' xml:space="preserve"' if (r_txt[:1].isspace() or r_txt[-1:].isspace()) else ""
            r_nodes.append(f"<a:r>{rr_pr}<a:t{sp_attr}>{_xml_text_esc(r_txt)}</a:t></a:r>")
        paras_xml = f'<a:p><a:pPr algn="{algn}"/>{"".join(r_nodes)}</a:p>' if r_nodes else build_txbody_paras_xml(text, rpr_xml=rpr_xml, ppr_xml=f'<a:pPr algn="{algn}"/>')
    else:
        paras_xml = build_txbody_paras_xml(text, rpr_xml=rpr_xml, ppr_xml=f'<a:pPr algn="{algn}"/>')
    return (
        f'<p:sp><p:nvSpPr><p:cNvPr id="{shape_id}" name="{_xml_esc(name)}"/><p:cNvSpPr txBox="1"/><p:nvPr>{ph_xml}</p:nvPr></p:nvSpPr>'
        f'<p:spPr><a:xfrm><a:off x="{px_emu(x)}" y="{px_emu(y)}"/><a:ext cx="{max(36000, px_emu(w))}" cy="{max(36000, px_emu(h))}"/></a:xfrm>'
        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/></p:spPr>'
        f'<p:txBody><a:bodyPr wrap="{wrap}" lIns="0" tIns="0" rIns="0" bIns="0" rtlCol="0"><a:spAutoFit/></a:bodyPr><a:lstStyle/>'
        f'{paras_xml}</p:txBody></p:sp>'
    )


def _compile_svg_primitives_xml(
    svg_el: dict[str, Any], start_id: int, font_scheme: dict[str, str], active_morphs: set[str] | None = None,
) -> tuple[list[str], int, dict[str, int]]:
    vb_x, vb_y, vb_w, vb_h = svg_el["vb"]
    box_x, box_y, box_w, box_h = svg_el["x"], svg_el["y"], svg_el["w"], svg_el["h"]
    scale = min(box_w / max(1.0, vb_w), box_h / max(1.0, vb_h))
    off_x, off_y = box_x + (box_w - vb_w * scale) * 0.5, box_y + (box_h - vb_h * scale) * 0.5
    _mx = lambda vx: off_x + (vx - vb_x) * scale
    _my = lambda vy: off_y + (vy - vb_y) * scale
    act_m = active_morphs or set()

    shapes_xml: list[str] = []
    sid = start_id
    counts = {"vector_shapes": 0, "svg_texts": 0}
    for prim in svg_el["primitives"]:
        kind = prim["p"]
        p_mid = str(prim.get("morph_id") or "").strip()
        m_name = f"!!{p_mid}" if (p_mid and p_mid in act_m) else ""
        if kind in ("rect", "ellipse"):
            px, py = _mx(prim["x"]), _my(prim["y"])
            pw, ph = max(2.0, prim["w"] * scale), max(2.0, prim["h"] * scale)
            prst = "ellipse" if kind == "ellipse" else ("roundRect" if prim.get("rx", 0) > 0 else "rect")
            fill_xml = f'<a:solidFill><a:srgbClr val="{prim["fill"]}"/></a:solidFill>' if prim.get("fill") else "<a:noFill/>"
            ln_xml = ""
            if prim.get("stroke") and prim.get("sw", 0) > 0:
                dash_xml = '<a:prstDash val="dash"/>' if prim.get("dash") else ""
                ln_w = max(9525, round(prim["sw"] * scale * EMU_PER_PX))
                ln_xml = f'<a:ln w="{ln_w}"><a:solidFill><a:srgbClr val="{prim["stroke"]}"/></a:solidFill>{dash_xml}</a:ln>'
            sname = _xml_esc(m_name or f"SVG {kind} {sid}")
            shapes_xml.append(
                f'<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="{sname}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                f'<p:spPr><a:xfrm><a:off x="{px_emu(px)}" y="{px_emu(py)}"/><a:ext cx="{px_emu(pw)}" cy="{px_emu(ph)}"/></a:xfrm>'
                f'<a:prstGeom prst="{prst}"><a:avLst/></a:prstGeom>{fill_xml}{ln_xml}</p:spPr></p:sp>'
            )
            sid += 1
            counts["vector_shapes"] += 1
        elif kind == "line":
            x1, y1, x2, y2 = _mx(prim["x1"]), _my(prim["y1"]), _mx(prim["x2"]), _my(prim["y2"])
            lx, ly, lw, lh = min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1)
            flip = (' flipH="1"' if x2 < x1 else "") + (' flipV="1"' if y2 < y1 else "")
            dash_xml = '<a:prstDash val="dash"/>' if prim.get("dash") else ""
            ln_w = max(12700, round(prim["sw"] * scale * EMU_PER_PX))
            col = prim.get("stroke") or "1E293B"
            sname = _xml_esc(m_name or f"SVG line {sid}")
            shapes_xml.append(
                f'<p:cxnSp><p:nvCxnSpPr><p:cNvPr id="{sid}" name="{sname}"/><p:cNvCxnSpPr/><p:nvPr/></p:nvCxnSpPr>'
                f'<p:spPr><a:xfrm{flip}><a:off x="{px_emu(lx)}" y="{px_emu(ly)}"/><a:ext cx="{px_emu(lw)}" cy="{px_emu(lh)}"/></a:xfrm>'
                f'<a:prstGeom prst="line"><a:avLst/></a:prstGeom><a:ln w="{ln_w}"><a:solidFill><a:srgbClr val="{col}"/></a:solidFill>{dash_xml}</a:ln></p:spPr></p:cxnSp>'
            )
            sid += 1
            counts["vector_shapes"] += 1
        elif kind == "path":
            if p_xml := compile_path_primitive_xml(prim, sid, mx_fn=_mx, my_fn=_my, scale=scale, shape_name=m_name or None):
                shapes_xml.append(p_xml)
                sid += 1
                counts["vector_shapes"] += 1
        elif kind == "polygon":
            pts = [(_mx(vx), _my(vy)) for vx, vy in prim["points"]]
            min_x, min_y = min(p[0] for p in pts), min(p[1] for p in pts)
            pw_emu, ph_emu = max(12700, px_emu(max(p[0] for p in pts) - min_x)), max(12700, px_emu(max(p[1] for p in pts) - min_y))
            cmds = [f'<a:moveTo><a:pt x="{px_emu(pts[0][0] - min_x)}" y="{px_emu(pts[0][1] - min_y)}"/></a:moveTo>']
            cmds.extend(f'<a:lnTo><a:pt x="{px_emu(vx - min_x)}" y="{px_emu(vy - min_y)}"/></a:lnTo>' for vx, vy in pts[1:])
            cmds.append("<a:close/>")
            fill_xml = f'<a:solidFill><a:srgbClr val="{prim["fill"]}"/></a:solidFill>' if prim.get("fill") else "<a:noFill/>"
            ln_xml = ""
            if prim.get("stroke") and prim.get("sw", 0) > 0:
                dash_xml = '<a:prstDash val="dash"/>' if prim.get("dash") else ""
                ln_w = max(9525, round(prim["sw"] * scale * EMU_PER_PX))
                ln_xml = f'<a:ln w="{ln_w}"><a:solidFill><a:srgbClr val="{prim["stroke"]}"/></a:solidFill>{dash_xml}</a:ln>'
            sname = _xml_esc(m_name or f"SVG polygon {sid}")
            shapes_xml.append(
                f'<p:sp><p:nvSpPr><p:cNvPr id="{sid}" name="{sname}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                f'<p:spPr><a:xfrm><a:off x="{px_emu(min_x)}" y="{px_emu(min_y)}"/><a:ext cx="{pw_emu}" cy="{ph_emu}"/></a:xfrm>'
                f'<a:custGeom><a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/><a:rect l="l" t="t" r="r" b="b"/>'
                f'<a:pathLst><a:path w="{pw_emu}" h="{ph_emu}">{"".join(cmds)}</a:path></a:pathLst></a:custGeom>{fill_xml}{ln_xml}</p:spPr></p:sp>'
            )
            sid += 1
            counts["vector_shapes"] += 1
        elif kind == "text":
            fs_px, txt, is_bold = max(14.0, prim["fs"] * scale), prim["text"], bool(prim.get("bold"))
            est_w, est_h = max(fs_px * 2.5, lg.estimate_text_width_px(txt, fs_px, bold=is_bold) + 20.0), fs_px * 1.45
            tx, ty, anc = _mx(prim["x"]), _my(prim["y"]) - fs_px * 0.92, prim.get("anchor", "start")
            tx -= est_w * 0.5 if anc == "middle" else (est_w if anc == "end" else 0.0)
            shapes_xml.append(
                _make_text_sp_xml(
                    sid, m_name or f"SVG Label {sid}", txt, x=max(0.0, tx), y=max(0.0, ty), w=est_w, h=est_h,
                    fs_px=fs_px, bold=is_bold, color_hex=prim["color"], align=anc, font_scheme=font_scheme, single_line=True,
                )
            )
            sid += 1
            counts["svg_texts"] += 1
    return shapes_xml, sid, counts


def _resolve_table_col_widths_emu(tbl: dict[str, Any], num_cols: int) -> list[int]:
    total_w_px = max(200.0, float(tbl["w"]))
    total_emu = max(120000 * num_cols, px_emu(total_w_px))
    dom_cols = [float(w) for w in (tbl.get("col_widths_px") or []) if float(w) > 0]
    if len(dom_cols) == num_cols and sum(dom_cols) > 0:
        s = sum(dom_cols)
        return [max(120000, round(total_emu * (w / s))) for w in dom_cols]
    raw_specs = list(tbl.get("col_specs") or []) or ([str(c.get("width_spec") or "") for c in tbl["rows"][0]] if tbl.get("rows") else [])
    px_weights: list[float | None] = []
    assigned, unspecified = 0.0, 0
    for idx in range(num_cols):
        sp = (raw_specs[idx] if idx < len(raw_specs) else "").strip().lower()
        val = (total_w_px * (_parse_num(sp, 0.0) / 100.0)) if (sp.endswith("%") and _parse_num(sp, 0.0) > 0) else (_parse_num(sp, 0.0) if (sp and _parse_num(sp, 0.0) > 0) else None)
        px_weights.append(val)
        if val is not None:
            assigned += val
        else:
            unspecified += 1
    if assigned <= 0.0:
        return [max(120000, total_emu // max(1, num_cols)) for _ in range(num_cols)]
    each_rem = (max(total_w_px * 0.12 * unspecified, total_w_px - assigned) / max(1, unspecified)) if unspecified else 0.0
    final_px = [w if w is not None else each_rem for w in px_weights]
    tot_px = max(1.0, sum(final_px))
    return [max(120000, round(total_emu * (w / tot_px))) for w in final_px]


def _compile_table_xml(
    shape_id: int, tbl: dict[str, Any], *, ink_hex: str, muted_hex: str, accent_hex: str, border_hex: str, font_scheme: dict[str, str],
) -> str:
    rows = tbl["rows"]
    num_cols = max(len(r) for r in rows)
    col_widths_emu = _resolve_table_col_widths_emu(tbl, num_cols)
    dom_row_h = [float(h) for h in (tbl.get("row_heights_px") or []) if float(h) > 0]
    default_row_h = max(120000, px_emu(tbl["h"]) // max(1, len(rows)))
    grid_xml = "".join(f'<a:gridCol w="{w_emu}"/>' for w_emu in col_widths_emu)
    trs_xml: list[str] = []
    for r_idx, r in enumerate(rows):
        row_h_emu = max(120000, px_emu(dom_row_h[r_idx])) if len(dom_row_h) == len(rows) else default_row_h
        tcs_xml: list[str] = []
        for c_idx in range(num_cols):
            cell = r[c_idx] if c_idx < len(r) else {"text": "", "is_header": False, "bold": False, "accent": False}
            is_hdr = bool(cell.get("is_header"))
            col_val = accent_hex if cell.get("accent") else (muted_hex if is_hdr else ink_hex)
            sz, b_attr, ln_w = px_sz_hundredths(21.0 if is_hdr else 26.0), (' b="1"' if (is_hdr or cell.get("bold")) else ' b="0"'), (19050 if is_hdr else 9525)
            lat_f, ea_f = (font_scheme["mono_latin"] if is_hdr else font_scheme["minor_latin"]), font_scheme["minor_ea"]
            tc_rpr = (
                f'<a:rPr lang="zh-CN" altLang="en-US" sz="{sz}"{b_attr} dirty="0">'
                f'<a:solidFill><a:srgbClr val="{col_val}"/></a:solidFill>'
                f'<a:latin typeface="{_xml_esc(lat_f)}"/><a:ea typeface="{_xml_esc(ea_f)}"/></a:rPr>'
            )
            tc_paras = build_txbody_paras_xml(cell.get("text", ""), rpr_xml=tc_rpr)
            tcs_xml.append(
                f'<a:tc><a:txBody><a:bodyPr/><a:lstStyle/>{tc_paras}</a:txBody>'
                f'<a:tcPr marL="114300" marR="114300" marT="76200" marB="76200" anchor="ctr">'
                f'<a:lnL><a:noFill/></a:lnL><a:lnR><a:noFill/></a:lnR>'
                f'<a:lnT w="{ln_w}"><a:solidFill><a:srgbClr val="{border_hex}"/></a:solidFill></a:lnT>'
                f'<a:lnB w="{ln_w}"><a:solidFill><a:srgbClr val="{border_hex}"/></a:solidFill></a:lnB><a:noFill/></a:tcPr></a:tc>'
            )
        trs_xml.append(f'<a:tr h="{row_h_emu}">{"".join(tcs_xml)}</a:tr>')
    return (
        f'<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="{shape_id}" name="Table {shape_id}"/>'
        f'<p:cNvGraphicFramePr><a:graphicFrameLocks noGrp="1"/></p:cNvGraphicFramePr><p:nvPr/></p:nvGraphicFramePr>'
        f'<p:xfrm><a:off x="{px_emu(tbl["x"])}" y="{px_emu(tbl["y"])}"/><a:ext cx="{sum(col_widths_emu)}" cy="{px_emu(tbl["h"])}"/></p:xfrm>'
        f'<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
        f'<a:tbl><a:tblPr firstRow="1" bandRow="0"><a:noFill/></a:tblPr><a:tblGrid>{grid_xml}</a:tblGrid>{"".join(trs_xml)}</a:tbl>'
        f'</a:graphicData></a:graphic></p:graphicFrame>'
    )


def write_ooxml_pptx(
    slides_ir: list[dict[str, Any]], out_path: Path, *, title: str, canvas_w: int, canvas_h: int,
    assets_root: Path, tokens: dict[str, str], font_style: str = "sans", compile_mode: str = "static-ooxml",
    step_expanded: bool = False, do_audit: bool = False, dom_text_grouping: str | None = None,
    ambient_bg_baked: bool = False, size_preset: str = "standard",
) -> dict[str, Any]:
    slide_w_emu, slide_h_emu = px_emu(canvas_w), px_emu(canvas_h)
    media_reg = bind_slide_media(slides_ir, assets_root)
    font_scheme = resolve_pptx_font_scheme(font_style)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    active_morphs_per_slide, transitions_per_slide, morph_diagnostics = plan_slide_morphs(slides_ir)
    slide_xml_map: dict[str, str] = {}
    slide_rels_map: dict[str, str] = {}
    notes_xml_map: dict[str, str] = {}
    notes_rels_map: dict[str, str] = {}
    per_slide_stats: list[dict[str, Any]] = []
    slide_backgrounds: list[dict[str, Any]] = []
    bg_map_tokens: list[str] = []
    deck_acc_hex = resolve_color_hex("var(--accent)", tokens, "FFFFFF", "1D4ED8") or "1D4ED8"

    for idx, sl in enumerate(slides_ir):
        s_num = idx + 1
        sl_toks = sl.get("tokens") or tokens
        bg_hex = sl.get("bg_hex") or "FFFFFF"
        ink_hex = resolve_color_hex("var(--ink)", sl_toks, bg_hex, "1E293B" if sl.get("polarity") != "dark" else "F4F7FB") or "1E293B"
        mut_hex = resolve_color_hex("var(--ink-muted)", sl_toks, bg_hex, "525866") or "525866"
        acc_hex = resolve_color_hex("var(--accent)", sl_toks, bg_hex, deck_acc_hex) or deck_acc_hex
        brd_hex = resolve_color_hex("var(--border)", sl_toks, bg_hex, "CBD5E1") or "CBD5E1"

        active_morphs, eff_transition = active_morphs_per_slide[idx], transitions_per_slide[idx]
        rels_entries = ['<Relationship Id="rIdLayout" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>']
        rel_seq = 1

        def _add_img_rel(rec: dict[str, Any]) -> str:
            nonlocal rel_seq
            rid = f"rIdMedia{rel_seq}"
            rel_seq += 1
            rels_entries.append(f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/{rec["name"]}"/>')
            return rid

        bg_rec = sl.pop("_bg_media_rec", None)
        bg_src = str(sl.pop("_bg_source", "baked" if (bg_rec and ambient_bg_baked) else ("user_bg" if bg_rec else "solid")))
        bg_sha = str(sl.pop("_bg_sha256", bg_rec["sha256"] if bg_rec else ""))
        slide_backgrounds.append({"slide": s_num, "source": bg_src, "sha256": bg_sha})
        bg_map_tokens.append(f"{s_num}:{bg_src}:{bg_sha or '-'}")
        bg_src_rect = _bg_cover_src_rect_xml(bg_rec.get("blob") if bg_rec else None, canvas_w, canvas_h)
        bg_xml = (
            f'<p:bg><p:bgPr><a:blipFill dpi="0" rotWithShape="1"><a:blip r:embed="{_add_img_rel(bg_rec)}"/>{bg_src_rect}<a:stretch><a:fillRect/></a:stretch></a:blipFill><a:effectLst/></p:bgPr></p:bg>'
            if bg_rec is not None
            else f'<p:bg><p:bgPr><a:solidFill><a:srgbClr val="{bg_hex}"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
        )

        shapes_xml: list[str] = []
        sid = 2
        st_counts = {"slide": s_num, "text_boxes": 0, "tables": 0, "pictures": 0, "vector_shapes": 0, "transition": eff_transition, "morph": eff_transition == "morph"}
        ordered_els = [e for e in sl["elements"] if e["kind"] == "surface"] + [e for e in sl["elements"] if e["kind"] != "surface"]
        for el in ordered_els:
            ekind = el["kind"]
            mid = str(el.get("morph_id") or "").strip()
            morph_name = f"!!{mid}" if (ekind in ("text", "image") and mid and mid in active_morphs) else ""
            if ekind == "surface":
                surf_shapes, sid = compile_surface_xml(el, sid)
                shapes_xml.extend(surf_shapes)
                st_counts["vector_shapes"] += len(surf_shapes)
            elif ekind == "text":
                sname = morph_name or ("Title 1" if el.get("is_title") else f"TextBox {sid}")
                is_maj = bool(el.get("is_title")) or el.get("tag") in ("h1", "h2", "h3", "kpi")
                shapes_xml.append(
                    _make_text_sp_xml(
                        sid, sname, el["text"], x=el["x"], y=el["y"], w=el["w"], h=el["h"],
                        fs_px=el.get("fs", 28.0), bold=bool(el.get("bold")), color_hex=el.get("color") or ink_hex,
                        align=el.get("align", "l"), is_title=bool(el.get("is_title")), is_major=is_maj,
                        is_mono=bool(el.get("mono")), latin_font=el.get("latin_font", ""),
                        font_scheme=font_scheme, single_line=bool(el.get("single_line")),
                        runs=el.get("runs"),
                    )
                )
                sid += 1
                st_counts["text_boxes"] += 1
            elif ekind == "table":
                shapes_xml.append(_compile_table_xml(sid, el, ink_hex=ink_hex, muted_hex=mut_hex, accent_hex=acc_hex, border_hex=brd_hex, font_scheme=font_scheme))
                sid += 1
                st_counts["tables"] += 1
            elif ekind == "svg":
                svg_shapes, sid, sc = _compile_svg_primitives_xml(el, sid, font_scheme, active_morphs)
                shapes_xml.extend(svg_shapes)
                st_counts["vector_shapes"] += sc["vector_shapes"]
                st_counts["text_boxes"] += sc["svg_texts"]
            elif ekind == "image":
                if (rec := el.pop("_media_rec", None)) is not None:
                    rid, pname = _add_img_rel(rec), (morph_name or f"Picture {sid}")
                    alt_txt = str(el.get("alt") or "").strip()
                    descr_attr = f' descr="{_xml_esc(alt_txt)}"' if alt_txt else ""
                    shapes_xml.append(
                        f'<p:pic><p:nvPicPr><p:cNvPr id="{sid}" name="{_xml_esc(pname)}"{descr_attr}/><p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>'
                        f'<p:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>'
                        f'<p:spPr><a:xfrm><a:off x="{px_emu(el["x"])}" y="{px_emu(el["y"])}"/><a:ext cx="{max(36000, px_emu(el["w"]))}" cy="{max(36000, px_emu(el["h"]))}"/></a:xfrm>'
                        f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>'
                    )
                    sid += 1
                    st_counts["pictures"] += 1

        trans_xml = (
            '<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" xmlns:p159="http://schemas.microsoft.com/office/powerpoint/2015/09/main">'
            '<mc:Choice Requires="p159"><p:transition spd="med"><p159:morph option="byObject"/></p:transition></mc:Choice>'
            '<mc:Fallback><p:transition spd="med"><p:fade/></p:transition></mc:Fallback></mc:AlternateContent>'
            if eff_transition == "morph"
            else '<p:transition spd="med"><p:push dir="l"/></p:transition>' if eff_transition == "push"
            else ('<p:transition spd="med"><p:fade/></p:transition>' if eff_transition == "fade" else "")
        )

        if notes_txt := str(sl.get("notes") or "").strip():
            notes_paras = build_txbody_paras_xml(notes_txt, rpr_xml='<a:rPr lang="zh-CN" altLang="en-US"/>')
            rels_entries.append(f'<Relationship Id="rIdNotes" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide{s_num}.xml"/>')
            notes_xml_map[f"ppt/notesSlides/notesSlide{s_num}.xml"] = (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                '<p:notes xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
                '<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
                '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
                f'<p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes Placeholder"/><p:cNvSpPr/><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/>{notes_paras}</p:txBody></p:sp>'
                '</p:spTree></p:cSld></p:notes>'
            )
            notes_rels_map[f"ppt/notesSlides/_rels/notesSlide{s_num}.xml.rels"] = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="../slides/slide{s_num}.xml"/></Relationships>'

        bg_alt_txt = str(sl.get("bg_alt") or "").strip()
        csld_attr = f' name="{_xml_esc(bg_alt_txt)}"' if (bg_rec is not None and bg_alt_txt) else ""
        slide_xml_map[f"ppt/slides/slide{s_num}.xml"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
            f'<p:cSld{csld_attr}>{bg_xml}<p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
            f'{"".join(shapes_xml)}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>{trans_xml}</p:sld>'
        )
        slide_rels_map[f"ppt/slides/_rels/slide{s_num}.xml.rels"] = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(rels_entries) + "</Relationships>"
        per_slide_stats.append(st_counts)

    ct_defaults = [
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
        '<Default Extension="xml" ContentType="application/xml"/>',
    ] + [f'<Default Extension="{ext}" ContentType="{"image/jpeg" if ext == "jpg" else f"image/{ext}"}"/>' for ext in sorted({m["ext"] for m in media_reg.items})]
    ct_overrides = [
        '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>',
        '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>',
        '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>',
        '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>',
        '<Override PartName="/ppt/presProps.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presProps+xml"/>',
        '<Override PartName="/ppt/viewProps.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.viewProps+xml"/>',
        '<Override PartName="/ppt/tableStyles.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.tableStyles+xml"/>',
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>',
        '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>',
    ] + [f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>' for i in range(1, len(slides_ir) + 1)] + [
        f'<Override PartName="/{n_part}" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>' for n_part in sorted(notes_xml_map)
    ]
    pres_sld_ids = [f'<p:sldId id="{255 + i}" r:id="rIdSlide{i}"/>' for i in range(1, len(slides_ir) + 1)]
    pres_rels = [
        '<Relationship Id="rIdMaster1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>',
        '<Relationship Id="rIdTheme1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="theme/theme1.xml"/>',
        '<Relationship Id="rIdPresProps" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/presProps" Target="presProps.xml"/>',
        '<Relationship Id="rIdViewProps" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/viewProps" Target="viewProps.xml"/>',
        '<Relationship Id="rIdTableStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/tableStyles" Target="tableStyles.xml"/>',
    ] + [f'<Relationship Id="rIdSlide{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>' for i in range(1, len(slides_ir) + 1)]

    company_tag = "otto-slide:steps-expanded" if step_expanded else "otto-slide"
    if dom_text_grouping in ("line", "block", "auto"):
        company_tag += f";otto-slide:text-grouping={dom_text_grouping}"
    if size_preset=="light":
        company_tag+=";otto-slide:static-trails"
    if ambient_bg_baked:
        company_tag += ";otto-slide:ambient-bg-baked"
    if bg_map_tokens:
        company_tag += f";otto-slide:bg-map={','.join(bg_map_tokens)}"
    xml_parts: dict[str, str] = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' + "".join(ct_defaults + ct_overrides) + "</Types>",
        "_rels/.rels": ROOT_RELS_XML,
        "docProps/core.xml": f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:title>{_xml_esc(title)}</dc:title><dc:creator>otto-slide</dc:creator><dcterms:created xsi:type="dcterms:W3CDTF">{now_iso}</dcterms:created><dcterms:modified xsi:type="dcterms:W3CDTF">{now_iso}</dcterms:modified></cp:coreProperties>',
        "docProps/app.xml": f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"><Application>otto-slide</Application><Manager>{_xml_esc(compile_mode)}</Manager><Company>{company_tag}</Company><Slides>{len(slides_ir)}</Slides></Properties>',
        "ppt/presentation.xml": f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rIdMaster1"/></p:sldMasterIdLst><p:sldIdLst>{"".join(pres_sld_ids)}</p:sldIdLst><p:sldSz cx="{slide_w_emu}" cy="{slide_h_emu}"/><p:notesSz cx="6858000" cy="9144000"/><p:defaultTextStyle/></p:presentation>',
        "ppt/_rels/presentation.xml.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + "".join(pres_rels) + "</Relationships>",
        "ppt/presProps.xml": PRES_PROPS_XML,
        "ppt/viewProps.xml": VIEW_PROPS_XML,
        "ppt/tableStyles.xml": TABLE_STYLES_XML,
        "ppt/theme/theme1.xml": build_theme_xml(font_scheme, deck_acc_hex),
        "ppt/slideMasters/slideMaster1.xml": SLIDE_MASTER_XML,
        "ppt/slideMasters/_rels/slideMaster1.xml.rels": SLIDE_MASTER_RELS_XML,
        "ppt/slideLayouts/slideLayout1.xml": SLIDE_LAYOUT_XML,
        "ppt/slideLayouts/_rels/slideLayout1.xml.rels": SLIDE_LAYOUT_RELS_XML,
        **slide_xml_map,
        **slide_rels_map,
        **notes_xml_map,
        **notes_rels_map,
    }
    for part_name, xml_body in xml_parts.items():
        try:
            ET.fromstring(xml_body.encode("utf-8"))
        except ET.ParseError as exc:
            raise ValueError(f"Refusing to write malformed OOXML part {part_name}: {exc}") from exc

    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for pk, xv in xml_parts.items():
            zf.writestr(pk, xv)
        for m in media_reg.items:
            zf.writestr(f"ppt/media/{m['name']}", m["blob"])
    zip_bytes = zip_buf.getvalue()

    out_abs = out_path.resolve()
    out_abs.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_abs.with_name(f".{out_abs.name}.{os.getpid()}.tmp")
    audit_res: dict[str, Any] | None = None
    published = False
    try:
        tmp_path.write_bytes(zip_bytes)
        if do_audit:
            audit_res = audit_compiled_pptx(
                tmp_path, expected_slides=len(slides_ir), expected_w_emu=slide_w_emu, expected_h_emu=slide_h_emu
            )
            if media_reg.dropped:
                audit_res["issues"].append(f"Dropped {len(media_reg.dropped)} missing image(s): {media_reg.dropped[:3]!r}")
                audit_res["ok"] = False
            if audit_res["ok"]:
                os.replace(tmp_path, out_abs)
                published = True
        else:
            os.replace(tmp_path, out_abs)
            published = True
    finally:
        tmp_path.unlink(missing_ok=True)

    res_pkg: dict[str, Any] = {
        "out": str(out_abs), "published": published,
        "bytes": out_abs.stat().st_size if (published and out_abs.is_file()) else len(zip_bytes),
        "slide_count": len(slides_ir),
        "font_scheme": font_scheme,
        "canvas": {"width": canvas_w, "height": canvas_h, "w_emu": slide_w_emu, "h_emu": slide_h_emu},
        "compiled_slides": per_slide_stats, "slide_backgrounds": slide_backgrounds, "media_embedded": len(media_reg.items),
        "dropped_images": media_reg.dropped, "diagnostics": morph_diagnostics,
    }
    if audit_res is not None:
        res_pkg["audit"] = audit_res
    return res_pkg


def audit_compiled_pptx(
    pptx_path: Path,
    *,
    expected_slides: int,
    expected_w_emu: int,
    expected_h_emu: int,
    max_xml_part_bytes: int = DEFAULT_MAX_XML_PART_BYTES,
    max_media_part_bytes: int = DEFAULT_MAX_MEDIA_PART_BYTES,
    max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES,
    max_media_parts: int = DEFAULT_MAX_MEDIA_PARTS,
) -> dict[str, Any]:
    issues: list[str] = []
    fatal_pkg_err = False
    ns = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main", "a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    total_texts = total_vectors = total_tables = total_pics = morph_slides = 0
    cw_px = expected_w_emu / EMU_PER_PX if expected_w_emu > 0 else None
    ch_px = expected_h_emu / EMU_PER_PX if expected_h_emu > 0 else None
    try:
        with zipfile.ZipFile(pptx_path, "r") as zf:
            opc = BoundedOpcReader(
                zf,
                max_xml_part_bytes=max_xml_part_bytes,
                max_media_part_bytes=max_media_part_bytes,
                max_total_bytes=max_total_bytes,
                max_media_parts=max_media_parts,
            )
            names = opc.names
            parsed_xml: dict[str, ET.Element] = {}
            raw_xml_map: dict[str, bytes] = {}
            media_entries = 0
            for name in sorted(names):
                if name.endswith((".xml", ".rels")):
                    try:
                        blob, tree = opc.read_xml_bytes_and_tree(name)
                        raw_xml_map[name] = blob
                        parsed_xml[name] = tree
                    except ValueError as exc:
                        fatal_pkg_err = True
                        issues.append(str(exc))
                elif name.startswith("ppt/media/"):
                    media_entries += 1
                    info = zf.getinfo(name)
                    if media_entries > max_media_parts:
                        fatal_pkg_err = True
                        issues.append(f"PPTX embedded media part count exceeds budget ({max_media_parts})")
                        break
                    if info.file_size > max_media_part_bytes:
                        fatal_pkg_err = True
                        issues.append(f"PPTX media part {name!r} ({info.file_size} B) exceeds budget ({max_media_part_bytes} B)")
                    elif opc.total_read + info.file_size > max_total_bytes:
                        fatal_pkg_err = True
                        issues.append(f"PPTX cumulative uncompressed size exceeds budget ({max_total_bytes} B) at {name!r}")
            if "ppt/presentation.xml" not in names:
                fatal_pkg_err = True
                issues.append("Missing ppt/presentation.xml")
            elif (pres_el := parsed_xml.get("ppt/presentation.xml")) is not None:
                sz = pres_el.find("p:sldSz", ns)
                if sz is None:
                    issues.append("Missing <p:sldSz> in presentation.xml")
                else:
                    cx, cy = int(sz.attrib.get("cx", "0")), int(sz.attrib.get("cy", "0"))
                    if cx != expected_w_emu or cy != expected_h_emu:
                        issues.append(f"Slide size EMU mismatch: got {cx}x{cy}, expected {expected_w_emu}x{expected_h_emu}")
            slide_files = sorted((n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=lambda p: int(re.search(r"slide(\d+)\.xml$", p).group(1)))  # type: ignore[union-attr]
            if len(slide_files) != expected_slides:
                issues.append(f"Slide count mismatch: got {len(slide_files)}, expected {expected_slides}")
            for sf in slide_files:
                m_num = re.search(r"slide(\d+)\.xml$", sf)
                s_idx = int(m_num.group(1)) if m_num else 1
                raw_xml = (raw_xml_map.get(sf) or b"").decode("utf-8", errors="replace")
                if "p159:morph" in raw_xml:
                    morph_slides += 1
                sroot = parsed_xml.get(sf)
                if sroot is None:
                    continue
                for sp in sroot.findall(".//p:sp", ns):
                    if [t.text for t in sp.findall(".//a:t", ns) if t.text and t.text.strip()]:
                        total_texts += 1
                    else:
                        total_vectors += 1
                total_vectors += len(sroot.findall(".//p:cxnSp", ns))
                total_tables += len(sroot.findall(".//a:tbl", ns))
                total_pics += len(sroot.findall(".//p:pic", ns))
                issues.extend(lg.audit_ooxml_slide_overlaps(sroot, s_idx, ns, canvas_w_px=cw_px, canvas_h_px=ch_px))
    except (OSError, zipfile.BadZipFile, ValueError) as exc:
        fatal_pkg_err = True
        issues.append(f"Invalid or unreadable PPTX package ({pptx_path.name}): {exc}")
    return {
        "ok": len(issues) == 0, "fatal_package_error": fatal_pkg_err, "slide_count": expected_slides,
        "editable_text_shapes": total_texts, "native_vector_shapes": total_vectors,
        "native_tables": total_tables, "pictures": total_pics,
        "morph_transitions": morph_slides, "issues": issues,
    }


def group_components(data: bytes, page: dict[str, Any]) -> bytes:
    """Group compiler-generated shapes after chart replacement. Keep XML prefixes and child IDs."""
    if b"<p:grpSp>" in data or page.get("layout")=="fragment":
        return data
    root=ET.fromstring(data)
    tree=root.find(".//{*}spTree")
    if tree is None:
        return data
    ids=[int(n.get("id")) for n in tree.findall(".//{*}cNvPr")]
    next_id=max(ids,default=1)+1
    layout=page.get("layout")
    chart=layout in ("comparison","trend","diverging","bridge") or page.get("evidence_kind")=="chart"
    buckets={}
    names={}
    tree_children=list(tree)
    child_boxes=[]
    for idx,shape in enumerate(tree_children):
        tag=shape.tag.split("}")[-1]
        off=next((el for p in ("./{*}spPr/{*}xfrm/{*}off","./{*}xfrm/{*}off","./{*}grpSpPr/{*}xfrm/{*}off")
                  if (el:=shape.find(p)) is not None),None)
        ext=next((el for p in ("./{*}spPr/{*}xfrm/{*}ext","./{*}xfrm/{*}ext","./{*}grpSpPr/{*}xfrm/{*}ext")
                  if (el:=shape.find(p)) is not None),None)
        if off is not None and ext is not None:
            bx,by,bw,bh=round(float(off.get("x"))),round(float(off.get("y"))),round(float(ext.get("cx"))),round(float(ext.get("cy")))
            child_boxes.append((idx,bx,by,bx+bw,by+bh))
        if tag not in ("sp","cxnSp"):
            continue
        cn=shape.find(".//{*}cNvPr")
        if cn is None or off is None or ext is None or cn.get("name","").startswith("!!"):
            continue
        x,y=round(float(off.get("x"))),round(float(off.get("y")))
        w,h=round(float(ext.get("cx"))),round(float(ext.get("cy")))
        top=y/EMU_PER_PX
        identity=cn.get("id")
        text=any(t.text for t in shape.findall(".//{*}t"))
        group=None
        if shape.find(".//{*}ph") is not None:
            names[identity]="页面标题"
            continue
        if top<125 and top>=0 and (y+h)/EMU_PER_PX<152:
            group="页眉信息"
        elif top>=960:
            group="底部进度条"
        elif layout=="comparison" and page.get("lines") and len(page["lines"][0])==4 and top>=837:
            group="同比标注"
        elif layout=="metric" or page.get("metric_focus") or page.get("evidence_kind")=="metric":
            if top>=300 and (layout=="metric" or x/EMU_PER_PX<720):
                group="核心指标组"
        elif chart and 298<=top<405:
            group="图表辅图"
        elif chart and not text and top>=405:
            group="图表绘图区"
        elif not text and top>=125 and h/EMU_PER_PX<80:
            group="版面装饰"
        names[identity]=(group or ("正文" if text else "版面装饰"))+("文字" if text else "图形")+" "+identity
        if group:
            buckets.setdefault(group,[]).append((identity,x,y,x+w,y+h,idx))
    # Only operate on known, flat serializer output. Native graphicFrames, pictures,
    # placeholders and extension/timing records stay byte-for-byte intact.
    pattern=rb'<p:(sp|cxnSp)(?:\s[^>]*)?>.*?</p:\1>'
    pieces={}
    for match in re.finditer(pattern,data,re.S):
        raw=match.group()
        ident=re.search(rb'<p:cNvPr\b[^>]*?\bid="(\d+)"',raw)
        if ident and (sid:=ident[1].decode()) in names:
            pieces[sid]=(match.start(),match.end(),re.sub(rb'(<p:cNvPr\b[^>]*?\bname=")[^"]*"',lambda m:m[1]+names[sid].encode()+b'"',raw,count=1))
    updates={sid:item[2] for sid,item in pieces.items()}
    for title,items in buckets.items():
        if len(items)<2 or any(i[0] not in pieces for i in items):
            continue
        x,y=min(i[1] for i in items),min(i[2] for i in items)
        x2,y2=max(i[3] for i in items),max(i[4] for i in items)
        w,h=max(1,x2-x),max(1,y2-y)
        bucket_indices={i[5] for i in items}
        lo_idx,hi_idx=min(bucket_indices),max(bucket_indices)
        # Keep Z-order exact: skip grouping if an intervening non-member overlaps the group's bbox.
        if any(lo_idx<c_idx<hi_idx and c_idx not in bucket_indices and bx<x2 and bx2>x and by<y2 and by2>y
               for c_idx,bx,by,bx2,by2 in child_boxes):
            continue
        wrapper=(f'<p:grpSp><p:nvGrpSpPr><p:cNvPr id="{next_id}" name="{title}"/>'
                 f'<p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm>'
                 f'<a:off x="{x}" y="{y}"/><a:ext cx="{w}" cy="{h}"/>'
                 f'<a:chOff x="{x}" y="{y}"/><a:chExt cx="{w}" cy="{h}"/></a:xfrm></p:grpSpPr>')
        children=b"".join(pieces[i[0]][2] for i in items)
        for sid,*_ in items:
            updates[sid]=b""
        updates[items[0][0]]=wrapper.encode()+children+b"</p:grpSp>"
        next_id+=1
    chunks=[]
    offset=0
    for sid,(begin,end,_) in pieces.items():
        chunks.extend([data[offset:begin],updates[sid]])
        offset=end
    result=b"".join(chunks)+data[offset:]
    final=ET.fromstring(result)
    actual=[int(n.get("id")) for n in final.findall(".//{*}cNvPr")]
    grouped_child_ids={int(n.get("id")) for grp in final.findall(".//{*}grpSp") for child in grp
                       if child.tag.split("}")[-1] not in ("nvGrpSpPr","grpSpPr")
                       for n in child.findall(".//{*}cNvPr")}
    if len(actual)!=len(set(actual)) or not set(ids)<=set(actual) or any(
            int(t.get("spid")) not in actual or int(t.get("spid")) in grouped_child_ids
            for t in final.iter() if t.get("spid")):
        raise ValueError("分组后对象或动画目标不完整")
    return result
