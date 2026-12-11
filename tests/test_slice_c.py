#!/usr/bin/env python3
"""Slice C unit tests: SVG primitive cross-slide `!!morph`, web-stage `data-focus-step` spotlight
and static-safe `data-count-up` KPI easing, and optional `--expand-click-steps` PPTX export.
"""
from __future__ import annotations

from pathlib import Path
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
import deck_shell
import extract_pptx_lite
import html_to_pptx
import lint_deck
import verify_contrast
import verify_deck


def _slide_bang_names(pptx_path: Path) -> list[list[str]]:
    ns = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main"}
    per_slide: list[list[str]] = []
    with zipfile.ZipFile(pptx_path, "r") as zf:
        idx = 1
        while f"ppt/slides/slide{idx}.xml" in zf.namelist():
            sroot = ET.fromstring(zf.read(f"ppt/slides/slide{idx}.xml"))
            bangs: list[str] = []
            for path_q in (".//p:sp/p:nvSpPr/p:cNvPr", ".//p:cxnSp/p:nvCxnSpPr/p:cNvPr", ".//p:pic/p:nvPicPr/p:cNvPr"):
                for cnv in sroot.findall(path_q, ns):
                    nm = cnv.get("name", "")
                    if nm.startswith("!!"):
                        bangs.append(nm)
            per_slide.append(sorted(bangs))
            idx += 1
    return per_slide


