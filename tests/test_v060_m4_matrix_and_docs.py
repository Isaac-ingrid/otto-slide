#!/usr/bin/env python3
"""v0.6.0 M4 regression suite covering T07 (legacy PPTX reconciliation), T08 (multi-ratio & dark silk opt-in),
and T10 / docs contract (direct-finish vs preview-first workflow & reachable references).
"""
from __future__ import annotations

import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _story_deck as sdeck
import deck_shell as ds
import extract_pptx_lite as epl
import html_to_pptx as h2p
import lint_deck as ld
import preview_styles as ps
import verify_contrast as vc
import verify_deck as vd


def _make_rgb_png(w: int = 72, h: int = 48, rgb: tuple[int, int, int] = (28, 88, 152)) -> bytes:
    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + (bytes(rgb) * w) for _ in range(h))
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw, 9)) + _chunk(b"IEND", b"")


def _write_legacy_q3_pptx(dest: Path) -> Path:
    """Build a synthetic legacy PPTX containing title, body copy, speaker notes, table, and embedded PNG."""
    png_blob = _make_rgb_png()
    slides = [
        {
            "slide_number": 1,
            "html": (
                '<div style="padding:96px 112px;">'
                "<h1>2024 Q3 区域交付复盘</h1>"
                "<p>本页汇总华东与华南产线实测良率，保留全部原始口径。</p>"
                '<img src="legacy-device.png" alt="产线实拍终端" style="width:360px;height:240px;" />'
                "</div>"
            ),
            "notes": "口头说明：第三季度设备换型停机已计入分母，不作剔除美化。",
        },
        {
            "slide_number": 2,
            "html": (
                '<div style="padding:96px 112px;">'
                "<h2>产线关键指标对照表</h2>"
                "<table><thead><tr><th>产线</th><th>样本批次</th><th>一次通过率</th></tr></thead>"
                "<tbody><tr><td>苏州 A 线</td><td>128 批</td><td>近 98.4%</td></tr>"
                "<tr><td>东莞 B 线</td><td>96 批</td><td>超 97.1%</td></tr></tbody></table>"
                "</div>"
            ),
            "notes": "口头说明：东莞 B 线含两批新模具试产。",
        },
    ]
    with tempfile.TemporaryDirectory() as td:
        td_p = Path(td)
        (td_p / "legacy-device.png").write_bytes(png_blob)
        src_html = td_p / "legacy.html"
        ds.compose_deck_file(slides, src_html, theme=vc.resolve_slide_theme("corporate", "paired"), ratio="16:9")
        h2p.compile_html_to_pptx(src_html, dest, no_browser=True, do_audit=True)
    return dest


