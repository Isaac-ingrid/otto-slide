import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import _cdp_dom
import _pptx_surfaces as psurf
import deck_shell
import html_to_pptx
import lint_deck
import verify_contrast as vc
import verify_deck

REPO_ROOT = Path(__file__).resolve().parents[1]
VS_ROOT = REPO_ROOT / "assets" / "visual-styles"
NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
}


class V040UpgradeTest(unittest.TestCase):
    def test_module_line_ceilings_surface_fallbacks_and_plate_budgets(self):
        for mod_name, limit in (("_pptx_surfaces.py", 280), ("_qr_svg.py", 260), ("_generate_style_plates.py", 340)):
            lines = (REPO_ROOT / "scripts" / mod_name).read_text(encoding="utf-8").splitlines()
            self.assertLessEqual(len(lines), limit, f"{mod_name} exceeded {limit} lines ({len(lines)})")

        # Unknown custom surface roles fall back to panel and sanitize malformed hex strings
        norm = psurf.normalize_dom_surfaces(
            [{"role": "custom-card", "x": 40, "y": 60, "w": 300, "h": 180, "rx": 16, "opacity": 1.0}],
            tokens={}, bg_hex="101222", polarity="dark",
        )
        self.assertEqual(len(norm), 1)
        self.assertEqual(norm[0]["role"], "panel")
        bad_surf = dict(norm[0], fill_hex="not-a-hex", border_hex="#123", top_rim_hex="zzzzzz")
        shapes_xml, _ = psurf.compile_surface_xml(bad_surf, 10)
        for sx in shapes_xml:
            ET.fromstring(f'<root xmlns:p="{NS["p"]}" xmlns:a="{NS["a"]}">{sx}</root>')

        catalog = json.loads((VS_ROOT / "catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(len(catalog), 9)
        seen_motifs: set[str] = set()
        for style_name, entry in catalog.items():
            seen_motifs.add(entry.get("motif"))
            t = entry["theme"]
            self.assertNotEqual(t["accent"].upper(), t["accent_2"].upper())
            self.assertGreaterEqual(vc.contrast_ratio(t["accent_2"], t["bg"]), 4.5, style_name)
            self.assertGreaterEqual(vc.contrast_ratio(t["accent_2"], t["surface"]), 4.5, style_name)
            for role in ("cover", "diagram", "reading"):
                plate = VS_ROOT / style_name / f"{role}.png"
                self.assertTrue(plate.is_file() and plate.stat().st_size <= 120 * 1024, str(plate))
        self.assertEqual(seen_motifs, {"aurora", "spatial", "pulse", "silk"})

    def test_all_eight_styles_across_eight_layouts_and_pptx_surface_z_order(self):
        slide_files = sorted((VS_ROOT / "layouts").glob("s0[1-8]-*.html"))
        self.assertEqual(len(slide_files), 8)
        slides = [
            deck_shell.parse_slide_fragment_html(f.read_text(encoding="utf-8"), default_slide_number=i, source_name=f.name)
            for i, f in enumerate(slide_files, start=1)
        ]

        def _assert_surface_z_order(pptx_file: Path, slide_idx: int, expected_prefixes: tuple[str, ...]) -> None:
            with zipfile.ZipFile(pptx_file) as zf:
                sp_tree = ET.fromstring(zf.read(f"ppt/slides/slide{slide_idx}.xml")).find("p:cSld/p:spTree", NS)
            assert sp_tree is not None
            surf_pos, txt_pos, names = [], [], []
            for pos, child in enumerate(list(sp_tree)):
                cnv = child.find(".//p:cNvPr", NS)
                sname = cnv.attrib.get("name", "") if cnv is not None else ""
                has_text = any((t.text or "").strip() for t in child.findall(".//a:t", NS))
                if sname.startswith("Surface "):
                    surf_pos.append(pos)
                    names.append(sname)
                    self.assertFalse(has_text)
                elif has_text:
                    txt_pos.append(pos)
            self.assertTrue(surf_pos and txt_pos and max(surf_pos) < min(txt_pos))
            for pref in expected_prefixes:
                self.assertTrue(any(n.startswith(pref) for n in names), f"Missing {pref!r} in slide{slide_idx}.xml")

        presets = "ice-fog mint-glass deep-aurora titanium amber cobalt orchid rose".split()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for preset in presets:
                with self.subTest(preset=preset):
                    deck_html = root / preset / "index.html"
                    deck_shell.compose_deck_file(slides, deck_html, theme={"visual_style": preset, "motion": "refined"}, lang="zh-CN")
                    lint_rep = lint_deck.lint_deck_file(deck_html, offline=True, strict_svg=True)
                    self.assertEqual(lint_rep["status"], "OK", lint_rep["errors"])
                    self.assertEqual(lint_rep["warnings"], [])
                    st_pptx = root / preset / "static-8.pptx"
                    self.assertTrue(html_to_pptx.compile_html_to_pptx(deck_html, st_pptx, no_browser=True, do_audit=True)["ok"])
                    self.assertTrue(verify_deck.verify_deliverables(deck_html, pptx_path=st_pptx, skip_render=True)["verification_ok"])

            _assert_surface_z_order(root / "mint-glass" / "static-8.pptx", 2, ("Surface Panel", "Surface TopRim", "Surface SeamLead", "Surface SeamBeacon"))
            _assert_surface_z_order(root / "mint-glass" / "static-8.pptx", 3, ("Surface SeamLead", "Surface SeamBeacon", "Surface Pill"))
            _assert_surface_z_order(root / "deep-aurora" / "static-8.pptx", 5, ("Surface Panel", "Surface TopRim", "Surface Pill"))

            # Verify chrome: "minimal" hides .vs-mast & .vs-rail consistently across static-ooxml, dom-cdp & verify_deck
            min_slides = [dict(slides[0], chrome="minimal"), slides[1]]
            min_html = root / "minimal" / "index.html"
            deck_shell.compose_deck_file(min_slides, min_html, theme={"visual_style": "mint-glass"}, lang="zh-CN")
            min_st_pptx = root / "minimal" / "static.pptx"
            self.assertTrue(html_to_pptx.compile_html_to_pptx(min_html, min_st_pptx, no_browser=True, do_audit=True)["ok"])
            with zipfile.ZipFile(min_st_pptx) as zf:
                ms1 = zf.read("ppt/slides/slide1.xml").decode("utf-8")
            self.assertNotIn("GEMINI-LOCAL-MCP", ms1)
            self.assertNotIn("THE LOCAL WORKSPACE", ms1)
            self.assertTrue(verify_deck.verify_deliverables(min_html, pptx_path=min_st_pptx, skip_render=True)["verification_ok"])

            if not html_to_pptx.ru.find_browser():
                return

            min_dom_pptx = root / "minimal" / "dom.pptx"
            self.assertTrue(html_to_pptx.compile_html_to_pptx(min_html, min_dom_pptx, no_browser=False, do_audit=True, text_grouping="block")["ok"])
            self.assertTrue(verify_deck.verify_deliverables(min_html, pptx_path=min_dom_pptx, skip_render=True)["verification_ok"])

            for dom_style in ("mint-glass", "deep-aurora"):
                src_html = root / dom_style / "index.html"
                dom_pptx = root / dom_style / "dom-8.pptx"
                dom_rep = html_to_pptx.compile_html_to_pptx(src_html, dom_pptx, no_browser=False, do_audit=True, text_grouping="block")
                self.assertTrue(dom_rep["ok"], dom_rep.get("audit"))
                _assert_surface_z_order(dom_pptx, 2, ("Surface Panel", "Surface TopRim", "Surface SeamLead", "Surface SeamBeacon"))
                _assert_surface_z_order(dom_pptx, 3, ("Surface SeamLead", "Surface SeamBeacon", "Surface Pill"))
                _assert_surface_z_order(dom_pptx, 5, ("Surface Panel", "Surface TopRim", "Surface Pill"))
                self.assertTrue(verify_deck.verify_deliverables(src_html, pptx_path=dom_pptx, skip_render=True)["verification_ok"])

            steps_pptx = root / "mint-glass" / "dom-8-steps.pptx"
            steps_rep = html_to_pptx.compile_html_to_pptx(
                root / "mint-glass" / "index.html", steps_pptx, no_browser=False, do_audit=True, text_grouping="block", expand_click_steps=True
            )
            self.assertTrue(steps_rep["ok"], steps_rep.get("audit"))
            self.assertEqual(steps_rep["slide_count"], 16)
            s6_frames = steps_rep["step_expansion"]["slide_map"]["6"]
            v_steps = verify_deck.verify_deliverables(root / "mint-glass" / "index.html", pptx_path=steps_pptx, skip_render=True)
            self.assertTrue(v_steps["verification_ok"], v_steps["issues"])
            self.assertEqual(v_steps["pptx_text_parity"]["missing"], [])
            self.assertEqual(v_steps["pptx_text_parity"]["premature"], [])

            with zipfile.ZipFile(steps_pptx) as zf:
                f_xmls = [zf.read(f"ppt/slides/slide{fn}.xml").decode("utf-8") for fn in s6_frames]
            for c_txt in ("因果批注 01", "因果批注 02", "因果批注 03"):
                self.assertNotIn(c_txt, f_xmls[0])
            self.assertTrue("因果批注 01" in f_xmls[1] and "因果批注 02" not in f_xmls[1])
            self.assertTrue("因果批注 02" in f_xmls[2] and "因果批注 01" not in f_xmls[2] and "因果批注 03" not in f_xmls[2])
            self.assertTrue("因果批注 03" in f_xmls[3] and "因果批注 01" not in f_xmls[3])

    def test_cdp_signature_is_final_proofread_roundtrip_progress_and_minimal_chrome(self):
        if not html_to_pptx.ru.find_browser():
            self.skipTest("Local Chromium/Edge not available for CDP probe")

        slide_files = sorted((VS_ROOT / "layouts").glob("s0[1-8]-*.html"))
        slides = [
            deck_shell.parse_slide_fragment_html(f.read_text(encoding="utf-8"), default_slide_number=i, source_name=f.name)
            for i, f in enumerate(slide_files, start=1)
        ]
        slides[0]["chrome"] = "minimal"

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            deck_html = root / "live" / "index.html"
            deck_shell.compose_deck_file(slides, deck_html, theme={"visual_style": "deep-aurora", "motion": "refined"}, lang="zh-CN")
            no_prog_html = root / "noprog" / "index.html"
            deck_shell.compose_deck_file(slides[:2], no_prog_html, theme={"visual_style": "mint-glass", "progress_bar": False}, lang="zh-CN")

            deck_url = deck_html.resolve().as_uri()
            with _cdp_dom.CdpBrowserSession(1920, 1080, offline=True) as sess:
                assert sess.ws is not None
                sess.ws.call("Emulation.setEmulatedMedia", {"media": "screen", "features": [{"name": "prefers-reduced-motion", "value": "no-preference"}]})

                sess.goto_slide(deck_url, 5)
                cap5 = sess.evaluate_json("""(() => {
                    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'e', bubbles: true }));
                    const sig = document.querySelector('.slide.is-active [data-signature="seam-sweep"]');
                    return {
                        capture: document.body.classList.contains('capture-mode'),
                        isFinal: sig ? sig.classList.contains('is-final') : false,
                        clipPath: sig ? getComputedStyle(sig).clipPath : '',
                        editMode: window.deckApi.isEditMode(),
                        progressDisplay: getComputedStyle(document.getElementById('deck-progress')).display,
                        proofDisplay: getComputedStyle(document.getElementById('deck-proofbar')).display,
                    };
                })()""")
                self.assertTrue(cap5["capture"] and cap5["isFinal"] and not cap5["editMode"])
                self.assertEqual((cap5["clipPath"], cap5["progressDisplay"], cap5["proofDisplay"]), ("none", "none", "none"))

                sess.ws.call("Page.navigate", {"url": deck_url})
                deadline = time.monotonic() + 8.0
                while time.monotonic() < deadline:
                    if sess.evaluate_json("document.readyState === 'complete' && Boolean(window.deckApi)"):
                        break
                    time.sleep(0.05)

                live_res = sess.evaluate_json("""(() => {
                    const mastDisp = getComputedStyle(document.querySelector('.slide[data-slide="1"] .vs-mast')).display;
                    const railDisp = getComputedStyle(document.querySelector('.slide[data-slide="1"] .vs-rail')).display;
                    const p1 = window.deckApi.progressPercent();

                    // Exercise overview grid & pulse-packet before exporting proofread HTML to prove zero runtime DOM residue
                    window.deckApi.toggleOverview(true);
                    window.deckApi.toggleOverview(false);

                    window.deckApi.goTo(5, { instant: false, revealAll: false });
                    window.deckApi.settle();
                    const s5 = document.querySelector('.slide[data-slide="5"]');
                    const seamEl = s5.querySelector('[data-signature="seam-sweep"]');
                    const pendingBeforeClick = s5.classList.contains('has-seam-pending') && !seamEl.classList.contains('is-final');
                    window.deckApi.stepForward();
                    window.deckApi.settle();
                    const finalAfterClick = seamEl.classList.contains('is-final') && !s5.classList.contains('has-seam-pending');

                    window.deckApi.goTo(6, { instant: false, revealAll: false });
                    window.deckApi.settle();
                    const c1 = document.querySelector('.slide[data-slide="6"] [data-step-callout="1"]');
                    const c2 = document.querySelector('.slide[data-slide="6"] [data-step-callout="2"]');
                    const step0Hidden = c1.classList.contains('is-callout-hidden') && c2.classList.contains('is-callout-hidden');
                    window.deckApi.stepForward();
                    const step1State = c1.classList.contains('is-callout-active') && c2.classList.contains('is-callout-hidden');
                    window.deckApi.stepForward();
                    const step2State = c1.classList.contains('is-callout-hidden') && c2.classList.contains('is-callout-active');

                    window.deckApi.goTo(8, { instant: true });
                    const p8 = window.deckApi.progressPercent();
                    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'e', bubbles: true, cancelable: true }));
                    const editOn = window.deckApi.isEditMode();
                    const h2 = document.querySelector('.slide[data-slide="8"] h2');
                    h2.focus();
                    h2.textContent = '一键离线校对完成，双端同步交付。';
                    h2.dispatchEvent(new Event('input', { bubbles: true }));
                    for (const k of [' ', 'ArrowRight', 'b', 'p']) {
                        h2.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, cancelable: true }));
                    }
                    const slideDuringTyping = window.deckApi.current();
                    const blackoutDuringTyping = window.deckApi.isBlackout();
                    const editCount = window.deckApi.editCount();
                    const exported = window.deckApi.exportEditedHtml();
                    h2.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
                    const editOffAfterEsc = !window.deckApi.isEditMode();

                    window.dispatchEvent(new Event('beforeprint'));
                    const allFinalOnPrint = Array.from(document.querySelectorAll('[data-signature]')).every(n => n.classList.contains('is-final'));

                    return {
                        mastDisp, railDisp, p1, p8, pendingBeforeClick, finalAfterClick,
                        step0Hidden, step1State, step2State, editOn, slideDuringTyping, blackoutDuringTyping,
                        editCount, exported, editOffAfterEsc, allFinalOnPrint,
                    };
                })()""")
                self.assertEqual((live_res["mastDisp"], live_res["railDisp"]), ("none", "none"))
                self.assertAlmostEqual(live_res["p1"], 12.5, places=2)
                self.assertAlmostEqual(live_res["p8"], 100.0, places=2)
                for flag in ("pendingBeforeClick", "finalAfterClick", "step0Hidden", "step1State", "step2State", "editOn", "editOffAfterEsc", "allFinalOnPrint"):
                    self.assertTrue(live_res[flag], flag)
                self.assertEqual(live_res["slideDuringTyping"], 8)
                self.assertFalse(live_res["blackoutDuringTyping"])
                self.assertEqual(live_res["editCount"], 1)

                # Proofread HTML export roundtrip: real newline after DOCTYPE, lint_deck OK, html_to_pptx + verify_deck OK
                exported_html: str = live_res["exported"]
                self.assertTrue(exported_html.startswith("<!DOCTYPE html>\n<html"), exported_html[:48])
                self.assertNotIn("<!DOCTYPE html>\\n", exported_html[:48])
                proof_path = root / "live" / "proofread.html"
                proof_pptx = root / "live" / "proofread.pptx"
                proof_path.write_text(exported_html, encoding="utf-8")
                p_lint = lint_deck.lint_deck_file(proof_path, offline=True, strict_svg=True)
                self.assertEqual(p_lint["status"], "OK", p_lint["errors"])
                self.assertEqual(p_lint["warnings"], [])
                p_comp = html_to_pptx.compile_html_to_pptx(proof_path, proof_pptx, no_browser=False, do_audit=True, text_grouping="block")
                self.assertTrue(p_comp["ok"], p_comp.get("audit"))
                self.assertTrue(verify_deck.verify_deliverables(proof_path, pptx_path=proof_pptx, skip_render=True)["verification_ok"])

                sess.ws.call("Page.navigate", {"url": no_prog_html.resolve().as_uri()})
                deadline = time.monotonic() + 8.0
                while time.monotonic() < deadline:
                    if sess.evaluate_json("document.readyState === 'complete' && Boolean(window.deckApi)"):
                        break
                    time.sleep(0.05)
                self.assertEqual(sess.evaluate_json("getComputedStyle(document.getElementById('deck-progress')).display"), "none")

    def test_rag_sandbox_practical_comparison_decks_in_mint_glass_and_deep_aurora(self):
        chosen = [
            "s01-signal-cover.html", "s02-icon-flow.html", "s04-spatial-stack.html",
            "s05-light-seam-compare.html", "s07-data-direct-callout.html", "s08-terminal-qr-closing.html",
        ]
        slides = [
            deck_shell.parse_slide_fragment_html((VS_ROOT / "layouts" / fn).read_text(encoding="utf-8"), default_slide_number=i, source_name=fn)
            for i, fn in enumerate(chosen, start=1)
        ]
        use_dom = bool(html_to_pptx.ru.find_browser())
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for style_name in ("mint-glass", "deep-aurora"):
                with self.subTest(style=style_name):
                    out_html = root / style_name / "web" / "index.html"
                    out_pptx = root / style_name / "dist" / "rag-sandbox.pptx"
                    deck_shell.compose_deck_file(
                        slides, out_html, title="企业级 RAG 检索与本机代码沙箱安全边界",
                        theme={"visual_style": style_name, "motion": "refined"}, lang="zh-CN",
                    )
                    l_rep = lint_deck.lint_deck_file(out_html, offline=True, strict_svg=True)
                    self.assertEqual((l_rep["status"], l_rep["warnings"]), ("OK", []), l_rep["errors"])
                    self.assertTrue(html_to_pptx.compile_html_to_pptx(out_html, out_pptx, no_browser=not use_dom, do_audit=True, text_grouping="block")["ok"])
                    self.assertTrue(verify_deck.verify_deliverables(out_html, pptx_path=out_pptx, skip_render=True)["verification_ok"])


if __name__ == "__main__":
    unittest.main()
