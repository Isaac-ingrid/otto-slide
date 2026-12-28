#!/usr/bin/env python3
"""Browser-free static HTML + inline SVG (including curved paths, icons & SVG Morph) parser."""
from __future__ import annotations

from html.parser import HTMLParser
import re
from typing import Any

from _deck_css import STAGE_CHROME_IDS
import _layout_guards as lg
from _pptx_parts import (
    CSS_PROP_RE, EMU_PER_PX, HEX_COLOR_RE, PT_PER_PX, RATIO_CANVAS_PX, RGB_COLOR_RE,
    ROOT_VARS_RE, URL_BG_RE, VAR_RE, _parse_inline_style, _parse_num, _xml_esc,
    detect_canvas_size, parse_css_tokens_and_rules, px_emu, px_sz_hundredths,
    resolve_color_hex, resolve_css_paint,
)
from _pptx_static_css import (
    append_block_text,
    build_div_stack_entry,
    commit_static_text_block,
    emit_static_div_surface,
    is_hidden_attrs,
    lookup_static_props,
    open_inline_run,
    place_root_svg,
)
from _pptx_svg_path import blend_hex6, build_svg_primitive
from _svg_guards import IDENTITY_2D, _apply_pt, _mat_mul, parse_svg_transform


class _StaticDeckParser(HTMLParser):
    """Parse assembled `web/index.html` into normalized slide IR dictionaries."""

    TEXT_BLOCK_TAGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "pre", "blockquote", "figcaption", "dt", "dd"})
    STANDALONE_INLINE_TAGS = frozenset({"span", "strong", "b", "em", "code", "label", "a"})
    HTML_VOID_TAGS = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"})
    SVG_SKIP_TAGS = frozenset({"title", "desc", "defs", "symbol", "clippath", "mask", "metadata", "filter", "pattern", "marker", "lineargradient", "radialgradient"})
    SVG_UNSUPPORTED_TAGS = frozenset({"foreignobject", "image", "use", "textpath", "switch"})

    def __init__(self, tokens: dict[str, str], rules: dict[tuple[int | None, str], dict[str, str]], canvas_w: int, canvas_h: int) -> None:
        super().__init__(convert_charrefs=True)
        self.tokens, self.rules, self.canvas_w, self.canvas_h = tokens, rules, canvas_w, canvas_h
        self.doc_title, self._in_doc_title, self._skip_overview, self._skip_tag = "Presentation", False, 0, 0
        self.warnings: list[str] = []
        self._hidden_stack: list[str] = []
        self.slides: list[dict[str, Any]] = []
        self.cur_slide: dict[str, Any] | None = None
        self.in_header, self.header_brand, self.header_page, self._header_role = 0, [], [], None
        self.in_table, self.cur_table_rows, self.cur_table_col_specs = False, [], []
        self.cur_row: list[dict[str, Any]] | None = None
        self.cur_cell: dict[str, Any] | None = None
        self.svg_stack: list[dict[str, Any]] = []
        self.cur_svg: dict[str, Any] | None = None
        self.cur_svg_text: dict[str, Any] | None = None
        self.cur_text_block: dict[str, Any] | None = None
        self.div_stack: list[dict[str, Any]] = []

    def _slide_tokens(self) -> dict[str, str]:
        return self.cur_slide["tokens"] if (self.cur_slide and "tokens" in self.cur_slide) else self.tokens

    def _div_opacity(self) -> float:
        op = 1.0
        for d in self.div_stack:
            if "opacity" in d["props"]:
                op *= max(0.0, min(1.0, _parse_num(d["props"]["opacity"], 1.0)))
        return op

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_l = tag.lower()
        amap = {k.lower(): (v or "") for k, v in attrs}
        classes = [c for c in amap.get("class", "").split() if c]

        if tag_l == "title" and self.cur_slide is None and not self.svg_stack:
            self._in_doc_title = True
            return
        if "deck-overview" in classes or amap.get("id") in STAGE_CHROME_IDS:
            self._skip_overview += 1
            return
        if self._skip_overview > 0:
            if tag_l in ("div", "nav", "aside", "section"):
                self._skip_overview += 1
            return
        if tag_l in ("style", "script", "template", "noscript"):
            self._skip_tag += 1
            return
        if self._skip_tag > 0:
            return
        if self._hidden_stack:
            if tag_l not in self.HTML_VOID_TAGS:
                self._hidden_stack.append(tag_l)
            return

        if self.cur_slide is None:
            if tag_l == "section" and ("slide" in classes or "data-slide" in amap):
                raw_ds = (amap.get("data-slide") or "").strip()
                s_num = int(raw_ds) if raw_ds.isdigit() and int(raw_ds) > 0 else (len(self.slides) + 1)
                s_toks = {**self.tokens, **{k: v for k, v in (self.rules.get((s_num, ":slide")) or {}).items() if k.startswith("--")}}
                bg_hex = resolve_color_hex(amap.get("data-bg") or s_toks.get("--bg") or "#FFFFFF", s_toks, "FFFFFF", "FFFFFF") or "FFFFFF"
                m_url = URL_BG_RE.search(amap.get("style", ""))
                self.cur_slide = {
                    "slide_number": s_num, "bg_hex": bg_hex, "bg_image": m_url.group(1).strip() if m_url else "",
                    "bg_alt": amap.get("data-bg-alt", "").strip(),
                    "polarity": amap.get("data-polarity") or "light", "variant": amap.get("data-variant") or "default",
                    "ambient_slide": amap.get("data-ambient-slide", "").strip().lower(),
                    "notes": amap.get("data-notes", "").strip(), "transition": amap.get("data-transition", "auto"),
                    "tokens": s_toks, "elements": [], "_svg_invalid_morphs": [],
                    "_minimal_chrome": amap.get("data-chrome", "").strip().lower() == "minimal" or "vs-chrome-minimal" in classes,
                    "_section_depth": 1, "_in_notes_aside": 0, "_notes_buf": [],
                    "_cursor_y": 136.0, "_stat_cursor_y": 420.0, "_col_left_y": None, "_col_right_y": None, "_has_split": False,
                }
            return

        if self.cur_slide["_in_notes_aside"] > 0:
            if tag_l not in self.HTML_VOID_TAGS:
                self.cur_slide["_in_notes_aside"] += 1
            return
        if tag_l == "aside" and "notes" in classes:
            self.cur_slide["_in_notes_aside"] = 1
            return

        s_num, bg_hex, s_toks = self.cur_slide["slide_number"], self.cur_slide["bg_hex"], self._slide_tokens()
        props = lookup_static_props(self.rules, self.div_stack, s_num, tag_l, classes, amap.get("style", ""))
        allow_ah = tag_l == "svg" and bool(amap.get("data-icon")) and self.cur_svg is None
        in_min_chrome = bool(self.cur_slide.get("_minimal_chrome")) or any("vs-chrome-minimal" in d["classes"] for d in self.div_stack)
        if is_hidden_attrs(amap, props, allow_aria_hidden=allow_ah) or (in_min_chrome and ("vs-mast" in classes or "vs-rail" in classes)):
            if tag_l not in self.HTML_VOID_TAGS:
                self._hidden_stack.append(tag_l)
            return
        if tag_l == "section":
            self.cur_slide["_section_depth"] += 1
            return

        if tag_l == "header" or "slide-header" in classes:
            self.in_header, self.header_brand, self.header_page = self.in_header + 1, [], []
            return
        if self.in_header > 0:
            if "brand-name" in classes:
                self._header_role = "brand"
            elif "page-num" in classes:
                self._header_role = "page"
            elif tag_l == "img" and amap.get("src"):
                self.cur_slide["elements"].append({"kind": "image", "src": amap["src"], "alt": amap.get("alt", "").strip(), "x": 112.0, "y": 54.0, "w": 120.0, "h": 42.0})
            return

        if tag_l == "svg" and self.cur_svg is None:
            vb_nums = [float(t) for t in re.split(r"[\s,]+", (amap.get("viewbox") or "0 0 800 480").strip()) if t]
            if len(vb_nums) != 4 or vb_nums[2] <= 0 or vb_nums[3] <= 0:
                vb_nums = [0.0, 0.0, 800.0, 480.0]
            parent_col = self.cur_text_block["color"] if self.cur_text_block else (
                resolve_color_hex(self.div_stack[-1]["props"].get("color"), s_toks, bg_hex, None) if self.div_stack else None
            )
            inh_col = resolve_color_hex(props.get("color"), s_toks, bg_hex, None) or parent_col or resolve_color_hex("var(--ink)", s_toks, bg_hex, "1E293B") or "1E293B"
            r_fill, r_stroke = amap.get("fill") or props.get("fill"), amap.get("stroke") or props.get("stroke")
            r_sw = _parse_num(amap.get("stroke-width") or props.get("stroke-width"), 1.5 if r_stroke else 0.0)
            r_op = self._div_opacity() * (_parse_num(props.get("opacity"), 1.0) if "opacity" in props else 1.0)
            svg_obj = {
                "kind": "svg", "hidden": False, "is_icon": bool(amap.get("data-icon")),
                "is_overlay": amap.get("data-overlay", "").strip().lower() == "true",
                "inline_parent": self.cur_text_block is not None, "classes": classes, "props": props,
                "attr_w": amap.get("width", ""), "attr_h": amap.get("height", ""),
                "vb": vb_nums, "primitives": [], "morph_id": amap.get("data-morph-id", "").strip(),
                "_ctx": [{"tag": "svg", "mat": IDENTITY_2D, "fill": r_fill, "stroke": r_stroke, "sw": r_sw, "color_hex": inh_col, "inherits_root_color": True, "opacity": r_op}],
            }
            self.svg_stack.append(svg_obj)
            self.cur_svg = svg_obj
            return

        if self.cur_svg is not None:
            if tag_l in self.SVG_SKIP_TAGS:
                self._skip_tag += 1
                return
            if tag_l in self.SVG_UNSUPPORTED_TAGS:
                self.warnings.append(f"slide {s_num}: unsupported SVG <{tag_l}> skipped in native OOXML vector export")
                if tag_l in ("foreignobject", "switch", "textpath"):
                    self._skip_tag += 1
                return
            st_props = {**props, **_parse_inline_style(amap.get("style"))}
            ctx = self.cur_svg["_ctx"][-1]
            if tag_l in ("g", "svg"):
                if g_mid := amap.get("data-morph-id", "").strip():
                    self.cur_slide["_svg_invalid_morphs"].append((g_mid, tag_l))
                lm = parse_svg_transform(amap.get("transform"))
                if tag_l == "svg":
                    sx, sy = _parse_num(amap.get("x")), _parse_num(amap.get("y"))
                    if sx or sy:
                        lm = _mat_mul(((1.0, 0.0, sx), (0.0, 1.0, sy)), lm)
                    self.svg_stack.append({"nested": True})
                g_col_raw = (st_props.get("color") or amap.get("color") or "").strip()
                g_col_res = resolve_color_hex(g_col_raw, {**s_toks, "--ink": f"#{ctx['color_hex']}"}, bg_hex, None) if g_col_raw else None
                g_fill, g_stroke = amap.get("fill") or st_props.get("fill"), amap.get("stroke") or st_props.get("stroke")
                g_sw_raw = amap.get("stroke-width") or st_props.get("stroke-width")
                g_op_raw = amap.get("opacity") or st_props.get("opacity")
                self.cur_svg["_ctx"].append({
                    "tag": tag_l, "mat": _mat_mul(ctx["mat"], lm),
                    "fill": g_fill if g_fill is not None else ctx["fill"],
                    "stroke": g_stroke if g_stroke is not None else ctx["stroke"],
                    "sw": _parse_num(g_sw_raw, ctx["sw"]) if g_sw_raw else ctx["sw"],
                    "color_hex": g_col_res or ctx["color_hex"],
                    "inherits_root_color": bool(ctx.get("inherits_root_color", True)) and (g_col_res is None),
                    "opacity": ctx["opacity"] * (_parse_num(g_op_raw, 1.0) if g_op_raw is not None else 1.0),
                })
                return

            if tag_l in ("rect", "circle", "ellipse", "line", "path", "polygon", "polyline"):
                if prim := build_svg_primitive(tag_l, amap, st_props, ctx, s_toks, bg_hex, diag_out=self.warnings, slide_num=s_num):
                    self.cur_svg["primitives"].append(prim)
            elif tag_l == "text":
                lm = _mat_mul(ctx["mat"], parse_svg_transform(amap.get("transform")))
                fs = _parse_num(amap.get("font-size") or st_props.get("font-size"), 22.0)
                fw = amap.get("font-weight") or st_props.get("font-weight") or "400"
                tx, ty = _apply_pt(lm, _parse_num(amap.get("x")), _parse_num(amap.get("y")))
                t_col_raw = (st_props.get("color") or amap.get("color") or "").strip()
                t_col_local = resolve_color_hex(t_col_raw, {**s_toks, "--ink": f"#{ctx['color_hex']}"}, bg_hex, None) if t_col_raw else None
                inh_root = bool(ctx.get("inherits_root_color", True)) and (t_col_local is None)
                t_raw = (amap.get("fill") if "fill" in amap else st_props.get("fill")) or ctx["fill"] or "#000000"
                t_op_raw = amap.get("opacity") or st_props.get("opacity")
                tf_op_raw = amap.get("fill-opacity") or st_props.get("fill-opacity")
                eff_op = ctx["opacity"] * (_parse_num(t_op_raw, 1.0) if t_op_raw is not None else 1.0) * (_parse_num(tf_op_raw, 1.0) if tf_op_raw is not None else 1.0)
                t_col = resolve_color_hex(t_raw, {**s_toks, "--ink": f"#{t_col_local or ctx['color_hex']}"}, bg_hex, "000000")
                is_cc = t_raw.strip().lower() == "currentcolor"
                self.cur_svg_text = {
                    "p": "text", "x": tx, "y": ty, "fs": fs,
                    "bold": fw in ("bold", "700", "800", "900") or (_parse_num(fw) >= 650),
                    "anchor": (amap.get("text-anchor") or st_props.get("text-anchor") or "start").strip().lower(),
                    "color": blend_hex6(t_col, bg_hex, eff_op) or "000000",
                    "cc_fill": is_cc, "cc_fill_root": is_cc and inh_root,
                    "opacity": eff_op, "fill_op": eff_op, "morph_id": amap.get("data-morph-id", "").strip(), "chunks": [],
                }
            return

        if tag_l == "table":
            self.in_table, self.cur_table_rows, self.cur_table_col_specs = True, [], []
            return
        if self.in_table:
            if tag_l == "col":
                self.cur_table_col_specs.append((props.get("width") or amap.get("width") or "").strip())
            elif tag_l == "tr":
                self.cur_row = []
            elif tag_l in ("th", "td") and self.cur_row is not None:
                self.cur_cell = {"is_header": tag_l == "th", "chunks": [], "bold": tag_l == "th", "accent": False, "width_spec": (props.get("width") or amap.get("width") or "").strip()}
            elif tag_l in ("strong", "b") and self.cur_cell is not None:
                self.cur_cell["bold"] = True
            elif "swiss-highlight" in classes and self.cur_cell is not None:
                self.cur_cell["accent"] = self.cur_cell["bold"] = True
            return

        if tag_l == "img" and amap.get("src"):
            self.cur_slide["elements"].append({
                "kind": "image", "src": amap["src"], "alt": amap.get("alt", "").strip(),
                "light_trail": amap.get("data-light-trail", ""),
                "x": _parse_num(props.get("left"), 1080.0), "y": _parse_num(props.get("top"), self.cur_slide["_cursor_y"]),
                "w": _parse_num(props.get("width") or amap.get("width"), 640.0), "h": _parse_num(props.get("height") or amap.get("height"), 420.0),
                "morph_id": amap.get("data-morph-id", "").strip(),
            })
            return

        if tag_l == "div":
            toks = lg.class_tokens(classes)
            entry, is_kpi, is_metric = build_div_stack_entry(amap, classes, toks, props, self.cur_slide, self.canvas_w, self.canvas_h, s_toks)
            self.div_stack.append(entry)
            if (is_kpi or is_metric) and self.cur_text_block is None:
                fs = _parse_num(props.get("font-size"), 34.0 if is_metric else (28.0 if "label" in toks else 160.0), s_toks)
                def_tok = "var(--ink)" if (is_metric or "label" in toks) else "var(--accent)"
                col = blend_hex6(resolve_color_hex(props.get("color") or def_tok, s_toks, bg_hex, "1D4ED8"), bg_hex, self._div_opacity())
                self.cur_text_block = {
                    "kind": "text", "tag": "vs-metric" if is_metric else "kpi", "depth": 1, "fs": fs, "bold": True, "mono": False,
                    "color": col or "1D4ED8", "morph_id": amap.get("data-morph-id", "").strip(),
                    "chunks": [], "runs": [], "run_stack": [], "props": props, "classes": classes, "opacity": self._div_opacity(),
                }
            return

        if self.cur_text_block is not None:
            if tag_l == "br":
                self.cur_text_block["chunks"].append("\n")
                if self.cur_text_block.get("runs") and not self.cur_text_block["runs"][-1].get("br"):
                    self.cur_text_block["runs"].append({"br": True})
                return
            if tag_l == self.cur_text_block["tag"]:
                self.cur_text_block["depth"] += 1
                return
            if tag_l in self.STANDALONE_INLINE_TAGS:
                open_inline_run(self.cur_text_block, tag_l, props, s_toks, bg_hex, self._div_opacity())
            return

        if tag_l in self.TEXT_BLOCK_TAGS or tag_l in self.STANDALONE_INLINE_TAGS:
            is_inline = tag_l in self.STANDALONE_INLINE_TAGS
            default_fs = {"h1": 96.0, "h2": 56.0, "h3": 36.0, "p": 27.0, "li": 26.0, "pre": 23.0}.get(tag_l, 24.0 if is_inline else 27.0)
            fs = _parse_num(props.get("font-size"), default_fs, s_toks)
            fw = props.get("font-weight", "700" if tag_l in ("h1", "h2", "h3", "strong", "b") else "400")
            bold = fw in ("bold", "700", "800", "900") or (_parse_num(fw, 400.0, s_toks) >= 650) or tag_l in ("h1", "h2", "h3", "strong", "b")
            ff_low = (props.get("font-family") or "").lower()
            el_op = self._div_opacity() * (_parse_num(props.get("opacity"), 1.0, s_toks) if "opacity" in props else 1.0)
            fb_tok = "var(--ink)" if tag_l in ("h1", "h2", "h3", "li", "pre", "strong", "b") else "var(--ink-muted)"
            fb_col = resolve_color_hex(fb_tok, s_toks, bg_hex, "1E293B") or "1E293B"
            if "color" in props:
                c_kind, c_hex = resolve_css_paint(props.get("color"), s_toks, bg_hex)
                if c_kind == "color" and c_hex:
                    raw_col = c_hex
                elif c_kind in ("transparent", "none"):
                    raw_col = bg_hex
                else:
                    if c_kind == "invalid":
                        self.warnings.append(f"slide {s_num}: invalid CSS color {props.get('color')!r}; using theme ink fallback")
                    raw_col = fb_col
            else:
                raw_col = fb_col
            self.cur_text_block = {
                "kind": "text", "tag": tag_l, "depth": 1, "inline": is_inline,
                "mono": tag_l in ("pre", "code") or "mono" in ff_low or "consolas" in ff_low,
                "fs": fs, "bold": bold, "color": blend_hex6(raw_col, bg_hex, el_op) or fb_col,
                "morph_id": amap.get("data-morph-id", "").strip(), "chunks": [], "runs": [], "run_stack": [],
                "props": props, "classes": classes, "opacity": el_op,
            }

    def handle_data(self, data: str) -> None:
        if self._in_doc_title:
            self.doc_title = data.strip() or self.doc_title
            return
        if self._skip_overview > 0 or self._skip_tag > 0:
            return
        if self.cur_slide is not None and self.cur_slide.get("_in_notes_aside", 0) > 0:
            self.cur_slide["_notes_buf"].append(data)
            return
        if self._hidden_stack or self.cur_slide is None:
            return
        if self.in_header > 0:
            if self._header_role == "brand":
                self.header_brand.append(data)
            elif self._header_role == "page":
                self.header_page.append(data)
            return
        if self.cur_svg_text is not None:
            self.cur_svg_text["chunks"].append(data)
        elif self.cur_cell is not None:
            self.cur_cell["chunks"].append(data)
        elif self.cur_text_block is not None:
            append_block_text(self.cur_text_block, data)

    def handle_endtag(self, tag: str) -> None:
        tag_l = tag.lower()
        if tag_l == "title" and self._in_doc_title:
            self._in_doc_title = False
            return
        if self._skip_overview > 0:
            if tag_l in ("div", "nav", "aside", "section"):
                self._skip_overview -= 1
            return
        if self._skip_tag > 0:
            if tag_l in ("style", "script", "template", "noscript", "foreignobject", "switch", "textpath") or tag_l in self.SVG_SKIP_TAGS:
                self._skip_tag -= 1
            return
        if self.cur_slide is not None and self.cur_slide.get("_in_notes_aside", 0) > 0:
            if tag_l not in self.HTML_VOID_TAGS:
                self.cur_slide["_in_notes_aside"] -= 1
            return
        if self._hidden_stack:
            if tag_l == self._hidden_stack[-1]:
                self._hidden_stack.pop()
            return
        if self.cur_slide is None:
            return
        s_toks = self._slide_tokens()

        if tag_l == "header" and self.in_header > 0:
            self.in_header, self._header_role = self.in_header - 1, None
            b_txt, p_txt = "".join(self.header_brand).strip(), "".join(self.header_page).strip()
            ink_hex = resolve_color_hex("var(--ink)", s_toks, self.cur_slide["bg_hex"], "1E293B") or "1E293B"
            mut_hex = resolve_color_hex("var(--ink-muted)", s_toks, self.cur_slide["bg_hex"], "525866") or "525866"
            if b_txt:
                self.cur_slide["elements"].append({"kind": "text", "tag": "header", "text": b_txt, "x": 112.0, "y": 52.0, "w": 520.0, "h": 44.0, "fs": 25.0, "bold": True, "color": ink_hex, "align": "l"})
            if p_txt:
                self.cur_slide["elements"].append({"kind": "text", "tag": "page", "text": p_txt, "x": float(self.canvas_w - 312), "y": 54.0, "w": 200.0, "h": 40.0, "fs": 22.0, "bold": True, "color": mut_hex, "align": "r"})
            return
        if self.in_header > 0 and tag_l == "span":
            self._header_role = None
            return

        if self.cur_svg is not None:
            if tag_l == "text" and self.cur_svg_text is not None:
                if txt := " ".join("".join(self.cur_svg_text["chunks"]).split()):
                    self.cur_svg_text["text"] = txt
                    self.cur_svg["primitives"].append(self.cur_svg_text)
                elif empty_mid := self.cur_svg_text.get("morph_id"):
                    self.cur_slide["_svg_invalid_morphs"].append((empty_mid, "empty_text"))
                self.cur_svg_text = None
                return
            if tag_l == "g" and len(self.cur_svg["_ctx"]) > 1 and self.cur_svg["_ctx"][-1]["tag"] == "g":
                self.cur_svg["_ctx"].pop()
                return
            if tag_l == "svg" and self.svg_stack:
                self.svg_stack.pop()
                if len(self.cur_svg["_ctx"]) > 1 and self.cur_svg["_ctx"][-1]["tag"] == "svg":
                    self.cur_svg["_ctx"].pop()
                if not self.svg_stack:
                    root_svg, self.cur_svg = self.cur_svg, None
                    classes, props = root_svg.pop("classes", []), root_svg.pop("props", {})
                    attr_w, attr_h = root_svg.pop("attr_w", ""), root_svg.pop("attr_h", "")
                    inline_p = root_svg.pop("inline_parent", False)
                    root_svg.pop("_ctx", None)
                    if not root_svg["hidden"] and (root_svg["primitives"] or root_svg.get("morph_id")):
                        place_root_svg(root_svg, self.cur_slide, self.div_stack, classes, props, attr_w, attr_h, inline_p, self.canvas_w, self.canvas_h, s_toks)
                return

        if self.in_table:
            if tag_l in ("th", "td") and self.cur_cell is not None and self.cur_row is not None:
                self.cur_cell["text"] = " ".join("".join(self.cur_cell["chunks"]).split())
                self.cur_row.append(self.cur_cell)
                self.cur_cell = None
            elif tag_l == "tr" and self.cur_row is not None:
                if self.cur_row:
                    self.cur_table_rows.append(self.cur_row)
                self.cur_row = None
            elif tag_l == "table":
                self.in_table = False
                if self.cur_table_rows:
                    ty = max(260.0, self.cur_slide["_cursor_y"] + 16.0)
                    th = min(float(self.canvas_h - ty - 84.0), max(220.0, len(self.cur_table_rows) * 96.0))
                    col_specs = list(self.cur_table_col_specs) or [str(c.get("width_spec") or "") for c in self.cur_table_rows[0]]
                    self.cur_slide["elements"].append({"kind": "table", "x": 112.0, "y": ty, "w": float(self.canvas_w - 224), "h": th, "rows": self.cur_table_rows, "col_specs": col_specs})
                    self.cur_slide["_cursor_y"] = ty + th + 24.0
            return

        if tag_l == "div":
            if self.cur_text_block is not None and self.cur_text_block["tag"] in ("kpi", "vs-metric"):
                self._commit_text_block()
            if self.div_stack:
                popped_div = self.div_stack.pop()
                emit_static_div_surface(popped_div, self.cur_slide, self.canvas_w, self.canvas_h, s_toks, self._div_opacity())
                if popped_div.get("col_role") in ("left", "right"):
                    ly, ry = self.cur_slide.get("_col_left_y") or self.cur_slide["_cursor_y"], self.cur_slide.get("_col_right_y") or self.cur_slide["_cursor_y"]
                    self.cur_slide["_cursor_y"] = max(float(self.cur_slide["_cursor_y"]), float(ly), float(ry))
            return

        if self.cur_text_block is not None:
            if tag_l == self.cur_text_block["tag"]:
                self.cur_text_block["depth"] -= 1
                if self.cur_text_block["depth"] <= 0:
                    self._commit_text_block()
                return
            if self.cur_text_block.get("run_stack") and self.cur_text_block["run_stack"][-1]["tag"] == tag_l:
                self.cur_text_block["run_stack"].pop()
                return

        if tag_l == "section" and self.cur_slide is not None:
            self.cur_slide["_section_depth"] = int(self.cur_slide.get("_section_depth", 1)) - 1
            if self.cur_slide["_section_depth"] <= 0:
                aside_notes = " ".join("".join(self.cur_slide.pop("_notes_buf", [])).split())
                if aside_notes:
                    prev_n = self.cur_slide.get("notes", "").strip()
                    self.cur_slide["notes"] = f"{prev_n}\n{aside_notes}".strip() if (prev_n and aside_notes not in prev_n) else (prev_n or aside_notes)
                for k in ("_minimal_chrome", "_section_depth", "_in_notes_aside", "_cursor_y", "_stat_cursor_y", "_col_left_y", "_col_right_y", "_has_split", "_icon_slot", "_icon_row_y"):
                    self.cur_slide.pop(k, None)
                self.slides.append(self.cur_slide)
                self.cur_slide = None

    def _commit_text_block(self) -> None:
        blk, self.cur_text_block = self.cur_text_block, None
        commit_static_text_block(blk, self.cur_slide, self.div_stack, self.canvas_w, self.canvas_h, self._slide_tokens())