class TestV060M4MatrixAndDocs(unittest.TestCase):
    def test_t07_legacy_pptx_table_notes_and_image_reconciliation(self) -> None:
        """T07: Extract legacy PPTX with table, notes, and image; verify lossless overhaul & pinpoint missing copy."""
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            legacy_pptx = _write_legacy_q3_pptx(folder / "legacy-q3.pptx")
            media_dir = folder / "web" / "assets" / "pptx-import"
            extracted = epl.extract_pptx_package(legacy_pptx, out_dir=media_dir, rel_prefix="assets/pptx-import", write_manifest=True)
            self.assertEqual(extracted["slide_count"], 2)
            self.assertEqual(extracted["notes_slides"], 2)
            self.assertEqual(len(extracted["unique_images"]), 1)
            self.assertEqual(len(extracted["slides"][1]["tables"]), 1)

            img_rel = extracted["slides"][0]["images"][0]["path"]
            tbl = extracted["slides"][1]["tables"][0]
            tr_html = "".join(
                "<tr>" + "".join(f"<th>{c}</th>" if r_i == 0 else f"<td>{c}</td>" for c in row) + "</tr>"
                for r_i, row in enumerate(tbl)
            )
            overhauled_slides = [
                {
                    "slide_number": 1,
                    "include_header": False,
                    "html": (
                        '<div style="padding:92px 112px;">'
                        f'<h1>{extracted["slides"][0]["title"]}</h1>'
                        f'<p style="font-size:30px;">{extracted["slides"][0]["texts"][0]}</p>'
                        f'<img src="{img_rel}" alt="实拍图" style="position:absolute;left:1180px;top:360px;width:480px;height:320px;" />'
                        "</div>"
                    ),
                    "notes": extracted["slides"][0]["notes"],
                },
                {
                    "slide_number": 2,
                    "include_header": False,
                    "html": (
                        '<div style="padding:92px 112px;">'
                        f'<h2>{extracted["slides"][1]["title"]}</h2>'
                        f'<table style="width:100%;border-collapse:collapse;font-size:28px;">{tr_html}</table>'
                        "</div>"
                    ),
                    "notes": extracted["slides"][1]["notes"],
                },
            ]
            rebuilt_html = folder / "web" / "index.html"
            rebuilt_pptx = folder / "dist" / "overhauled.pptx"
            ds.compose_deck_file(overhauled_slides, rebuilt_html, theme=vc.resolve_slide_theme("flexoki", "observable"), ratio="16:9")
            self.assertEqual(ld.lint_deck_file(rebuilt_html, offline=True, strict_svg=True)["status"], "OK")
            c_rep = h2p.compile_html_to_pptx(rebuilt_html, rebuilt_pptx, no_browser=True, do_audit=True)
            self.assertTrue(c_rep["ok"], c_rep.get("audit"))
            v_ok = vd.verify_deliverables(rebuilt_html, pptx_path=rebuilt_pptx, skip_render=True)
            self.assertTrue(v_ok["verification_ok"], v_ok["issues"])

            # Verify missing-item pinpointing: tamper PPTX by dropping '超 97.1%' from slide 2 XML.
            tampered_pptx = folder / "dist" / "tampered.pptx"
            with zipfile.ZipFile(rebuilt_pptx, "r") as zin, zipfile.ZipFile(tampered_pptx, "w", zipfile.ZIP_DEFLATED) as zout:
                for item in zin.infolist():
                    data = zin.read(item.filename)
                    if item.filename == "ppt/slides/slide2.xml":
                        data = data.replace("超 97.1%".encode("utf-8"), "缺失".encode("utf-8"))
                    zout.writestr(item, data)
            v_bad = vd.verify_deliverables(rebuilt_html, pptx_path=tampered_pptx, skip_render=True)
            self.assertFalse(v_bad["verification_ok"])
            self.assertTrue(any(m["slide"] == 2 and "超 97.1%" in m["text"] for m in v_bad["pptx_text_parity"]["missing"]))

    def test_t08_multi_ratio_canvases_and_dark_silk_opt_in_regression(self) -> None:
        """T08: 3:4, 9:16, 1:1 canvases & dark aurora-silk preserve dimensions and never enable motion unasked."""
        expected_ratios = {
            "3:4": ((1080, 1440), [7.5, 10.0]),
            "9:16": ((1080, 1920), [7.5, 13.33]),
            "1:1": ((1440, 1440), [10.0, 10.0]),
        }
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            s15_src = (ROOT / "assets" / "layouts" / "s15-minimal-thesis.html").read_text(encoding="utf-8")
            for ratio_key, (px_pair, inch_pair) in expected_ratios.items():
                frag = ds.parse_slide_fragment_html(s15_src, default_slide_number=1)
                out_html = folder / f"deck-{ratio_key.replace(':', 'x')}.html"
                out_pptx = folder / f"deck-{ratio_key.replace(':', 'x')}.pptx"
                rep = ds.compose_deck_file([frag], out_html, theme=vc.resolve_slide_theme("corporate", "paired"), ratio=ratio_key)
                self.assertEqual((rep["canvas"]["width"], rep["canvas"]["height"]), px_pair)
                raw_html = out_html.read_text(encoding="utf-8")
                self.assertIn('data-motion="none"', raw_html)
                self.assertNotIn('data-ambient="webgl-silk"', raw_html)
                self.assertEqual(ld.lint_deck_file(out_html, offline=True, strict_svg=True)["status"], "OK")
                h2p.compile_html_to_pptx(out_html, out_pptx, no_browser=True, do_audit=True)
                ext = epl.extract_pptx_package(out_pptx)
                self.assertEqual(ext["slide_size_in"], inch_pair)
                self.assertTrue(vd.verify_deliverables(out_html, pptx_path=out_pptx, skip_render=True)["verification_ok"])

            # Opt-in aurora-silk + webgl-silk on 16:9 still works while keeping motion="none" unless requested.
            silk_html = folder / "silk" / "index.html"
            ds.compose_deck_file(
                [{"slide_number": 1, "visual_role": "cover", "html": '<div style="padding:120px;"><h1>暗场丝绸样稿</h1></div>'}],
                silk_html,
                theme={"visual_style": "aurora-silk", "ambient": "webgl-silk"},
                ratio="16:9",
            )
            silk_raw = silk_html.read_text(encoding="utf-8")
            self.assertIn('data-ambient="webgl-silk"', silk_raw)
            self.assertIn('data-motion="none"', silk_raw)
            self.assertEqual(ld.lint_deck_file(silk_html, offline=True, strict_svg=True)["status"], "OK")

    def test_t10_direct_finish_vs_preview_first_and_v060_docs_contract(self) -> None:
        """T10: Same story input supports preview-first (3 candidates) and direct-finish delivery; v0.6.0 docs align."""
        skill_text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn('version: "0.6.0"', skill_text)
        for step_kw in ("### 1. 需求", "### 2. 事实", "### 3. 选型", "### 4. 生成", "### 5. 验收", "### 6. 交付"):
            self.assertIn(step_kw, skill_text)
        self.assertTrue((ROOT / "references" / "story-cjk-and-layouts.md").is_file())
        eval_data = json.loads((ROOT / "evals" / "evals.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(eval_data["evals"]), 6)

        sample_story = ROOT / "assets" / "previews" / "global-ev-sales.zh-CN.json"
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            # Mode A (Preview-first): produces 3 selectable options & stops before creating deck/pptx.
            pv_html = folder / "preview" / "board.html"
            pv_manifest = ps.generate_style_preview(pv_html, story_path=sample_story, no_browser=True)
            self.assertEqual(len(pv_manifest["options"]), 3)
            self.assertFalse((folder / "direct" / "index.html").exists())

            # Mode B (Direct-finish): materialize recommended Swiss Research direction directly into deliverable HTML + PPTX.
            direct_html = folder / "direct" / "index.html"
            direct_pptx = folder / "direct" / "deck.pptx"
            mat = sdeck.materialize_story_deck(
                preview_json_path=Path(pv_manifest["out_json"]),
                story_path=sample_story,
                select_option="swiss-research",
                slides_out_dir=folder / "direct" / "slides",
                theme_out_path=folder / "direct" / "theme.json",
                deck_out_path=direct_html,
                compose_fn=ds.compose_deck_file,
                use_browser=False,
            )
            self.assertTrue(mat["ok"])
            self.assertEqual(mat["pages"][1]["chart_type"], "bar-horizontal")
            h2p.compile_html_to_pptx(direct_html, direct_pptx, no_browser=True, do_audit=True)
            self.assertTrue(vd.verify_deliverables(direct_html, pptx_path=direct_pptx, skip_render=True)["verification_ok"])


if __name__ == "__main__":
    unittest.main()
