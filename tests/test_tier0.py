#!/usr/bin/env python3
"""Tier 0 zero-dependency standard-library unit tests for otto-slide."""
from __future__ import annotations

import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import deck_shell
import doctor
import extract_pptx_lite
import gen_image_api
import lint_deck
import preview_styles
import verify_contrast


def _make_minimal_png(width: int = 32, height: int = 20) -> bytes:
    """Build a valid minimal RGB PNG image using pure stdlib struct + zlib."""
    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw_rows = b"".join(b"\x00" + (b"\x20\x60\xc0" * width) for _ in range(height))
    idat = zlib.compress(raw_rows)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def _write_synthetic_pptx(target: Path) -> Path:
    """Create a valid 2-slide .pptx ZIP archive with titles, paragraphs, table, notes, and duplicate PNG refs."""
    png_bytes = _make_minimal_png(64, 36)
    pres_xml = """<?xml version="1.0" encoding="UTF-8"?>
<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
                xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
                xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:sldIdLst>
    <p:sldId id="256" r:id="rId1"/>
    <p:sldId id="257" r:id="rId2"/>
  </p:sldIdLst>
  <p:sldSz cx="12192000" cy="6858000"/>
</p:presentation>"""

    pres_rels = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide2.xml"/>
</Relationships>"""

    slide1_xml = """<?xml version="1.0" encoding="UTF-8"?>
<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
       xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
       xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld>
    <p:spTree>
      <p:sp>
        <p:nvSpPr><p:cNvPr id="2" name="Title 1"/><p:cNvSpPr/><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>
        <p:txBody><a:bodyPr/><a:p><a:r><a:t>Q4 Architecture Review</a:t></a:r></a:p></p:txBody>
      </p:sp>
      <p:sp>
        <p:nvSpPr><p:cNvPr id="3" name="Body 1"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
        <p:txBody><a:bodyPr/><a:p><a:r><a:t>Zero-drift DAG execution</a:t></a:r></a:p></p:txBody>
      </p:sp>
      <p:pic>
        <p:nvPicPr><p:cNvPr id="4" name="Pic 1"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>
        <p:blipFill><a:blip r:embed="rIdImg1"/></p:blipFill>
        <p:spPr><a:xfrm><a:off x="1219200" y="685800"/><a:ext cx="6096000" cy="3429000"/></a:xfrm></p:spPr>
      </p:pic>
    </p:spTree>
  </p:cSld>
</p:sld>"""

    slide1_rels = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rIdImg1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/image1.png"/>
  <Relationship Id="rIdNotes1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide1.xml"/>
</Relationships>"""

    notes1_xml = """<?xml version="1.0" encoding="UTF-8"?>
<p:notes xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
         xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld>
    <p:spTree>
      <p:sp>
        <p:nvSpPr><p:cNvPr id="2" name="Notes"/><p:cNvSpPr/><p:nvPr><p:ph type="body"/></p:nvPr></p:nvSpPr>
        <p:txBody><a:bodyPr/><a:p><a:r><a:t>Emphasize deterministic state gates.</a:t></a:r></a:p></p:txBody>
      </p:sp>
      <p:sp>
        <p:nvSpPr><p:cNvPr id="3" name="SlideNum"/><p:cNvSpPr/><p:nvPr><p:ph type="sldNum"/></p:nvPr></p:nvSpPr>
        <p:txBody><a:bodyPr/><a:p><a:r><a:t>1</a:t></a:r></a:p></p:txBody>
      </p:sp>
    </p:spTree>
  </p:cSld>
</p:notes>"""

    slide2_xml = """<?xml version="1.0" encoding="UTF-8"?>
<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
       xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
       xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
  <p:cSld>
    <p:spTree>
      <p:sp>
        <p:nvSpPr><p:cNvPr id="2" name="Title 2"/><p:cNvSpPr/><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>
        <p:txBody><a:bodyPr/><a:p><a:r><a:t>Latency Metrics</a:t></a:r></a:p></p:txBody>
      </p:sp>
      <p:graphicFrame>
        <a:graphic>
          <a:graphicData>
            <a:tbl>
              <a:tr>
                <a:tc><a:txBody><a:p><a:r><a:t>Stage</a:t></a:r></a:p></a:txBody></a:tc>
                <a:tc><a:txBody><a:p><a:r><a:t>P99</a:t></a:r></a:p></a:txBody></a:tc>
              </a:tr>
              <a:tr>
                <a:tc><a:txBody><a:p><a:r><a:t>Gate</a:t></a:r></a:p></a:txBody></a:tc>
                <a:tc><a:txBody><a:p><a:r><a:t>4.2ms</a:t></a:r></a:p></a:txBody></a:tc>
              </a:tr>
            </a:tbl>
          </a:graphicData>
        </a:graphic>
      </p:graphicFrame>
      <p:pic>
        <p:nvPicPr><p:cNvPr id="5" name="Pic Reuse"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>
        <p:blipFill><a:blip r:embed="rIdImg1"/></p:blipFill>
        <p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="1219200" cy="685800"/></a:xfrm></p:spPr>
      </p:pic>
    </p:spTree>
  </p:cSld>
</p:sld>"""

    slide2_rels = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rIdImg1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/image1.png"/>
