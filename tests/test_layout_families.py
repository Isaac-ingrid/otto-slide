"""Regression coverage for the two ready-to-use layout families."""
from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import deck_shell


class LayoutFamilyTests(unittest.TestCase):
    def test_bundled_sample_photos_are_offline_and_allowlisted(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "paper.html"
            deck_shell.assemble_from_slides_dir(
                ROOT / "assets/layouts", out, theme_path=ROOT / "assets/themes/paper.json",
            )
            html = out.read_text(encoding="utf-8")
            self.assertNotIn("otto-sample:", html)
            self.assertGreaterEqual(html.count("data:image/jpeg;base64,"), 2)
            self.assertIn('data-motion="none"', html)
            self.assertNotIn("function editionChoreography", html)
        with self.assertRaisesRegex(ValueError, "Unknown built-in photo"):
            deck_shell.parse_slide_fragment_html('<img src="otto-sample:../private">')

    def test_chinese_editions_cover_all_base_layouts(self):
        used = set()
        with tempfile.TemporaryDirectory() as folder:
            for slug in ("clay", "dial", "coast"):
                src = ROOT / "assets/layouts/editions" / slug
                for page in src.glob("*.html"):
                    match = re.search(r'"base_layout"\s*:\s*"(s\d+)"', page.read_text(encoding="utf8"))
                    self.assertIsNotNone(match, page)
                    used.add(match[1])
                out = Path(folder) / f"{slug}.html"
                result = deck_shell.assemble_from_slides_dir(
                    src, out, theme_path=ROOT / f"assets/themes/edition-{slug}.json",
                )
                self.assertEqual(result["slide_count"], 8)
                html = out.read_text(encoding="utf8")
                self.assertNotIn("otto-sample:", html)
                self.assertIn("data:image/png;base64,", html)
                self.assertIn(".edition-index", html)
                self.assertIn("function editionChoreography", html)
                self.assertIn(f")('{slug}')", html)
                self.assertNotIn('data-motion="none"', html)
        self.assertEqual(used, {f"s{i:02d}" for i in range(1, 16)})
        with self.assertRaisesRegex(ValueError, "base_layout"):
            deck_shell.parse_slide_fragment_html('<!-- slide: {"base_layout":"../s01"} --><p>标题</p>')

    def test_orbit_keeps_reading_pages_quiet(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "orbit.html"
            deck_shell.assemble_from_slides_dir(
                ROOT / "assets/visual-styles/layouts", out, theme_path=ROOT / "assets/themes/orbit.json",
            )
            html = out.read_text(encoding="utf-8")
            self.assertIn('data-motion="cinematic"', html)
            self.assertIn('class="vs-orbits"', html)
            sections = re.findall(r'<section\b[^>]*data-slide="\d+"[^>]*>', html)
            self.assertEqual(len(sections), 8)
            for i, tag in enumerate(sections):
                self.assertEqual('data-ambient-slide="webgl-silk"' in tag, i < 4)
                self.assertEqual('data-pointer-glow="off"' in tag, i >= 4)

    def test_study_uses_same_copy_and_unique_linework(self):
        import json
        from _style_composition import compose_fragment
        from _deck_css import extract_visible_html_text

        root = ROOT / "assets/visual-styles"
        styles = json.loads((root / "catalog.json").read_text(encoding="utf8"))
        for path in sorted((root / "layouts").glob("s0[1-8]*.html")):
            source = path.read_text(encoding="utf8")
            variants = [compose_fragment(source, key) for key in styles]
            for variant in variants:
                self.assertEqual(extract_visible_html_text(variant).split(), extract_visible_html_text(source).split())
            if path.name.startswith("s01"):
                self.assertEqual(len(set(variants)), len(styles))
            if path.name.startswith("s02"):
                for variant in variants:
                    self.assertEqual(variant.count("data-anim-dur="), 3)
                    self.assertEqual(variant.count('data-anim-trigger="click"'), 4)
        self.assertEqual(compose_fragment("<p>原稿</p>", "rose"), "<p>原稿</p>")
