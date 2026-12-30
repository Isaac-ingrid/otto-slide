#!/usr/bin/env python3
"""Universal HTML / SVG / Manifest to Native Editable OOXML (.pptx) Compiler for otto-slide.

Progressive 3-tier geometry resolution:
  1. `dom-playwright`: Playwright headless Chromium (`Range.getClientRects()`) when `playwright` is installed.
  2. `dom-cdp`: Zero-dependency stdlib CDP WebSocket attached to local Chrome / Edge / cached Chromium.
  3. `static-ooxml`: Pure-stdlib deterministic HTML/CSS/SVG layout parser (`--no-browser` or headless server).
"""
from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager, ExitStack
import json
from pathlib import Path
import sys
import tempfile
from typing import Any, Iterator

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import _cdp_dom as cdp_dom
import _layout_guards as lg
from _pptx_dom import EXTRACT_JS
from _pptx_ooxml import HAS_PILLOW, audit_compiled_pptx, write_ooxml_pptx
from _pptx_parts import detect_font_style_from_html
from _pptx_surfaces import normalize_dom_surfaces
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
from _visual_styles import summarize_ambient_bake

try:
    import playwright.sync_api as pw_sync
    HAS_PLAYWRIGHT = True
except ImportError:
    pw_sync = None  # type: ignore[assignment]
    HAS_PLAYWRIGHT = False


def _apply_dom_svg_current_color(svg_el: dict[str, Any], dom_col: str | None, bg_hex: str) -> None:
    if not dom_col:
        return
    for prim in svg_el.get("primitives") or []:
        if prim.get("cc_stroke_root", prim.get("cc_stroke")) and prim.get("stroke"):
            s_op = float(prim.get("stroke_op", prim.get("opacity", 1.0)))
            prim["stroke"] = blend_hex6(dom_col, bg_hex, s_op)
        if prim.get("cc_fill_root", prim.get("cc_fill")):
            f_op = float(prim.get("fill_op", prim.get("opacity", 1.0)))
            blended = blend_hex6(dom_col, bg_hex, f_op)
            if prim.get("p") == "text":
                if blended:
                    prim["color"] = blended
            elif prim.get("fill"):
                prim["fill"] = blended