</Relationships>"""

    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("ppt/presentation.xml", pres_xml)
        zf.writestr("ppt/_rels/presentation.xml.rels", pres_rels)
        zf.writestr("ppt/slides/slide1.xml", slide1_xml)
        zf.writestr("ppt/slides/_rels/slide1.xml.rels", slide1_rels)
        zf.writestr("ppt/notesSlides/notesSlide1.xml", notes1_xml)
        zf.writestr("ppt/slides/slide2.xml", slide2_xml)
        zf.writestr("ppt/slides/_rels/slide2.xml.rels", slide2_rels)
        zf.writestr("ppt/media/image1.png", png_bytes)
    return target


class TestTier0Scripts(unittest.TestCase):
    def test_doctor_redacts_secrets(self) -> None:
        dummy_val = "placeholder_dummy_value_999"
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": dummy_val}, clear=False):
            rep = doctor.collect_environment_report()
            serialized = json.dumps(rep)
            self.assertTrue(rep["tier0_ready"])
            self.assertTrue(rep["tier1_pptx_ready"])
            self.assertIn(rep["pptx_mode"], ("dom-playwright", "dom-cdp", "static-ooxml"))
            self.assertIn("uv", rep["binaries"])
            self.assertEqual(rep["image_api"]["status"], "configured")
            self.assertTrue(rep["image_api"]["gemini_env_present"])
            self.assertNotIn(dummy_val, serialized)

    def test_verify_contrast_matrix_and_export(self) -> None:
        res = verify_contrast.audit_matrix(4.5)
        self.assertEqual(res["status"], "OK")
        self.assertEqual(res["palette_pairs_checked"], 1024)
        self.assertGreaterEqual(res["min_ratio"], 4.63)

        theme = verify_contrast.resolve_slide_theme("flexoki:observable")
        self.assertEqual(theme["polarity"], "light")
        self.assertIn("--cat-1", theme["tokens"])
        self.assertGreaterEqual(verify_contrast.contrast_ratio(theme["ink"], theme["bg"]), 4.5)

    def test_extract_pptx_lite_dedup_tables_notes_and_dimensions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            pptx_file = _write_synthetic_pptx(td_path / "sample.pptx")
            out_media = td_path / "extracted"
            res = extract_pptx_lite.extract_pptx_package(
                pptx_file, out_dir=out_media, rel_prefix="assets/media", write_manifest=True
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["slide_count"], 2)
            self.assertEqual(res["slide_size_in"], [13.33, 7.5])
            self.assertEqual(res["notes_slides"], 1)
            self.assertEqual(res["image_refs"], 2)
            self.assertEqual(res["unique_images_count"], 1)
            self.assertEqual(res["unique_images"][0]["size_px"], [64, 36])

            s1, s2 = res["slides"]
            self.assertEqual(s1["title"], "Q4 Architecture Review")
            self.assertEqual(s1["texts"], ["Zero-drift DAG execution"])
            self.assertEqual(s1["notes"], "Emphasize deterministic state gates.")
            self.assertEqual(s1["images"][0]["bbox_pct"], [10.0, 10.0, 50.0, 50.0])
            self.assertFalse(s1["images"][0]["reused"])

            self.assertEqual(s2["title"], "Latency Metrics")
            self.assertEqual(s2["tables"], [[["Stage", "P99"], ["Gate", "4.2ms"]]])
            self.assertTrue(s2["images"][0]["reused"])
            self.assertTrue((out_media / "extracted-slides.json").is_file())

    def test_gen_image_api_dry_run_and_redaction(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ref_img = Path(td) / "ref.png"
            ref_img.write_bytes(_make_minimal_png(16, 16))
            out_img = Path(td) / "out.png"

            with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "gem-secret-abc"}, clear=True):
                plan = gen_image_api.build_request_plan(
                    prompt="A clean blueprint diagram",
                    ratio="3:4",
                    refs=[ref_img],
                    background="transparent",
                )
                self.assertEqual(plan["provider"], "gemini")
                self.assertEqual(plan["size"], "1104x1472")
                self.assertEqual(plan["ref_count"], 1)

                proc = subprocess.run(
                    [
                        sys.executable,
                        str(SCRIPTS_DIR / "gen_image_api.py"),
                        "generate",
                        "--prompt",
                        "Test prompt",
                        "--ratio",
                        "16:9",
                        "--ref",
                        str(ref_img),
                        "--out",
                        str(out_img),
                        "--dry-run",
                        "--json",
                    ],
                    capture_output=True,
                    text=True,
                    check=False,
                    env={**os.environ, "GEMINI_API_KEY": "gem-secret-abc"},
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertNotIn("gem-secret-abc", proc.stdout)
                parsed = json.loads(proc.stdout)
                self.assertTrue(parsed["dry_run"])
                self.assertEqual(parsed["ref_count"], 1)

    def test_deck_shell_assembly_notes_skin_and_lint_clean(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            slides_dir = td_path / "slides"
            slides_dir.mkdir()

            (slides_dir / "s01.html").write_text(
                """<!-- slide: {"slide_number": 1, "transition": "morph"} -->
