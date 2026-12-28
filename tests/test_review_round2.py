#!/usr/bin/env python3
"""Round-2 review regression suite: bidirectional step parity, nested <section>, atomic audit publish,
empty slide filters, offline CDP fail-closed, budgeted verify_deck error reporting, 4-state CSS colors,
OpenAI 3:4 --fit crop CLI, s01 --ts-h1 token wiring, semantic block runs, and overview computed styles.
"""
from __future__ import annotations

from pathlib import Path
import io
import json
import sys
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _cdp_dom as cdp_dom
import _color_oklch as okc
import _pptx_ooxml as ooxml
import deck_shell
import gen_image_api
import html_to_pptx
import lint_deck
import media_tools
import verify_contrast
import verify_deck


def _build_two_frame_fixture(td_path: Path) -> tuple[Path, Path]:
    deck_html = td_path / "two-frame.html"
    out_pptx = td_path / "two-frame.pptx"
    theme = verify_contrast.resolve_slide_theme("corporate", "paired")
    deck_shell.compose_deck_file(
        [
            {
                "slide_number": 1,
                "include_header": False,
                "notes": "Opening presenter note for frame one.",
                "html": (
                    "<h1>Overview Stage</h1>"
                    "<p>Baseline architecture facts.</p>"
                    '<p data-anim-trigger="click" data-anim-order="1">Confidential Final Verdict</p>'
                ),
            }
        ],
        deck_html,
        theme=theme,
    )
    res = html_to_pptx.compile_html_to_pptx(
        deck_html, out_pptx, no_browser=True, expand_click_steps=True, do_audit=True
    )
    if not res["ok"]:
        raise AssertionError(f"fixture compile failed: {res}")
    return deck_html, out_pptx


