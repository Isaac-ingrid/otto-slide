import json
from pathlib import Path
import re
import struct
import sys
import tempfile
import time
import unittest
import zipfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _cdp_dom
import _layout_guards as lg
import deck_shell
import extract_pptx_lite as epl
import html_to_pptx
import lint_deck
import verify_contrast as vc
import verify_deck

REPO_ROOT = Path(__file__).resolve().parents[1]
VS_ROOT = REPO_ROOT / "assets" / "visual-styles"


def _solid_png(rgb: bytes = b"\x22\x55\x88", w: int = 32, h: int = 18) -> bytes:
    def _chunk(tag: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + (rgb * w) for _ in range(h))
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b"")


def _rewrite_zip(src: Path, dst: Path, fn) -> None:
    with zipfile.ZipFile(src, "r") as zin, zipfile.ZipFile(dst, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for name in zin.namelist():
            zout.writestr(name, fn(name, zin.read(name)))


class V050AmbientSilkTest(unittest.TestCase):
    def _load_sample_slides(self, count: int = 3) -> list[dict]:
        layouts = sorted((VS_ROOT / "layouts").glob("s0[1-8]-*.html"))[:count]
        return [
            deck_shell.parse_slide_fragment_html(f.read_text(encoding="utf-8"), default_slide_number=i, source_name=f.name)
            for i, f in enumerate(layouts, start=1)
        ]

    def test_opt_in_zero_bloat_no_resident_orbit_or_cursor_spot_and_light_guard(self):
        slides = self._load_sample_slides(3)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for style in ("mint-glass", "deep-aurora", "aurora-silk"):
                out_html = root / f"{style}-default" / "index.html"
                rep = deck_shell.compose_deck_file(slides, out_html, theme={"visual_style": style, "motion": "refined"}, lang="zh-CN")
                self.assertEqual(rep["warnings"], [], style)
                raw = out_html.read_text(encoding="utf-8")
                self.assertNotIn("deck-ambient-webgl", raw)
                self.assertNotIn("evalRibbon", raw)

            # Even when ambient='webgl-silk' is active, resident rotating borders & cursor spotlights are absent
            silk_html = root / "silk-clean" / "index.html"
            deck_shell.compose_deck_file(
                slides, silk_html, theme={"visual_style": "aurora-silk", "ambient": "webgl-silk", "motion": "refined"}, lang="zh-CN",
            )
            silk_raw = silk_html.read_text(encoding="utf-8")
            self.assertIn('data-ambient="webgl-silk"', silk_raw)
            self.assertNotIn("otto-border-orbit", silk_raw)
            self.assertNotIn("deck-cursor-spot", silk_raw)

            light_html = root / "mint-guarded" / "index.html"
            light_rep = deck_shell.compose_deck_file(
                slides, light_html, theme={"visual_style": "mint-glass", "ambient": "webgl-silk", "motion": "refined"}, lang="zh-CN",
            )
            self.assertTrue(any("webgl-silk" in w for w in light_rep["warnings"]), light_rep["warnings"])
            self.assertNotIn("deck-ambient-webgl", light_html.read_text(encoding="utf-8"))

            with self.assertRaisesRegex(ValueError, "Unknown ambient"):
                deck_shell.compose_deck_file(slides, root / "bad" / "index.html", theme={"visual_style": "deep-aurora", "ambient": "neon-plasma"})
            self.assertFalse((root / "bad" / "index.html").exists())

    def test_aurora_silk_three_role_plates_wcag_and_center_restraint(self):
        catalog = json.loads((VS_ROOT / "catalog.json").read_text(encoding="utf-8"))
        entry = catalog["aurora-silk"]
        self.assertEqual(entry["motif"], "silk")
        t = entry["theme"]
        self.assertGreaterEqual(vc.contrast_ratio(t["ink"], t["bg"]), 12.0)
        self.assertGreaterEqual(vc.contrast_ratio(t["accent"], t["bg"]), 4.5)
        self.assertGreaterEqual(vc.contrast_ratio(t["accent_2"], t["bg"]), 4.5)

        blobs = {}
        for role in ("cover", "diagram", "reading"):
            p = VS_ROOT / "aurora-silk" / f"{role}.png"
            self.assertTrue(p.is_file() and p.stat().st_size <= 120 * 1024, str(p))
            blobs[role] = p.read_bytes()
        self.assertEqual(len(set(blobs.values())), 3)

        if html_to_pptx.HAS_PILLOW:
            from PIL import Image
            import io

            def _mid_lum(blob: bytes) -> float:
                with Image.open(io.BytesIO(blob)) as im:
                    crop = im.convert("RGB").crop((720, 260, 1440, 820)).resize((48, 32))
                    pxs = list(getattr(crop, "get_flattened_data", crop.getdata)())
                    return sum((0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0 for r, g, b in pxs) / len(pxs)

            # Cover holds silk memory point; diagram recedes; reading keeps pure obsidian center with edge-only glow
            self.assertGreater(_mid_lum(blobs["cover"]), _mid_lum(blobs["diagram"]))
            self.assertGreater(_mid_lum(blobs["diagram"]), _mid_lum(blobs["reading"]))

    def test_p0_dark_to_explicit_white_chapter_to_dark_across_screen_and_print_cdp(self):
        """P0 regression: dark silk -> explicit #FFFFFF dark-text slide -> custom bg_image -> dark silk."""
        base = self._load_sample_slides(3)
        white_chapter = {
            "slide_number": 2,
            "bg": "#FFFFFF",
            "polarity": "light",
            "css": ".ch-box { padding: 140px 120px; color: #102738; } .ch-box h2 { color: #102738; font-size: 76px; margin: 0 0 20px; } .ch-box p { color: #334155; font-size: 32px; }",
            "html": '<div class="ch-box"><h2>02 / 白底章节隔离页</h2><p>显式白底黑字在屏幕与打印媒体下均不得被丝绸光场吞没。</p></div>',
        }
        custom_bg_slide = {
            "slide_number": 3,
            "bg_image": "user-plate.png",
            "visual_role": "diagram",
            "html": base[1]["html"],
        }
        dark_reading = dict(base[2], slide_number=4)
        mixed_slides = [dict(base[0], slide_number=1), white_chapter, custom_bg_slide, dark_reading]

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "user-plate.png").write_bytes(_solid_png(b"\x14\x28\x3c"))
            deck_html = root / "index.html"
            deck_shell.compose_deck_file(
                mixed_slides, deck_html,
                theme={"visual_style": "aurora-silk", "ambient": "webgl-silk", "motion": "refined"},
                lang="zh-CN",
            )
            raw = deck_html.read_text(encoding="utf-8")
            # Only slides 1 and 4 get data-ambient-slide="webgl-silk"; slides 2 (white) & 3 (user bg) opt out
            self.assertEqual(len(re.findall(r'<section\b[^>]*\bdata-ambient-slide="webgl-silk"', raw)), 2)

            lint_rep = lint_deck.lint_deck_file(deck_html, offline=True, strict_svg=True)
            self.assertEqual((lint_rep["status"], lint_rep["warnings"]), ("OK", []), lint_rep["errors"])

            if not html_to_pptx.ru.find_browser():
                return

            url = deck_html.resolve().as_uri()
            with _cdp_dom.CdpBrowserSession(1920, 1080, offline=True, enable_webgl=True) as sess:
                assert sess.ws is not None
                sess.ws.call("Emulation.setEmulatedMedia", {
                    "media": "screen",
                    "features": [{"name": "prefers-reduced-motion", "value": "no-preference"}],
                })
                sess.ws.call("Page.navigate", {"url": url})
                for _ in range(80):
                    if sess.evaluate_json("document.readyState === 'complete' && Boolean(window.deckApi) && document.body.classList.contains('has-webgl-silk')"):
                        break
                    time.sleep(0.05)

                # Screen checks across slides 1 -> 2 (white) -> 3 (custom bg) -> 4 (dark reading static)
                screen_probe = sess.evaluate_json("""(() => {
                    const s1 = document.querySelector('.slide[data-slide="1"]');
                    const s2 = document.querySelector('.slide[data-slide="2"]');
                    const s3 = document.querySelector('.slide[data-slide="3"]');
                    const s4 = document.querySelector('.slide[data-slide="4"]');
                    const cv = document.getElementById('deck-ambient-webgl');

                    const s1ScreenBg = getComputedStyle(s1).backgroundColor;
                    const s1Role = window.__ottoAmbientSilk.currentRoleState();

                    window.deckApi.goTo(2, { instant: true });
                    const s2ScreenBg = getComputedStyle(s2).backgroundColor;
                    const s2H2Color = getComputedStyle(s2.querySelector('h2')).color;
                    const s2Export = window.__ottoAmbientSilk.exportBackgroundImage();
                    const s2CanvasOp = cv ? getComputedStyle(cv).opacity : '1';

                    window.deckApi.goTo(3, { instant: true });
                    const s3BgImg = getComputedStyle(s3).backgroundImage;
                    const s3Export = window.__ottoAmbientSilk.exportBackgroundImage();

                    window.deckApi.goTo(4, { instant: true });
                    const s4ScreenBg = getComputedStyle(s4).backgroundColor;
                    const s4Role = window.__ottoAmbientSilk.currentRoleState();

                    return {
                        s1ScreenBg, s1Role,
                        s2ScreenBg, s2H2Color, s2Export, s2CanvasOp,
                        s3BgImg, s3Export,
                        s4ScreenBg, s4Role,
                    };
                })()""")
                self.assertIn(screen_probe["s1ScreenBg"], ("rgba(0, 0, 0, 0)", "transparent"))
                self.assertTrue(screen_probe["s1Role"]["ambient"] and not screen_probe["s1Role"]["staticRole"])
                self.assertAlmostEqual(screen_probe["s1Role"]["ribbonGain"], 1.0, places=2)

                # Slide 2 explicit white background stays opaque rgb(255, 255, 255) with dark text on screen!
                self.assertEqual(screen_probe["s2ScreenBg"], "rgb(255, 255, 255)")
                self.assertEqual(screen_probe["s2H2Color"], "rgb(16, 39, 56)")
                self.assertIsNone(screen_probe["s2Export"])
                self.assertEqual(screen_probe["s2CanvasOp"], "0")

                # Slide 3 custom user background image stays intact
                self.assertIn("user-plate.png", screen_probe["s3BgImg"])
                self.assertIsNone(screen_probe["s3Export"])

                # Slide 4 reading role is ambient-enabled, static by default, and edge-only
                self.assertIn(screen_probe["s4ScreenBg"], ("rgba(0, 0, 0, 0)", "transparent"))
                self.assertTrue(screen_probe["s4Role"]["ambient"] and screen_probe["s4Role"]["staticRole"])
                self.assertAlmostEqual(screen_probe["s4Role"]["edgeOnly"], 1.0, places=2)

                # Print media check: every slide restores its own background (white stays white, dark restores static plate)
                sess.ws.call("Emulation.setEmulatedMedia", {"media": "print", "features": []})
                print_probe = sess.evaluate_json("""(() => {
                    const s1 = getComputedStyle(document.querySelector('.slide[data-slide="1"]'));
                    const s2 = getComputedStyle(document.querySelector('.slide[data-slide="2"]'));
                    const s2H2 = getComputedStyle(document.querySelector('.slide[data-slide="2"] h2'));
                    const s3 = getComputedStyle(document.querySelector('.slide[data-slide="3"]'));
                    const s4 = getComputedStyle(document.querySelector('.slide[data-slide="4"]'));
                    const cv = getComputedStyle(document.getElementById('deck-ambient-webgl'));
                    return {
                        canvasDisp: cv.display,
                        s1BgColor: s1.backgroundColor, s1BgImg: s1.backgroundImage,
                        s2BgColor: s2.backgroundColor, s2H2Color: s2H2.color,
                        s3BgImg: s3.backgroundImage,
                        s4BgImg: s4.backgroundImage,
                    };
                })()""")
                self.assertEqual(print_probe["canvasDisp"], "none")
                self.assertIn("aurora-silk/cover.png", print_probe["s1BgImg"])
                self.assertEqual(print_probe["s2BgColor"], "rgb(255, 255, 255)")
                self.assertEqual(print_probe["s2H2Color"], "rgb(16, 39, 56)")
                self.assertIn("user-plate.png", print_probe["s3BgImg"])
                self.assertIn("aurora-silk/reading.png", print_probe["s4BgImg"])

    def test_p1_per_slide_bg_provenance_tamper_rejection_and_honest_replay_tier(self):
        """P1 regression: per-slide bg-map provenance catches swapped baked BGs & distinguishes record vs live replay."""
        if not html_to_pptx.ru.find_browser():
            self.skipTest("Local Chromium/Edge not available for WebGL bake parity test")

        base = self._load_sample_slides(3)
        white_slide = {
            "slide_number": 3,
            "bg": "#FFFFFF",
            "polarity": "light",
            "html": '<h2 style="color:#102738;margin:140px 112px">03 / 白底纯色审计页</h2>',
        }
        user_slide = {
            "slide_number": 4,
            "bg_image": "custom-bg.png",
            "visual_role": "reading",
            "html": base[2]["html"],
        }
        slides = [dict(base[0], slide_number=1), dict(base[1], slide_number=2), white_slide, user_slide]

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            custom_png = _solid_png(b"\x18\x32\x48")
            alt_png = _solid_png(b"\x48\x18\x32")
            (root / "custom-bg.png").write_bytes(custom_png)
            deck_html = root / "index.html"
            deck_shell.compose_deck_file(
                slides, deck_html,
                theme={"visual_style": "aurora-silk", "ambient": "webgl-silk", "motion": "refined"},
                lang="zh-CN",
            )

            # Transition & Backdrop-Root regression between two dark ambient slides (s01 <-> s02)
            with _cdp_dom.CdpBrowserSession(1920, 1080, offline=True, enable_webgl=True) as sess:
                assert sess.ws is not None
                sess.ws.call("Emulation.setEmulatedMedia", {
                    "media": "screen",
                    "features": [{"name": "prefers-reduced-motion", "value": "no-preference"}],
                })
                sess.ws.call("Page.navigate", {"url": deck_html.resolve().as_uri()})
                for _ in range(80):
                    if sess.evaluate_json("document.readyState === 'complete' && Boolean(window.deckApi) && document.body.classList.contains('has-webgl-silk')"):
                        break
                    time.sleep(0.05)
                tr = sess.evaluate_json("""(() => {
                    window.deckApi.goTo(2);
                    const s1 = document.querySelector('.slide[data-slide="1"]');
                    const s2 = document.querySelector('.slide[data-slide="2"]');
                    return {
                        s1Anims: s1.getAnimations().length,
                        s2Anims: s2.getAnimations().length,
                        s2ChildAnims: Array.from(s2.children).reduce((n, c) => n + c.getAnimations().length, 0),
                    };
                })()""")
                self.assertEqual((tr["s1Anims"], tr["s2Anims"]), (0, 0))
                self.assertGreater(tr["s2ChildAnims"], 0)

            baked_pptx = root / "mixed-baked.pptx"
            baked_res = html_to_pptx.compile_html_to_pptx(
                deck_html, baked_pptx, no_browser=False, do_audit=True, text_grouping="block", bake_ambient_bg=True,
            )
            self.assertTrue(baked_res["ok"], baked_res.get("audit"))
            self.assertEqual(
                [b["source"] for b in baked_res["slide_backgrounds"]],
                ["baked", "baked", "solid", "user_bg"],
            )
            app_meta = lg.read_pptx_app_metadata(baked_pptx)
            self.assertTrue(app_meta["has_bg_map"])
            self.assertEqual([app_meta["slide_bg_map"][i]["source"] for i in (1, 2, 3, 4)], ["baked", "baked", "solid", "user_bg"])
            self.assertNotEqual(app_meta["slide_bg_map"][1]["sha256"], app_meta["slide_bg_map"][2]["sha256"])

            # 1. With skip_render=True: checks export record, does NOT claim pptx_media_parity == 'passed'!
            v_skip = verify_deck.verify_deliverables(deck_html, pptx_path=baked_pptx, skip_render=True)
            self.assertTrue(v_skip["verification_ok"], v_skip["issues"])
            mp_skip = v_skip["tier_status"]["pptx_media_parity"]
            self.assertEqual(mp_skip["status"], "skipped")
            self.assertEqual(mp_skip["verification_level"], "export_record_only")
            self.assertTrue(mp_skip["export_record_matched"])
            self.assertFalse(mp_skip["source_reverified"])
            self.assertIn("pptx_media_parity", v_skip["unverified_tiers"])

            # 2. With skip_render=False: replays live WebGL from source HTML and passes with source_replayed!
            v_live = verify_deck.verify_deliverables(deck_html, pptx_path=baked_pptx, skip_render=False)
            self.assertTrue(v_live["verification_ok"], v_live["issues"])
            mp_live = v_live["tier_status"]["pptx_media_parity"]
            self.assertEqual(mp_live["status"], "passed")
            self.assertEqual(mp_live["verification_level"], "source_replayed")
            self.assertTrue(mp_live["source_reverified"])

            # 3. Tamper A (exact user reproduction): replace Slide 2's baked background with Slide 1's baked background
            extracted = epl.extract_pptx_package(baked_pptx)
            s1_part = Path(extracted["slides"][0]["bg_image"]["part"]).name
            s2_part = Path(extracted["slides"][1]["bg_image"]["part"]).name
            self.assertNotEqual(s1_part, s2_part)
            swapped_pptx = root / "swapped-slide2-bg.pptx"
            _rewrite_zip(
                baked_pptx, swapped_pptx,
                lambda name, data: data.replace(f"../media/{s2_part}".encode(), f"../media/{s1_part}".encode())
                if name == "ppt/slides/_rels/slide2.xml.rels" else data,
            )
            for sr in (True, False):
                v_swap = verify_deck.verify_deliverables(deck_html, pptx_path=swapped_pptx, skip_render=sr)
                self.assertFalse(v_swap["verification_ok"], f"Swapped baked bg must fail (skip_render={sr})")
                self.assertEqual(v_swap["tier_status"]["pptx_media_parity"]["status"], "failed")
                self.assertTrue(any("slide 2:" in i and "pptx-baked-bg-record-mismatch" in i for i in v_swap["issues"]), v_swap["issues"])

            # 4. Tamper B: even if docProps/app.xml bg-map is forged to match Slide 1's hash on Slide 2, duplicate/live check rejects it
            s1_sha = app_meta["slide_bg_map"][1]["sha256"]
            s2_sha = app_meta["slide_bg_map"][2]["sha256"]
            forged_pptx = root / "forged-record.pptx"
            _rewrite_zip(
                swapped_pptx, forged_pptx,
                lambda name, data: data.replace(f"2:baked:{s2_sha}".encode(), f"2:baked:{s1_sha}".encode())
                if name == "docProps/app.xml" else data,
            )
            v_forged = verify_deck.verify_deliverables(deck_html, pptx_path=forged_pptx, skip_render=True)
            self.assertFalse(v_forged["verification_ok"])
            self.assertTrue(any("pptx-baked-bg-swapped-or-duplicated" in i for i in v_forged["issues"]), v_forged["issues"])

            # 5. Tamper C: corrupting user_bg on Slide 4 inside a partially-baked PPTX is rejected
            tampered_user_pptx = root / "tampered-user-bg.pptx"
            _rewrite_zip(
                baked_pptx, tampered_user_pptx,
                lambda name, data: alt_png if (name.startswith("ppt/media/") and data == custom_png) else data,
            )
            v_user = verify_deck.verify_deliverables(deck_html, pptx_path=tampered_user_pptx, skip_render=True)
            self.assertFalse(v_user["verification_ok"])
            self.assertTrue(any("slide 4:" in i and "pptx-bg-image-identity-mismatch" in i for i in v_user["issues"]), v_user["issues"])

            # 6. Stepped expansion deduplicates same-source-slide baked frames and passes live verification
            step_pptx = root / "step-baked.pptx"
            step_res = html_to_pptx.compile_html_to_pptx(
                deck_html, step_pptx, no_browser=False, do_audit=True,
                text_grouping="block", expand_click_steps=True, bake_ambient_bg=True,
            )
            self.assertTrue(step_res["ok"], step_res.get("audit"))
            # 2 baked dark slides (s01 + s02's 3 frames deduplicated to 1) + 1 user_bg = 3 embedded media parts
            self.assertEqual(step_res["media_embedded"], 3)
            v_step = verify_deck.verify_deliverables(deck_html, pptx_path=step_pptx, skip_render=False)
            self.assertTrue(v_step["verification_ok"], v_step["issues"])
            self.assertEqual(v_step["tier_status"]["pptx_media_parity"]["status"], "passed")

    def test_opt_in_compact_pointer_glow_toggle_and_bounds(self):
        slides = self._load_sample_slides(2)
        slides[1] = {**slides[1], "pointer_glow": False}
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 1. Default off: zero pointer-glow code injected
            off_html = root / "off" / "index.html"
            deck_shell.compose_deck_file(
                slides, off_html, theme={"visual_style": "aurora-silk", "ambient": "webgl-silk", "motion": "refined"}, lang="zh-CN",
            )
            off_raw = off_html.read_text(encoding="utf-8")
            self.assertNotIn("deck-pointer-glow", off_raw)
            self.assertNotIn('data-pointer-glow="on"', off_raw)

            # 2. Explicit opt-in boolean (default compact radius 185px)
            on_html = root / "on" / "index.html"
            rep_on = deck_shell.compose_deck_file(
                slides, on_html,
                theme={"visual_style": "aurora-silk", "ambient": "webgl-silk", "motion": "refined", "pointer_glow": True},
                lang="zh-CN",
            )
            self.assertEqual(rep_on["warnings"], [])
            on_raw = on_html.read_text(encoding="utf-8")
            self.assertIn('data-pointer-glow="on"', on_raw)
            self.assertIn('data-pointer-glow-radius="185"', on_raw)
            self.assertIn('data-pointer-glow="off"', on_raw)
            self.assertIn("#deck-pointer-glow", on_raw)
            lint_res = lint_deck.lint_deck_file(on_html, offline=True, strict_svg=True)
            self.assertEqual(lint_res["errors"], [], lint_res)
            self.assertEqual(lint_res["warnings"], [], lint_res)

            # 3. Dict radius clamping (clamped to [80, 280]) + pure-chroma calibration rejects gray accent_2
            hi_html = root / "hi" / "index.html"
            deck_shell.compose_deck_file(
                slides, hi_html, theme={"visual_style": "cobalt", "pointer_glow": {"enabled": True, "radius": 900}}, lang="zh-CN",
            )
            self.assertIn('data-pointer-glow-radius="280"', hi_html.read_text(encoding="utf-8"))

            lo_html = root / "lo" / "index.html"
            deck_shell.compose_deck_file(
                slides, lo_html, theme={"visual_style": "cobalt", "pointer_glow": {"enabled": True, "radius": 20}}, lang="zh-CN",
            )
            self.assertIn('data-pointer-glow-radius="80"', lo_html.read_text(encoding="utf-8"))

            crimson_html = root / "crimson" / "index.html"
            deck_shell.compose_deck_file(
                slides, crimson_html,
                theme={
                    "bg": "#050505", "ink": "#F5F5F5", "accent": "#DB4537", "accent_2": "#D6D3D1",
                    "tokens": {"--accent-2": "#D6D3D1"}, "pointer_glow": True,
                },
                lang="zh-CN",
            )
            cr_raw = crimson_html.read_text(encoding="utf-8")
            self.assertNotIn('data-pointer-glow-rgb2="214,211,209"', cr_raw)
            self.assertIn('data-pointer-glow-rgb2="168,0,1"', cr_raw)

            custom_col_html = root / "custom_col" / "index.html"
            deck_shell.compose_deck_file(
                slides, custom_col_html,
                theme={"bg": "#050505", "ink": "#F5F5F5", "accent": "#DB4537", "pointer_glow": {"enabled": True, "color": "#E11D48"}},
                lang="zh-CN",
            )
            self.assertIn('data-pointer-glow="on"', custom_col_html.read_text(encoding="utf-8"))

            # 4. Invalid config fails fast before creating output
            with self.assertRaisesRegex(ValueError, "pointer_glow"):
                deck_shell.compose_deck_file(slides, root / "bad" / "index.html", theme={"visual_style": "cobalt", "pointer_glow": "mega-floodlight"})
            self.assertFalse((root / "bad" / "index.html").exists())
            with self.assertRaisesRegex(ValueError, "pointer_glow.color"):
                deck_shell.compose_deck_file(slides, root / "bad_col" / "index.html", theme={"visual_style": "cobalt", "pointer_glow": {"enabled": True, "color": "not-a-color"}})
            self.assertFalse((root / "bad_col" / "index.html").exists())

            # 5. Live CDP check: active on screen pointermove with compact diameter, absent in capture-mode
            if _cdp_dom._candidate_browsers():
                with _cdp_dom.CdpBrowserSession(1920, 1080, offline=True) as sess:
                    assert sess.ws is not None
                    sess.ws.call("Emulation.setEmulatedMedia", {"media": "screen", "features": [{"name": "prefers-reduced-motion", "value": "no-preference"}]})
                    sess.ws.call("Page.navigate", {"url": on_html.resolve().as_uri()}, timeout=10.0)
                    for _ in range(60):
                        if sess.evaluate_json("document.readyState === 'complete' && Boolean(document.getElementById('deck-pointer-glow'))"):
                            break
                        time.sleep(0.05)
                    sess.ws.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": 420, "y": 360})
                    time.sleep(0.25)
                    live = sess.evaluate_json("""(() => {
                        const g = document.getElementById('deck-pointer-glow');
                        if (!g) return null;
                        const r = g.getBoundingClientRect();
                        return { visible: g.classList.contains('is-visible'), w: Math.round(r.width), h: Math.round(r.height) };
                    })()""")
                    self.assertIsNotNone(live)
                    self.assertTrue(live["visible"], live)
                    self.assertEqual((live["w"], live["h"]), (370, 370), live)

                    sess.goto_slide(on_html.resolve().as_uri(), 1)
                    cap = sess.evaluate_json("Boolean(document.getElementById('deck-pointer-glow'))")
                    self.assertFalse(cap)


if __name__ == "__main__":
    unittest.main()