<style>
.hero { padding: 120px 112px; }
.hero h1 { font-size: 96px; color: var(--ink); }
</style>
<div class="hero">
  <h1 data-morph-id="headline">Otto Slide 双轨引擎</h1>
  <p>零依赖 HTML 舞台与 16x8 WCAG 色彩校准</p>
  <aside class="notes">开场强调双轨架构：Track A 代码矢量与 Track B 母图生图。</aside>
</div>
""",
                encoding="utf-8",
            )

            (slides_dir / "s02.html").write_text(
                """<!-- slide: {"slide_number": 2} -->
<style>
.diag { padding: 96px 112px; }
</style>
<div class="diag">
  <h2 data-morph-id="headline">系统拓扑视图</h2>
  <svg viewBox="0 0 600 240" role="img" aria-labelledby="t-topo d-topo">
    <title id="t-topo">Core Pipeline</title>
    <desc id="d-topo">Two connected stages with calibrated contrast.</desc>
    <rect x="20" y="60" width="200" height="100" rx="12" fill="var(--surface)" stroke="var(--ink)" stroke-width="2"/>
    <path data-draw="stroke" d="M220 110 L360 110" stroke="var(--accent)" stroke-width="4" fill="none"/>
    <rect x="360" y="60" width="200" height="100" rx="12" fill="var(--surface)" stroke="var(--accent)" stroke-width="3"/>
  </svg>
