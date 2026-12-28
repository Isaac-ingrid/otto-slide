#!/usr/bin/env python3
"""Slice A unit tests: OKLCH perceptual color lock, semantic tokens, paired chapter polarity,
s05..s09 anti-slop layouts (including 3:4 portrait card), PPTX font_style mapping, and micro-text lint.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _color_oklch as okc
import deck_shell
import html_to_pptx
import lint_deck
import verify_contrast
import verify_deck


class TestSliceAColorTypographyAndLayouts(unittest.TestCase):
    def test_oklch_brand_calibration_preserves_hue_and_meets_wcag(self) -> None:
        # 1. Saturated brand crimson on dark Tokyo stage (#1a1b26)
        brand_red = "#b91c1c"
        dark_bg = "#1a1b26"
        self.assertLess(okc.contrast_ratio(brand_red, dark_bg), 4.5)
        cal_red, ratio_red, changed_red = okc.calibrate_brand_accent_oklch(brand_red, dark_bg, "#7aa2f7")
        self.assertTrue(changed_red)
        self.assertGreaterEqual(ratio_red, 4.5)
        self.assertLess(okc.hue_delta_deg(brand_red, cal_red), 4.0, f"hue drifted: {brand_red} -> {cal_red}")
        # Verify chroma stays perceptually vibrant compared to washed-out gray
        _, c_cal, _ = okc.hex_to_oklch(cal_red)
        self.assertGreater(c_cal, 0.10)

        # 2. Bright brand yellow on warm Flexoki paper (#fffcf0)
        brand_yellow = "#ffe600"
        light_bg = "#fffcf0"
        cal_yel, ratio_yel, changed_yel = okc.calibrate_brand_accent_oklch(brand_yellow, light_bg, "#af3029")
        self.assertTrue(changed_yel)
        self.assertGreaterEqual(ratio_yel, 4.5)
        self.assertLess(okc.hue_delta_deg(brand_yellow, cal_yel), 4.5, f"hue drifted: {brand_yellow} -> {cal_yel}")

    def test_semantic_tokens_and_paired_chapter_inverse_across_all_skins(self) -> None:
        matrix = verify_contrast.audit_matrix(4.5)
        self.assertEqual(matrix["status"], "OK", matrix["failures"])
        self.assertEqual(matrix["semantic_checks"], 128)

        hex6_re = re.compile(r"^#[0-9a-fA-F]{6}$")
        for skin_key in sorted(verify_contrast.THEMES):
            base = verify_contrast.resolve_slide_theme(skin_key, "paired")
            inv = verify_contrast.resolve_slide_theme(skin_key, "paired", variant="inverse")
            self.assertNotEqual(base["polarity"], inv["polarity"], skin_key)
            for theme_obj in (base, inv):
                toks = theme_obj["tokens"]
                for st_key in ("--status-ok", "--status-warn", "--status-danger", "--status-info"):
                    self.assertIn(st_key, toks)
                    self.assertGreaterEqual(verify_contrast.contrast_ratio(toks[st_key], theme_obj["bg"]), 4.5)
                    self.assertGreaterEqual(verify_contrast.contrast_ratio(toks[st_key], theme_obj["surface"]), 4.5)
                for solid_key in ("--paper-2", "--accent-tint", "--surface-elevated", "--status-ok-tint"):
                    self.assertRegex(toks[solid_key], hex6_re)

    def test_inverse_chapter_slide_and_font_style_pptx_roundtrip(self) -> None:
        ns = {
            "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
            "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
        }
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            theme_ed = verify_contrast.resolve_slide_theme("flexoki", "observable")
            theme_ed["font_style"] = "editorial"
            deck_html = td_path / "editorial-inverse.html"
            deck_shell.compose_deck_file(
                [
                    {
                        "slide_number": 1,
                        "include_header": False,
                        "html": "<h1>Editorial Opening Thesis</h1><p>Warm paper backdrop with literary serif display.</p>",
                    },
                    {
                        "slide_number": 2,
                        "variant": "inverse",
                        "include_header": False,
                        "html": (
                            '<h2>Chapter Two Inverse Stage</h2>'
                            '<p style="color: var(--status-ok);">Verified status-ok contrast on inverse dark canvas.</p>'
                            '<pre>$ otto verify --strict</pre>'
                        ),
                    },
                ],
                deck_html,
                theme=theme_ed,
            )
            l_rep = lint_deck.lint_deck_file(deck_html, offline=True, strict_svg=True)
            self.assertEqual(l_rep["status"], "OK", l_rep["errors"])
            self.assertEqual(l_rep["warnings"], [])

            out_pptx = td_path / "editorial-inverse.pptx"
            c_rep = html_to_pptx.compile_html_to_pptx(deck_html, out_pptx, no_browser=True, do_audit=True)
            self.assertTrue(c_rep["ok"], c_rep.get("audit"))
            self.assertEqual(c_rep["font_style"], "editorial")

            with zipfile.ZipFile(out_pptx, "r") as zf:
                t_root = ET.fromstring(zf.read("ppt/theme/theme1.xml"))
                s1_root = ET.fromstring(zf.read("ppt/slides/slide1.xml"))
                s2_root = ET.fromstring(zf.read("ppt/slides/slide2.xml"))

            maj_lat = t_root.find(".//a:majorFont/a:latin", ns)
            maj_ea = t_root.find(".//a:majorFont/a:ea", ns)
            self.assertIsNotNone(maj_lat)
            self.assertEqual(maj_lat.get("typeface"), "Georgia")  # type: ignore[union-attr]
            self.assertEqual(maj_ea.get("typeface"), "Songti SC")  # type: ignore[union-attr]

            s1_bg = s1_root.find(".//p:bg//a:srgbClr", ns)
            s2_bg = s2_root.find(".//p:bg//a:srgbClr", ns)
            self.assertEqual(s1_bg.get("val"), "FFFCF0")  # type: ignore[union-attr]
            self.assertEqual(s2_bg.get("val"), "282828")  # type: ignore[union-attr]

            # Check inverse slide heading contrast against dark #282828 and monospace <pre> typeface
            s2_fonts: list[str] = []
            for sp in s2_root.findall(".//p:sp", ns):
                txt = "".join(t.text or "" for t in sp.findall(".//a:t", ns))
                clr = sp.find(".//a:rPr/a:solidFill/a:srgbClr", ns)
                lat = sp.find(".//a:rPr/a:latin", ns)
                if clr is not None and txt:
                    self.assertGreaterEqual(
                        verify_contrast.contrast_ratio(f"#{clr.get('val')}", "#282828"),
                        4.5,
                        f"low inverse contrast on {txt!r}",
                    )
                if lat is not None and "otto verify" in txt:
                    s2_fonts.append(lat.get("typeface") or "")
            self.assertIn("Consolas", s2_fonts)

            # Custom skinless theme with font_style='tech' + inverse slide
            custom_html = td_path / "custom-tech.html"
            deck_shell.compose_deck_file(
                [
                    {"slide_number": 1, "html": "<h1>Custom Tech</h1>"},
                    {"slide_number": 2, "variant": "inverse", "html": "<h2>Synthesized Dark Chapter</h2><pre>cargo test</pre>"},
                ],
                custom_html,
                theme={"bg": "#F7F9FC", "ink": "#101828", "accent": "#1D4ED8", "font_style": "tech"},
            )
            custom_pptx = td_path / "custom-tech.pptx"
            ct_res = html_to_pptx.compile_html_to_pptx(custom_html, custom_pptx, no_browser=True, do_audit=True)
            self.assertTrue(ct_res["ok"], ct_res.get("audit"))
            self.assertEqual(ct_res["font_scheme"]["major_latin"], "Space Grotesk")
            self.assertEqual(ct_res["font_scheme"]["mono_latin"], "JetBrains Mono")

    def test_portrait_3x4_layout_and_micro_text_lint_warning(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            s09_src = (ROOT / "assets" / "layouts" / "s09-portrait-editorial-card.html").read_text(encoding="utf-8")
            frag = deck_shell.parse_slide_fragment_html(s09_src, default_slide_number=1)
            frag["slide_number"] = 1
            portrait_html = td_path / "portrait-3x4.html"
            theme = verify_contrast.resolve_slide_theme("cupcake", "observable")
            ds_rep = deck_shell.compose_deck_file([frag], portrait_html, theme=theme, ratio="3:4")
            self.assertTrue(ds_rep["ok"])
            self.assertEqual(ds_rep["canvas"], {"width": 1080, "height": 1440, "ratio": "3:4"})

            portrait_pptx = td_path / "portrait-3x4.pptx"
            p_res = html_to_pptx.compile_html_to_pptx(portrait_html, portrait_pptx, no_browser=True, do_audit=True)
            self.assertTrue(p_res["ok"], p_res.get("audit"))
            v_rep = verify_deck.verify_deliverables(portrait_html, pptx_path=portrait_pptx, skip_render=True)
            self.assertTrue(v_rep["verification_ok"], v_rep["issues"])
            self.assertEqual(v_rep["pptx_text_parity"]["missing"], [])

            # Micro-text warning (< 18px) & data-allow-micro opt-out + semantic token WCAG audit
            micro_html = td_path / "micro.html"
            deck_shell.compose_deck_file(
                [
                    {
                        "slide_number": 1,
                        "html": (
                            '<h2>Micro Copy Check</h2>'
                            '<p style="font-size: 13px;">Unreadable body footnote</p>'
                            '<p style="font-size: 12px;" data-allow-micro="true">Opted-in legal mark</p>'
                            '<svg viewBox="0 0 400 120" role="img" aria-labelledby="mt md">'
                            '<title id="mt">Micro SVG</title><desc id="md">Tiny label test.</desc>'
                            '<text x="20" y="60" font-size="14">Tiny Axis Tick</text></svg>'
                        ),
                    }
                ],
                micro_html,
                theme={**theme, "tokens": {**theme["tokens"], "--status-warn": "#e2e8f0"}},
            )
            m_rep = lint_deck.lint_deck_file(micro_html, offline=True, strict_svg=True)
            self.assertEqual(m_rep["status"], "FAIL")
            self.assertTrue(any("--status-warn" in e for e in m_rep["errors"]), m_rep["errors"])
            micro_warns = [w for w in m_rep["warnings"] if "micro-text" in w]
            self.assertEqual(len(micro_warns), 2, m_rep["warnings"])

    def test_s10_thesis_s11_quadrant_and_full_11_layouts_dom_and_static_export(self) -> None:
        layouts_dir = ROOT / "assets" / "layouts"
        bare_var_re = re.compile(r"var\(\s*--[a-zA-Z0-9_-]+\s*\)")
        for lf in sorted(layouts_dir.glob("*.html")):
            raw_lf = lf.read_text(encoding="utf-8")
            self.assertEqual(
                bare_var_re.findall(raw_lf),
                [],
                f"{lf.name} has bare CSS var() without standalone browser fallback",
            )
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            theme_file = td_path / "theme.json"
            theme_obj = verify_contrast.resolve_slide_theme("flexoki", "observable")
            theme_obj["font_style"] = "editorial"
            theme_file.write_text(json.dumps(theme_obj), encoding="utf-8")

            deck_html = td_path / "all-11-layouts.html"
            ds_rep = deck_shell.assemble_from_slides_dir(layouts_dir, deck_html, theme_path=theme_file, ratio="16:9")
            self.assertTrue(ds_rep["ok"])
            self.assertEqual(ds_rep["slide_count"], 15)
            self.assertEqual(ds_rep["warnings"], [])

            l_rep = lint_deck.lint_deck_file(deck_html, offline=True, strict_svg=True)
            self.assertEqual(l_rep["status"], "OK", l_rep["errors"])
            self.assertEqual(l_rep["warnings"], [])

            # Skinless custom dark theme derives dark --paper-2 (no bright #EEF2F7 leak) and keeps s05 inner bg transparent
            skinless_html = td_path / "skinless-dark-11.html"
            skinless_pptx = td_path / "skinless-dark-11.pptx"
            raw_slides = [
                deck_shell.parse_slide_fragment_html(p.read_text(encoding="utf-8"), idx)
                for idx, p in enumerate(sorted(layouts_dir.glob("*.html")), start=1)
            ]
            deck_shell.compose_deck_file(
                raw_slides,
                skinless_html,
                theme={"bg": "#11161C", "ink": "#F4F7FB", "accent": "#7AA2F7", "polarity": "dark"},
                ratio="16:9",
            )
            sk_text = skinless_html.read_text(encoding="utf-8")
            self.assertIn("--paper-2: #", sk_text)
            self.assertNotIn("background: var(--bg", sk_text)
            sk_res = html_to_pptx.compile_html_to_pptx(skinless_html, skinless_pptx, no_browser=True, do_audit=True)
            self.assertTrue(sk_res["ok"], sk_res.get("audit"))
            with zipfile.ZipFile(skinless_pptx, "r") as zf:
                s2_xml = zf.read("ppt/slides/slide2.xml").decode("utf-8")
            self.assertNotIn("EEF2F7", s2_xml)

            # Verify live browser DOM export (Playwright or zero-dep CDP) across all 11 layouts when available
            if html_to_pptx.ru.find_browser():
                dom_pptx = td_path / "all-11-dom.pptx"
                dom_res = html_to_pptx.compile_html_to_pptx(deck_html, dom_pptx, no_browser=False, do_audit=True)
                self.assertIn(dom_res["mode"], ("dom-playwright", "dom-cdp"))
                self.assertTrue(dom_res["ok"], dom_res.get("audit"))
                self.assertEqual(dom_res["slide_count"], 15)
                v_rep = verify_deck.verify_deliverables(deck_html, pptx_path=dom_pptx, skip_render=True)
                self.assertTrue(v_rep["verification_ok"], v_rep["issues"])
                self.assertEqual(v_rep["pptx_text_parity"]["missing"], [])


if __name__ == "__main__":
    unittest.main()
