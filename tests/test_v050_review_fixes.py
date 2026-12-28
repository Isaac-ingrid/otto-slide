#!/usr/bin/env python3
"""Regression tests for v0.5.0 external review findings (Must Fix 1-3, Should Fix 1-4, Nit)."""
from __future__ import annotations

from pathlib import Path
import re
import sys
import tempfile
import time
import unittest
from unittest import mock
import zipfile

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
TESTS_DIR = Path(__file__).resolve().parent
for _p in (str(SCRIPTS_DIR), str(TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import _cdp_dom as cdp_dom
import _color_oklch as okc
import _deck_css as dcss
import _layout_guards as lg
import _runtime_utils as ru
import _visual_styles as vs
import deck_shell as ds
import extract_pptx_lite as epl
import html_to_pptx as h2p
import lint_deck as ld
import verify_contrast as vc
import verify_deck as vd


def _rewrite_zip(src: Path, dst: Path, mutator) -> None:
    with zipfile.ZipFile(src, "r") as zi, zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_DEFLATED) as zo:
        for name in zi.namelist():
            zo.writestr(name, mutator(name, zi.read(name)))


def _rgb_to_hex(css_rgb: str) -> str:
    return okc.normalize_css_color_hex(css_rgb, fallback="#000000")


class V050ReviewFixesTest(unittest.TestCase):
    def test_explicit_white_slide_tokens_author_override_and_css_bg_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            html_out = root / "web" / "index.html"
            slides = [
                {"slide_number": 1, "visual_role": "cover", "html": "<h1>Dark Silk Cover</h1><p>Opening</p>"},
                {"slide_number": 2, "bg": "#FFFFFF", "html": '<h1>Default White Heading</h1><p>Inherited body copy</p><span class="ok">Ready</span>', "css": ".ok { color: var(--status-ok); }"},
                {"slide_number": 3, "bg": "#FFFFFF", "ink": "#1E3A8A", "html": "<h1>Author Custom Blue Ink</h1>"},
                {"slide_number": 4, "html": "<h1>CSS-Only White Slide</h1><p>No bg metadata</p>", "css": ".slide { background: #FFFFFF !important; }"},
            ]
            rep = ds.compose_deck_file(slides, html_out, theme={"visual_style": "aurora-silk", "ambient": "webgl-silk", "motion": "refined"})
            self.assertTrue(any("slide 4: per-slide CSS sets .slide background" in w for w in rep["warnings"]), rep["warnings"])

            lint_rep = ld.lint_deck_file(html_out, offline=True, strict_svg=True)
            self.assertEqual(lint_rep["status"], "OK", lint_rep["errors"])
            self.assertTrue(any("slide 4: per-slide CSS sets .slide background" in w for w in lint_rep["warnings"]))

            raw = html_out.read_text(encoding="utf-8")
            self.assertIn('data-slide="3"', raw)
            self.assertIn("--ink: #1E3A8A", raw)
            # Slide 4 uses CSS .slide background -> automatically excluded from webgl-silk transparency
            s4_tag = re.search(r'<section\b[^>]*\bdata-slide="4"[^>]*>', raw)
            self.assertIsNotNone(s4_tag)
            self.assertNotIn('data-ambient-slide="webgl-silk"', s4_tag.group(0))  # type: ignore[union-attr]

            # Static PPTX export inherits derived dark ink on white slides 2 & 4 and preserves author ink on slide 3
            pptx_static = root / "dist" / "static.pptx"
            comp = h2p.compile_html_to_pptx(html_out, pptx_static, no_browser=True, do_audit=True)
            self.assertTrue(comp["ok"], comp)
            with zipfile.ZipFile(pptx_static, "r") as zf:
                s2_xml = zf.read("ppt/slides/slide2.xml").decode("utf-8")
                s3_xml = zf.read("ppt/slides/slide3.xml").decode("utf-8")
            self.assertNotIn('val="FFFFFF"/></a:solidFill></a:rPr><a:t>Default White Heading', s2_xml)
            self.assertIn('val="1E3A8A"', s3_xml)

            # Negative lint check: tampered white-on-white slide token (hex, rgb(), named, muted, accent, status) must fail lint_deck
            bad_html = root / "web" / "bad-contrast.html"
            bad_html.write_text(
                re.sub(r'(\.slide\[data-slide="2"\]\s*\{[^}]*--ink:\s*)#[0-9a-fA-F]{6}', r"\1#FFFFFF", raw, count=1),
                encoding="utf-8",
            )
            bad_lint = ld.lint_deck_file(bad_html, offline=True)
            self.assertEqual(bad_lint["status"], "FAIL")
            self.assertTrue(any("slide 2: WCAG contrast failure" in e for e in bad_lint["errors"]), bad_lint["errors"])

            # Non-3/6-hex white syntaxes ('white', hsl(), rgb(%), #ffffffff), @media print isolation & CSS background-image
            from test_review_regressions import _minimal_png
            (root / "web2").mkdir(parents=True, exist_ok=True)
            (root / "web2" / "custom.png").write_bytes(_minimal_png())
            html_syntaxes = root / "web2" / "index.html"
            rep_syn = ds.compose_deck_file(
                [
                    {"slide_number": 1, "visual_role": "cover", "html": "<h1>Print Rule Only</h1>", "css": "@media print { .slide { background: #FFFFFF; } }"},
                    {"slide_number": 2, "bg": "white", "html": "<h1>Named White</h1>"},
                    {"slide_number": 3, "bg": "hsl(0, 0%, 100%)", "html": "<h1>HSL White</h1>"},
                    {"slide_number": 4, "bg": "rgb(100%, 100%, 100%)", "html": "<h1>Pct RGB White</h1>"},
                    {"slide_number": 5, "bg": "#ffffffff", "html": "<h1>Hex8 White</h1>"},
                    {"slide_number": 6, "html": "<h1>CSS Bg Image</h1><template><section class=\"slide\" data-slide=\"99\" data-bg=\"#FFFFFF\"></section></template>", "css": ".slide { background-image: url('custom.png'); }"},
                ],
                html_syntaxes,
                theme={"visual_style": "aurora-silk", "ambient": "webgl-silk"},
            )
            # Only slide 6 sets screen .slide background via CSS; slide 1's @media print rule must not warn or strip webgl-silk
            self.assertEqual([w for w in rep_syn["warnings"] if "sets .slide background" in w], [
                "slide 6: per-slide CSS sets .slide background directly; prefer slide metadata 'bg' or 'bg_image' so screen, print, ambient stage, and PPTX stay aligned."
            ])
            raw_syn = html_syntaxes.read_text(encoding="utf-8")
            s1_m = re.search(r'<section\b[^>]*\bdata-slide="1"[^>]*>', raw_syn)
            self.assertIn('data-ambient-slide="webgl-silk"', s1_m.group(0))  # type: ignore[union-attr]
            self.assertIn('data-polarity="dark"', s1_m.group(0))  # type: ignore[union-attr]
            for sn in ("2", "3", "4", "5"):
                sm = re.search(rf'<section\b[^>]*\bdata-slide="{sn}"[^>]*>', raw_syn)
                self.assertIn('data-bg="#FFFFFF"', sm.group(0))  # type: ignore[union-attr]
                self.assertIn('data-polarity="light"', sm.group(0))  # type: ignore[union-attr]
            s6_m = re.search(r'<section\b[^>]*\bdata-slide="6"[^>]*>', raw_syn)
            self.assertNotIn('data-ambient-slide="webgl-silk"', s6_m.group(0))  # type: ignore[union-attr]
            self.assertIn("custom.png", s6_m.group(0))  # type: ignore[union-attr]

            lint_syn = ld.lint_deck_file(html_syntaxes, offline=True)
            self.assertEqual(lint_syn["status"], "OK", lint_syn["errors"])
            pptx_syn = root / "dist" / "syntaxes.pptx"
            comp_syn = h2p.compile_html_to_pptx(html_syntaxes, pptx_syn, no_browser=True, do_audit=True)
            self.assertTrue(comp_syn["ok"], comp_syn)
            self.assertEqual([x["source"] for x in comp_syn["slide_backgrounds"]], ["static_plate", "solid", "solid", "solid", "solid", "user_bg"])
            ver_syn = vd.verify_deliverables(html_syntaxes, pptx_path=pptx_syn, skip_render=True)
            self.assertTrue(ver_syn["verification_ok"], ver_syn["issues"])

            # Non-hex ink / low-contrast ink_muted & accent on white slide must fail lint_deck
            bad_rgb_html = root / "web2" / "bad-rgb.html"
            ds.compose_deck_file(
                [{"slide_number": 1, "bg": "white", "ink": "rgb(255, 255, 255)", "ink_muted": "#FAFAFA", "accent": "#FEF9C3", "html": "<h1>Bad RGB</h1>"}],
                bad_rgb_html,
                theme={"bg": "#05040A", "polarity": "dark"},
            )
            bad_rgb_lint = ld.lint_deck_file(bad_rgb_html, offline=True)
            self.assertEqual(bad_rgb_lint["status"], "FAIL")
            self.assertGreaterEqual(len([e for e in bad_rgb_lint["errors"] if "slide 1: WCAG contrast failure" in e]), 3, bad_rgb_lint["errors"])

    def test_pptx_solid_bg_color_verification_and_bg_map_integrity(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            html_out = root / "web" / "index.html"
            fake_b1 = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32 + b"SLIDE1"
            fake_b2 = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32 + b"SLIDE2"
            slides = [
                {"slide_number": 1, "visual_role": "cover", "html": '<h1>Cover</h1><p data-anim-trigger="click">Step</p>'},
                {"slide_number": 2, "visual_role": "diagram", "html": "<h2>Diagram</h2>"},
                {"slide_number": 3, "bg": "#FFFFFF", "html": "<h2>White Chapter</h2>"},
            ]
            ds.compose_deck_file(slides, html_out, theme={"visual_style": "aurora-silk", "ambient": "webgl-silk"})

            def _fake_cdp(path, slides_ir, cw, ch, *, bake_ambient_bg=False, source_slide_by_frame=None, **kw):
                for sl in slides_ir:
                    if bake_ambient_bg and sl.get("ambient_slide") == "webgl-silk":
                        src_s = (source_slide_by_frame or {}).get(sl["slide_number"], sl["slide_number"])
                        sl["_baked_bg_bytes"] = fake_b1 if src_s == 1 else fake_b2
                        sl["_baked_bg_ext"] = "png"
                return True

            clean_pptx = root / "clean.pptx"
            with mock.patch.object(h2p, "_try_enrich_with_playwright", return_value=False), \
                 mock.patch.object(h2p, "_try_enrich_with_cdp", side_effect=_fake_cdp):
                res = h2p.compile_html_to_pptx(html_out, clean_pptx, expand_click_steps=True, bake_ambient_bg=True)
                self.assertTrue(res["ok"])
                # 4 expanded frames: frames 1,2 (source 1), frame 3 (source 2), frame 4 (source 3 white solid)
                self.assertEqual([x["source"] for x in res["slide_backgrounds"]], ["baked", "baked", "baked", "solid"])
                live_ok = vd.verify_deliverables(html_out, pptx_path=clean_pptx)
                self.assertTrue(live_ok["verification_ok"], live_ok["issues"])

            # 1. Must Fix 2: Flipping solid #FFFFFF -> #000000 on frame 4 fails both skip_render and live replay
            black_bg = root / "black-solid.pptx"
            _rewrite_zip(
                clean_pptx, black_bg,
                lambda n, b: b.replace(b'<a:srgbClr val="FFFFFF"/>', b'<a:srgbClr val="000000"/>', 1) if n == "ppt/slides/slide4.xml" else b,
            )
            rep_black_skip = vd.verify_deliverables(html_out, pptx_path=black_bg, skip_render=True)
            self.assertFalse(rep_black_skip["verification_ok"])
            self.assertTrue(any("pptx-bg-solid-color-mismatch" in i for i in rep_black_skip["issues"]), rep_black_skip["issues"])

            # 2. Must Fix 2b: Unsupported schemeClr / inherited <p:bg> marks media parity skipped + unverified (never passed)
            scheme_bg = root / "scheme-bg.pptx"
            _rewrite_zip(
                clean_pptx, scheme_bg,
                lambda n, b: b.replace(b'<a:srgbClr val="FFFFFF"/>', b'<a:schemeClr val="bg1"/>', 1) if n == "ppt/slides/slide4.xml" else b,
            )
            with mock.patch.object(h2p, "_try_enrich_with_playwright", return_value=False), \
                 mock.patch.object(h2p, "_try_enrich_with_cdp", side_effect=_fake_cdp):
                rep_scheme = vd.verify_deliverables(html_out, pptx_path=scheme_bg)
            self.assertTrue(rep_scheme["verification_ok"], rep_scheme["issues"])
            mp_scheme = rep_scheme["tier_status"]["pptx_media_parity"]
            self.assertEqual(mp_scheme["status"], "skipped")
            self.assertIn("unverified_pptx_bg_fill", mp_scheme["reason"] or "")
            self.assertEqual(mp_scheme["verification_level"], "source_replayed")
            self.assertTrue(mp_scheme["export_record_matched"])
            self.assertTrue(mp_scheme["source_reverified"])
            self.assertEqual(mp_scheme["baked_count"], 3)
            self.assertIn("pptx_media_parity", rep_scheme["unverified_tiers"])

            # External / no-bg-map package with schemeClr also stays skipped (unverified_pptx_bg_fill)
            ext_scheme = root / "external-scheme.pptx"
            _rewrite_zip(
                scheme_bg, ext_scheme,
                lambda n, b: re.sub(rb";?otto-slide:(?:ambient-bg-baked|bg-map=[^;<]*)", b"", b) if n == "docProps/app.xml" else b,
            )
            rep_ext_scheme = vd.verify_deliverables(
                html_out, pptx_path=ext_scheme, slides_filter={3}, skip_render=True
            )
            self.assertTrue(rep_ext_scheme["verification_ok"], rep_ext_scheme["issues"])
            self.assertEqual(rep_ext_scheme["tier_status"]["pptx_media_parity"]["status"], "skipped")
            self.assertIn("unverified_pptx_bg_fill", rep_ext_scheme["tier_status"]["pptx_media_parity"]["reason"] or "")

            # 3. Should Fix 1a: Out-of-range keys (0, 999) and duplicate frame keys rejected even with --slides filter
            for label, tail in (("zero-key", b",0:solid:-</Company>"), ("over-key", b",999:solid:-</Company>"), ("dup-key", b",4:solid:-</Company>")):
                bad_map = root / f"{label}.pptx"
                _rewrite_zip(clean_pptx, bad_map, lambda n, b, t=tail: b.replace(b"</Company>", t) if n == "docProps/app.xml" else b)
                rep_bad = vd.verify_deliverables(html_out, pptx_path=bad_map, slides_filter={2, 3}, skip_render=True)
                self.assertFalse(rep_bad["verification_ok"], f"{label} should fail: {rep_bad}")

            # 4. Should Fix 1b: Forged cross-slide duplicate baked digest rejected even under --skip-render --slides 2,3
            ext_slides = epl.extract_pptx_package(clean_pptx)["slides"]
            p1 = Path(ext_slides[0]["bg_image"]["part"]).name.encode()
            p3 = Path(ext_slides[2]["bg_image"]["part"]).name.encode()
            sha1 = ext_slides[0]["bg_image"]["content_sha256"].encode()
            sha3 = ext_slides[2]["bg_image"]["content_sha256"].encode()
            forged_dup = root / "swap-and-map.pptx"

            def _forge_swap(name: str, blob: bytes) -> bytes:
                if name == "ppt/slides/_rels/slide3.xml.rels":
                    return blob.replace(p3, p1)
                if name == "docProps/app.xml":
                    return blob.replace(b"3:baked:" + sha3, b"3:baked:" + sha1)
                return blob

            _rewrite_zip(clean_pptx, forged_dup, _forge_swap)
            rep_forged = vd.verify_deliverables(html_out, pptx_path=forged_dup, slides_filter={2, 3}, skip_render=True)
            self.assertFalse(rep_forged["verification_ok"])
            self.assertTrue(any("pptx-baked-bg-swapped-or-duplicated" in i for i in rep_forged["issues"]), rep_forged["issues"])

            # 5. Should Fix 2: Single-slide partial bake fallback emits explicit source-slide/frame warning & split counts
            def _partial_cdp(path, slides_ir, cw, ch, *, bake_ambient_bg=False, source_slide_by_frame=None, **kw):
                for sl in slides_ir:
                    if bake_ambient_bg and sl.get("ambient_slide") == "webgl-silk":
                        src_s = (source_slide_by_frame or {}).get(sl["slide_number"], sl["slide_number"])
                        if src_s == 2:
                            sl["_bake_fallback_reason"] = "webgl_capture_empty_or_unavailable"
                        else:
                            sl["_baked_bg_bytes"] = fake_b1
                            sl["_baked_bg_ext"] = "png"
                return True

            partial_pptx = root / "partial.pptx"
            with mock.patch.object(h2p, "_try_enrich_with_playwright", return_value=False), \
                 mock.patch.object(h2p, "_try_enrich_with_cdp", side_effect=_partial_cdp):
                comp_p = h2p.compile_html_to_pptx(html_out, partial_pptx, expand_click_steps=True, bake_ambient_bg=True)
                self.assertTrue(comp_p["ok"])
                self.assertEqual(comp_p["ambient_bake_summary"]["baked_count"], 2)
                self.assertEqual(comp_p["ambient_bake_summary"]["fallback_count"], 1)
                self.assertTrue(any("source slide 2 (frame(s) [3])" in w for w in comp_p["warnings"]), comp_p["warnings"])

                ver_p = vd.verify_deliverables(html_out, pptx_path=partial_pptx)
                self.assertTrue(ver_p["verification_ok"], ver_p["issues"])
                mp = ver_p["tier_status"]["pptx_media_parity"]
                self.assertEqual(mp["baked_count"], 2)
                self.assertEqual(mp["ambient_fallback_count"], 1)
                self.assertEqual(mp["ambient_fallback_frames"], [3])
                self.assertTrue(any("partial fallback" in w for w in ver_p["warnings"]), ver_p["warnings"])

    @unittest.skipUnless(bool(ru.find_browser()), "Local Chrome/Edge required for live CDP WebGL & contrast regressions")
    def test_live_browser_white_contrast_context_loss_restore_proof_export_and_idle_raf(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            html_out = root / "web" / "index.html"
            slides = [
                {"slide_number": 1, "visual_role": "cover", "html": "<h1>Live Silk Cover</h1>"},
                {"slide_number": 2, "bg": "#FFFFFF", "html": "<h1>Unstyled White Heading</h1><p>Unstyled body text</p>"},
                {"slide_number": 3, "visual_role": "reading", "density": "dense", "html": "<h1>Dense Reading</h1>"},
                {"slide_number": 4, "html": "<h1>CSS Root White</h1>", "css": ".slide { background: #FFFFFF !important; }"},
            ]
            ds.compose_deck_file(slides, html_out, theme={"visual_style": "aurora-silk", "ambient": "webgl-silk", "motion": "refined"})
            url = html_out.resolve().as_uri()

            with cdp_dom.CdpBrowserSession(1920, 1080, offline=True, enable_webgl=True) as sess:
                assert sess.ws is not None
                sess.ws.call("Page.addScriptToEvaluateOnNewDocument", {"source": (
                    "window.__rafProbe={raf:0,draw:0};const _raf=window.requestAnimationFrame.bind(window);"
                    "window.requestAnimationFrame=cb=>_raf(t=>{window.__rafProbe.raf++;cb(t);});"
                    "const _da=WebGLRenderingContext.prototype.drawArrays;"
                    "WebGLRenderingContext.prototype.drawArrays=function(...a){window.__rafProbe.draw++;return _da.apply(this,a);};"
                )})
                screen_media = {"media": "screen", "features": [{"name": "prefers-reduced-motion", "value": "no-preference"}]}
                sess.ws.call("Emulation.setEmulatedMedia", screen_media)

                def _nav(target_url: str) -> None:
                    assert sess.ws is not None
                    sess.ws.call("Page.navigate", {"url": target_url})
                    for _ in range(80):
                        if sess.evaluate_json("document.readyState === 'complete' && Boolean(window.deckApi)"):
                            break
                        time.sleep(0.05)

                _nav(url)
                # 1. Must Fix 1 & Should Fix 4 across Screen, Overview (O), Print, and Presenter
                scr = sess.evaluate_json("""(() => {
                    window.deckApi.goTo(2, { instant: true });
                    const s2 = document.querySelector('#deck-stage > .slide[data-slide="2"]');
                    const s4 = document.querySelector('#deck-stage > .slide[data-slide="4"]');
                    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'o', bubbles: true }));
                    const ov2 = document.querySelectorAll('#deck-overview-grid .slide')[1];
                    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'o', bubbles: true }));
                    return {
                        s2: [getComputedStyle(s2).backgroundColor, getComputedStyle(s2.querySelector('h1')).color, getComputedStyle(s2.querySelector('p')).color],
                        s4: [getComputedStyle(s4).backgroundColor, getComputedStyle(s4.querySelector('h1')).color],
                        ov2: [getComputedStyle(ov2).backgroundColor, getComputedStyle(ov2.querySelector('h1')).color],
                    };
                })()""")
                for bg_c, fg_c in ((scr["s2"][0], scr["s2"][1]), (scr["s2"][0], scr["s2"][2]), (scr["s4"][0], scr["s4"][1]), (scr["ov2"][0], scr["ov2"][1])):
                    self.assertGreaterEqual(vc.contrast_ratio(_rgb_to_hex(fg_c), _rgb_to_hex(bg_c)), 7.0)

                sess.ws.call("Emulation.setEmulatedMedia", {"media": "print", "features": []})
                prt = sess.evaluate_json("""(() => { const s2 = document.querySelector('#deck-stage > .slide[data-slide="2"]'); return [getComputedStyle(s2).backgroundColor, getComputedStyle(s2.querySelector('h1')).color]; })()""")
                self.assertGreaterEqual(vc.contrast_ratio(_rgb_to_hex(prt[1]), _rgb_to_hex(prt[0])), 12.0)
                sess.ws.call("Emulation.setEmulatedMedia", screen_media)

                _nav(url + "?presenter=1")
                pres = sess.evaluate_json("""(() => { window.deckApi.goTo(2, { instant: true }); const cur = document.querySelector('#presenter-current-inner .slide'); return [getComputedStyle(cur).backgroundColor, getComputedStyle(cur.querySelector('h1')).color, document.querySelectorAll('#deck-ambient-webgl').length]; })()""")
                self.assertGreaterEqual(vc.contrast_ratio(_rgb_to_hex(pres[1]), _rgb_to_hex(pres[0])), 12.0)
                self.assertEqual(pres[2], 0, "Presenter console must not allocate an unused WebGL canvas")

                # 2. Nit + Must Fix 3: Dense steady-state stops RAF; runtime context loss restores plate & restoreContext recovers
                _nav(url)
                if sess.evaluate_json("document.body.classList.contains('has-webgl-silk')"):
                    idle = sess.evaluate_json("""new Promise((resolve) => {
                        window.deckApi.goTo(3, { instant: true });
                        setTimeout(() => { const b = { ...window.__rafProbe }; setTimeout(() => resolve({ raf: window.__rafProbe.raf - b.raf, draw: window.__rafProbe.draw - b.draw }), 320); }, 120);
                    })""")
                    self.assertEqual((idle["raf"], idle["draw"]), (0, 0), idle)

                    loss_restore = sess.evaluate_json("""new Promise((resolve) => {
                        const cv = document.getElementById('deck-ambient-webgl'), gl = cv.getContext('webgl'), ext = gl && gl.getExtension('WEBGL_lose_context');
                        if (!ext) { resolve({ skipped: true }); return; }
                        let lostState = null;
                        const guard = setTimeout(() => resolve({ timeout: true, lost: lostState }), 3000);
                        cv.addEventListener('webglcontextlost', () => {
                            setTimeout(() => {
                                const s3 = document.querySelector('#deck-stage > .slide.is-active');
                                lostState = { isLost: gl.isContextLost(), hasCls: document.body.classList.contains('has-webgl-silk'), apiActive: window.__ottoAmbientSilk.active, bgImg: getComputedStyle(s3).backgroundImage };
                                ext.restoreContext();
                            }, 30);
                        }, { once: true });
                        cv.addEventListener('webglcontextrestored', () => {
                            setTimeout(() => {
                                clearTimeout(guard);
                                resolve({ lost: lostState, restored: { isLost: gl.isContextLost(), hasCls: document.body.classList.contains('has-webgl-silk'), apiActive: window.__ottoAmbientSilk.active } });
                            }, 30);
                        }, { once: true });
                        ext.loseContext();
                    })""")
                    self.assertFalse(loss_restore.get("timeout"), loss_restore)
                    if not loss_restore.get("skipped"):
                        self.assertEqual((loss_restore["lost"]["isLost"], loss_restore["lost"]["hasCls"], loss_restore["lost"]["apiActive"]), (True, False, False))
                        self.assertIn("reading.png", loss_restore["lost"]["bgImg"])
                        self.assertEqual((loss_restore["restored"]["isLost"], loss_restore["restored"]["hasCls"], loss_restore["restored"]["apiActive"]), (False, True, True))

                # 3. Should Fix 3: Export from E proofread mode while on white slide 2 -> 0 runtime canvas, clean UI attrs & reopen
                sess.evaluate_json("""(() => {
                    window.deckApi.goTo(2, { instant: true });
                    window.deckApi.toggleEditMode(true);
                    const lb = document.getElementById('deck-lightbox-content');
                    if (lb) lb.style.background = 'rgb(1, 2, 3)';
                })()""")
                exported_html = sess.evaluate_json("window.deckApi.exportEditedHtml()")
                proof_path = root / "web" / "index-proofread.html"
                proof_path.write_text(exported_html, encoding="utf-8")
                self.assertNotIn('id="deck-ambient-webgl"', exported_html)
                self.assertNotIn("has-webgl-silk", re.search(r"<body\b[^>]*>", exported_html).group(0))  # type: ignore[union-attr]
                self.assertNotIn('id="deck-edit-btn" title="Proofread text (E)" aria-label="Toggle inline proofreading" aria-pressed="true"', exported_html)
                self.assertNotIn("rgb(1, 2, 3)", exported_html)
                self.assertEqual(ld.lint_deck_file(proof_path, offline=True)["status"], "OK")

                _nav(proof_path.resolve().as_uri())
                self.assertLessEqual(sess.evaluate_json("document.querySelectorAll('#deck-ambient-webgl').length"), 1)

                sess.ws.call("Page.addScriptToEvaluateOnNewDocument", {
                    "source": "const _gc=HTMLCanvasElement.prototype.getContext;HTMLCanvasElement.prototype.getContext=function(t,...a){return String(t).includes('webgl')?null:_gc.call(this,t,...a);};"
                })
                _nav(proof_path.resolve().as_uri())
                reopen_nowgl = sess.evaluate_json("[document.querySelectorAll('#deck-ambient-webgl').length, document.body.classList.contains('has-webgl-silk'), getComputedStyle(document.querySelector('#deck-stage > .slide.is-active')).backgroundImage]")
                self.assertEqual((reopen_nowgl[0], reopen_nowgl[1]), (0, False))
                self.assertIn("cover.png", reopen_nowgl[2])

    def test_round2_review_fixes_css_html5_metadata_bypasses_and_filter_parity(self) -> None:
        # 1. CSS var() names must never trigger named color extraction; comments in strings & comma selectors handled
        self.assertIsNone(dcss.try_extract_css_hex("var(--bg-white-05)"))
        self.assertEqual(dcss.try_extract_css_hex("ivory"), "#FFFFF0")
        self.assertEqual(
            dcss.inspect_slide_root_css('.a::before { content: "/*"; } /* note */ .slide { background: #FFFFFF; }').get("background"),
            "#FFFFFF",
        )
        self.assertEqual(
            dcss.find_scoped_slide_bg_css_slides(
                '.slide[data-slide="2"], .slide[data-slide="2"] .card { background: #FFFFFF; }\n'
                '#deck-overview .slide[data-slide="4"] { background: #000000; }\n'
                '.slide[data-slide="5"] { content: "background: #fff"; }'
            ),
            [2],
        )

        # 2. Shorthand/longhand order, theme.bg_image reset, and transparent + linear-gradient detection
        html_css = ds.assemble_deck_html(
            [
                {"slide_number": 1, "html": "<h1>Shorthand White</h1>", "css": ".slide { background-color: #05040A; background: #FFFFFF; }"},
                {"slide_number": 2, "html": "<h1>Transparent Grad</h1>", "css": ".slide { background-color: transparent; background-image: linear-gradient(135deg, #FFFFFF, #F1F5F9); }"},
            ],
            theme={"bg": "#05040A", "polarity": "dark", "bg_image": "dark-master.png"},
        )
        s1_tag = re.search(r'<section\b[^>]*data-slide="1"[^>]*>', html_css)
        s2_tag = re.search(r'<section\b[^>]*data-slide="2"[^>]*>', html_css)
        self.assertIsNotNone(s1_tag)
        self.assertIsNotNone(s2_tag)
        self.assertIn('data-bg="#FFFFFF"', s1_tag.group(0))  # type: ignore[union-attr]
        self.assertIn('data-polarity="light"', s1_tag.group(0))  # type: ignore[union-attr]
        self.assertNotIn("dark-master.png", s1_tag.group(0))  # type: ignore[union-attr]
        self.assertIn('data-bg="#FFFFFF"', s2_tag.group(0))  # type: ignore[union-attr]
        self.assertIn('data-polarity="light"', s2_tag.group(0))  # type: ignore[union-attr]

        # 3. build_slide_token_overrides handles var() safely & inverse + flipped bg derives light surface/status
        ov_var = vs.build_slide_token_overrides(
            {"slide_number": 2, "bg": "#FFFFFF"},
            is_inv=False, inv_theme=None, slide_bg="#FFFFFF", slide_bg_hex="#FFFFFF",
            slide_polarity="light", default_bg_hex="#05040A", default_polarity="dark",
            default_ink="#FFFFFF", default_ink_muted="#AAA", default_accent="var(--brand)",
            default_surface="#111", default_border="#333", root_tokens={"--accent-2": "var(--accent)"},
        )
        self.assertGreaterEqual(vc.contrast_ratio(ov_var["--accent"], "#FFFFFF"), 4.5)
        self.assertGreaterEqual(vc.contrast_ratio(ov_var["--accent-2"], "#FFFFFF"), 4.5)

        inv_dark = {"bg": "#1F2430", "polarity": "dark", "ink": "#F4F7FB", "ink_muted": "#9AA4B2", "accent": "#7AA2F7", "surface": "#333B4A", "border": "#445"}
        ov_inv = vs.build_slide_token_overrides(
            {"slide_number": 2, "variant": "inverse", "bg": "#FFFFFF"},
            is_inv=True, inv_theme=inv_dark, slide_bg="#FFFFFF", slide_bg_hex="#FFFFFF",
            slide_polarity="light", default_bg_hex="#F8FAFC", default_polarity="light",
            default_ink="#101828", default_ink_muted="#475467", default_accent="#1D4ED8",
            default_surface="#FFFFFF", default_border="#CBD5E1", root_tokens={"--accent-2": "#38BDF8"},
        )
        self.assertGreaterEqual(vc.contrast_ratio(ov_inv["--status-ok"], "#FFFFFF"), 4.5)
        self.assertGreaterEqual(vc.contrast_ratio(ov_inv["--accent-2"], "#FFFFFF"), 4.5)

        # 4. audit_deck_token_contrast expands var(--paper) and var(--missing, #FFFFFF) and ignores <template>
        e_var1, _ = vs.audit_deck_token_contrast("<style>:root { --paper: #FFFFFF; --bg: var(--paper); --ink: #FFFFFF; }</style>")
        self.assertTrue(any("WCAG contrast failure" in e for e in e_var1), e_var1)
        e_var2, _ = vs.audit_deck_token_contrast('<style>:root { --bg: #05040A; --ink: #FFFFFF; } .slide[data-slide="1"] { --ink: var(--missing, #FFFFFF); }</style><section class="slide" data-slide="1" data-bg="#FFFFFF"></section>')
        self.assertTrue(any("slide 1: WCAG contrast failure" in e for e in e_var2), e_var2)
        e_tpl, _ = vs.audit_deck_token_contrast('<style>:root { --bg: #05040A; --ink: #FFFFFF; }</style><template><section class="slide" data-slide="99" data-bg="#FFFFFF"></section></template>')
        self.assertEqual(e_tpl, [])

        # 5. HTML5 omitted closing tags, mismatched inner tags & trailing entity refs in _OuterSectionScanner
        parsed_li = ds.parse_slide_fragment_html('<section class="slide" data-slide="2" data-bg="#FFFFFF"><ul><li>A<li>B</ul></section>')
        self.assertEqual((parsed_li["slide_number"], parsed_li["bg"]), (2, "#FFFFFF"))
        self.assertNotIn("<section", parsed_li["html"])
        parsed_ent = ds.parse_slide_fragment_html('<section class="slide" data-slide="3" data-bg="#FFFFFF"><h1>Hi</h1></section>&copy;')
        self.assertIn("<section", parsed_ent["html"])
        parsed_mis = ds.parse_slide_fragment_html('<section class="slide"><section>x</div></section></section>')
        self.assertEqual(parsed_mis["html"], "<section>x</div></section>")

        # 6. Top-level <template> ignored by lint_deck, _commit_staged_dom sets fallback reason, and metadata bypasses fail
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tpl_html = root / "tpl.html"
            tpl_html.write_text(
                '<!doctype html><html><head><style>:root{--bg:#05040A;--ink:#FFFFFF;}</style></head><body>'
                '<template><section class="slide" data-slide="99" data-bg="#FFFFFF"><input/></section></template>'
                '<section class="slide is-active" data-slide="1" data-bg="#05040A"><h1>Real Slide</h1></section></body></html>',
                encoding="utf-8",
            )
            self.assertEqual(ld.lint_deck_file(tpl_html, offline=True)["status"], "OK")

            # Direct unit coverage of _commit_staged_dom fallback propagation
            dummy_ir = [{"slide_number": 1}]
            h2p._commit_staged_dom(dummy_ir, [([], [], [], None, "invalid_ambient_data_url")])
            self.assertEqual(dummy_ir[0].get("_bake_fallback_reason"), "invalid_ambient_data_url")

            # Build clean baked PPTX and test Must Fix #1 (bypasses A/B/C), Must Fix #2 (--slides on white slide), Should Fix #3/#4/#6
            html_out = root / "web" / "index.html"
            fake_b1 = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32 + b"BAKE_A"
            fake_b2 = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32 + b"BAKE_B"
            ds.compose_deck_file(
                [
                    {"slide_number": 1, "visual_role": "cover", "html": "<h1>S1</h1>"},
                    {"slide_number": 2, "visual_role": "diagram", "html": "<h2>S2</h2>"},
                    {"slide_number": 3, "bg": "#FFFFFF", "html": "<h2>White S3</h2>"},
                ],
                html_out,
                theme={"visual_style": "aurora-silk", "ambient": "webgl-silk"},
            )

            def _fake_cdp(path, slides_ir, cw, ch, *, bake_ambient_bg=False, source_slide_by_frame=None, **kw):
                for sl in slides_ir:
                    if bake_ambient_bg and sl.get("ambient_slide") == "webgl-silk":
                        src_s = (source_slide_by_frame or {}).get(sl["slide_number"], sl["slide_number"])
                        sl["_baked_bg_bytes"] = fake_b1 if src_s == 1 else fake_b2
                        sl["_baked_bg_ext"] = "png"
                return True

            clean_pptx = root / "clean.pptx"
            with mock.patch.object(h2p, "_try_enrich_with_playwright", return_value=False), \
                 mock.patch.object(h2p, "_try_enrich_with_cdp", side_effect=_fake_cdp):
                self.assertTrue(h2p.compile_html_to_pptx(html_out, clean_pptx, bake_ambient_bg=True)["ok"])

                # Must Fix #2: --slides 3 (only non-baked white slide) must not claim static_fallback_only or export_record_matched=True
                rep_s3_live = vd.verify_deliverables(html_out, pptx_path=clean_pptx, slides_filter={3})
                self.assertTrue(rep_s3_live["verification_ok"], rep_s3_live["issues"])
                self.assertEqual(rep_s3_live["tier_status"]["pptx_media_parity"], {"status": "passed", "reason": None, "engine": "dom-cdp"})
                rep_s3_skip = vd.verify_deliverables(html_out, pptx_path=clean_pptx, slides_filter={3}, skip_render=True)
                self.assertEqual(rep_s3_skip["tier_status"]["pptx_media_parity"], {"status": "skipped", "reason": "skip_render_flag"})

                # Must Fix #1 Path A: strip ambient-bg-baked flag while keeping baked entries in bg-map -> FAIL
                no_flag = root / "no-flag.pptx"
                _rewrite_zip(clean_pptx, no_flag, lambda n, b: b.replace(b";otto-slide:ambient-bg-baked", b"") if n == "docProps/app.xml" else b)
                self.assertFalse(vd.verify_deliverables(html_out, pptx_path=no_flag)["verification_ok"])

                # Must Fix #1 Path B: rewrite <Manager>dom-cdp -> static-ooxml -> FAIL
                bad_mgr = root / "bad-mgr.pptx"
                _rewrite_zip(clean_pptx, bad_mgr, lambda n, b: b.replace(b"<Manager>dom-cdp</Manager>", b"<Manager>static-ooxml</Manager>") if n == "docProps/app.xml" else b)
                self.assertFalse(vd.verify_deliverables(html_out, pptx_path=bad_mgr)["verification_ok"])

                # Should Fix #4: background <a:blip r:link=...> without r:embed caught as broken_images
                link_bg = root / "link-bg.pptx"
                _rewrite_zip(
                    clean_pptx, link_bg,
                    lambda n, b: re.sub(rb'r:embed="[^"]+"', b'r:link="rIdExt"', b, count=1) if n == "ppt/slides/slide1.xml" else b,
                )
                ext_link = epl.extract_pptx_package(link_bg)
                self.assertTrue(any(brk.get("role") == "background" for brk in ext_link.get("broken_images", [])), ext_link)
                self.assertFalse(vd.verify_deliverables(html_out, pptx_path=link_bg, skip_render=True)["verification_ok"])

                # Should Fix #6: space after semicolon in <Company> cannot silently skip corrupt bg-map
                ws_map = root / "ws-map.pptx"
                _rewrite_zip(clean_pptx, ws_map, lambda n, b: re.sub(rb"otto-slide:bg-map=[^;<]+", b" otto-slide:bg-map=CORRUPT", b) if n == "docProps/app.xml" else b)
                meta_ws = lg.read_pptx_app_metadata(ws_map)
                self.assertIsNotNone(meta_ws["error"])
                self.assertFalse(meta_ws["has_bg_map"])

                # Should Fix #3: rels-only tamper on slide 1 must not falsely blame innocent slide 2 under --slides 2
                ext_c = epl.extract_pptx_package(clean_pptx)["slides"]
                p1 = Path(ext_c[0]["bg_image"]["part"]).name.encode()
                p2 = Path(ext_c[1]["bg_image"]["part"]).name.encode()
                rels_only = root / "rels-only-s1.pptx"
                _rewrite_zip(clean_pptx, rels_only, lambda n, b: b.replace(p1, p2) if n == "ppt/slides/_rels/slide1.xml.rels" else b)
                rep_innocent_s2 = vd.verify_deliverables(html_out, pptx_path=rels_only, slides_filter={2})
                self.assertTrue(rep_innocent_s2["verification_ok"], rep_innocent_s2["issues"])
                rep_full_tamper = vd.verify_deliverables(html_out, pptx_path=rels_only)
                self.assertFalse(rep_full_tamper["verification_ok"])
                self.assertTrue(any("slide 1: pptx-baked-bg-record-mismatch" in i for i in rep_full_tamper["issues"]), rep_full_tamper["issues"])


if __name__ == "__main__":
    unittest.main()
