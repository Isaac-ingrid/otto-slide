#!/usr/bin/env python3
"""Universal HTML / SVG / Manifest to Native Editable OOXML (.pptx) Compiler for otto-slide.

Progressive 3-tier geometry resolution:
  1. `dom-playwright`: Playwright headless Chromium (`Range.getClientRects()`) when `playwright` is installed.
  2. `dom-cdp`: Zero-dependency stdlib CDP WebSocket attached to local Chrome / Edge / cached Chromium.
  3. `static-ooxml`: Pure-stdlib deterministic HTML/CSS/SVG layout parser (`--no-browser` or headless server).
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import _cdp_dom as cdp_dom
import _layout_guards as lg
from _pptx_dom import EXTRACT_JS
from _pptx_ooxml import HAS_PILLOW, audit_compiled_pptx, write_ooxml_pptx
from _pptx_parts import detect_font_style_from_html
from _pptx_static import (
    EMU_PER_PX,
    PT_PER_PX,
    RATIO_CANVAS_PX,
    _StaticDeckParser,
    detect_canvas_size,
    parse_css_tokens_and_rules,
    px_emu,
    px_sz_hundredths,
    resolve_color_hex,
)
from _pptx_steps import expand_html_click_steps
from _pptx_svg_path import blend_hex6
import _runtime_utils as ru

try:
    import playwright.sync_api as pw_sync
    HAS_PLAYWRIGHT = True
except ImportError:
    pw_sync = None  # type: ignore[assignment]
    HAS_PLAYWRIGHT = False


def _apply_dom_svg_current_color(svg_el: dict[str, Any], dom_col: str | None) -> None:
    if not dom_col:
        return
    for prim in svg_el.get("primitives") or []:
        if prim.get("cc_stroke") and prim.get("stroke"):
            prim["stroke"] = dom_col
        if prim.get("cc_fill"):
            if prim.get("p") == "text":
                prim["color"] = dom_col
            elif prim.get("fill"):
                prim["fill"] = dom_col


def _stage_dom_measurement(sl: dict[str, Any], dom_data: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    valid_svg_mids = set(dom_data.get("validSvgMorphIds") or [])
    artwork: list[dict[str, Any]] = []
    for el in sl["elements"]:
        if el["kind"] not in ("text", "image"):
            copied = dict(el)
            copied.pop("morph_id", None)
            if copied.get("kind") == "svg":
                c_prims: list[dict[str, Any]] = []
                for pr in copied.get("primitives") or []:
                    p_copy = dict(pr)
                    if p_copy.get("morph_id") and p_copy["morph_id"] not in valid_svg_mids:
                        p_copy["morph_id"] = ""
                    c_prims.append(p_copy)
                copied["primitives"] = c_prims
            artwork.append(copied)
    for el in dom_data["text"]:
        col = resolve_color_hex(el.pop("css_color"), {}, sl["bg_hex"])
        op = float(el.pop("opacity", 1.0))
        el["color"] = blend_hex6(col, sl["bg_hex"], op)
    for kind, key in (("svg", "svgs"), ("table", "tables")):
        elements = [el for el in artwork if el["kind"] == kind]
        boxes = dom_data[key]
        if len(elements) == len(boxes):
            for el, bounds in zip(elements, boxes):
                b_copy = dict(bounds)
                css_col = b_copy.pop("css_color", None)
                if b_copy["w"] > 0 and b_copy["h"] > 0:
                    el.update(b_copy)
                if kind == "svg" and css_col:
                    _apply_dom_svg_current_color(el, resolve_color_hex(css_col, {}, sl["bg_hex"]))
    dom_images = [dict(im) for im in (dom_data.get("images") or [])]
    text, title_count = dom_data["text"], dom_data["titleCount"]
    return (
        text[:title_count] + artwork + dom_images + text[title_count:],
        list(dom_data.get("morphDiagnostics") or []),
        list(dom_data.get("attemptedMorphIds") or []),
    )


def _commit_staged_dom(slides_ir: list[dict[str, Any]], staged: list[tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]]) -> None:
    for sl, (elements, morph_diags, attempted_ids) in zip(slides_ir, staged):
        sl["elements"] = elements
        sl["_svg_invalid_morphs"] = []
        sl["_morph_diagnostics"] = morph_diags
        sl["_attempted_morph_ids"] = attempted_ids


def _try_enrich_with_playwright(html_path: Path, slides_ir: list[dict[str, Any]], canvas_w: int, canvas_h: int) -> bool:
    if not HAS_PLAYWRIGHT or pw_sync is None:
        return False
    staged: list[tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]] = []
    try:
        file_url = html_path.resolve().as_uri()
        with pw_sync.sync_playwright() as p:
            browser = ru.launch_chromium(p, headless=True)
            context = browser.new_context(
                viewport={"width": canvas_w, "height": canvas_h},
                device_scale_factor=1, offline=True, reduced_motion="reduce",
            )
            page = context.new_page()
            for sl in slides_ir:
                s_idx = sl["slide_number"]
                page.goto(f"{file_url}?slide={s_idx}", wait_until="load", timeout=15000)
                page.wait_for_function("document.fonts.status === 'loaded'", timeout=5000)
                dom_data = page.evaluate(EXTRACT_JS, s_idx)
                if not isinstance(dom_data, dict):
                    return False
                staged.append(_stage_dom_measurement(sl, dom_data))
            context.close()
            browser.close()
    except Exception:
        return False
    _commit_staged_dom(slides_ir, staged)
    return True


def _try_enrich_with_cdp(html_path: Path, slides_ir: list[dict[str, Any]], canvas_w: int, canvas_h: int) -> bool:
    if not ru.find_browser():
        return False
    staged: list[tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]] = []
    js_fn = EXTRACT_JS.strip()
    try:
        file_url = html_path.resolve().as_uri()
        with cdp_dom.CdpBrowserSession(canvas_w, canvas_h) as sess:
            for sl in slides_ir:
                s_idx = int(sl["slide_number"])
                sess.goto_slide(file_url, s_idx)
                dom_data = sess.evaluate_json(f"({js_fn})({s_idx})")
                if not isinstance(dom_data, dict):
                    return False
                staged.append(_stage_dom_measurement(sl, dom_data))
    except Exception:
        return False
    _commit_staged_dom(slides_ir, staged)
    return True


def compile_html_to_pptx(
    html_path: Path, out_path: Path, *, ratio: str | None = None, width: int | None = None, height: int | None = None,
    font_style: str | None = None, no_browser: bool = False, expand_click_steps: bool = False, do_audit: bool = True,
) -> dict[str, Any]:
    html_abs = html_path.resolve()
    if not html_abs.is_file():
        raise FileNotFoundError(f"HTML deck not found: {html_abs}")
    raw_html = html_abs.read_text(encoding="utf-8")
    step_meta: dict[str, Any] | None = None
    if expand_click_steps:
        raw_html, step_meta = expand_html_click_steps(raw_html)
    cw, ch = detect_canvas_size(raw_html, ratio=ratio, width=width, height=height)
    tokens, rules = parse_css_tokens_and_rules(raw_html)
    eff_font_style = (font_style or detect_font_style_from_html(raw_html, tokens)).strip().lower()

    parser = _StaticDeckParser(tokens, rules, cw, ch)
    parser.feed(raw_html)
    parser.close()
    if not parser.slides:
        raise ValueError(f'No <section class="slide"> elements found in {html_abs}')

    warnings: list[str] = []
    dom_mode = ""
    if not no_browser:
        measure_target: Path | None = html_abs
        temp_expanded: Path | None = None
        stage_err: OSError | None = None
        if step_meta and step_meta.get("expanded_slides_added", 0) > 0:
            try:
                with tempfile.NamedTemporaryFile(
                    mode="w", encoding="utf-8", prefix=".otto-steps-", suffix=".html",
                    dir=html_abs.parent, delete=False,
                ) as tf:
                    tf.write(raw_html)
                    temp_expanded = Path(tf.name)
                measure_target = temp_expanded
            except OSError as exc:
                stage_err = exc
                measure_target = None
        try:
            if measure_target is not None and _try_enrich_with_playwright(measure_target, parser.slides, cw, ch):
                dom_mode = "dom-playwright"
            elif measure_target is not None and _try_enrich_with_cdp(measure_target, parser.slides, cw, ch):
                dom_mode = "dom-cdp"
            else:
                if stage_err is not None:
                    reason = f"unable to write temporary step-expanded HTML in {html_abs.parent} ({stage_err})"
                elif not ru.find_browser():
                    reason = "no local Chrome/Edge/Chromium browser available"
                else:
                    reason = "headless browser DOM measurement failed"
                warnings.append(
                    f"degraded-to-static-ooxml: {reason}; exported via static layout estimator "
                    "(install Chrome/Chromium or 'playwright' for exact browser line-break geometry, or pass --no-browser when intentional)"
                )
        finally:
            if temp_expanded is not None:
                try:
                    temp_expanded.unlink(missing_ok=True)
                except OSError:
                    pass

    mode = dom_mode or "static-ooxml"
    compile_mode = dom_mode or ("static-ooxml" if no_browser else "static-ooxml-fallback")
    pkg = write_ooxml_pptx(
        parser.slides, out_path, title=parser.doc_title, canvas_w=cw, canvas_h=ch,
        assets_root=html_abs.parent, tokens=tokens, font_style=eff_font_style, compile_mode=compile_mode,
    )
    res: dict[str, Any] = {"ok": True, "mode": mode, "font_style": eff_font_style, "html": str(html_abs), "warnings": warnings, **pkg}
    if step_meta is not None:
        res["step_expansion"] = step_meta
    if do_audit:
        audit = audit_compiled_pptx(
            Path(pkg["out"]), expected_slides=pkg["slide_count"],
            expected_w_emu=pkg["canvas"]["w_emu"], expected_h_emu=pkg["canvas"]["h_emu"],
        )
        if pkg["dropped_images"]:
            audit["issues"].append(f"Dropped {len(pkg['dropped_images'])} missing image(s): {pkg['dropped_images'][:3]!r}")
            audit["ok"] = False
        res["audit"] = audit
        res["ok"] = audit["ok"]
    return res


def build_pptx_from_manifest(
    manifest_path: Path, out_path: Path, *, assets_dir: Path | None = None, ratio: str | None = None, do_audit: bool = True,
) -> dict[str, Any]:
    m_abs = manifest_path.resolve()
    if not m_abs.is_file():
        raise FileNotFoundError(f"Manifest not found: {m_abs}")
    data = json.loads(m_abs.read_text(encoding="utf-8"))
    cw, ch = detect_canvas_size("", ratio=ratio or data.get("ratio"))
    if isinstance(data.get("canvas"), dict):
        cw, ch = int(data["canvas"].get("width") or cw), int(data["canvas"].get("height") or ch)
    eff_font_style = str(data.get("font_style") or "sans").strip().lower()

    slides_ir: list[dict[str, Any]] = []
    for idx, raw_sl in enumerate(data.get("slides") or [], start=1):
        bg_hex = resolve_color_hex(raw_sl.get("bg") or data.get("bg") or "#FFFFFF", {}, "FFFFFF", "FFFFFF") or "FFFFFF"
        els: list[dict[str, Any]] = []
        cy = 272.0
        if raw_sl.get("title"):
            t_str, t_fs, t_w = str(raw_sl["title"]), (72.0 if idx == 1 else 54.0), float(cw - 224)
            t_h = max(110.0, t_fs * 1.35 * max(1, len(lg.estimate_wrapped_lines(t_str, t_fs, t_w, bold=True))))
            els.append({
                "kind": "text", "tag": "h1", "is_title": True, "text": t_str,
                "x": 112.0, "y": 132.0, "w": t_w, "h": t_h, "fs": t_fs, "bold": True,
                "color": resolve_color_hex(raw_sl.get("ink") or "#1E293B", {}, bg_hex, "1E293B"),
                "morph_id": raw_sl.get("morph_id", ""),
            })
            cy = max(272.0, 132.0 + t_h + 28.0)
        for line in raw_sl.get("texts") or []:
            l_str, l_w = str(line), float(cw - 224)
            l_h = max(52.0, 28.0 * 1.38 * max(1, len(lg.estimate_wrapped_lines(l_str, 28.0, l_w, bold=False))))
            els.append({
                "kind": "text", "tag": "p", "is_title": False, "text": l_str,
                "x": 112.0, "y": cy, "w": l_w, "h": l_h, "fs": 28.0, "bold": False,
                "color": resolve_color_hex(raw_sl.get("ink_muted") or "#475569", {}, bg_hex, "475569"),
            })
            cy += l_h + 16.0
        for tbl in raw_sl.get("tables") or []:
            rows_ir = [[{"text": str(c), "is_header": r_i == 0, "bold": r_i == 0, "accent": False} for c in row] for r_i, row in enumerate(tbl)]
            if rows_ir:
                els.append({"kind": "table", "x": 112.0, "y": cy, "w": float(cw - 224), "h": len(rows_ir) * 84.0, "rows": rows_ir})
                cy += len(rows_ir) * 84.0 + 24.0
        els.extend(raw_sl.get("elements") or [])
        slides_ir.append({
            "slide_number": idx, "bg_hex": bg_hex, "bg_image": str(raw_sl.get("bg_image") or ""),
            "notes": str(raw_sl.get("notes") or ""), "transition": str(raw_sl.get("transition") or "auto"), "elements": els,
        })
    if not slides_ir:
        raise ValueError("Manifest contains no slides")

    pkg = write_ooxml_pptx(
        slides_ir, out_path, title=str(data.get("title") or "Presentation"),
        canvas_w=cw, canvas_h=ch, assets_root=(assets_dir or m_abs.parent).resolve(),
        tokens={}, font_style=eff_font_style, compile_mode="manifest",
    )
    res: dict[str, Any] = {"ok": True, "mode": "manifest", "font_style": eff_font_style, "manifest": str(m_abs), "warnings": [], **pkg}
    if do_audit:
        audit = audit_compiled_pptx(
            Path(pkg["out"]), expected_slides=pkg["slide_count"],
            expected_w_emu=pkg["canvas"]["w_emu"], expected_h_emu=pkg["canvas"]["h_emu"],
        )
        res["audit"], res["ok"] = audit, audit["ok"]
    return res


def main(argv: list[str] | None = None) -> int:
    ru.configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Compile HTML/SVG deck or manifest JSON into native editable .pptx.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--html", type=Path, help="Input web/index.html")
    group.add_argument("--from-manifest", type=Path, help="Input deck-manifest.json (headless-free)")
    parser.add_argument("--assets-dir", type=Path, default=None, help="Assets root directory for --from-manifest")
    parser.add_argument("--out", type=Path, required=True, help="Output .pptx path")
    parser.add_argument("--ratio", type=str, default=None, help="16:9, 3:4, 9:16, or 1:1")
    parser.add_argument("--width", type=int, default=None)
    parser.add_argument("--height", type=int, default=None)
    parser.add_argument("--no-browser", action="store_true", help="Force pure static HTML/SVG compilation without browser DOM")
    parser.add_argument("--expand-click-steps", action="store_true", help="Expand click-reveal and focus-spotlight steps into progressive PPTX slides")
    parser.add_argument("--audit", action="store_true", help="Audit generated OOXML package structure and shapes")
    parser.add_argument("--json", action="store_true", help="Emit JSON summary")
    args = parser.parse_args(argv)

    try:
        res = (
            build_pptx_from_manifest(args.from_manifest, args.out, assets_dir=args.assets_dir, ratio=args.ratio, do_audit=True)
            if args.from_manifest
            else compile_html_to_pptx(
                args.html, args.out, ratio=args.ratio, width=args.width, height=args.height,
                no_browser=args.no_browser, expand_click_steps=args.expand_click_steps, do_audit=True,
            )
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        for warn in res.get("warnings") or []:
            print(f"[WARN] {warn}", file=sys.stderr)
        for diag in res.get("diagnostics") or []:
            print(f"Morph diagnostic: {diag['message']}", file=sys.stderr)
        print(f"html_to_pptx ({res['mode']}): ok={res['ok']} slides={res['slide_count']} out={res['out']} ({res['bytes']} bytes)")
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