</div>
""",
                encoding="utf-8",
            )

            theme_path = td_path / "theme.json"
            theme_path.write_text(
                json.dumps(
                    {
                        "title": "Otto Slide Architecture",
                        "skin": "flexoki",
                        "palette": "observable",
                        "font_style": "tech",
                        "motion": "refined",
                        "header": {"brand_name": "OTTO", "show_page_num": True},
                    }
                ),
                encoding="utf-8",
            )

            out_html = td_path / "web" / "index.html"
            res = deck_shell.assemble_from_slides_dir(slides_dir, out_html, theme_path=theme_path, ratio="16:9")
            self.assertTrue(res["ok"])
            self.assertEqual(res["slide_count"], 2)
            self.assertEqual(res["lang"], "zh-CN")
            self.assertEqual(res["warnings"], [])

            html_body = out_html.read_text(encoding="utf-8")
            self.assertIn('data-notes="开场强调双轨架构：Track A 代码矢量与 Track B 母图生图。"', html_body)
            self.assertNotIn('<aside class="notes">', html_body)
            self.assertIn("--spring-glide: linear(", html_body)
            self.assertIn("id=\"deck-overview\"", html_body)
            self.assertIn('.slide[data-slide="1"] .hero h1', html_body)

            lint_res = lint_deck.lint_deck_file(out_html, offline=True, strict_svg=True)
            self.assertEqual(lint_res["status"], "OK", lint_res["errors"])
            self.assertEqual(lint_res["slide_count"], 2)
            self.assertEqual(lint_res["svg_count"], 1)

    def test_deck_shell_rejects_baked_reference_draft(self) -> None:
        with self.assertRaises(ValueError):
            deck_shell.assemble_deck_html(
                [{"slide_number": 1, "html": '<img src="../assets/reference/s1.png" alt="draft"/>'}]
            )

    def test_lint_deck_catches_slop_and_a11y_violations(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bad_html = Path(td) / "bad.html"
            bad_html.write_text(
                """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <style>:root { --bg: #ffffff; --ink: #cccccc; }</style>
</head>
<body>
  <div class="deck-stage">
    <section class="slide" data-slide="1">
      <h1 id="dup">架构总览｜第一部分</h1>
      <input type="text" value="form slop" />
      <button onclick="alert(1)">Bad</button>
      <svg id="dup" role="img">
        <feTurbulence type="fractalNoise" baseFrequency="0.05"/>
      </svg>
    </section>
  </div>
</body>
</html>""",
                encoding="utf-8",
            )
            rep = lint_deck.lint_deck_file(bad_html, offline=True, strict_svg=True)
            self.assertEqual(rep["status"], "FAIL")
            joined = "\n".join(rep["errors"])
            self.assertIn("fullwidth pipe '｜'", joined)
            self.assertIn("interactive form element <input>", joined)
            self.assertIn("executable inline handler 'onclick'", joined)
            self.assertIn("expensive SVG filter <feturbulence>", joined)
            self.assertIn("WCAG contrast failure", joined)
            self.assertIn("duplicate id='dup'", joined)
            self.assertIn("must have a viewBox", joined)

    def test_preview_styles_generates_offline_lint_clean_board(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_html = Path(td) / "preview" / "style-options.html"
            res = preview_styles.generate_style_preview(
                out_html,
                title="Otto Multi-Agent Runtime",
                brand_color="#ffe600",  # Low contrast yellow on light paper -> auto-calibrated!
                ratio="16:9",
            )
            self.assertTrue(res["ok"])
            self.assertEqual(len(res["options"]), 3)
            self.assertTrue(res["options"][0]["brand_color_adjusted"])
            self.assertTrue(out_html.is_file())
            self.assertTrue(Path(res["out_json"]).is_file())

            lint_res = lint_deck.lint_deck_file(out_html, offline=True, strict_svg=True)
            self.assertEqual(lint_res["status"], "OK", lint_res["errors"])

    def test_shipped_stage2_assets_and_layouts_lint_clean(self) -> None:
        pairings_path = ROOT / "assets" / "themes" / "curated-pairings.json"
        self.assertTrue(pairings_path.is_file())
        pairings_data = json.loads(pairings_path.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(pairings_data.get("pairings", [])), 6)
        for p in pairings_data["pairings"]:
            resolved = verify_contrast.resolve_slide_theme(p["skin"], p["palette"])
            self.assertGreaterEqual(verify_contrast.contrast_ratio(resolved["ink"], resolved["bg"]), 4.5)

        mockups_svg = ROOT / "assets" / "icons-and-mockups.svg"
        svg_rep = lint_deck.lint_deck_file(mockups_svg, offline=True, strict_svg=True, check_contrast=False)
        self.assertEqual(svg_rep["status"], "OK", svg_rep["errors"])

        layouts_dir = ROOT / "assets" / "layouts"
        with tempfile.TemporaryDirectory() as td:
            theme_file = Path(td) / "theme.json"
            theme_file.write_text(
                json.dumps(verify_contrast.resolve_slide_theme("corporate", "paired")),
                encoding="utf-8",
            )
            assembled = Path(td) / "starter-deck.html"
            res = deck_shell.assemble_from_slides_dir(layouts_dir, assembled, theme_path=theme_file, ratio="16:9")
            self.assertTrue(res["ok"])
            self.assertEqual(res["slide_count"], 15)
            self.assertEqual(res["warnings"], [])
            assembled_html = assembled.read_text(encoding="utf-8")
            self.assertIn("html:lang(zh)", assembled_html)
            self.assertIn("--lh-display: 1.22;", assembled_html)

            deck_rep = lint_deck.lint_deck_file(assembled, offline=True, strict_svg=True)
            self.assertEqual(deck_rep["status"], "OK", deck_rep["errors"])
            self.assertEqual(deck_rep["warnings"], [])


if __name__ == "__main__":
    unittest.main()