class TestSliceCSvgMorphSpotlightAndStepExpansion(unittest.TestCase):
    def test_svg_primitive_morph_pairing_and_negative_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            theme = verify_contrast.resolve_slide_theme("corporate", "paired")

            # 1. Valid SVG <rect>, <path>, <line>, and <text> -> SVG / HTML Morph across 3 slides
            valid_html = td_path / "svg-morph-valid.html"
            deck_shell.compose_deck_file(
                [
                    {
                        "slide_number": 1,
                        "include_header": False,
                        "html": """<h1>Global Topology</h1>
<svg viewBox="0 0 1200 420" role="img" aria-labelledby="sm1-t sm1-d">
  <title id="sm1-t">Global pipeline</title>
  <desc id="sm1-d">Overview with Dispatch Gate node.</desc>
  <rect data-morph-id="gate-box" x="120" y="110" width="320" height="180" rx="16" fill="var(--surface)" stroke="var(--accent)" stroke-width="4"/>
  <path data-morph-id="gate-wave" d="M 460 200 C 560 120, 660 280, 760 200" fill="none" stroke="var(--accent)" stroke-width="4"/>
  <line data-morph-id="gate-spine" x1="780" y1="200" x2="1040" y2="200" stroke="var(--ink)" stroke-width="3"/>
  <text data-morph-id="gate-label" x="280" y="210" text-anchor="middle" fill="var(--accent)" font-size="32" font-weight="800">Dispatch Gate</text>
</svg>""",
                    },
                    {
                        "slide_number": 2,
                        "transition": "morph",
                        "include_header": False,
                        "html": """<h2>Expanded Gate Internals</h2>
<svg viewBox="0 0 1200 480" role="img" aria-labelledby="sm2-t sm2-d">
  <title id="sm2-t">Expanded gate</title>
  <desc id="sm2-d">Zoomed Dispatch Gate state machine.</desc>
  <rect data-morph-id="gate-box" x="80" y="60" width="760" height="340" rx="22" fill="var(--surface)" stroke="var(--accent)" stroke-width="5"/>
  <path data-morph-id="gate-wave" d="M 140 310 C 300 180, 520 380, 760 240" fill="none" stroke="var(--accent)" stroke-width="4"/>
  <line data-morph-id="gate-spine" x1="860" y1="230" x2="1120" y2="230" stroke="var(--ink)" stroke-width="4"/>
  <text data-morph-id="gate-label" x="460" y="140" text-anchor="middle" fill="var(--accent)" font-size="38" font-weight="800">Dispatch Gate</text>
</svg>""",
                    },
                    {
                        "slide_number": 3,
                        "transition": "morph",
                        "include_header": False,
                        "html": '<h2 data-morph-id="gate-label" style="white-space:nowrap">Dispatch Gate Guarantees</h2><p>SVG label promoted smoothly into the Slide 3 HTML heading.</p>',
                    },
                ],
                valid_html,
                theme=theme,
            )
            self.assertEqual(lint_deck.lint_deck_file(valid_html, offline=True, strict_svg=True)["status"], "OK")

            for no_br, out_name in ((True, "svg-morph-static.pptx"), (False, "svg-morph-dom.pptx")):
                if not no_br and not html_to_pptx.ru.find_browser():
                    continue
                out_p = td_path / out_name
                res = html_to_pptx.compile_html_to_pptx(valid_html, out_p, no_browser=no_br, do_audit=True)
                self.assertTrue(res["ok"], res.get("audit"))
                self.assertEqual(res["diagnostics"], [], f"mode={res['mode']} diags={res['diagnostics']}")
                self.assertEqual(res["audit"]["morph_transitions"], 2)
                bangs = _slide_bang_names(out_p)
                self.assertEqual(bangs[0], ["!!gate-box", "!!gate-label", "!!gate-spine", "!!gate-wave"])
                self.assertEqual(bangs[1], ["!!gate-box", "!!gate-label", "!!gate-spine", "!!gate-wave"])
                self.assertEqual(bangs[2], ["!!gate-label"])

            # 2. Negative diagnostics: <svg>, <g>, cross-HTML/SVG duplicate, and mismatched kind
            neg_html = td_path / "svg-morph-neg.html"
            deck_shell.compose_deck_file(
                [
                    {
                        "slide_number": 1,
                        "include_header": False,
                        "html": """<p data-morph-id="dup-id">HTML duplicate</p>
<svg data-morph-id="root-svg-id" viewBox="0 0 600 240" role="img" aria-labelledby="n1-t n1-d">
  <title id="n1-t">Negative checks</title><desc id="n1-d">Invalid SVG morph anchors.</desc>
  <g data-morph-id="group-id"><rect x="20" y="20" width="120" height="80" fill="var(--surface)"/></g>
  <rect data-morph-id="dup-id" x="180" y="20" width="120" height="80" fill="var(--surface)"/>
  <rect data-morph-id="mismatch-id" x="340" y="20" width="120" height="80" fill="var(--surface)"/>
</svg>""",
                    },
                    {
                        "slide_number": 2,
                        "transition": "morph",
                        "include_header": False,
                        "html": '<h2 data-morph-id="mismatch-id" style="white-space:nowrap">Mismatched HTML Text</h2>',
                    },
                ],
                neg_html,
                theme=theme,
            )
            for no_br, out_name in ((True, "neg-static.pptx"), (False, "neg-dom.pptx")):
                if not no_br and not html_to_pptx.ru.find_browser():
                    continue
                neg_p = td_path / out_name
                neg_res = html_to_pptx.compile_html_to_pptx(neg_html, neg_p, no_browser=no_br, do_audit=True)
                self.assertTrue(neg_res["ok"], neg_res.get("audit"))
                self.assertEqual(neg_res["audit"]["morph_transitions"], 0)
                reasons = {(d["slide"], d["morph_id"], d["reason"]) for d in neg_res["diagnostics"]}
                self.assertIn((1, "root-svg-id", "no_editable_textbox"), reasons)
                self.assertIn((1, "group-id", "multiple_candidates"), reasons)
                self.assertIn((1, "dup-id", "duplicate_morph_id"), reasons)
                self.assertIn((2, "mismatch-id", "mismatched_morph_kind"), reasons)

    def test_expand_click_steps_pptx_and_web_spotlight_countup_runtime(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            theme = verify_contrast.resolve_slide_theme("tokyo", "cyber")
            theme["motion"] = "refined"
            deck_html = td_path / "progressive-deck.html"
            deck_shell.compose_deck_file(
                [
                    {
                        "slide_number": 1,
                        "include_header": False,
                        "html": '<h1 data-morph-id="hero" style="white-space:nowrap">Throughput Overview</h1><div class="ed-kpi" id="kpi-box" data-count-up="320" data-count-from="400">1,280 req/s</div>',
                    },
                    {
                        "slide_number": 2,
                        "include_header": False,
                        "notes": 'Walk through Stage A & Stage B <atomic> "gate" first.',
                        "html": """<h2 data-morph-id="hero" style="white-space:nowrap">Progressive Gate Walkthrough</h2>
<svg viewBox="0 0 900 240" role="img" aria-labelledby="pg-t pg-d">
  <title id="pg-t">Two-stage focus spotlight</title>
  <desc id="pg-d">Stage A and Stage B focus groups.</desc>
  <g id="focus-a" data-focus-step="1">
    <rect x="40" y="40" width="340" height="140" rx="14" fill="var(--surface)" stroke="var(--accent)" stroke-width="4"/>
    <text x="210" y="120" text-anchor="middle" fill="var(--ink)" font-size="28" font-weight="700">Stage A: Ingress</text>
  </g>
  <g id="focus-b" data-focus-step="2">
    <rect x="480" y="40" width="360" height="140" rx="14" fill="var(--surface)" stroke="var(--status-ok)" stroke-width="4"/>
    <text x="660" y="120" text-anchor="middle" fill="var(--ink)" font-size="28" font-weight="700">Stage B: Commit</text>
  </g>
</svg>
<p id="step1-note" data-anim-trigger="click" data-anim-order="1" style="margin-top:24px">Step 1 callout: Ingress validates SHA-256 token.</p>
<p id="step2-note" data-anim-trigger="click" data-anim-order="2" style="margin-top:20px">Step 2 callout: Commit writes atomic receipt.</p>""",
                    },
                    {
                        "slide_number": 3,
                        "transition": "morph",
                        "include_header": False,
                        "html": '<h2 data-morph-id="hero" style="white-space:nowrap">Final Audit Summary</h2><p>All stages converged cleanly.</p>',
                    },
                ],
                deck_html,
                theme=theme,
            )

            # 1. Default compilation keeps 1:1 slide count (3 slides) and passes full parity gate
            default_pptx = td_path / "default-3.pptx"
            def_res = html_to_pptx.compile_html_to_pptx(deck_html, default_pptx, no_browser=True, expand_click_steps=False, do_audit=True)
            self.assertTrue(def_res["ok"], def_res.get("audit"))
            self.assertEqual(def_res["slide_count"], 3)
            self.assertTrue(verify_deck.verify_deliverables(deck_html, pptx_path=default_pptx, skip_render=True)["verification_ok"])

            # 2. --expand-click-steps expands Slide 2 (2 steps -> 3 build frames) => 5 total slides in static & DOM modes
            for no_br, fname in ((True, "expanded-static.pptx"), (False, "expanded-dom.pptx")):
                if not no_br and not html_to_pptx.ru.find_browser():
                    continue
                exp_pptx = td_path / fname
                exp_res = html_to_pptx.compile_html_to_pptx(
                    deck_html, exp_pptx, no_browser=no_br, expand_click_steps=True, do_audit=True
                )
                self.assertTrue(exp_res["ok"], exp_res.get("audit"))
                self.assertEqual(exp_res["slide_count"], 5)
                self.assertEqual(exp_res["step_expansion"]["slide_map"], {"1": [1], "2": [2, 3, 4], "3": [5]})
                self.assertEqual(exp_res["diagnostics"], [])
                # Morph on 1->2 and 4->5 (2 morph transitions), instant 'none' on 2->3 and 3->4
                self.assertEqual(exp_res["audit"]["morph_transitions"], 2)

                exp_verify = verify_deck.verify_deliverables(deck_html, pptx_path=exp_pptx, skip_render=True)
                self.assertTrue(exp_verify["verification_ok"], exp_verify["issues"])
                self.assertEqual(exp_verify["pptx_slide_count"], 5)
                self.assertEqual(exp_verify["pptx_text_parity"]["missing"], [])

                ext = extract_pptx_lite.extract_pptx_package(exp_pptx)
                self.assertEqual(ext["slide_count"], 5)
                self.assertEqual(ext["notes_slides"], 1)
                self.assertEqual(ext["slides"][1]["notes"], 'Walk through Stage A & Stage B <atomic> "gate" first.')
                s2_f0 = " ".join(ext["slides"][1]["texts"])
                s2_f1 = " ".join(ext["slides"][2]["texts"])
                s2_f2 = " ".join(ext["slides"][3]["texts"])
                self.assertNotIn("Step 1 callout", s2_f0)
                self.assertIn("Step 1 callout", s2_f1)
                self.assertNotIn("Step 2 callout", s2_f1)
                self.assertIn("Step 1 callout", s2_f2)
                self.assertIn("Step 2 callout", s2_f2)

            # 2b. Hidden click-reveal <table> does not desync visible <table> DOM proportional column widths
            tbl_html = td_path / "table-steps.html"
            deck_shell.compose_deck_file(
                [
                    {
                        "slide_number": 1,
                        "include_header": False,
                        "html": (
                            "<h2>Progressive Table Build</h2>"
                            '<table style="width:100%;margin-bottom:36px"><tr><th style="width:20%">Gate</th><th style="width:80%">Invariant</th></tr><tr><td>Ingress</td><td>SHA-256 Lock</td></tr></table>'
                            '<table data-anim-trigger="click" data-anim-order="1" style="width:100%"><tr><th style="width:30%">Metric</th><th style="width:70%">Result</th></tr><tr><td>Drift</td><td>0 collisions</td></tr></table>'
                        ),
                    }
                ],
                tbl_html,
                theme=theme,
            )
            for no_br, tfname in ((True, "tbl-static.pptx"), (False, "tbl-dom.pptx")):
                if not no_br and not html_to_pptx.ru.find_browser():
                    continue
                tbl_pptx = td_path / tfname
                tbl_res = html_to_pptx.compile_html_to_pptx(tbl_html, tbl_pptx, no_browser=no_br, expand_click_steps=True, do_audit=True)
                self.assertTrue(tbl_res["ok"], tbl_res.get("audit"))
                tbl_ext = extract_pptx_lite.extract_pptx_package(tbl_pptx)
                self.assertEqual(len(tbl_ext["slides"][0]["tables"]), 1)
                self.assertEqual(len(tbl_ext["slides"][1]["tables"]), 2)
                with zipfile.ZipFile(tbl_pptx, "r") as zf:
                    ts1_xml = ET.fromstring(zf.read("ppt/slides/slide1.xml"))
                cols = [int(c.get("w", "0")) for c in ts1_xml.findall(".//{http://schemas.openxmlformats.org/drawingml/2006/main}gridCol")]
                self.assertEqual(len(cols), 2)
                self.assertLess(cols[0] * 2, cols[1])

            # 2c. Read-only directory OSError on NamedTemporaryFile gracefully falls back to static-ooxml
            ro_pptx = td_path / "readonly-fallback.pptx"
            with mock.patch.object(html_to_pptx.tempfile, "NamedTemporaryFile", side_effect=PermissionError("read-only dir")):
                ro_res = html_to_pptx.compile_html_to_pptx(deck_html, ro_pptx, no_browser=False, expand_click_steps=True, do_audit=True)
            self.assertTrue(ro_res["ok"], ro_res.get("audit"))
            self.assertEqual(ro_res["mode"], "static-ooxml")
            self.assertEqual(ro_res["slide_count"], 5)
            self.assertTrue(any("degraded-to-static-ooxml" in w for w in ro_res["warnings"]), ro_res["warnings"])

            # 3. Verify live web-stage JS (`data-focus-step`, `data-count-up`, and `?slide=` static convergence) via CDP
            if html_to_pptx.ru.find_browser():
                uri = deck_html.resolve().as_uri()
                with cdp_dom.CdpBrowserSession(1920, 1080) as sess:
                    # Capture mode (?slide=2): all steps visible, zero dimming
                    sess.goto_slide(uri, 2)
                    cap_state = sess.evaluate_json(
                        """(() => ({
                          capture: document.body.classList.contains('capture-mode'),
                          hiddenCount: document.querySelectorAll('.is-step-hidden').length,
                          dimmedCount: document.querySelectorAll('.is-focus-dimmed').length,
                          kpiLiteral: document.getElementById('kpi-box').textContent
                        }))()"""
                    )
                    self.assertTrue(cap_state["capture"])
                    self.assertEqual(cap_state["hiddenCount"], 0)
                    self.assertEqual(cap_state["dimmedCount"], 0)
                    self.assertEqual(cap_state["kpiLiteral"], "1,280 req/s")

                    # Interactive presentation mode (no ?slide=, prefers-reduced-motion: no-preference)
                    assert sess.ws is not None
                    sess.ws.call(
                        "Emulation.setEmulatedMedia",
                        {"media": "screen", "features": [{"name": "prefers-reduced-motion", "value": "no-preference"}]},
                    )
                    sess.ws.call("Page.navigate", {"url": uri})
                    sess.evaluate_json(
                        """new Promise(resolve => {
                          const check = () => (document.readyState === 'complete' && window.deckApi) ? resolve(true) : setTimeout(check, 30);
                          check();
                        })"""
                    )
                    live_state = sess.evaluate_json(
                        """(() => {
                          window.deckApi.settle();
                          const kpiAfterSettle = document.getElementById('kpi-box').textContent;
                          window.deckApi.goTo(2, { instant: true, revealAll: false });
                          const initStepCount = window.deckApi.stepCount();
                          const initHidden = document.querySelectorAll('.slide[data-slide="2"] .is-step-hidden').length;
                          const initDimmed = document.querySelectorAll('.slide[data-slide="2"] .is-focus-dimmed').length;

                          window.deckApi.stepForward();
                          const s1FocusA = document.getElementById('focus-a').classList.contains('is-focused');
                          const s1DimB = document.getElementById('focus-b').classList.contains('is-focus-dimmed');
                          const s1NoteVis = !document.getElementById('step1-note').classList.contains('is-step-hidden');
                          const s2NoteHid = document.getElementById('step2-note').classList.contains('is-step-hidden');

                          window.deckApi.stepForward();
                          const s2DimA = document.getElementById('focus-a').classList.contains('is-focus-dimmed');
                          const s2FocusB = document.getElementById('focus-b').classList.contains('is-focused');
                          const s2NoteVis = !document.getElementById('step2-note').classList.contains('is-step-hidden');

                          window.deckApi.stepBackward();
                          window.deckApi.stepBackward();
                          const backToZeroDim = document.querySelectorAll('.slide[data-slide="2"] .is-focus-dimmed').length;
                          return {
                            kpiAfterSettle, initStepCount, initHidden, initDimmed,
                            s1FocusA, s1DimB, s1NoteVis, s2NoteHid,
                            s2DimA, s2FocusB, s2NoteVis, backToZeroDim
                          };
                        })()"""
                    )
                    self.assertEqual(live_state["kpiAfterSettle"], "1,280 req/s")
                    self.assertEqual(live_state["initStepCount"], 2)
                    self.assertEqual(live_state["initHidden"], 2)
                    self.assertEqual(live_state["initDimmed"], 0)
                    self.assertTrue(live_state["s1FocusA"])
                    self.assertTrue(live_state["s1DimB"])
                    self.assertTrue(live_state["s1NoteVis"])
                    self.assertTrue(live_state["s2NoteHid"])
                    self.assertTrue(live_state["s2DimA"])
                    self.assertTrue(live_state["s2FocusB"])
                    self.assertTrue(live_state["s2NoteVis"])
                    self.assertEqual(live_state["backToZeroDim"], 0)


if __name__ == "__main__":
    unittest.main()