class TestReviewRound2Regressions(unittest.TestCase):
    def test_mf1a_premature_step_reveal_on_first_frame_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            deck_html, valid_pptx = _build_two_frame_fixture(td_path)
            self.assertTrue(verify_deck.verify_deliverables(deck_html, pptx_path=valid_pptx, skip_render=True)["verification_ok"])

            leaked_pptx = td_path / "leaked-frame1.pptx"
            with zipfile.ZipFile(valid_pptx, "r") as zin, zipfile.ZipFile(leaked_pptx, "w") as zout:
                s2_bytes = zin.read("ppt/slides/slide2.xml")
                for info in zin.infolist():
                    raw = s2_bytes if info.filename == "ppt/slides/slide1.xml" else zin.read(info.filename)
                    zout.writestr(info, raw)

            rep = verify_deck.verify_deliverables(deck_html, pptx_path=leaked_pptx, skip_render=True)
            self.assertFalse(rep["verification_ok"])
            self.assertTrue(
                any("pptx-premature-text" in i and "Confidential Final Verdict" in i for i in rep["issues"]),
                rep["issues"],
            )

    def test_mf1b_missing_first_frame_speaker_notes_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            deck_html, valid_pptx = _build_two_frame_fixture(td_path)

            no_notes_pptx = td_path / "missing-notes.pptx"
            with zipfile.ZipFile(valid_pptx, "r") as zin, zipfile.ZipFile(no_notes_pptx, "w") as zout:
                for info in zin.infolist():
                    if "notesSlide" in info.filename:
                        continue
                    raw = zin.read(info.filename)
                    if info.filename == "ppt/slides/_rels/slide1.xml.rels":
                        txt = raw.decode("utf-8")
                        txt = txt.replace(
                            '<Relationship Id="rIdNotes" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide1.xml"/>',
                            "",
                        )
                        raw = txt.encode("utf-8")
                    zout.writestr(info, raw)

            rep = verify_deck.verify_deliverables(deck_html, pptx_path=no_notes_pptx, skip_render=True)
            self.assertFalse(rep["verification_ok"])
            self.assertTrue(any("pptx-missing-notes" in i for i in rep["issues"]), rep["issues"])

    def test_mf1c_unexpected_first_frame_transition_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            deck_html, valid_pptx = _build_two_frame_fixture(td_path)

            bad_trans_pptx = td_path / "unexpected-fade.pptx"
            with zipfile.ZipFile(valid_pptx, "r") as zin, zipfile.ZipFile(bad_trans_pptx, "w") as zout:
                for info in zin.infolist():
                    raw = zin.read(info.filename)
                    if info.filename == "ppt/slides/slide1.xml":
                        raw = raw.decode("utf-8").replace(
                            "</p:sld>", '<p:transition spd="med"><p:fade/></p:transition></p:sld>'
                        ).encode("utf-8")
                    zout.writestr(info, raw)

            rep = verify_deck.verify_deliverables(deck_html, pptx_path=bad_trans_pptx, skip_render=True)
            self.assertFalse(rep["verification_ok"])
            self.assertTrue(any("pptx-transition-mismatch" in i for i in rep["issues"]), rep["issues"])

    def test_mf2_nested_section_inside_slide_preserves_content_and_click_steps(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            deck_html = td_path / "nested-section.html"
            out_pptx = td_path / "nested-section.pptx"
            deck_shell.compose_deck_file(
                [
                    {
                        "slide_number": 1,
                        "include_header": False,
                        "html": '<h1>Overview</h1><section><p>Context</p></section><p data-anim-trigger="click">Conclusion</p>',
                    }
                ],
                deck_html,
                theme=verify_contrast.resolve_slide_theme("corporate", "paired"),
            )
            l_rep = lint_deck.lint_deck_file(deck_html, offline=True, strict_svg=True)
            self.assertEqual(l_rep["status"], "OK", l_rep["errors"])
            self.assertEqual(l_rep["slide_count"], 1)

            c_res = html_to_pptx.compile_html_to_pptx(
                deck_html, out_pptx, no_browser=True, expand_click_steps=True, do_audit=True
            )
            self.assertTrue(c_res["ok"], c_res)
            self.assertEqual(c_res["slide_count"], 2)

            v_rep = verify_deck.verify_deliverables(deck_html, pptx_path=out_pptx, skip_render=True)
            self.assertTrue(v_rep["verification_ok"], v_rep["issues"])
            self.assertEqual(v_rep["pptx_text_parity"]["checked_slides"], [1, 2])

    def test_mf3_failed_audit_never_overwrites_existing_valid_pptx(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            _, target_pptx = _build_two_frame_fixture(td_path)
            sentinel = target_pptx.read_bytes()

            oob_manifest = td_path / "oob-manifest.json"
            oob_manifest.write_text(
                json.dumps({
                    "title": "Out of Canvas Deck",
                    "canvas": {"width": 1920, "height": 1080},
                    "slides": [{
                        "title": "Valid Heading",
                        "elements": [{
                            "kind": "text", "tag": "p", "text": "Offscreen Box",
                            "x": 2100.0, "y": 240.0, "w": 320.0, "h": 60.0, "fs": 28.0, "color": "1E293B",
                        }],
                    }],
                }),
                encoding="utf-8",
            )
            bad_res = html_to_pptx.build_pptx_from_manifest(oob_manifest, target_pptx, do_audit=True)
            self.assertFalse(bad_res["ok"])
            self.assertFalse(bad_res["published"])
            self.assertTrue(any("pptx-out-of-canvas" in i for i in bad_res["audit"]["issues"]), bad_res["audit"])
            self.assertEqual(target_pptx.read_bytes(), sentinel)

            # Dropped missing image in HTML compile also preserves existing target_pptx
            missing_img_html = td_path / "missing-img.html"
            deck_shell.compose_deck_file(
                [{"slide_number": 1, "html": '<h1>Missing Asset</h1><img src="nonexistent.png" alt="missing"/>'}],
                missing_img_html,
                theme=verify_contrast.resolve_slide_theme("corporate", "paired"),
            )
            bad_html_res = html_to_pptx.compile_html_to_pptx(
                missing_img_html, target_pptx, no_browser=True, do_audit=True
            )
            self.assertFalse(bad_html_res["ok"])
            self.assertFalse(bad_html_res["published"])
            self.assertEqual(target_pptx.read_bytes(), sentinel)

            # Explicit do_audit=False (--no-audit) allows writing un-audited output
            un_audited = td_path / "unaudited.pptx"
            raw_res = html_to_pptx.build_pptx_from_manifest(oob_manifest, un_audited, do_audit=False)
            self.assertTrue(raw_res["ok"])
            self.assertTrue(raw_res["published"])
            self.assertTrue(un_audited.is_file())

    def test_sf1_nonexistent_slides_filter_fails_without_verifying_whole_deck(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            deck_html, exp_pptx = _build_two_frame_fixture(td_path)
            rep = verify_deck.verify_deliverables(
                deck_html, pptx_path=exp_pptx, slides_filter={99}, skip_render=True
            )
            self.assertFalse(rep["verification_ok"])
            self.assertEqual(rep["pptx_text_parity"]["checked_slides"], [])
            self.assertEqual(rep["tier_status"]["pptx_text_parity"]["status"], "skipped")
            self.assertTrue(any("invalid --slides filter" in i for i in rep["issues"]), rep["issues"])

    def test_sf2_offline_cdp_isolation_failure_stops_before_navigation(self) -> None:
        fake_ws = mock.MagicMock()

        def _call_side_effect(method: str, params: dict | None = None, **kw: object) -> dict:
            if method == "Network.emulateNetworkConditions":
                raise RuntimeError("Network domain disabled")
            if method == "Page.navigate":
                raise AssertionError("Page.navigate must never run after offline isolation failure")
            return {}

        fake_ws.call.side_effect = _call_side_effect
        fake_proc = mock.MagicMock()
        fake_proc.poll.return_value = None
        fake_proc.pid = 99999
        fake_proc.stderr = None

        def _write_port_and_return_proc(cmd: list[str], **kw: object) -> mock.MagicMock:
            for arg in cmd:
                if arg.startswith("--user-data-dir="):
                    (Path(arg.split("=", 1)[1]) / "DevToolsActivePort").write_text("9222\n/devtools/browser/1\n", encoding="utf-8")
            return fake_proc

        with (
            mock.patch.object(cdp_dom.subprocess, "Popen", side_effect=_write_port_and_return_proc),
            mock.patch.object(cdp_dom.subprocess, "run", return_value=mock.MagicMock(returncode=0)),
            mock.patch.object(cdp_dom, "_open_page_ws", return_value="ws://127.0.0.1:9222/devtools/page/1"),
            mock.patch.object(cdp_dom, "_MiniWebSocket", return_value=fake_ws),
        ):
            sess = cdp_dom.CdpBrowserSession(1280, 720, executable_path="fake-chrome", offline=True)
            with self.assertRaises(RuntimeError) as ctx:
                sess.__enter__()
            self.assertIn("offline network isolation failed", str(ctx.exception))

            with tempfile.TemporaryDirectory() as td:
                td_path = Path(td)
                deck_html = td_path / "offline-fallback.html"
                out_pptx = td_path / "offline-fallback.pptx"
                deck_shell.compose_deck_file(
                    [{"slide_number": 1, "html": "<h1>Offline Fallback</h1>"}],
                    deck_html,
                    theme=verify_contrast.resolve_slide_theme("corporate", "paired"),
                )
                with (
                    mock.patch.object(html_to_pptx, "HAS_PLAYWRIGHT", False),
                    mock.patch.object(html_to_pptx.ru, "find_browser", return_value="fake-chrome"),
                    mock.patch.object(cdp_dom, "_candidate_browsers", return_value=["fake-chrome"]),
                ):
                    c_res = html_to_pptx.compile_html_to_pptx(deck_html, out_pptx, no_browser=False, do_audit=True)
                self.assertTrue(c_res["ok"])
                self.assertEqual(c_res["actual_mode"], "static-ooxml")
                self.assertTrue(
                    any("offline network isolation failed" in w for w in c_res["warnings"]),
                    c_res["warnings"],
                )

    def test_sf3_corrupt_xml_and_opc_budget_in_verify_deck_return_structured_report(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            deck_html, valid_pptx = _build_two_frame_fixture(td_path)
            corrupt_pptx = td_path / "corrupt-slide.pptx"
            with zipfile.ZipFile(valid_pptx, "r") as zin, zipfile.ZipFile(corrupt_pptx, "w") as zout:
                for info in zin.infolist():
                    raw = b"<p:sld><broken></p:sld>" if info.filename == "ppt/slides/slide1.xml" else zin.read(info.filename)
                    zout.writestr(info, raw)

            rep = verify_deck.verify_deliverables(deck_html, pptx_path=corrupt_pptx, skip_render=True)
            self.assertFalse(rep["verification_ok"])
            self.assertEqual(rep["tier_status"]["structural_pptx"]["status"], "failed")
            self.assertEqual(rep["tier_status"]["pptx_text_parity"]["status"], "skipped")
            self.assertTrue(any("Malformed XML in ppt/slides/slide1.xml" in i for i in rep["issues"]), rep["issues"])

            budget_audit = ooxml.audit_compiled_pptx(
                valid_pptx, expected_slides=2, expected_w_emu=1920 * 6350, expected_h_emu=1080 * 6350,
                max_xml_part_bytes=128,
            )
            self.assertFalse(budget_audit["ok"])
            self.assertTrue(budget_audit["fatal_package_error"])
            self.assertTrue(any("exceeds budget" in i for i in budget_audit["issues"]), budget_audit["issues"])

    def test_sf4_hex4_and_hsla_colors_match_between_theme_and_static_pptx(self) -> None:
        bg = "#000000"
        self.assertEqual(okc.normalize_css_color_hex("#f008", bg_hex=bg), "#880000")
        self.assertEqual(okc.normalize_css_color_hex("hsla(0, 100%, 50%, 0.5)", bg_hex=bg), "#800000")

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            deck_html = td_path / "colors.html"
            out_pptx = td_path / "colors.pptx"
            deck_shell.compose_deck_file(
                [
                    {
                        "slide_number": 1,
                        "bg": "#000000",
                        "polarity": "dark",
                        "include_header": False,
                        "html": (
                            '<h1 style="color:#f008">Alpha Hex Heading</h1>'
                            '<p style="color:hsla(0, 100%, 50%, 0.5)">HSLA Copy</p>'
                            '<p style="color:not-a-valid-color">Fallback Ink Copy</p>'
                            '<svg viewBox="0 0 240 100" role="img" aria-labelledby="ct cd">'
                            '<title id="ct">Alpha Paint</title><desc id="cd">Transparent stroke vs hex4 fill.</desc>'
                            '<rect x="10" y="10" width="90" height="60" fill="#f008" stroke="transparent" stroke-width="4"/>'
                            "</svg>"
                        ),
                    }
                ],
                deck_html,
                theme={"bg": "#000000", "ink": "#F4F7FB", "accent": "#7AA2F7", "polarity": "dark"},
            )
            res = html_to_pptx.compile_html_to_pptx(deck_html, out_pptx, no_browser=True, do_audit=True)
            self.assertTrue(res["ok"], res)
            self.assertTrue(any("invalid CSS color" in w for w in res["warnings"]), res["warnings"])
            with zipfile.ZipFile(out_pptx, "r") as zf:
                s1_xml = zf.read("ppt/slides/slide1.xml").decode("utf-8").upper()
            self.assertIn('VAL="880000"', s1_xml)
            self.assertIn('VAL="800000"', s1_xml)
            self.assertNotIn("<A:LN", s1_xml)

    def test_ux1_ux2_ux3_and_overview_computed_styles(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            # UX-1: OpenAI 3:4 plan explicitly flags 2:3 mismatch & --fit crop CLI works
            with mock.patch.dict("os.environ", {"OPENAI_API_KEY": "sk-dummy"}, clear=True):
                plan = gen_image_api.build_request_plan(prompt="Editorial poster", ratio="3:4", provider="openai")
            self.assertEqual(plan["size"], "1024x1536")
            self.assertFalse(plan["exact_ratio_match"])
            self.assertIn("--fit crop", plan["packaging_hint"] or "")

            if media_tools.HAS_PILLOW and media_tools.Image is not None:
                ref_dir = td_path / "assets" / "reference"
                ref_dir.mkdir(parents=True)
                media_tools.Image.new("RGB", (1024, 1536), (30, 64, 175)).save(ref_dir / "s1.png")
                with mock.patch("sys.stdout", io.StringIO()):
                    rc = media_tools.main(["export-images", "--deck", str(td_path), "--ratio", "3:4", "--fit", "crop"])
                self.assertEqual(rc, 0)
                with media_tools.Image.open(td_path / "dist" / "images" / "01.png") as exported_im:
                    self.assertEqual(exported_im.size, (1080, 1440))

            # UX-2: s01-editorial-cover.html honors --ts-h1 token in both HTML and static PPTX
            s01_frag = deck_shell.parse_slide_fragment_html(
                (ROOT / "assets" / "layouts" / "s01-editorial-cover.html").read_text(encoding="utf-8"), 1
            )
            s01_html = td_path / "s01-token.html"
            s01_pptx = td_path / "s01-token.pptx"
            theme = verify_contrast.resolve_slide_theme("corporate", "paired")
            theme["tokens"]["--ts-h1"] = "76px"
            deck_shell.compose_deck_file([s01_frag], s01_html, theme=theme)
            s01_res = html_to_pptx.compile_html_to_pptx(s01_html, s01_pptx, no_browser=True, do_audit=True)
            self.assertTrue(s01_res["ok"], s01_res)
            with zipfile.ZipFile(s01_pptx, "r") as zf:
                s01_xml = zf.read("ppt/slides/slide1.xml").decode("utf-8")
            self.assertIn('sz="3800"', s01_xml)

            # UX-3 & Section 4: live browser CDP block runs + overview cloned #id computed style
            if html_to_pptx.ru.find_browser():
                blk_html = td_path / "block-and-overview.html"
                blk_pptx = td_path / "block-runs.pptx"
                deck_shell.compose_deck_file(
                    [
                        {
                            "slide_number": 1,
                            "include_header": False,
                            "css": "#callout { color: rgb(180, 35, 42); font-weight: 800; }",
                            "html": (
                                "<h1>Semantic Block Runs</h1>"
                                '<p id="callout">先验证<strong style="color:#1d4ed8">依赖</strong>再派发</p>'
                            ),
                        }
                    ],
                    blk_html,
                    theme=verify_contrast.resolve_slide_theme("corporate", "paired"),
                )
                with mock.patch.object(html_to_pptx, "HAS_PLAYWRIGHT", False):
                    blk_res = html_to_pptx.compile_html_to_pptx(
                        blk_html, blk_pptx, no_browser=False, text_grouping="block", do_audit=True
                    )
                self.assertTrue(blk_res["ok"], blk_res)
                self.assertEqual(blk_res["actual_mode"], "dom-cdp")
                ns = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main", "a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
                with zipfile.ZipFile(blk_pptx, "r") as zf:
                    s_root = ET.fromstring(zf.read("ppt/slides/slide1.xml"))
                sp_list = s_root.findall(".//p:sp", ns)
                self.assertEqual(len(sp_list), 2, "expected 1 heading shape + 1 merged paragraph shape")
                p_runs = sp_list[1].findall(".//a:r", ns)
                self.assertEqual([r.find("a:t", ns).text for r in p_runs], ["先验证", "依赖", "再派发"])  # type: ignore[union-attr]
                self.assertEqual(p_runs[1].find("a:rPr/a:solidFill/a:srgbClr", ns).get("val"), "1D4ED8")  # type: ignore[union-attr]

                with cdp_dom.CdpBrowserSession(1920, 1080) as sess:
                    assert sess.ws is not None
                    sess.ws.call("Page.navigate", {"url": blk_html.resolve().as_uri()})
                    ov_style = sess.evaluate_json(
                        """new Promise(resolve => {
                          const wait = () => {
                            const btn = document.getElementById('deck-grid-btn');
                            if (document.readyState !== 'complete' || !btn) return setTimeout(wait, 30);
                            btn.click();
                            const cloned = document.querySelector('#deck-overview [id^="callout-ov"]');
                            resolve({
                              id: cloned ? cloned.id : '',
                              color: cloned ? getComputedStyle(cloned).color : ''
                            });
                          };
                          wait();
                        })"""
                    )
                    self.assertEqual(ov_style["id"], "callout-ov1")
                    self.assertEqual(ov_style["color"], "rgb(180, 35, 42)")


if __name__ == "__main__":
    unittest.main()
