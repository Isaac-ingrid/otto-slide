import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import _cjk_fit as cf
import extract_pptx_lite as epl
import lint_deck as ld

SAMPLE = ROOT / "assets/previews/global-ev-sales.zh-CN.json"
PREVIEW_CLI = ROOT / "scripts/preview_styles.py"
DECK_CLI = ROOT / "scripts/deck_shell.py"
PPTX_CLI = ROOT / "scripts/html_to_pptx.py"
VERIFY_CLI = ROOT / "scripts/verify_deck.py"

LONG_CJK_TITLE = "2022—2024 年全球电动汽车销量增长趋势与区域市场分析展望"


class TestV060StoryTypographyAndDelivery(unittest.TestCase):
    def test_t02_long_cjk_title_fits_all_three_directions_without_clipping(self) -> None:
        """T02: §4 long CJK title fits across 1280x650, 1440x900, and zoom modal while preserving verbatim copy."""
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            story_data = json.loads(SAMPLE.read_text(encoding="utf-8"))
            story_data["title"] = LONG_CJK_TITLE
            story_in = folder / "long-story.json"
            story_in.write_text(json.dumps(story_data, ensure_ascii=False, indent=2), encoding="utf-8")

            board_html = folder / "long-board.html"
            res = subprocess.run(
                [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(story_in), "--out", str(board_html), "--json"],
                capture_output=True, encoding="utf-8", check=True,
            )
            manifest = json.loads(res.stdout)
            self.assertEqual(manifest["copy_policy"], "strict")
            self.assertTrue(all(opt["selectable"] for opt in manifest["options"]))
            for opt in manifest["options"]:
                cover_rec = opt["pages"][0]
                self.assertIn(cover_rec["fit_status"], ("passed", "warning"))
                self.assertTrue(cf.verify_locked_copy_integrity(LONG_CJK_TITLE, cover_rec["title_lines"]))
                for term in ("销量", "增长", "趋势", "市场", "分析", "展望"):
                    self.assertTrue(any(term in line for line in cover_rec["title_lines"]), cover_rec["title_lines"])

            rep = ld.lint_deck_file(board_html, offline=True, strict_svg=True)
            self.assertEqual(rep["status"], "OK", rep["errors"])
            self.assertEqual(rep["warnings"], [])

            if manifest["measurement"]["mode"] == "browser-cdp":
                self.assertIn("1440x900", manifest["measurement"]["viewports_checked"])
                self.assertIn("1280x650", manifest["measurement"]["viewports_checked"])
                self.assertIn("zoom-modal", manifest["measurement"]["viewports_checked"])
                zoom = next(v for v in cf.measure_html_fit(board_html.read_text(encoding="utf-8"))["views"]
                            if v["view"] == "zoom-modal")
                self.assertEqual(
                    {(s["opt"], s["page_id"]) for s in zoom["slides"]},
                    {(opt["id"], page["id"]) for opt in manifest["options"] for page in opt["pages"]},
                )

    def test_t02_editable_copy_policy_displays_rewrite_diff_and_extreme_locked_blocks_cleanly(self) -> None:
        """T02 + T09: editable policy exposes rewrite_diff; extreme locked copy fails closed without overwriting."""
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            editable_data = json.loads(SAMPLE.read_text(encoding="utf-8"))
            editable_data["title"] = LONG_CJK_TITLE
            editable_data["copy_policy"] = "editable"
            ed_in = folder / "editable.json"
            ed_out = folder / "board.html"
            ed_in.write_text(json.dumps(editable_data, ensure_ascii=False), encoding="utf-8")
            res = subprocess.run(
                [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(ed_in), "--out", str(ed_out), "--no-browser", "--json"],
                capture_output=True, encoding="utf-8", check=True,
            )
            ed_manifest = json.loads(res.stdout)
            self.assertEqual(ed_manifest["measurement"]["mode"], "estimated")
            self.assertTrue(ed_manifest["measurement"]["skipped_checks"])
            diff = ed_manifest["options"][0]["pages"][0].get("rewrite_diff")
            self.assertIsNotNone(diff)
            self.assertEqual(diff["extracted_eyebrow"], "2022—2024 年")
            saved_html = ed_out.read_text(encoding="utf-8")
            self.assertIn("改写对照", saved_html)

            extreme = json.loads(SAMPLE.read_text(encoding="utf-8"))
            extreme["copy_policy"] = "strict"
            extreme["title"] = "2022—2024 年全球与亚太北美欧洲拉美中东非洲电动汽车乘用车商用车销量增长趋势及供应链电池产能政策补贴充电基础设施深度分析展望总报告" * 3
            ext_in = folder / "extreme.json"
            ext_in.write_text(json.dumps(extreme, ensure_ascii=False), encoding="utf-8")
            bad = subprocess.run(
                [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(ext_in), "--out", str(ed_out), "--no-browser"],
                capture_output=True, encoding="utf-8",
            )
            self.assertEqual(bad.returncode, 2)
            self.assertIn("blocking", bad.stderr.lower())
            self.assertEqual(ed_out.read_text(encoding="utf-8"), saved_html)

    def test_t05_and_t06_selection_export_single_page_edit_and_no_browser_disclosure(self) -> None:
        """T05 + T06: select Research (with Option A cover override), export PPTX, then edit only conclusion-01."""
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            story_data = json.loads(SAMPLE.read_text(encoding="utf-8"))
            story_data["title"] = LONG_CJK_TITLE
            story_file = folder / "story.json"
            story_file.write_text(json.dumps(story_data, ensure_ascii=False, indent=2), encoding="utf-8")

            preview_html = folder / "preview" / "story-options.html"
            subprocess.run(
                [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(story_file), "--out", str(preview_html), "--no-browser", "--json"],
                capture_output=True, encoding="utf-8", check=True,
            )
            preview_json = preview_html.with_suffix(".json")

            slides_dir = folder / "web" / "slides"
            theme_json = folder / "web" / "theme.json"
            deck_html = folder / "web" / "index.html"
            mat = subprocess.run(
                [
                    sys.executable, "-B", str(DECK_CLI),
                    "--from-story-preview", str(preview_json),
                    "--story", str(story_file),
                    "--select", "option-b",
                    "--page-override", "cover-01=option-a",
                    "--brand-color", "#1D4ED8",
                    "--slides-out", str(slides_dir),
                    "--theme-out", str(theme_json),
                    "--out", str(deck_html),
                    "--no-browser", "--json",
                ],
                capture_output=True, encoding="utf-8", check=True,
            )
            mat_rep = json.loads(mat.stdout)
            self.assertEqual(mat_rep["measurement"]["mode"], "estimated")
            self.assertEqual(mat_rep["pages"][0]["direction"], "editorial")
            self.assertEqual(mat_rep["pages"][1]["layout_id"], "comparison-horizontal")
            self.assertEqual(mat_rep["pages"][1]["chart_type"], "bar-horizontal")
            self.assertEqual(mat_rep["pages"][1]["highlight_index"], 2)

            s1_before = hashlib.sha256((slides_dir / "s01-cover-01.html").read_bytes()).hexdigest()
            s2_before = hashlib.sha256((slides_dir / "s02-evidence-01.html").read_bytes()).hexdigest()
            s3_before = hashlib.sha256((slides_dir / "s03-conclusion-01.html").read_bytes()).hexdigest()

            pptx_out = folder / "dist" / "research.pptx"
            subprocess.run(
                [sys.executable, "-B", str(PPTX_CLI), "--html", str(deck_html), "--out", str(pptx_out), "--no-browser", "--audit", "--json"],
                capture_output=True, encoding="utf-8", check=True,
            )
            ver = subprocess.run(
                [sys.executable, "-B", str(VERIFY_CLI), "--html", str(deck_html), "--pptx", str(pptx_out), "--skip-render", "--json"],
                capture_output=True, encoding="utf-8", check=True,
            )
            ver_rep = json.loads(ver.stdout)
            self.assertEqual(ver_rep["status"], "OK", ver_rep["issues"])
            self.assertEqual(ver_rep["tier_status"]["browser_screenshots"]["status"], "skipped")

            extracted_1 = epl.extract_pptx_package(pptx_out)
            slide2_blob = " ".join(extracted_1["slides"][1]["texts"])
            self.assertIn("近 1,400", slide2_blob)
            self.assertIn("超 1,700", slide2_blob)

            story_v2 = dict(story_data)
            story_v2["conclusion"] = "总量持续走高，下一阶段需拆解区域增速差异"
            story_v2["takeaway"] = "保留既有全球销量横条证据与来源口径，仅更新第三页行动建议。"
            story_v2_file = folder / "story-v2.json"
            story_v2_file.write_text(json.dumps(story_v2, ensure_ascii=False, indent=2), encoding="utf-8")

            upd = subprocess.run(
                [
                    sys.executable, "-B", str(DECK_CLI),
                    "--slides-dir", str(slides_dir),
                    "--theme", str(theme_json),
                    "--story", str(story_v2_file),
                    "--update-page", "conclusion-01",
                    "--out", str(deck_html),
                    "--no-browser", "--json",
                ],
                capture_output=True, encoding="utf-8", check=True,
            )
            upd_rep = json.loads(upd.stdout)
            self.assertFalse(upd_rep["full_recheck_triggered"])
            actions = {d["id"]: d["action"] for d in upd_rep["page_diffs"]}
            self.assertEqual(actions, {"cover-01": "preserved", "evidence-01": "preserved", "conclusion-01": "updated"})
            self.assertEqual(hashlib.sha256((slides_dir / "s01-cover-01.html").read_bytes()).hexdigest(), s1_before)
            self.assertEqual(hashlib.sha256((slides_dir / "s02-evidence-01.html").read_bytes()).hexdigest(), s2_before)
            self.assertNotEqual(hashlib.sha256((slides_dir / "s03-conclusion-01.html").read_bytes()).hexdigest(), s3_before)

            good_deck_html = deck_html.read_text(encoding="utf-8")
            story_bad = dict(story_v2)
            story_bad["conclusion"] = "极端超长锁定结论标题导致版心溢出" * 16
            bad_file = folder / "story-bad.json"
            bad_file.write_text(json.dumps(story_bad, ensure_ascii=False), encoding="utf-8")
            bad_upd = subprocess.run(
                [
                    sys.executable, "-B", str(DECK_CLI),
                    "--slides-dir", str(slides_dir),
                    "--theme", str(theme_json),
                    "--story", str(bad_file),
                    "--update-page", "conclusion-01",
                    "--out", str(deck_html),
                    "--no-browser",
                ],
                capture_output=True, encoding="utf-8",
            )
            self.assertEqual(bad_upd.returncode, 2)
            self.assertIn("conclusion-01", bad_upd.stderr)
            self.assertEqual(deck_html.read_text(encoding="utf-8"), good_deck_html)


if __name__ == "__main__":
    unittest.main()
