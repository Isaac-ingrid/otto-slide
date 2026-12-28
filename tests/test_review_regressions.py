#!/usr/bin/env python3
"""Regression test suite for code-review Must Fix (1-5), Should Fix (1-6), UX flags, and geometry/CDP/OPC guards."""
from __future__ import annotations

import io
import json
from pathlib import Path
import socket
import struct
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
import zipfile
import zlib

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _cdp_dom as cdp_dom
import _color_oklch as okc
import _layout_guards as lg
import _pptx_ooxml as ooxml
import _pptx_svg_path as svg_path
import deck_shell
import doctor
import extract_pptx_lite
import html_to_pptx
import lint_deck
import verify_contrast
import verify_deck


def _minimal_png(rgb: bytes = b"\x1d\x4e\xd8", w: int = 24, h: int = 16) -> bytes:
    def _chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    idat = zlib.compress(b"".join(b"\x00" + (rgb * w) for _ in range(h)))
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


class TestReviewRegressions(unittest.TestCase):
    def test_mf1_and_sf2_expand_click_steps_parity_filter_and_cloned_id_css_refs(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            (td_path / "photo.png").write_bytes(_minimal_png())
            slides_dir = td_path / "slides"
            slides_dir.mkdir()
            (slides_dir / "s01.html").write_text(
                """<!-- slide: {"slide_number": 1, "include_header": false, "notes": "Slide 1 note"} -->
<style>
#callout { color: #b4232a; font-weight: 800; }
#badge-box { background-image: url(#grad-a); }
</style>
<section class="slide" data-slide="1" id="sec-one">
  <h1>Progressive Step Gate</h1>
  <svg viewBox="0 0 420 140" role="img" aria-labelledby="g-title g-desc">
    <title id="g-title">Gradient Box</title>
    <desc id="g-desc">Local gradient and internal href.</desc>
    <defs><linearGradient id="grad-a"><stop offset="0%" stop-color="#1d4ed8"/></linearGradient></defs>
    <rect id="rect-a" x="20" y="20" width="160" height="80" fill="url(#grad-a)" stroke="#1e293b" stroke-width="2"/>
    <text x="100" y="68" text-anchor="middle" font-size="24" fill="#ffffff">Frame Node</text>
  </svg>
  <div id="badge-box" aria-describedby="callout"><a href="#callout">Jump</a></div>
  <img src="photo.png" alt="Embedded asset" style="width:160px;height:100px"/>
  <p id="callout" data-anim-trigger="click" data-anim-order="1">Reveal Step Copy</p>
</section>
""",
                encoding="utf-8",
            )
            (slides_dir / "s02.html").write_text(
                """<!-- slide: {"slide_number": 2, "include_header": false} -->
<h2>Next Summary Slide</h2>
<table><tr><th>Stage</th><th>Status</th></tr><tr><td>Verify</td><td>Green</td></tr></table>
""",
                encoding="utf-8",
            )
            deck_html = td_path / "deck.html"
            theme_file = td_path / "theme.json"
            theme_file.write_text(json.dumps(verify_contrast.resolve_slide_theme("corporate", "paired")), encoding="utf-8")
            deck_shell.assemble_from_slides_dir(slides_dir, deck_html, theme_path=theme_file)

            # Expanded HTML must preserve all local ID/CSS/url(#...) contracts without duplicate IDs
            raw_html = deck_html.read_text(encoding="utf-8")
            expanded_html, step_meta = html_to_pptx.expand_html_click_steps(raw_html)
            self.assertEqual(step_meta["slide_map"], {"1": [1, 2], "2": [3]})
            self.assertIn('.slide[data-slide="1"] #callout', expanded_html)
            self.assertIn('.slide[data-slide="2"] #callout-step1', expanded_html)
            self.assertIn("url(#grad-a-step1)", expanded_html)
            self.assertIn('href="#callout-step1"', expanded_html)
            self.assertIn('aria-describedby="callout-step1"', expanded_html)
            self.assertIn('id="sec-one-step1"', expanded_html)
            exp_file = td_path / "expanded-check.html"
            exp_file.write_text(expanded_html, encoding="utf-8")
            exp_lint = lint_deck.lint_deck_file(exp_file, offline=True, strict_svg=True)
            self.assertEqual(exp_lint["status"], "OK", exp_lint["errors"])

            # Compile & verify in static mode + forced CDP mode (when local browser exists)
            modes_to_run: list[tuple[str, bool, bool]] = [("static", True, False)]
            if html_to_pptx.ru.find_browser():
                modes_to_run.append(("cdp", False, True))
            for label, no_br, force_cdp in modes_to_run:
                out_pptx = td_path / f"progressive-{label}.pptx"
                ctx_mgr = mock.patch.object(html_to_pptx, "HAS_PLAYWRIGHT", False) if force_cdp else contextlib_null()
                with ctx_mgr:
                    c_res = html_to_pptx.compile_html_to_pptx(
                        deck_html, out_pptx, no_browser=no_br, expand_click_steps=True, do_audit=True
                    )
                self.assertTrue(c_res["ok"], c_res)
                if force_cdp:
                    self.assertEqual(c_res["actual_mode"], "dom-cdp")
                    # Verify #callout-step1 matched its scoped #b4232a CSS rule in live browser DOM!
                    with zipfile.ZipFile(out_pptx, "r") as zf:
                        s2_raw = zf.read("ppt/slides/slide2.xml").decode("utf-8")
                    self.assertIn("B4232A", s2_raw.upper())

                v_all = verify_deck.verify_deliverables(deck_html, pptx_path=out_pptx, skip_render=True)
                self.assertTrue(v_all["verification_ok"], v_all["issues"])
                self.assertEqual(v_all["pptx_slide_count"], 3)

                # Source-slide filter --slides 1 checks frames [1, 2]; --slides 2 checks frame [3]
                v_s1 = verify_deck.verify_deliverables(deck_html, pptx_path=out_pptx, slides_filter={1}, skip_render=True)
                self.assertTrue(v_s1["verification_ok"], v_s1["issues"])
                self.assertEqual(v_s1["pptx_text_parity"]["checked_slides"], [1, 2])
                v_s2 = verify_deck.verify_deliverables(deck_html, pptx_path=out_pptx, slides_filter={2}, skip_render=True)
                self.assertTrue(v_s2["verification_ok"], v_s2["issues"])
                self.assertEqual(v_s2["pptx_text_parity"]["checked_slides"], [3])

            # Negative control: corrupt frame 2 Reveal text and add illegal transition on follow-up frame
            bad_step_pptx = td_path / "bad-step.pptx"
            with zipfile.ZipFile(td_path / "progressive-static.pptx", "r") as zin, zipfile.ZipFile(bad_step_pptx, "w") as zout:
                for info in zin.infolist():
                    data = zin.read(info.filename)
                    if info.filename == "ppt/slides/slide2.xml":
                        txt = data.decode("utf-8").replace("Reveal Step Copy", "Wrong Copy")
                        txt = txt.replace("</p:sld>", '<p:transition spd="med"><p:fade/></p:transition></p:sld>')
                        data = txt.encode("utf-8")
                    zout.writestr(info, data)
            v_bad = verify_deck.verify_deliverables(deck_html, pptx_path=bad_step_pptx, skip_render=True)
            self.assertFalse(v_bad["verification_ok"])
            self.assertTrue(any("pptx-missing-text" in i and "source slide 1 frame 2/2" in i for i in v_bad["issues"]), v_bad["issues"])
            self.assertTrue(any("followup step frame must not carry a slide transition" in i for i in v_bad["issues"]), v_bad["issues"])

            # Verify stage.html.tmpl overview isolateCloneIds preserves internal SVG/ARIA refs without duplicate IDs
            if html_to_pptx.ru.find_browser():
                with cdp_dom.CdpBrowserSession(1920, 1080) as sess:
                    assert sess.ws is not None
                    sess.ws.call("Page.navigate", {"url": deck_html.resolve().as_uri()})
                    ov_check = sess.evaluate_json(
                        """new Promise(resolve => {
                          const wait = () => {
                            if (document.readyState !== 'complete' || !document.getElementById('deck-grid-btn')) return setTimeout(wait, 30);
                            document.getElementById('deck-grid-btn').click();
                            const ids = Array.from(document.querySelectorAll('[id]')).map(n => n.id);
                            const dupes = ids.filter((id, i) => ids.indexOf(id) !== i);
                            const thumbSvg = document.querySelector('.deck-overview-thumb svg[role="img"]');
                            const thumbRect = document.querySelector('.deck-overview-thumb rect[id^="rect-a-ov"]');
                            resolve({
                              dupes,
                              labelledBy: thumbSvg ? thumbSvg.getAttribute('aria-labelledby') : '',
                              rectFill: thumbRect ? thumbRect.getAttribute('fill') : ''
                            });
                          };
                          wait();
                        })"""
                    )
                    self.assertEqual(ov_check["dupes"], [])
                    self.assertIn("g-title-ov1", ov_check["labelledBy"])
                    self.assertEqual(ov_check["rectFill"], "url(#grad-a-ov1)")

    def test_mf2_embedded_image_verification_without_out_dir_and_broken_rel_negative_control(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            (td_path / "photo.png").write_bytes(_minimal_png(b"\x20\x90\x50"))
            (td_path / "plate.png").write_bytes(_minimal_png(b"\xf0\xf4\xf8"))
            deck_html = td_path / "img-deck.html"
            out_pptx = td_path / "img-deck.pptx"
            deck_shell.compose_deck_file(
                [{"slide_number": 1, "bg_image": "plate.png", "html": '<h1>Media Deck</h1><img src="photo.png" alt="product"/>'}],
                deck_html,
                theme=verify_contrast.resolve_slide_theme("corporate", "paired"),
            )
            c_res = html_to_pptx.compile_html_to_pptx(deck_html, out_pptx, no_browser=True, do_audit=True)
            self.assertTrue(c_res["ok"], c_res)

            # Positive control: verify_deliverables (calls extract_pptx_package without out_dir) passes cleanly
            v_ok = verify_deck.verify_deliverables(deck_html, pptx_path=out_pptx, skip_render=True)
            self.assertTrue(v_ok["verification_ok"], v_ok["issues"])

            # Negative control 1: drop embedded media binary from ZIP
            missing_part_pptx = td_path / "missing-media.pptx"
            with zipfile.ZipFile(out_pptx, "r") as zin, zipfile.ZipFile(missing_part_pptx, "w") as zout:
                for info in zin.infolist():
                    if not info.filename.startswith("ppt/media/"):
                        zout.writestr(info, zin.read(info.filename))
            ext_bad = extract_pptx_lite.extract_pptx_package(missing_part_pptx)
            self.assertFalse(ext_bad["ok"])
            self.assertGreaterEqual(len(ext_bad["broken_images"]), 1)
            v_missing = verify_deck.verify_deliverables(deck_html, pptx_path=missing_part_pptx, skip_render=True)
            self.assertFalse(v_missing["verification_ok"])
            self.assertTrue(any("pptx-broken-image" in i for i in v_missing["issues"]), v_missing["issues"])
            self.assertTrue(any("pptx-missing-image" in i for i in v_missing["issues"]), v_missing["issues"])

            # Negative control 2: corrupt r:embed relationship ID in slide1.xml
            bad_rel_pptx = td_path / "bad-rel.pptx"
            with zipfile.ZipFile(out_pptx, "r") as zin, zipfile.ZipFile(bad_rel_pptx, "w") as zout:
                for info in zin.infolist():
                    raw = zin.read(info.filename)
                    if info.filename == "ppt/slides/slide1.xml":
                        raw = raw.replace(b"rIdMedia2", b"rIdBroken99")
                    zout.writestr(info, raw)
            v_bad_rel = verify_deck.verify_deliverables(deck_html, pptx_path=bad_rel_pptx, skip_render=True)
            self.assertFalse(v_bad_rel["verification_ok"])
            self.assertTrue(any("missing_relationship" in i for i in v_bad_rel["issues"]), v_bad_rel["issues"])

    def test_mf3_illegal_xml_control_chars_line_breaks_atomic_write_and_single_parse_audit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            manifest_p = td_path / "ctrl-manifest.json"
            manifest_p.write_text(
                json.dumps({
                    "title": "Control\x00Title\u000bCheck",
                    "slides": [{
                        "title": "Heading\u000bLineTwo\x07",
                        "texts": ["before\u000bafter\x00clean\nSecond Paragraph"],
                        "tables": [[["Col\x01A", "Val\u000bB"]]],
                        "notes": "Note line 1\u000bNote line 2\x08",
                    }],
                }),
                encoding="utf-8",
            )
            out_pptx = td_path / "ctrl.pptx"
            res = html_to_pptx.build_pptx_from_manifest(manifest_p, out_pptx, do_audit=True)
            self.assertTrue(res["ok"], res)
            with zipfile.ZipFile(out_pptx, "r") as zf:
                s1_xml = zf.read("ppt/slides/slide1.xml").decode("utf-8")
            self.assertIn("<a:br>", s1_xml)
            ET.fromstring(s1_xml)
            ext = extract_pptx_lite.extract_pptx_package(out_pptx)
            self.assertIn("before afterclean", " ".join(ext["slides"][0]["texts"]))
            self.assertIn("Second Paragraph", " ".join(ext["slides"][0]["texts"]))

            # Atomic target protection: existing good PPTX is untouched if pre-write XML validation rejects output
            sentinel_bytes = out_pptx.read_bytes()
            with mock.patch.object(ooxml.ET, "fromstring", side_effect=ET.ParseError("synthetic malformed XML")):
                with self.assertRaises(ValueError):
                    html_to_pptx.build_pptx_from_manifest(manifest_p, out_pptx, do_audit=True)
            self.assertEqual(out_pptx.read_bytes(), sentinel_bytes)

            # Audit never double-parses or raises ParseError traceback on externally corrupted slide XML
            corrupt_pptx = td_path / "corrupt-xml.pptx"
            with zipfile.ZipFile(out_pptx, "r") as zin, zipfile.ZipFile(corrupt_pptx, "w") as zout:
                for info in zin.infolist():
                    raw = zin.read(info.filename)
                    if info.filename == "ppt/slides/slide1.xml":
                        raw = b"<p:sld>\x0b<unclosed></p:sld>"
                    zout.writestr(info, raw)
            audit_bad = ooxml.audit_compiled_pptx(
                corrupt_pptx, expected_slides=1, expected_w_emu=1920 * 6350, expected_h_emu=1080 * 6350
            )
            self.assertFalse(audit_bad["ok"])
            self.assertTrue(any("Malformed XML in ppt/slides/slide1.xml" in i for i in audit_bad["issues"]), audit_bad["issues"])

    def test_mf4_svg_path_tokenizer_progress_invariant_and_diagnostics(self) -> None:
        for bad_d in ("M0 0Z?", "?", "M 10", "M0 0 A 10 10 0 2 1 20 20", "M0 0 L 10 @"):
            t0 = time.monotonic()
            toks, err = svg_path.tokenize_svg_path_checked(bad_d)
            self.assertLess(time.monotonic() - t0, 0.2, f"stalled on {bad_d!r}")
            self.assertIsNotNone(err, f"expected diagnostic for {bad_d!r}, got {toks}")

        with tempfile.TemporaryDirectory() as td:
            bad_html = Path(td) / "bad-path.html"
            deck_shell.compose_deck_file(
                [{
                    "slide_number": 1,
                    "html": (
                        '<h1>Path Typo</h1>'
                        '<svg viewBox="0 0 200 100" role="img" aria-labelledby="pt pd">'
                        '<title id="pt">Typo</title><desc id="pd">Trailing Z? typo.</desc>'
                        '<path d="M0 0 L100 50 Z?" fill="none" stroke="#1d4ed8" stroke-width="2"/></svg>'
                    ),
                }],
                bad_html,
                theme=verify_contrast.resolve_slide_theme("corporate", "paired"),
            )
            l_rep = lint_deck.lint_deck_file(bad_html, offline=True, strict_svg=True)
            self.assertEqual(l_rep["status"], "FAIL")
            self.assertTrue(any("malformed SVG <path> d attribute" in e for e in l_rep["errors"]), l_rep["errors"])
            out_pptx = Path(td) / "typo.pptx"
            c_rep = html_to_pptx.compile_html_to_pptx(bad_html, out_pptx, no_browser=True, do_audit=True)
            self.assertTrue(c_rep["ok"])
            self.assertTrue(any("malformed SVG <path> d attribute" in w for w in c_rep["warnings"]), c_rep["warnings"])

    def test_mf5_offline_css_url_import_and_skip_render_on_lint_failure(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            bad_offline = td_path / "offline-leak.html"
            deck_shell.compose_deck_file(
                [{
                    "slide_number": 1,
                    "css": '@import "https://example.invalid/fonts.css"; .hero { background-image: url("https://example.invalid/cover.png"); }',
                    "html": '<div class="hero" style="background:url(//example.invalid/inline.png)"><h1>Offline Check</h1></div>',
                }],
                bad_offline,
                theme=verify_contrast.resolve_slide_theme("corporate", "paired"),
            )
            l_rep = lint_deck.lint_deck_file(bad_offline, offline=True, strict_svg=True)
            self.assertEqual(l_rep["status"], "FAIL")
            self.assertGreaterEqual(len([e for e in l_rep["errors"] if "offline mode forbids" in e]), 3, l_rep["errors"])

            # verify_deliverables must skip rendering rejected HTML and never invoke CDP/Playwright
            with mock.patch.object(cdp_dom, "CdpBrowserSession", side_effect=AssertionError("must not launch browser on lint failure")):
                v_rep = verify_deck.verify_deliverables(
                    bad_offline, out_dir=td_path / "verify", skip_pptx=True, skip_render=False, offline=True
                )
            self.assertFalse(v_rep["verification_ok"])
            self.assertEqual(v_rep["tier_status"]["browser_screenshots"]["status"], "skipped")
            self.assertEqual(v_rep["tier_status"]["browser_screenshots"]["reason"], "html_lint_failed")

    def test_sf1_svg_ir_default_fill_rotated_rect_polyline_nostroke_path_and_local_currentcolor(self) -> None:
        base_ctx = {"mat": svg_path.sg.IDENTITY_2D, "fill": None, "stroke": None, "sw": 0.0, "color_hex": "1D4ED8", "inherits_root_color": True, "opacity": 1.0}
        # 1. Default black fill on <circle> without fill attribute
        circ = svg_path.build_svg_primitive("circle", {"cx": "40", "cy": "40", "r": "20"}, {}, base_ctx, {}, "FFFFFF")
        self.assertIsNotNone(circ)
        self.assertEqual(circ["fill"], "000000")  # type: ignore[index]

        # 2. Rotated <rect> becomes non-AABB equivalent <path>
        rot_rect = svg_path.build_svg_primitive(
            "rect", {"x": "20", "y": "20", "width": "100", "height": "40", "transform": "rotate(45 70 40)", "fill": "#1d4ed8"},
            {}, base_ctx, {}, "FFFFFF",
        )
        self.assertIsNotNone(rot_rect)
        self.assertEqual(rot_rect["p"], "path")  # type: ignore[index]

        # 3. <polyline> emits stroked path primitive
        poly = svg_path.build_svg_primitive(
            "polyline", {"points": "10,10 50,40 90,10", "fill": "none", "stroke": "#0b7256", "stroke-width": "3"},
            {}, base_ctx, {}, "FFFFFF",
        )
        self.assertIsNotNone(poly)
        self.assertEqual(poly["p"], "path")  # type: ignore[index]
        self.assertEqual(poly["stroke"], "0B7256")  # type: ignore[index]

        # 4. fill="none" straight <path> with no stroke emits None (no phantom visible stroke)
        invisible = svg_path.build_svg_primitive("path", {"d": "M 10 10 L 90 10", "fill": "none"}, {}, base_ctx, {}, "FFFFFF")
        self.assertIsNone(invisible)

        # 5. Nested color override + opacity currentColor is not clobbered by root SVG color in DOM enrichment
        with tempfile.TemporaryDirectory() as td:
            html_p = Path(td) / "cc.html"
            pptx_p = Path(td) / "cc.pptx"
            deck_shell.compose_deck_file(
                [{
                    "slide_number": 1,
                    "bg": "#FFFFFF",
                    "html": (
                        '<h1>SVG Local Color</h1>'
                        '<svg viewBox="0 0 300 120" role="img" aria-labelledby="ct cd" style="color:#1d4ed8">'
                        '<title id="ct">Color</title><desc id="cd">Nested currentColor.</desc>'
                        '<path d="M 10 30 L 120 30" stroke="currentColor" stroke-width="4" opacity="0.5" fill="none"/>'
                        '<g style="color:#ff0000"><rect x="150" y="20" width="80" height="60" fill="currentColor" opacity="0.5"/></g>'
                        '</svg>'
                    ),
                }],
                html_p,
                theme={"bg": "#FFFFFF", "ink": "#1E293B", "accent": "#1D4ED8"},
            )
            c_res = html_to_pptx.compile_html_to_pptx(html_p, pptx_p, no_browser=False, do_audit=True)
            self.assertTrue(c_res["ok"], c_res)
            with zipfile.ZipFile(pptx_p, "r") as zf:
                s1_xml = zf.read("ppt/slides/slide1.xml").decode("utf-8").upper()
            # Nested red #FF0000 at 0.5 over #FFFFFF => #FF8080; root #1D4ED8 at 0.5 over #FFFFFF => #8EA6EC
            self.assertIn("FF8080", s1_xml)
            self.assertIn("8EA6EC", s1_xml)

    def test_sf3_utf8_bom_missing_explicit_theme_and_unquoted_bogus_fragment_section(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            slides_dir = td_path / "slides"
            slides_dir.mkdir()
            (slides_dir / "s01.html").write_bytes(
                "\ufeff<section class=slide data-slide=1><h1>BOM & Unquoted Section</h1></section>".encode("utf-8")
            )
            bom_theme = td_path / "bom-theme.json"
            bom_theme.write_bytes(("\ufeff" + json.dumps({"bg": "#FFFFFF", "ink": "#1E293B", "accent": "#1D4ED8"})).encode("utf-8"))
            out_html = td_path / "out.html"

            rc_ok = deck_shell.main(["--slides-dir", str(slides_dir), "--theme", str(bom_theme), "--out", str(out_html), "--json"])
            self.assertEqual(rc_ok, 0)
            assembled = out_html.read_text(encoding="utf-8")
            self.assertEqual(assembled.count("<section "), 1, "outer unquoted <section class=slide> must be unwrapped")

            # Explicit nonexistent --theme must fail with exit code 2
            err_buf = io.StringIO()
            with mock.patch("sys.stderr", err_buf):
                rc_missing = deck_shell.main([
                    "--slides-dir", str(slides_dir), "--theme", str(td_path / "does-not-exist.json"), "--out", str(out_html)
                ])
            self.assertEqual(rc_missing, 2)
            self.assertIn("Theme JSON not found", err_buf.getvalue())

            # Unquoted bogus data-slide must fail before assembly naming file and field
            (slides_dir / "s02.html").write_text("<section class=slide data-slide=bogus><h2>Bad</h2></section>", encoding="utf-8")
            err_buf2 = io.StringIO()
            with mock.patch("sys.stderr", err_buf2):
                rc_bogus = deck_shell.main(["--slides-dir", str(slides_dir), "--out", str(out_html)])
            self.assertEqual(rc_bogus, 2)
            self.assertIn("s02.html", err_buf2.getvalue())
            self.assertIn("data-slide", err_buf2.getvalue())

    def test_sf4_rgba_skinless_theme_and_mid_gray_bidirectional_oklch_calibration(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_html = Path(td) / "rgba-theme.html"
            res = deck_shell.compose_deck_file(
                [{"slide_number": 1, "html": "<h1>RGBA Ink Theme</h1>"}, {"slide_number": 2, "variant": "inverse", "html": "<h2>Inverse</h2>"}],
                out_html,
                theme={"bg": "#fff", "ink": "rgba(0, 0, 0, 0.9)", "accent": "hsl(220, 80%, 45%)"},
            )
            self.assertTrue(res["ok"])

        cal_hex, cal_ratio, changed = okc.calibrate_brand_accent_oklch("#888", "#808080", "#888")
        self.assertTrue(changed)
        self.assertGreaterEqual(cal_ratio, 4.5, f"expected dark-side solution >= 4.5:1 on #808080, got {cal_hex} ({cal_ratio}:1)")

        unmet = okc.calibrate_brand_accent_oklch_details("#888", "#808080", "#888", min_ratio=9.0)
        self.assertFalse(unmet["satisfied"])
        with self.assertRaises(ValueError):
            okc.calibrate_brand_accent_oklch("#888", "#808080", "#888", min_ratio=9.0, strict=True)

    def test_sf5_and_sf6_cdp_limits_cleanup_and_opc_extraction_budgets(self) -> None:
        # 1. _MiniWebSocket enforces command deadline under endless browser events and caps frame length
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(2)
        port = srv.getsockname()[1]

        def _fake_cdp_server(mode: str) -> None:
            conn, _ = srv.accept()
            with conn:
                _ = conn.recv(4096)
                conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n")
                _ = conn.recv(4096)
                if mode == "spam_events":
                    ev = b'{"method":"Runtime.consoleAPICalled","params":{}}'
                    frame = bytes([0x81, len(ev)]) + ev
                    end_t = time.monotonic() + 1.2
                    while time.monotonic() < end_t:
                        try:
                            conn.sendall(frame)
                            time.sleep(0.03)
                        except OSError:
                            break
                elif mode == "oversize":
                    conn.sendall(bytes([0x81, 127]) + struct.pack(">Q", 64 * 1024 * 1024))

        t_spam = threading.Thread(target=_fake_cdp_server, args=("spam_events",), daemon=True)
        t_spam.start()
        ws = cdp_dom._MiniWebSocket(f"ws://127.0.0.1:{port}/devtools/page/1", timeout=2.0)
        try:
            with self.assertRaises(TimeoutError):
                ws.call("Page.enable", timeout=0.35)
        finally:
            ws.close()

        t_big = threading.Thread(target=_fake_cdp_server, args=("oversize",), daemon=True)
        t_big.start()
        ws2 = cdp_dom._MiniWebSocket(f"ws://127.0.0.1:{port}/devtools/page/2", timeout=2.0, max_message_bytes=8192)
        try:
            with self.assertRaises(ValueError):
                ws2.call("Page.enable", timeout=1.0)
        finally:
            ws2.close()
            srv.close()

        # 2. CdpBrowserSession.__enter__ cleans up when KeyboardInterrupt hits during startup
        sess = cdp_dom.CdpBrowserSession(1280, 720, executable_path="fake-chrome")
        with mock.patch.object(sess, "_start_once", side_effect=KeyboardInterrupt()), mock.patch.object(sess, "_cleanup") as m_clean:
            with self.assertRaises(KeyboardInterrupt):
                sess.__enter__()
            m_clean.assert_called_once()

        # 3. goto_slide raises TimeoutError when slide readiness never converges
        sess_nav = cdp_dom.CdpBrowserSession(1280, 720, nav_timeout=0.2)
        fake_ws = mock.MagicMock()
        fake_ws.call.return_value = {"result": {"value": False}}
        sess_nav.ws = fake_ws
        with self.assertRaises(TimeoutError):
            sess_nav.goto_slide("file:///deck.html", 2)

        # 4. OPC extraction budgets & DTD/ENTITY rejection
        with tempfile.TemporaryDirectory() as td:
            dtd_pptx = Path(td) / "dtd.pptx"
            with zipfile.ZipFile(dtd_pptx, "w") as zf:
                zf.writestr("ppt/presentation.xml", '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe "bar">]><p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"/>')
            with self.assertRaises(ValueError):
                extract_pptx_lite.extract_pptx_package(dtd_pptx)

            big_pptx = Path(td) / "big.pptx"
            with zipfile.ZipFile(big_pptx, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("ppt/presentation.xml", '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:sldSz cx="12192000" cy="6858000"/></p:presentation>')
                zf.writestr("ppt/slides/slide1.xml", '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">' + (" " * 4096) + "</p:sld>")
            with self.assertRaises(ValueError):
                extract_pptx_lite.extract_pptx_package(big_pptx, max_xml_part_bytes=1024)

    def test_section4_diagonal_svg_line_inherited_stroke_ooxml_out_of_canvas_and_cli_flags(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            theme = verify_contrast.resolve_slide_theme("corporate", "paired")

            # 1. Diagonal line with inherited <g stroke="..."> crossing text fails; non-crossing diagonal passes
            diag_bad = td_path / "diag-bad.html"
            deck_shell.compose_deck_file(
                [{
                    "slide_number": 1,
                    "html": (
                        '<svg viewBox="0 0 500 220" role="img" aria-labelledby="dt dd">'
                        '<title id="dt">Diagonal Collision</title><desc id="dd">Inherited stroke diagonal crossing text.</desc>'
                        '<g stroke="#1e293b" stroke-width="2"><line x1="60" y1="40" x2="360" y2="150"/></g>'
                        '<text x="210" y="102" text-anchor="middle" font-size="28" font-weight="700">Diagonal Label</text></svg>'
                    ),
                }],
                diag_bad,
                theme=theme,
            )
            rep_bad = lint_deck.lint_deck_file(diag_bad, offline=True, strict_svg=True)
            self.assertEqual(rep_bad["status"], "FAIL")
            self.assertTrue(any("crosses diagonal line" in e for e in rep_bad["errors"]), rep_bad["errors"])

            diag_good = td_path / "diag-good.html"
            deck_shell.compose_deck_file(
                [{
                    "slide_number": 1,
                    "html": (
                        '<svg viewBox="0 0 500 220" role="img" aria-labelledby="gt gd">'
                        '<title id="gt">Clean Diagonal</title><desc id="gd">Separated label above diagonal trend.</desc>'
                        '<g stroke="#1e293b" stroke-width="2"><line x1="60" y1="180" x2="420" y2="90"/></g>'
                        '<text x="160" y="56" text-anchor="middle" font-size="26" font-weight="700">Clean Trend</text></svg>'
                    ),
                }],
                diag_good,
                theme=theme,
            )
            self.assertEqual(lint_deck.lint_deck_file(diag_good, offline=True, strict_svg=True)["status"], "OK")

            # 2. OOXML single-object out-of-canvas detection
            ns = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main", "a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
            oob_xml = ET.fromstring(
                f"""<p:sld xmlns:a="{ns['a']}" xmlns:p="{ns['p']}"><p:cSld><p:spTree>
                <p:sp><p:nvSpPr><p:cNvPr id="2" name="OffscreenBox"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>
                <p:spPr><a:xfrm><a:off x="{1880 * 6350}" y="{200 * 6350}"/><a:ext cx="{400 * 6350}" cy="{80 * 6350}"/></a:xfrm></p:spPr>
                <p:txBody><a:bodyPr wrap="none"/><a:p><a:r><a:rPr sz="2000"/><a:t>Clipped Right Copy</a:t></a:r></a:p></p:txBody></p:sp>
                </p:spTree></p:cSld></p:sld>"""
            )
            oob_issues = lg.audit_ooxml_slide_overlaps(oob_xml, 1, ns, canvas_w_px=1920.0, canvas_h_px=1080.0)
            self.assertTrue(any("pptx-out-of-canvas" in i for i in oob_issues), oob_issues)

            # 3. --no-audit CLI flag and doctor deliverable_routes
            doc_rep = doctor.collect_environment_report()
            self.assertIn("deliverable_routes", doc_rep)
            self.assertIn("predicted_pptx_mode", doc_rep)
            no_audit_pptx = td_path / "no-audit.pptx"
            out_buf = io.StringIO()
            with mock.patch("sys.stdout", out_buf):
                rc = html_to_pptx.main(["--html", str(diag_good), "--no-browser", "--no-audit", "--out", str(no_audit_pptx), "--json"])
            self.assertEqual(rc, 0)
            parsed_cli = json.loads(out_buf.getvalue())
            self.assertNotIn("audit", parsed_cli)
            self.assertEqual(parsed_cli["actual_mode"], "static-ooxml")


class contextlib_null:
    def __enter__(self) -> None:
        return None

    def __exit__(self, *args: object) -> None:
        return None


if __name__ == "__main__":
    unittest.main()
