#!/usr/bin/env python3
"""Tier 1 media, layout skeleton, OOXML (.pptx) compilation, and deck verification tests."""
from __future__ import annotations

import json
import struct
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import deck_shell
import extract_pptx_lite
import html_to_pptx
import measure_slide_layout
import media_tools
import verify_contrast
import verify_deck

try:
    from PIL import Image, ImageDraw
    HAS_PILLOW = True
except ImportError:
    HAS_PILLOW = False


class TestTier1CompilationAndMedia(unittest.TestCase):
    def test_html_to_pptx_svg_tables_morph_notes_and_verify_roundtrip(self) -> None:
        """End-to-end HTML/SVG -> Native Editable .pptx -> extract_pptx_lite & verify_deck parity."""
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            slides_dir = td_path / "slides"
            slides_dir.mkdir()

            # Copy the 4 shipped anti-slop layouts and enrich Slide 1 with speaker notes
            for src_file in sorted((ROOT / "assets" / "layouts").glob("*.html")):
                content = src_file.read_text(encoding="utf-8")
                if src_file.name.startswith("s01-"):
                    content += '\n<aside class="notes">Highlight zero-drift optimistic locking on opening slide.</aside>\n'
                (slides_dir / src_file.name).write_text(content, encoding="utf-8")

            theme_obj = verify_contrast.resolve_slide_theme("corporate", "paired")
            theme_obj["title"] = "Otto Architecture Roadshow"
            theme_obj["motion"] = "refined"
            theme_obj["header"] = {"brand_name": "OTTO", "show_page_num": True}
            theme_file = td_path / "theme.json"
            theme_file.write_text(json.dumps(theme_obj), encoding="utf-8")

            web_html = td_path / "web" / "index.html"
            ds_res = deck_shell.assemble_from_slides_dir(slides_dir, web_html, theme_path=theme_file, ratio="16:9")
            self.assertTrue(ds_res["ok"])
            self.assertEqual(ds_res["slide_count"], 11)

            out_pptx = td_path / "dist" / "deck.pptx"
            pptx_res = html_to_pptx.compile_html_to_pptx(web_html, out_pptx, no_browser=True, do_audit=True)
            self.assertTrue(pptx_res["ok"], pptx_res.get("audit"))
            self.assertEqual(pptx_res["slide_count"], 11)

            audit = pptx_res["audit"]
            self.assertTrue(audit["ok"], audit["issues"])
            self.assertGreaterEqual(audit["editable_text_shapes"], 35)
            self.assertGreaterEqual(audit["native_vector_shapes"], 30)
            self.assertEqual(audit["native_tables"], 1)
            self.assertEqual(audit["morph_transitions"], 1)

            # Round-trip extraction via pure-stdlib extract_pptx_lite
            extracted = extract_pptx_lite.extract_pptx_package(out_pptx)
            self.assertEqual(extracted["slide_count"], 11)
            self.assertEqual(extracted["slide_size_in"], [13.33, 7.5])
            self.assertEqual(extracted["notes_slides"], 1)
            self.assertIn("Deterministic Agent Orchestration", extracted["slides"][0]["title"])
            self.assertIn("optimistic locking", extracted["slides"][0]["notes"])
            self.assertEqual(len(extracted["slides"][2]["tables"]), 1)
            self.assertEqual(extracted["slides"][2]["tables"][0][0][0], "Dimension")

            # Verify HTML <-> PPTX parity gate (including standalone <span> cover labels & proportional table gridCols)
            verify_dir = td_path / "verify"
            v_rep = verify_deck.verify_deliverables(
                web_html, pptx_path=out_pptx, out_dir=verify_dir, skip_render=True
            )
            self.assertTrue(v_rep["verification_ok"], v_rep["issues"])
            self.assertEqual(v_rep["pptx_text_parity"]["missing"], [])
            self.assertIn("structural_html", v_rep["verified_tiers"])
            self.assertIn("structural_pptx", v_rep["verified_tiers"])
            self.assertIn("pptx_text_parity", v_rep["verified_tiers"])
            self.assertTrue((verify_dir / "verification-report.json").is_file())
            with zipfile.ZipFile(out_pptx, "r") as zf:
                s3_root = ET.fromstring(zf.read("ppt/slides/slide3.xml"))
            a_ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
            col_ws = [int(c.get("w", "0")) for c in s3_root.findall(".//a:tblGrid/a:gridCol", a_ns)]
            self.assertEqual(len(col_ws), 3)
            self.assertLess(col_ws[0], col_ws[1])
            self.assertLess(col_ws[1], col_ws[2])

    def test_html_to_pptx_manifest_fallback_and_bleed_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            manifest_path = td_path / "deck-manifest.json"
            manifest_path.write_text(
                json.dumps(
                    {
                        "title": "Manifest Fallback Deck",
                        "ratio": "3:4",
                        "slides": [
                            {
                                "title": "Portrait Social Cover",
                                "bg": "#FAF7F5",
                                "ink": "#291334",
                                "texts": ["Zero browser dependency fallback path"],
                                "notes": "Verify 3:4 portrait EMU dimensions.",
                            },
                            {
                                "title": "Benchmark Matrix",
                                "bg": "#FAF7F5",
                                "ink": "#291334",
                                "tables": [[["Metric", "Value"], ["Contrast", "4.65:1"]]],
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            out_pptx = td_path / "portrait.pptx"
            res = html_to_pptx.build_pptx_from_manifest(manifest_path, out_pptx, do_audit=True)
            self.assertTrue(res["ok"], res.get("audit"))
            extracted = extract_pptx_lite.extract_pptx_package(out_pptx)
            self.assertEqual(extracted["slide_size_in"], [7.5, 10.0])
            self.assertEqual(extracted["notes_slides"], 1)
            self.assertEqual(len(extracted["slides"][1]["tables"]), 1)

            # Floating bleed cutout violation detection
            bad_bleed_html = td_path / "bleed.html"
            deck_shell.compose_deck_file(
                [
                    {
                        "slide_number": 1,
                        "bg": "#F4F6F9",
                        "html": '<h1>Cutout Check</h1><img class="hero-bleed" src="hero.png" style="position:absolute;left:240px;top:180px;" alt="cutout"/>',
                    }
                ],
                bad_bleed_html,
                theme=verify_contrast.resolve_slide_theme("corporate", "paired"),
            )
            v_bad = verify_deck.verify_deliverables(bad_bleed_html, skip_pptx=True, skip_render=True)
            self.assertFalse(v_bad["verification_ok"])
            self.assertTrue(any("floating-bleed-cutout" in iss for iss in v_bad["issues"]))

    def test_image_morph_pairing_in_manifest_and_static_html(self) -> None:
        """Preserve image Morph pairing (!!<id> on <p:pic>) across manifest and static HTML exports."""
        def _minimal_png() -> bytes:
            def _chunk(tag: bytes, payload: bytes) -> bytes:
                crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
                return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)
            ihdr = struct.pack(">IIBBBBB", 16, 16, 8, 2, 0, 0, 0)
            idat = zlib.compress(b"".join(b"\x00" + (b"\x1d\x4e\xd8" * 16) for _ in range(16)))
            return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")

        ns = {
            "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
            "p159": "http://schemas.microsoft.com/office/powerpoint/2015/09/main",
        }
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            img_file = td_path / "hero.png"
            img_file.write_bytes(_minimal_png())

            manifest_path = td_path / "image-morph.json"
            manifest_path.write_text(
                json.dumps({
                    "title": "Image Morph Regression",
                    "ratio": "16:9",
                    "slides": [
                        {
                            "title": "Before Position",
                            "elements": [{"kind": "image", "src": "hero.png", "x": 120, "y": 240, "w": 420, "h": 280, "morph_id": "hero-img"}],
                        },
                        {
                            "title": "After Position",
                            "elements": [{"kind": "image", "src": "hero.png", "x": 980, "y": 220, "w": 560, "h": 370, "morph_id": "hero-img"}],
                        },
                    ],
                }),
                encoding="utf-8",
            )
            out_pptx = td_path / "image-morph.pptx"
            res = html_to_pptx.build_pptx_from_manifest(manifest_path, out_pptx, do_audit=True)
            self.assertTrue(res["ok"], res.get("audit"))
            self.assertEqual(res["diagnostics"], [])
            self.assertEqual(res["audit"]["morph_transitions"], 1)
            with zipfile.ZipFile(out_pptx, "r") as zf:
                s1 = ET.fromstring(zf.read("ppt/slides/slide1.xml"))
                s2 = ET.fromstring(zf.read("ppt/slides/slide2.xml"))
            self.assertEqual([c.get("name") for c in s1.findall(".//p:pic/p:nvPicPr/p:cNvPr", ns)], ["!!hero-img"])
            self.assertEqual([c.get("name") for c in s2.findall(".//p:pic/p:nvPicPr/p:cNvPr", ns)], ["!!hero-img"])
            self.assertIsNone(s1.find(".//p159:morph", ns))
            self.assertIsNotNone(s2.find(".//p159:morph", ns))

            # Duplicate image morph_id on the same slide must still be rejected cleanly
            dup_manifest = td_path / "dup-image-morph.json"
            dup_manifest.write_text(
                json.dumps({
                    "title": "Duplicate Image Morph",
                    "slides": [
                        {
                            "title": "Dup Slide",
                            "elements": [
                                {"kind": "image", "src": "hero.png", "x": 100, "y": 240, "w": 240, "h": 180, "morph_id": "hero-img"},
                                {"kind": "image", "src": "hero.png", "x": 420, "y": 240, "w": 240, "h": 180, "morph_id": "hero-img"},
                            ],
                        },
                        {
                            "title": "Target Slide",
                            "transition": "morph",
                            "elements": [{"kind": "image", "src": "hero.png", "x": 860, "y": 240, "w": 320, "h": 220, "morph_id": "hero-img"}],
                        },
                    ],
                }),
                encoding="utf-8",
            )
            dup_pptx = td_path / "dup-image-morph.pptx"
            dup_res = html_to_pptx.build_pptx_from_manifest(dup_manifest, dup_pptx, do_audit=True)
            self.assertTrue(dup_res["ok"])
            self.assertEqual(dup_res["audit"]["morph_transitions"], 0)
            self.assertIn((1, "hero-img", "duplicate_morph_id"), {(d["slide"], d["morph_id"], d["reason"]) for d in dup_res["diagnostics"]})

            # Static HTML (--no-browser) image Morph pairing
            html_deck = td_path / "static-img.html"
            deck_shell.compose_deck_file([
                {"slide_number": 1, "transition": "none", "html": '<h1>Slide 1</h1><img src="hero.png" data-morph-id="hero-img" alt="hero"/>'},
                {"slide_number": 2, "transition": "morph", "html": '<h2>Slide 2</h2><img src="hero.png" data-morph-id="hero-img" alt="hero"/>'},
            ], html_deck)
            static_pptx = td_path / "static-img.pptx"
            st_res = html_to_pptx.compile_html_to_pptx(html_deck, static_pptx, no_browser=True, do_audit=True)
            self.assertTrue(st_res["ok"], st_res.get("audit"))
            self.assertEqual(st_res["diagnostics"], [])
            self.assertEqual(st_res["audit"]["morph_transitions"], 1)

    @unittest.skipUnless(HAS_PILLOW, "Pillow not installed")
    def test_media_tools_and_measure_slide_layout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)

            # 1. Brand reference card & trimmed logo
            logo_src = td_path / "logo-raw.png"
            logo_im = Image.new("RGBA", (200, 120), (0, 0, 0, 0))
            ImageDraw.Draw(logo_im).rounded_rectangle([40, 24, 160, 96], radius=16, fill=(29, 78, 216, 255))
            logo_im.save(logo_src)

            brand_card = td_path / "brand" / "brand-ref.png"
            trimmed_logo = td_path / "brand" / "logo-4x.png"
            br_res = media_tools.build_brand_ref_card(
                name="Otto",
                colors_spec="#1D4ED8:Primary,#0F172A:Ink",
                logo_path=logo_src,
                out_card=brand_card,
                out_logo=trimmed_logo,
            )
            self.assertTrue(br_res["ok"])
            self.assertEqual(br_res["size"], [1280, 720])
            with Image.open(trimmed_logo) as tim:
                self.assertLess(tim.width, 200)

            # 2. Synthetic Stage-1 16:9 reference slides -> measure_slide_layout + stitch + crop
            ref_dir = td_path / "assets" / "reference"
            ref_dir.mkdir(parents=True)
            s1_path = ref_dir / "s1.png"
            s1_im = Image.new("RGB", (1536, 864), (244, 246, 249))
            d1 = ImageDraw.Draw(s1_im)
            # Simulated headline band + right bleeding focal visual
            d1.rectangle([96, 160, 760, 236], fill=(30, 41, 59))
            d1.rectangle([1080, 120, 1536, 780], fill=(29, 78, 216))
            s1_im.save(s1_path)

            s2_path = ref_dir / "s2.png"
            s2_im = Image.new("RGB", (1536, 864), (18, 22, 34))
            d2 = ImageDraw.Draw(s2_im)
            # Textured gradient corners to trigger clean_backdrop_plate
            for gx in range(0, 520, 8):
                d2.line([(gx, 0), (0, gx)], fill=(120, 90, 220), width=3)
            d2.rectangle([100, 150, 720, 210], fill=(240, 245, 252))
            s2_im.save(s2_path)

            skel_out = td_path / "verify" / "layout-skeleton.json"
            skel = measure_slide_layout.measure_deck_layout([s1_path, s2_path], out_path=skel_out)
            self.assertTrue(skel["ok"])
            self.assertEqual(skel["slide_count"], 2)
            self.assertEqual(skel["slides"][0]["polarity"], "light")
            self.assertEqual(skel["slides"][0]["backdrop_recommendation"], "flat_solid")
            self.assertTrue(skel["slides"][0]["layout"]["has_right_visual_bleed"])
            self.assertEqual(skel["slides"][1]["polarity"], "dark")
            self.assertEqual(skel["slides"][1]["backdrop_recommendation"], "clean_backdrop_plate")
            self.assertTrue(skel_out.is_file())

            # Stitch 2-up contact sheet & prepare-ref compression
            sheet_out = td_path / "verify" / "overview.png"
            st_res = media_tools.stitch_contact_sheet([s1_path, s2_path], sheet_out, cols=2, labels=["S1", "S2"])
            self.assertTrue(st_res["ok"])
            self.assertTrue(sheet_out.is_file())

            prep_out = td_path / "verify" / "ref.jpg"
            pr_res = media_tools.prepare_ref_image(sheet_out, prep_out, max_bytes=250_000)
            self.assertTrue(pr_res["ok"])
            self.assertLessEqual(pr_res["bytes"], 250_000)

            # Crop right-bleeding visual with bottom fade + solid matte background
            crop_out = td_path / "crops" / "right-hero.png"
            cr_res = media_tools.crop_region(
                s1_path,
                crop_out,
                bbox_raw="1350,150,570,825",
                coord_space="1920x1080",
                mask="rounded:20",
                fade_edge="bottom:25",
                matte_bg="#F4F6F9",
            )
            self.assertTrue(cr_res["ok"])
            self.assertEqual(cr_res["mode"], "RGB")
            self.assertIn("right", cr_res["bleed_edges"])
            self.assertIn("right: 0;", cr_res["anchor_css"])

            # 3. Sprite sheet prompt & transparent slicing
            items_json = td_path / "items.json"
            items_json.write_text(
                json.dumps([
                    {"id": "gate_lock", "desc": " Isometric brass padlock"},
                    {"id": "dag_node", "desc": " Glowing cobalt cube"},
                ]),
                encoding="utf-8",
            )
            sp_res = media_tools.build_sheet_prompt(items_json, ratio="16:9")
            self.assertEqual(sp_res["grid"], [2, 1])

            sprite = Image.new("RGB", (800, 400), (255, 255, 255))
            sd = ImageDraw.Draw(sprite)
            sd.ellipse([120, 100, 280, 300], fill=(180, 90, 30))
            sd.rectangle([520, 110, 680, 290], fill=(29, 78, 216))
            sprite_path = td_path / "sprite.png"
            sprite.save(sprite_path)

            cutouts_dir = td_path / "cutouts"
            sl_res = media_tools.slice_asset_sheet(sprite_path, items_json, cutouts_dir, remove_bg="white")
            self.assertEqual(sl_res["count"], 2)
            for out_item in sl_res["outputs"]:
                self.assertFalse(out_item["empty"])
                with Image.open(out_item["out"]) as cim:
                    self.assertEqual(cim.mode, "RGBA")
                    self.assertEqual(cim.getpixel((0, 0))[3], 0)

            # 4. 3:4 Social image pack export + zip
            xhs_deck = td_path / "xhs"
            xhs_ref = xhs_deck / "assets" / "reference"
            xhs_ref.mkdir(parents=True)
            for idx in (1, 2):
                card_im = Image.new("RGB", (1104, 1472), (250, 247, 245))
                ImageDraw.Draw(card_im).rectangle([80, 120, 980, 320], fill=(166, 30, 105))
                card_im.save(xhs_ref / f"s{idx}.png")

            ex_res = media_tools.export_deck_images(xhs_deck, ratio="3:4")
            self.assertTrue(ex_res["ok"])
            self.assertEqual(ex_res["count"], 2)
            with Image.open(ex_res["files"][0]) as exp_im:
                self.assertEqual(exp_im.size, (1080, 1440))
            with zipfile.ZipFile(ex_res["out_zip"], "r") as zf:
                self.assertEqual(sorted(zf.namelist()), ["01.png", "02.png"])


if __name__ == "__main__":
    unittest.main()
