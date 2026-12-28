#!/usr/bin/env python3
"""Slice B unit tests: 96-icon monochrome/duotone catalog, build-time `data-icon` inline expansion,
optical stroke scaling, geometric frames, projector-grade theme-reactive mockups, and curved SVG `<path>` OOXML compilation.
"""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _icon_catalog as ic
import deck_shell
import html_to_pptx
import lint_deck
import verify_contrast
import verify_deck


class TestSliceBIconsMockupsAndCurvedSvgPptx(unittest.TestCase):
    def test_catalog_96_icons_duotone_optical_strokes_and_pptx_vectors(self) -> None:
        cat = ic.load_icon_catalog()
        self.assertEqual(len(cat["icons"]), 96)
        self.assertEqual(
            set(cat["categories"]),
            {"ai_agents", "compute_cloud", "data_storage", "security_gates", "business_status"},
        )

        # Alias resolution (legacy + newly added Slice 1 symbols) & fail-fast validation
        self.assertEqual(ic.resolve_icon("mcp")[0], "tool")
        self.assertEqual(ic.resolve_icon("icon-guard")[0], "shield-check")
        self.assertEqual(ic.resolve_icon("llm")[0], "brain")
        self.assertEqual(ic.resolve_icon("pkce")[0], "oauth-key")
        self.assertEqual(ic.resolve_icon("patch")[0], "diff-patch")
        self.assertEqual(ic.resolve_icon("trash")[0], "recycle-bin")
        self.assertEqual(ic.resolve_icon("p99")[0], "latency-gauge")
        self.assertEqual(ic.resolve_icon("allowlist")[0], "policy-gate")
        self.assertEqual(ic.resolve_icon("accelerator")[0], "gpu-chip")
        with self.assertRaises(ValueError):
            ic.expand_data_icons('<svg data-icon="nonexistent-icon-xyz"></svg>')
        with self.assertRaises(ValueError):
            ic.expand_data_icons('<svg data-icon="cloud" data-icon-variant="invalid"></svg>')
        with self.assertRaises(ValueError):
            ic.expand_data_icons('<svg data-icon="cloud" data-icon-frame="invalid"></svg>')

        # Optical stroke scaling by size class
        for cls_name, expected_sw in (
            ("icon-sm", "1.90"),
            ("icon-md", "1.75"),
            ("icon-lg", "1.60"),
            ("icon-xl", "1.48"),
            ("vs-symbol", "1.42"),
        ):
            rendered = ic.expand_data_icons(f'<svg data-icon="cloud" class="{cls_name}"></svg>')
            self.assertIn(f'stroke-width="{expected_sw}"', rendered)

        # Duotone anti-artifact rules: closed tone_paths vs open polyline soft disc fallback, plus frames
        duo_closed = ic.expand_data_icons('<svg data-icon="shield-check" data-icon-variant="duotone" class="vs-symbol"></svg>')
        self.assertIn('fill-opacity="0.16"', duo_closed)
        self.assertNotIn('r="8.2"', duo_closed)

        duo_open = ic.expand_data_icons('<svg data-icon="terminal" data-icon-variant="duotone" class="vs-symbol"></svg>')
        self.assertIn('<circle cx="12" cy="12" r="8.2" fill="currentColor" fill-opacity="0.13" stroke="none"/>', duo_open)

        duo_framed = ic.expand_data_icons(
            '<svg data-icon="terminal" data-icon-variant="duotone" data-icon-frame="halo" class="vs-symbol"></svg>'
        )
        self.assertIn('stroke-dasharray="2.2 2.4"', duo_framed)
        self.assertNotIn('r="8.2"', duo_framed)
        self.assertIn('rx="5.6"', ic.expand_data_icons('<svg data-icon="sandbox" data-icon-frame="tile"></svg>'))
        self.assertIn('M2 6.2V2H6.2', ic.expand_data_icons('<svg data-icon="policy-gate" data-icon-frame="reticle"></svg>'))

        # Expand all 96 icons across a 3-slide deck, lint strictly, and compile to native OOXML vectors
        names = sorted(cat["icons"])
        s1_icons = " ".join(f'<svg data-icon="{n}" class="icon-md" style="color: var(--accent);"></svg>' for n in names[:32])
        s2_icons = " ".join(
            f'<svg data-icon="{n}" data-icon-variant="duotone" class="icon-md" style="color: var(--status-ok);"/>'
            for n in names[32:64]
        )
        s3_icons = " ".join(
            f'<svg data-icon="{n}" data-icon-variant="duotone" data-icon-frame="halo" class="icon-md" style="color: var(--accent);"></svg>'
            for n in names[64:]
        )

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            deck_html = td_path / "all-96-icons.html"
            out_pptx = td_path / "all-96-icons.pptx"
            theme = verify_contrast.resolve_slide_theme("corporate", "paired")
            deck_shell.compose_deck_file(
                [
                    {"slide_number": 1, "html": f"<h2>Catalog Batch A</h2><div>{s1_icons}</div>"},
                    {"slide_number": 2, "html": f"<h2>Catalog Batch B Duotone</h2><div>{s2_icons}</div>"},
                    {"slide_number": 3, "html": f"<h2>Catalog Batch C Duotone Halo</h2><div>{s3_icons}</div>"},
                ],
                deck_html,
                theme=theme,
            )
            l_rep = lint_deck.lint_deck_file(deck_html, offline=True, strict_svg=True)
            self.assertEqual(l_rep["status"], "OK", l_rep["errors"])
            self.assertEqual(l_rep["warnings"], [])

            c_rep = html_to_pptx.compile_html_to_pptx(deck_html, out_pptx, no_browser=True, do_audit=True)
            self.assertTrue(c_rep["ok"], c_rep.get("audit"))
            self.assertGreaterEqual(c_rep["audit"]["native_vector_shapes"], 220)

            with zipfile.ZipFile(out_pptx, "r") as zf:
                s1_xml = zf.read("ppt/slides/slide1.xml").decode("utf-8")
            self.assertIn("<a:cubicBezTo>", s1_xml)

    def test_mockups_zero_micro_text_and_curved_paths_with_morph_heading(self) -> None:
        mockups_svg = ROOT / "assets" / "icons-and-mockups.svg"
        m_rep = lint_deck.lint_deck_file(mockups_svg, offline=True, strict_svg=True, check_contrast=False)
        self.assertEqual(m_rep["status"], "OK", m_rep["errors"])
        self.assertEqual(m_rep["warnings"], [], "icons-and-mockups.svg must have zero micro-text warnings")

        ns = {
            "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
            "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
            "p159": "http://schemas.microsoft.com/office/powerpoint/2015/09/main",
        }
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            deck_html = td_path / "curved-morph.html"
            theme = verify_contrast.resolve_slide_theme("tokyo", "cyber")
            deck_shell.compose_deck_file(
                [
                    {
                        "slide_number": 1,
                        "include_header": False,
                        "html": """<h1 data-morph-id="hero-head" style="white-space:nowrap"><svg data-icon="sparkles" class="icon-lg" style="color: var(--status-ok);"></svg> Curved Vector Pipeline</h1>
<svg viewBox="0 0 900 360" role="img" aria-labelledby="cv-t cv-d">
  <title id="cv-t">Curved Bezier and Arc Diagram</title>
  <desc id="cv-d">Group transform with cubic spline, quadratic curve, and elliptical arc.</desc>
  <g transform="translate(60, 40)">
    <path d="M 40 160 C 160 20, 300 20, 420 160 S 660 300, 760 160" fill="none" stroke="var(--accent)" stroke-width="4"/>
    <path d="M 120 240 Q 260 120 400 240" fill="none" stroke="var(--status-info)" stroke-width="3"/>
    <path d="M 560 140 A 48 48 0 1 1 656 140 A 48 48 0 1 1 560 140 Z" fill="none" stroke="var(--status-ok)" stroke-width="3.5"/>
    <text x="230" y="72" text-anchor="middle" fill="var(--ink)" font-size="26" font-weight="700">Cubic &amp; Arc Primitives</text>
  </g>
</svg>""",
                    },
                    {
                        "slide_number": 2,
                        "transition": "morph",
                        "include_header": False,
                        "html": '<h2 data-morph-id="hero-head" style="white-space:nowrap"><svg data-icon="shield-check" class="icon-md" style="color: var(--accent);"></svg> Verified Native Shapes</h2>',
                    },
                ],
                deck_html,
                theme=theme,
            )

            # 1. Static browser-free compilation
            static_pptx = td_path / "static-curved.pptx"
            st_res = html_to_pptx.compile_html_to_pptx(deck_html, static_pptx, no_browser=True, do_audit=True)
            self.assertTrue(st_res["ok"], st_res.get("audit"))
            self.assertEqual(st_res["audit"]["morph_transitions"], 1)

            expected_ok_hex = theme["tokens"]["--status-ok"].lstrip("#").upper()
            with zipfile.ZipFile(static_pptx, "r") as zf:
                s1_raw = zf.read("ppt/slides/slide1.xml").decode("utf-8")
                s2_root = ET.fromstring(zf.read("ppt/slides/slide2.xml"))
            self.assertIn("<a:cubicBezTo>", s1_raw)
            self.assertIn(expected_ok_hex, s1_raw)
            self.assertIsNotNone(s2_root.find(".//p159:morph", ns))

            # 2. Live browser DOM compilation (Playwright or zero-dep CDP) when browser exists
            if html_to_pptx.ru.find_browser():
                dom_pptx = td_path / "dom-curved.pptx"
                dom_res = html_to_pptx.compile_html_to_pptx(deck_html, dom_pptx, no_browser=False, do_audit=True)
                self.assertIn(dom_res["mode"], ("dom-playwright", "dom-cdp"))
                self.assertTrue(dom_res["ok"], dom_res.get("audit"))
                self.assertEqual(dom_res["diagnostics"], [])
                self.assertEqual(dom_res["audit"]["morph_transitions"], 1)
                v_rep = verify_deck.verify_deliverables(deck_html, pptx_path=dom_pptx, skip_render=True)
                self.assertTrue(v_rep["verification_ok"], v_rep["issues"])


if __name__ == "__main__":
    unittest.main()
