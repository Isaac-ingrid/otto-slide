import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from xml.etree import ElementTree
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import deck_shell as ds
import extract_pptx_lite as epl
import html_to_pptx as h2p
import lint_deck as ld
import verify_contrast as vc
import verify_deck as vd
import _story_renderers as stories

PREVIEW_CLI = ROOT / "scripts/preview_styles.py"
DECK_CLI = ROOT / "scripts/deck_shell.py"
PPTX_CLI = ROOT / "scripts/html_to_pptx.py"


def _make_sample_png(width: int = 80, height: int = 60, rgb: tuple[int, int, int] = (38, 78, 136)) -> bytes:
    def _chunk(tag: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    row = b"\x00" + bytes(rgb) * width
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(row * height, 9)) + _chunk(b"IEND", b"")


class TestV060M3KindsAndLayouts(unittest.TestCase):
    def test_photo_ratio_survives_static_export(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            slides = []
            ratios = [3 / 2, 3 / 4, 16 / 9]
            for i, (name, direction) in enumerate(zip(
                ("dial", "clay", "coast"), ("swiss-research", "editorial", "engineering")
            ), 1):
                story = stories.load_and_normalize_story(ROOT / "assets/previews" / f"{name}.zh-CN.json")
                html, rec = stories.render_story_page(story, direction=direction, page_index=1, svg_prefix=f"s{i}")
                self.assertEqual(rec["asset_status"], "embedded-safe-contain")
                slides.append(dict(slide_number=i, include_header=False, html=html,
                                   css=stories.SHARED_STORY_SLIDE_CSS))
            web, pptx = folder / "photos.html", folder / "photos.pptx"
            ds.compose_deck_file(slides, web, ratio="16:9", lang="zh-CN")
            report = h2p.compile_html_to_pptx(web, pptx, no_browser=True, do_audit=True)
            self.assertTrue(report["ok"], report["audit"])
            with ZipFile(pptx) as package:
                for i, ratio in enumerate(ratios, 1):
                    slide = ElementTree.fromstring(package.read(f"ppt/slides/slide{i}.xml"))
                    bounds = slide.find(".//{*}pic/{*}spPr/{*}xfrm/{*}ext")
                    self.assertIsNotNone(bounds)
                    self.assertAlmostEqual(int(bounds.get("cx")) / int(bounds.get("cy")), ratio, places=3)

    def test_t03_process_story_preserves_step_order_without_inventing_numbers(self) -> None:
        """T03: Technical process input without numbers renders 3 distinct directions and exports editable PPTX."""
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            process_story = {
                "schema_version": "0.6.0",
                "lang": "zh-CN",
                "kind": "process",
                "kicker": "架构机制评审",
                "title": "乐观锁补丁与双运行时校验流水线",
                "subtitle": "从请求接入到原子落盘，所有门禁按确定性顺序执行。",
                "evidence_title": "四阶段状态闸门推进路径",
                "steps": [
                    {"id": "step-read", "code": "S01", "label": "基线读取", "detail": "读取目标文件并计算原始字节摘要"},
                    {"id": "step-plan", "code": "S02", "label": "唯一块定位", "detail": "核对上下文锚点，拒绝歧义替换"},
                    {"id": "step-syntax", "code": "S03", "label": "语法预检", "detail": "在临时副本内完成树解析校验"},
                    {"id": "step-commit", "code": "S04", "label": "原子替换", "detail": "复验摘要一致后替换目标文件"},
                ],
                "highlight": 3,
                "source": "来源：本地 MCP 工作区架构规范（无跑分推断）。",
                "conclusion": "确定性门禁把错误拦在落盘之前",
                "takeaway": "顺序描述机制职责，不自动推导性能倍率或吞吐百分比。",
            }
            story_file = folder / "process.json"
            story_file.write_text(json.dumps(process_story, ensure_ascii=False, indent=2), encoding="utf-8")

            preview_html = folder / "preview" / "process-board.html"
            res = subprocess.run(
                [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(story_file), "--out", str(preview_html), "--no-browser", "--json"],
                capture_output=True, encoding="utf-8", check=True,
            )
            manifest = json.loads(res.stdout)
            self.assertEqual([o["direction"] for o in manifest["options"]], ["editorial", "swiss-research", "engineering"])
            self.assertEqual(
                [o["pages"][1]["chart_type"] for o in manifest["options"]],
                ["process-table", "process-swimlane-svg", "process-pipeline-svg"],
            )
            html_text = preview_html.read_text(encoding="utf-8")
            self.assertNotIn("%", html_text.split("<main", 1)[1].split("</main>", 1)[0])
            l_rep = ld.lint_deck_file(preview_html, offline=True, strict_svg=True)
            self.assertEqual(l_rep["status"], "OK", l_rep["errors"])

            deck_html = folder / "web" / "index.html"
            subprocess.run(
                [
                    sys.executable, "-B", str(DECK_CLI),
                    "--from-story-preview", str(preview_html.with_suffix(".json")),
                    "--story", str(story_file),
                    "--select", "engineering",
                    "--out", str(deck_html),
                    "--no-browser", "--json",
                ],
                capture_output=True, encoding="utf-8", check=True,
            )
            pptx_out = folder / "dist" / "engineering.pptx"
            subprocess.run(
                [sys.executable, "-B", str(PPTX_CLI), "--html", str(deck_html), "--out", str(pptx_out), "--no-browser", "--audit"],
                capture_output=True, encoding="utf-8", check=True,
            )
            v_rep = vd.verify_deliverables(deck_html, pptx_path=pptx_out, skip_render=True)
            self.assertTrue(v_rep["verification_ok"], v_rep["issues"])
            extracted = epl.extract_pptx_package(pptx_out)
            s2_text = " ".join(extracted["slides"][1]["texts"])
            positions = [s2_text.index(lbl) for lbl in ("基线读取", "唯一块定位", "语法预检", "原子替换")]
            self.assertEqual(positions, sorted(positions))

    def test_t04_narrative_story_with_image_and_missing_image_fallback_plus_t09_broken_ref(self) -> None:
        """T04 + T09: Brand story embeds real product photo safely, falls back cleanly when image is omitted, and rejects broken image paths."""
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            img_file = folder / "product-shot.png"
            img_file.write_bytes(_make_sample_png())

            with_img_story = {
                "schema_version": "0.6.0",
                "lang": "zh-CN",
                "kind": "narrative",
                "kicker": "品牌与器物志",
                "title": "安静桌面上的单旋钮声学监听终端",
                "subtitle": "围绕真实铝合金腔体与桌面触感组织叙事，不虚构认证标志。",
                "evidence_title": "实物材质与桌面安放细节",
                "scenes": [
                    {
                        "id": "scene-craft",
                        "heading": "一体切削铝腔体",
                        "body": "保留阳极氧化原色与实体阻尼旋钮，避免屏幕反光干扰工作专注。",
                        "image": "product-shot.png",
                        "caption": "图 01 · 实拍样品完整留白展示（未裁切边缘）。",
                    },
                    {
                        "id": "scene-desk",
                        "heading": "低噪走线底座",
                        "body": "背部隐藏式单线缆出口让小桌面保持干净。",
                    },
                ],
                "source": "来源：工业设计样机实测档案。",
                "conclusion": "让器物退后一步，把注意力还给声音",
                "takeaway": "后续样稿仅使用已授权实拍图；无实拍图时采用纯文字排印版式。",
            }
            with_img_path = folder / "narrative-with-img.json"
            with_img_path.write_text(json.dumps(with_img_story, ensure_ascii=False, indent=2), encoding="utf-8")

            pv_with = folder / "preview-with.html"
            res_with = subprocess.run(
                [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(with_img_path), "--out", str(pv_with), "--no-browser", "--json"],
                capture_output=True, encoding="utf-8", check=True,
            )
            m_with = json.loads(res_with.stdout)
            self.assertEqual(m_with["options"][0]["pages"][1]["asset_status"], "embedded-safe-contain")
            self.assertEqual(ld.lint_deck_file(pv_with, offline=True, strict_svg=True)["status"], "OK")

            deck_with = folder / "web-with" / "index.html"
            pptx_with = folder / "dist" / "narrative-with.pptx"
            subprocess.run(
                [sys.executable, "-B", str(DECK_CLI), "--from-story-preview", str(pv_with.with_suffix(".json")),
                 "--story", str(with_img_path), "--select", "editorial", "--out", str(deck_with), "--no-browser"],
                capture_output=True, encoding="utf-8", check=True,
            )
            subprocess.run(
                [sys.executable, "-B", str(PPTX_CLI), "--html", str(deck_with), "--out", str(pptx_with), "--no-browser", "--audit"],
                capture_output=True, encoding="utf-8", check=True,
            )
            v_with = vd.verify_deliverables(deck_with, pptx_path=pptx_with, skip_render=True)
            self.assertTrue(v_with["verification_ok"], v_with["issues"])
            ext_with = epl.extract_pptx_package(pptx_with)
            self.assertEqual(len(ext_with["slides"][1]["images"]), 1)

            no_img_story = json.loads(json.dumps(with_img_story))
            no_img_story["scenes"][0].pop("image")
            no_img_story["scenes"][0].pop("caption")
            no_img_path = folder / "narrative-no-img.json"
            no_img_path.write_text(json.dumps(no_img_story, ensure_ascii=False, indent=2), encoding="utf-8")

            pv_no = folder / "preview-no.html"
            res_no = subprocess.run(
                [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(no_img_path), "--out", str(pv_no), "--no-browser", "--json"],
                capture_output=True, encoding="utf-8", check=True,
            )
            m_no = json.loads(res_no.stdout)
            for opt in m_no["options"]:
                ev_page = opt["pages"][1]
                self.assertEqual(ev_page["asset_status"], "fallback-typographic")
                self.assertTrue(any(d["code"] == "missing_image_typographic_fallback" for d in ev_page["diagnostics"]))
            self.assertNotIn("<img", pv_no.read_text(encoding="utf-8"))

            deck_no = folder / "web-no" / "index.html"
            pptx_no = folder / "dist" / "narrative-no.pptx"
            subprocess.run(
                [sys.executable, "-B", str(DECK_CLI), "--from-story-preview", str(pv_no.with_suffix(".json")),
                 "--story", str(no_img_path), "--select", "editorial", "--out", str(deck_no), "--no-browser"],
                capture_output=True, encoding="utf-8", check=True,
            )
            subprocess.run(
                [sys.executable, "-B", str(PPTX_CLI), "--html", str(deck_no), "--out", str(pptx_no), "--no-browser", "--audit"],
                capture_output=True, encoding="utf-8", check=True,
            )
            v_no = vd.verify_deliverables(deck_no, pptx_path=pptx_no, skip_render=True)
            self.assertTrue(v_no["verification_ok"], v_no["issues"])

            saved_no_html = pv_no.read_text(encoding="utf-8")
            broken_story = json.loads(json.dumps(with_img_story))
            broken_story["scenes"][0]["image"] = "non-existent-photo.png"
            broken_path = folder / "broken.json"
            broken_path.write_text(json.dumps(broken_story, ensure_ascii=False), encoding="utf-8")
            bad = subprocess.run(
                [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(broken_path), "--out", str(pv_no), "--no-browser"],
                capture_output=True, encoding="utf-8",
            )
            self.assertEqual(bad.returncode, 2)
            self.assertIn("not found", bad.stderr)
            self.assertEqual(pv_no.read_text(encoding="utf-8"), saved_no_html)

    def test_m3_new_layouts_specimens_catalog_and_three_variants_each(self) -> None:
        """Verify s12..s15 specimen catalog and short/long/missing-asset specimens assemble, lint, and compile cleanly."""
        spec_root = ROOT / "assets" / "layouts" / "specimens"
        catalog = json.loads((spec_root / "catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(
            [item["id"] for item in catalog["layouts"]],
            ["s12-magazine-spread", "s13-product-spotlight", "s14-full-bleed-photo", "s15-minimal-thesis"],
        )
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            theme_path = td_path / "theme.json"
            theme_obj = vc.resolve_slide_theme("flexoki", "observable")
            theme_obj["font_style"] = "editorial"
            theme_path.write_text(json.dumps(theme_obj), encoding="utf-8")

            for entry in catalog["layouts"]:
                lid = entry["id"]
                self.assertTrue(entry["supported_ratios"])
                self.assertIn("fallback_layout", entry)
                for key in ("short", "long", "missing_asset"):
                    rel = entry["specimens"][key]
                    self.assertTrue((spec_root / rel).is_file(), f"Missing specimen {rel}")
                deck_html = td_path / f"{lid}.html"
                deck_pptx = td_path / f"{lid}.pptx"
                rep = ds.assemble_from_slides_dir(spec_root / lid, deck_html, theme_path=theme_path, ratio="16:9")
                self.assertEqual(rep["slide_count"], 3, lid)
                self.assertEqual(rep["warnings"], [], lid)
                l_rep = ld.lint_deck_file(deck_html, offline=True, strict_svg=True)
                self.assertEqual(l_rep["status"], "OK", f"{lid}: {l_rep['errors']}")
                self.assertEqual(l_rep["warnings"], [], f"{lid}: {l_rep['warnings']}")
                c_rep = h2p.compile_html_to_pptx(deck_html, deck_pptx, no_browser=True, do_audit=True)
                self.assertTrue(c_rep["ok"], f"{lid}: {c_rep.get('audit')}")
                v_rep = vd.verify_deliverables(deck_html, pptx_path=deck_pptx, skip_render=True)
                self.assertTrue(v_rep["verification_ok"], f"{lid}: {v_rep['issues']}")


if __name__ == "__main__":
    unittest.main()