def _stage_dom_measurement(sl: dict[str, Any], dom_data: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    valid_svg_mids = set(dom_data.get("validSvgMorphIds") or [])
    artwork: list[dict[str, Any]] = []
    for el in sl["elements"]:
        if el["kind"] not in ("text", "image", "surface"):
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
    dom_surfaces = normalize_dom_surfaces(
        dom_data.get("surfaces"),
        tokens=sl.get("tokens") or {},
        bg_hex=sl.get("bg_hex") or "FFFFFF",
        polarity=sl.get("polarity") or "light",
    )
    for el in dom_data["text"]:
        col = resolve_color_hex(el.pop("css_color"), {}, sl["bg_hex"])
        op = float(el.pop("opacity", 1.0))
        el["color"] = blend_hex6(col, sl["bg_hex"], op)
        if el.get("runs"):
            for r_it in el["runs"]:
                if r_it.get("br"):
                    continue
                rc = resolve_color_hex(r_it.pop("css_color", None), {}, sl["bg_hex"])
                rop = float(r_it.pop("opacity", 1.0))
                r_it["color"] = blend_hex6(rc, sl["bg_hex"], rop) or el["color"]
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
                    _apply_dom_svg_current_color(el, resolve_color_hex(css_col, {}, sl["bg_hex"]), sl["bg_hex"])
    dom_images = [dict(im) for im in (dom_data.get("images") or [])]
    text, title_count = dom_data["text"], dom_data["titleCount"]
    base_artwork = [el for el in artwork if not el.get("is_overlay")]
    overlay_artwork = [el for el in artwork if el.get("is_overlay")]
    # Illustrated spreads may put a full-bleed image or type backing under the
    # heading. Keep the title first among text objects, above its artwork.
    if dom_data.get("artBehindTitle"):
        title_count = 0
        base_artwork = dom_images + base_artwork
        dom_images = []
    return (
        text[:title_count] + dom_surfaces + base_artwork + dom_images + overlay_artwork + text[title_count:],
        list(dom_data.get("morphDiagnostics") or []),
        list(dom_data.get("attemptedMorphIds") or []),
    )


_AMBIENT_EXPORT_JS = (
    "((window.__ottoAmbientSilk && window.__ottoAmbientSilk.active) "
    "? (window.__ottoAmbientSilk.exportBackgroundImage "
    "? window.__ottoAmbientSilk.exportBackgroundImage('image/jpeg', 0.90) "
    ": window.__ottoAmbientSilk.exportBackgroundPng()) : null)"
)


def _decode_ambient_image_data_url(raw: Any) -> tuple[bytes, str] | None:
    if not isinstance(raw, str) or ";base64," not in raw:
        return None
    head, payload = raw.split(";base64,", 1)
    head_l = head.strip().lower()
    if head_l == "data:image/jpeg":
        ext, magic = "jpg", b"\xff\xd8\xff"
    elif head_l == "data:image/png":
        ext, magic = "png", b"\x89PNG\r\n\x1a\n"
    else:
        return None
    try:
        blob = base64.b64decode(payload, validate=True)
    except Exception:
        return None
    return (blob, ext) if blob.startswith(magic) else None


def _commit_staged_dom(
    slides_ir: list[dict[str, Any]],
    staged: list[tuple[list[dict[str, Any]], list[dict[str, Any]], list[str], tuple[bytes, str] | None, str]],
) -> None:
    for sl, (elements, morph_diags, attempted_ids, baked_bg, bake_err) in zip(slides_ir, staged):
        sl["elements"] = elements
        sl["_svg_invalid_morphs"] = []
        sl["_morph_diagnostics"] = morph_diags
        sl["_attempted_morph_ids"] = attempted_ids
        if baked_bg:
            sl["_baked_bg_bytes"], sl["_baked_bg_ext"] = baked_bg
        elif bake_err:
            sl["_bake_fallback_reason"] = bake_err


@contextmanager
def _playwright_page(width: int, height: int, *, webgl: bool = False):
    with pw_sync.sync_playwright() as p:
        args = ["--enable-webgl", "--ignore-gpu-blocklist", "--enable-unsafe-swiftshader"] if webgl else None
        browser = ru.launch_chromium(p, headless=True, args=args)
        try:
            context = browser.new_context(viewport={"width": width, "height": height},
                                          device_scale_factor=1, offline=True, reduced_motion="reduce")
            yield context.new_page()
        finally:
            browser.close()


def _pw_goto_slide(page, url, number, *, reload=False, loaded_url=None):
    same_doc = (loaded_url[0] == url) if loaded_url is not None else (page.url.split("?", 1)[0] == url)
    if not reload and same_doc:
        try:
            if page.evaluate(cdp_dom.switch_slide_js(number)) is True:
                return
        except Exception:
            pass  # no usable stage API, navigate to the requested capture frame
    if loaded_url is not None:
        loaded_url[0] = None
    page.goto(f"{url}?slide={number}", wait_until="load", timeout=15000)
    page.wait_for_function(
        f"() => (!document.fonts || document.fonts.status === 'loaded') "
        f"&& Number(document.querySelector('.deck-stage .slide.is-active, #deck-stage .slide.is-active')?.dataset?.slide) === {int(number)}",
        timeout=5000,
    )
    if loaded_url is not None:
        loaded_url[0] = url


@contextmanager
def quick_browser(width=1920, height=1080):
    """One offline browser per quick export batch, including all layout retries."""
    with ExitStack() as stack:
        if HAS_PLAYWRIGHT:
            try:
                page = stack.enter_context(_playwright_page(width, height))
            except Exception:
                pass  # continue to the local Chrome/Edge backend
            else:
                loaded_url = [None]
                yield ("dom-playwright", lambda url, n, **kw: _pw_goto_slide(page, url, n, loaded_url=loaded_url, **kw), page.evaluate)
                return
        if ru.find_browser():
            try:
                session = stack.enter_context(cdp_dom.CdpBrowserSession(width, height, offline=True))
            except (OSError, RuntimeError, ValueError):
                pass
            else:
                yield ("dom-cdp", session.goto_slide, session.evaluate_json)
                return
        yield None


def _try_enrich_with_playwright(
    html_path: Path, slides_ir: list[dict[str, Any]], canvas_w: int, canvas_h: int, *,
    text_grouping: str = "line", bake_ambient_bg: bool = False,
    source_slide_by_frame: dict[int, int] | None = None,
) -> bool:
    if not HAS_PLAYWRIGHT or pw_sync is None:
        return False
    staged: list[tuple[list[dict[str, Any]], list[dict[str, Any]], list[str], tuple[bytes, str] | None, str]] = []
    baked_cache: dict[int, tuple[tuple[bytes, str] | None, str]] = {}
    js_fn = EXTRACT_JS.strip()
    g_arg = json.dumps(text_grouping)
    try:
        file_url = html_path.resolve().as_uri()
        with _playwright_page(canvas_w, canvas_h, webgl=bake_ambient_bg) as page:
            for sl in slides_ir:
                s_idx = int(sl["slide_number"])
                _pw_goto_slide(page, file_url, s_idx, reload=not staged)
                dom_data = page.evaluate(f"({js_fn})({s_idx}, {g_arg})")
                if not isinstance(dom_data, dict):
                    return False
                baked, bake_err = None, ""
                if bake_ambient_bg and sl.get("ambient_slide") == "webgl-silk":
                    src_key = (source_slide_by_frame or {}).get(s_idx, s_idx)
                    if src_key not in baked_cache:
                        raw_url = page.evaluate(_AMBIENT_EXPORT_JS)
                        dec = _decode_ambient_image_data_url(raw_url)
                        baked_cache[src_key] = (dec, "" if dec else ("webgl_capture_empty_or_unavailable" if not raw_url else "invalid_ambient_data_url"))
                    baked, bake_err = baked_cache[src_key]
                els, m_diags, att = _stage_dom_measurement(sl, dom_data)
                staged.append((els, m_diags, att, baked, bake_err))
    except Exception:
        return False
    _commit_staged_dom(slides_ir, staged)
    return True


def _try_enrich_with_cdp(
    html_path: Path, slides_ir: list[dict[str, Any]], canvas_w: int, canvas_h: int, *,
    text_grouping: str = "line", bake_ambient_bg: bool = False,
    source_slide_by_frame: dict[int, int] | None = None, err_out: list[str] | None = None,
) -> bool:
    if not ru.find_browser():
        return False
    staged: list[tuple[list[dict[str, Any]], list[dict[str, Any]], list[str], tuple[bytes, str] | None, str]] = []
    baked_cache: dict[int, tuple[tuple[bytes, str] | None, str]] = {}
    js_fn = EXTRACT_JS.strip()
    g_arg = json.dumps(text_grouping)
    try:
        file_url = html_path.resolve().as_uri()
        with cdp_dom.CdpBrowserSession(canvas_w, canvas_h, offline=True, enable_webgl=bake_ambient_bg) as sess:
            for sl in slides_ir:
                s_idx = int(sl["slide_number"])
                sess.goto_slide(file_url, s_idx)
                dom_data = sess.evaluate_json(f"({js_fn})({s_idx}, {g_arg})")
                if not isinstance(dom_data, dict):
                    if err_out is not None:
                        err_out.append(f"CDP returned empty DOM measurement on slide {s_idx}")
                    return False
                baked, bake_err = None, ""
                if bake_ambient_bg and sl.get("ambient_slide") == "webgl-silk":
                    src_key = (source_slide_by_frame or {}).get(s_idx, s_idx)
                    if src_key not in baked_cache:
                        raw_url = sess.evaluate_json(_AMBIENT_EXPORT_JS)
                        dec = _decode_ambient_image_data_url(raw_url)
                        baked_cache[src_key] = (dec, "" if dec else ("webgl_capture_empty_or_unavailable" if not raw_url else "invalid_ambient_data_url"))
                    baked, bake_err = baked_cache[src_key]
                els, m_diags, att = _stage_dom_measurement(sl, dom_data)
                staged.append((els, m_diags, att, baked, bake_err))
    except Exception as exc:
        if err_out is not None:
            err_out.append(str(exc))
        return False
    _commit_staged_dom(slides_ir, staged)
    return True


@contextmanager
def _dom_source(html_path: Path, expanded_html: str | None) -> Iterator[Path]:
    """Keep temporary expanded frames beside the source so relative URLs still resolve."""
    temporary = None
    try:
        if expanded_html is None:
            yield html_path
        else:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", prefix=".otto-steps-",
                                             suffix=".html", dir=html_path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(expanded_html)
            yield temporary
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def measure_source_dom(
    html_path: Path, slides: list[dict[str, Any]], width: int, height: int, *,
    modes: tuple[str, ...], text_grouping: str, expanded_html: str | None = None,
    bake_ambient_bg: bool = False, source_slide_by_frame: dict[int, int] | None = None,
) -> tuple[str | None, str | None]:
    """Apply the first successful DOM measurement, in the caller's allowed engine order."""
    if not modes:
        return None, "browser startup unavailable (run doctor.py --smoke)"
    errors: list[str] = []
    try:
        with _dom_source(html_path, expanded_html) as target:
            for mode in modes:
                if mode == "dom-playwright" and _try_enrich_with_playwright(
                    target, slides, width, height, text_grouping=text_grouping,
                    bake_ambient_bg=bake_ambient_bg, source_slide_by_frame=source_slide_by_frame,
                ):
                    return mode, None
                if mode == "dom-cdp" and _try_enrich_with_cdp(
                    target, slides, width, height, text_grouping=text_grouping,
                    bake_ambient_bg=bake_ambient_bg, source_slide_by_frame=source_slide_by_frame, err_out=errors,
                ):
                    return mode, None
    except OSError as exc:
        return None, f"unable to stage temporary step-expanded HTML in {html_path.parent} ({exc})"
    return None, errors[-1] if errors else f"DOM measurement unavailable for {', '.join(modes)}"


def _predict_dom_mode(*, no_browser: bool) -> str:
    if no_browser:
        return "static-ooxml"
    has_br = bool(ru.find_browser())
    if HAS_PLAYWRIGHT and has_br:
        return "dom-playwright"
    if has_br:
        return "dom-cdp"
    return "static-ooxml"


def compile_html_to_pptx(
    html_path: Path, out_path: Path, *, ratio: str | None = None, width: int | None = None, height: int | None = None,
    font_style: str | None = None, no_browser: bool = False, expand_click_steps: bool = False, do_audit: bool = True,
    text_grouping: str = "line", bake_ambient_bg: bool = False,
    probe_browser: bool = True, size_preset: str = "standard",
    measured: tuple[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    if text_grouping not in ("line","block","auto") or size_preset not in ("light","standard","creative"):
        raise ValueError("不支持的文本分组或体积预设")
    html_abs = html_path.resolve()
    if not html_abs.is_file():
        raise FileNotFoundError(f"HTML deck not found: {html_abs}")
    raw_html = html_abs.read_text(encoding="utf-8-sig")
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

    warnings: list[str] = list(parser.warnings)
    predicted_mode = _predict_dom_mode(no_browser=no_browser)
    dom_mode = None
    is_step_expanded = bool(step_meta and step_meta.get("expanded_slides_added", 0) > 0)
    if no_browser and bake_ambient_bg:
        warnings.append("bake-ambient-bg-skipped: --no-browser disables live WebGL canvas capture; using static background plates")
    source_slide_by_frame = (
        {int(fp["frame_number"]): int(fp["source_slide"]) for fp in (step_meta.get("frames") or [])}
        if is_step_expanded and step_meta
        else None
    )
    if measured is not None and not no_browser:
        # Quick builds already extracted these exact frames while checking collisions.
        dom_mode, frames = measured
        if dom_mode not in ("dom-cdp", "dom-playwright") or len(frames) != len(parser.slides) or is_step_expanded or bake_ambient_bg:
            raise ValueError("Incompatible browser measurement for this deck")
        _commit_staged_dom(parser.slides, [
            (*_stage_dom_measurement(sl, frame), None, "")
            for sl, frame in zip(parser.slides, frames)
        ])
    elif not no_browser:
        dom_mode, reason = measure_source_dom(
            html_abs, parser.slides, cw, ch, modes=("dom-playwright", "dom-cdp") if probe_browser else (),
            text_grouping=text_grouping, expanded_html=raw_html if is_step_expanded else None,
            bake_ambient_bg=bake_ambient_bg, source_slide_by_frame=source_slide_by_frame,
        )
        if dom_mode is None:
            warnings.append(
                f"degraded-to-static-ooxml: {reason}; exported via static layout estimator "
                "(install Chrome/Chromium or 'playwright' for exact browser line-break geometry, or pass --no-browser when intentional)"
            )

    bake_summary, bake_warnings = summarize_ambient_bake(
        parser.slides, requested=bake_ambient_bg, dom_mode=dom_mode, source_slide_by_frame=source_slide_by_frame,
    )
    any_baked_bg = bake_summary["baked_count"] > 0
    if not no_browser:
        if bake_ambient_bg and bake_summary["eligible_frames"] == 0 and dom_mode is not None:
            warnings.append("bake-ambient-bg-noop: deck has no active WebGL ambient slides; exported with standard slide backgrounds")
        else:
            warnings.extend(bake_warnings)

    mode = dom_mode or "static-ooxml"
    compile_mode = dom_mode or ("static-ooxml" if no_browser else "static-ooxml-fallback")
    export_fidelity: dict[str, Any] = (
        {
            "exact_dom_geometry": True,
            "mode": mode,
            "approximations": [],
        }
        if dom_mode
        else {
            "exact_dom_geometry": False,
            "mode": compile_mode,
            "approximations": [
                "Text wrapping and box heights are estimated from static character metrics without live browser font shaping.",
                "CSS flex/grid alignment, decorative borders, and CSS gradient scrims are approximated or omitted; explicit absolute frames, uncropped foreground picture aspect ratios, and full-bleed slide backgrounds are preserved.",
            ],
        }
    )
    if size_preset=="light":
        for slide in parser.slides:
            for element in slide["elements"]:
                element.pop("light_trail",None)
    pkg = write_ooxml_pptx(
        parser.slides, out_path, title=parser.doc_title, canvas_w=cw, canvas_h=ch,
        assets_root=html_abs.parent, tokens=tokens, font_style=eff_font_style,
        compile_mode=compile_mode, step_expanded=is_step_expanded, do_audit=do_audit,
        dom_text_grouping=text_grouping if dom_mode else None,
        ambient_bg_baked=any_baked_bg,size_preset=size_preset,
    )
    res: dict[str, Any] = {
        "ok": pkg["audit"]["ok"] if "audit" in pkg else True,
        "mode": mode, "predicted_mode": predicted_mode, "actual_mode": mode,
        "export_fidelity": export_fidelity,
        "text_grouping": text_grouping, "font_style": eff_font_style, "ambient_bg_baked": any_baked_bg,
        "ambient_bake_summary": bake_summary, "html": str(html_abs), "warnings": warnings, **pkg,
    }
    res["size_preset"]=size_preset
    if out_path.is_file() and out_path.stat().st_size>10_000_000:
        res["warnings"].append(f"PPTX 为 {out_path.stat().st_size/1e6:.2f} MB，转发时建议使用 light 静态底图预设。")
    if step_meta is not None:
        res["step_expansion"] = step_meta
    return res


def build_pptx_from_manifest(
    manifest_path: Path, out_path: Path, *, assets_dir: Path | None = None, ratio: str | None = None, do_audit: bool = True,
) -> dict[str, Any]:
    m_abs = manifest_path.resolve()
    data = ru.load_json_file(m_abs, label="Manifest")
    if not isinstance(data, dict):
        raise ValueError(f"Manifest must be a JSON object: {m_abs}")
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
        tokens={}, font_style=eff_font_style, compile_mode="manifest", do_audit=do_audit,
    )
    return {
        "ok": pkg["audit"]["ok"] if "audit" in pkg else True,
        "mode": "manifest", "predicted_mode": "manifest", "actual_mode": "manifest",
        "font_style": eff_font_style, "manifest": str(m_abs), "warnings": [], **pkg,
    }


def main(argv: list[str] | None = None) -> int:
    ru.configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Compile HTML/SVG deck or manifest JSON into native editable .pptx.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--html", "--input", dest="html", type=Path, help="Input web/index.html")
    group.add_argument("--from-manifest", type=Path, help="Input deck-manifest.json (headless-free)")
    parser.add_argument("--assets-dir", type=Path, default=None, help="Assets root directory for --from-manifest")
    parser.add_argument("--out", type=Path, required=True, help="Output .pptx path")
    parser.add_argument("--ratio", type=str, default=None, help="16:9, 3:4, 9:16, or 1:1")
    parser.add_argument("--width", type=int, default=None)
    parser.add_argument("--height", type=int, default=None)
    parser.add_argument("--no-browser", action="store_true", help="Force pure static HTML/SVG compilation without browser DOM")
    parser.add_argument("--expand-click-steps", action="store_true", help="Expand click-reveal and focus-spotlight steps into progressive PPTX slides")
    parser.add_argument("--bake-ambient-bg", action="store_true", help="When ambient='webgl-silk' is active under browser DOM mode, bake each slide's frozen WebGL canvas frame as its PPTX background")
    parser.add_argument("--size-preset",choices=("standard","light","creative"),default="standard")
    parser.add_argument("--text-grouping", choices=("line", "block", "auto"), default="auto", help="DOM text export grouping: auto selects semantic blocks except precision labels, 'line' (exact wrapped line geometry) or 'block' (reflowable semantic paragraph boxes with inline styled runs)")
    audit_grp = parser.add_mutually_exclusive_group()
    audit_grp.add_argument("--audit", dest="do_audit", action="store_true", default=True, help="Audit generated OOXML package structure and shapes (default)")
    audit_grp.add_argument("--no-audit", dest="do_audit", action="store_false", help="Skip post-write OOXML structure and overlap audit")
    parser.add_argument("--json", action="store_true", help="Emit JSON summary")
    args = parser.parse_args(argv)

    try:
        res = (
            build_pptx_from_manifest(args.from_manifest, args.out, assets_dir=args.assets_dir, ratio=args.ratio, do_audit=args.do_audit)
            if args.from_manifest
            else compile_html_to_pptx(
                args.html, args.out, ratio=args.ratio, width=args.width, height=args.height,
                no_browser=args.no_browser, expand_click_steps=args.expand_click_steps,
                do_audit=args.do_audit, text_grouping=args.text_grouping, size_preset=args.size_preset,
                bake_ambient_bg=args.bake_ambient_bg,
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
