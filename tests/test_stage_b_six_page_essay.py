#!/usr/bin/env python3
"""Stage B regression suite: 6-page photo essay (`light-essay.zh-CN.json`), variable narrative page
counts (3/6/10), dual-image shared-height comparison layout, deterministic 3-page board selection,
full-deck overflow audit for unshown pages, pacing rhythm, and continuous numbering/notes isolation.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _deck_css as deck_css
import _runtime_utils as ru
import _story_narrative_assets as nar_assets
import _story_renderers as stories
import extract_pptx_lite as epl
import html_to_pptx as h2p
import lint_deck as ld
import verify_deck as vd

PREVIEW_CLI = ROOT / "scripts/preview_styles.py"
DECK_CLI = ROOT / "scripts/deck_shell.py"
PREVIEWS_DIR = ROOT / "assets/previews"

LIGHT_ESSAY = PREVIEWS_DIR / "light-essay.zh-CN.json"
COAST_JSON = PREVIEWS_DIR / "coast.zh-CN.json"
COAST_JPG = PREVIEWS_DIR / "blue_hour_lighthouse_coastal.jpg"
DIAL_JPG = PREVIEWS_DIR / "silver_audio_controlle.jpg"
CLAY_JPG = PREVIEWS_DIR / "artisan_ceramic_hands_wheel.jpg"

EMU_PER_PX = 6350.0


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _pptx_foreground_pics(pptx_path: Path, slide_number: int) -> list[dict[str, float | str]]:
    out: list[dict[str, float | str]] = []
    with ZipFile(pptx_path) as zf:
        root = ET.fromstring(zf.read(f"ppt/slides/slide{slide_number}.xml"))
        for pic in root.findall(".//{*}pic"):
            cnv = pic.find(".//{*}nvPicPr/{*}cNvPr")
            off = pic.find(".//{*}spPr/{*}xfrm/{*}off")
            ext = pic.find(".//{*}spPr/{*}xfrm/{*}ext")
            if off is not None and ext is not None:
                x = int(off.get("x", "0")) / EMU_PER_PX
                y = int(off.get("y", "0")) / EMU_PER_PX
                w = int(ext.get("cx", "0")) / EMU_PER_PX
                h = int(ext.get("cy", "0")) / EMU_PER_PX
                if w > 0 and h > 0:
                    out.append({
                        "x": x, "y": y, "w": w, "h": h, "ratio": w / h,
                        "descr": (cnv.get("descr", "") if cnv is not None else ""),
                    })
    return out


class TestStageBSixPageEssay(unittest.TestCase):
    def test_board_selection_priority_dual_over_single_over_text_and_earliest_tiebreak(self) -> None:
        """Deterministic board selection picks first, most complex inner (dual > single > text, earliest tie), and last."""
        def _mk(inner_specs: list[tuple[str, str | None, list[str]]]) -> dict:
            pages = [{"id": "p01", "role": "cover", "image_ref": None, "image_refs": []}]
            for pid, iref, irefs in inner_specs:
                pages.append({"id": pid, "role": "evidence", "image_ref": iref, "image_refs": irefs})
            pages.append({"id": "p_end", "role": "conclusion", "image_ref": None, "image_refs": []})
            return {"pages_resolved": pages, "board_pages_resolved": None}

        # Dual wins over earlier single-image
        st_dual = _mk([("p02", None, []), ("p03", "i1", []), ("p04", None, ["i1", "i2"]), ("p05", "i2", [])])
        self.assertEqual(nar_assets.select_board_page_indices(st_dual), [0, 3, 5])
        # Tie among two dual-image inner pages -> earliest wins
        st_two_dual = _mk([("p02", None, ["i1", "i2"]), ("p03", None, ["i2", "i3"])])
        self.assertEqual(nar_assets.select_board_page_indices(st_two_dual), [0, 1, 3])
        # Single-image wins over earlier pure-text; tie among singles -> earliest wins
        st_single = _mk([("p02", None, []), ("p03", "i1", []), ("p04", "i2", [])])
        self.assertEqual(nar_assets.select_board_page_indices(st_single), [0, 2, 4])
        # All pure-text inner pages -> earliest inner wins
        st_text = _mk([("p02", None, []), ("p03", None, []), ("p04", None, [])])
        self.assertEqual(nar_assets.select_board_page_indices(st_text), [0, 1, 4])
        # Explicit 3-ID override honored verbatim
        self.assertEqual(nar_assets.select_board_page_indices(st_dual, explicit_ids=["p01", "p03", "p_end"]), [0, 2, 5])

    def test_dual_image_validation_mutual_exclusion_and_role_guards(self) -> None:
        """Mutual exclusion between image_ref/image_refs, bad lengths, duplicates, and wrong roles fail closed citing page ID & field."""
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            for jpg in (COAST_JPG, DIAL_JPG, CLAY_JPG):
                (folder / jpg.name).write_bytes(jpg.read_bytes())
            base = json.loads(LIGHT_ESSAY.read_text(encoding="utf-8"))

            cases: list[tuple[str, object, tuple[str, ...]]] = [
                ("both_image_ref_and_image_refs", lambda s: s["pages"][3].__setitem__("image_ref", "dial-photo"), ("compare-04", "mutually exclusive")),
                ("image_refs_wrong_len_1", lambda s: s["pages"][3].__setitem__("image_refs", ["dial-photo"]), ("compare-04", "image_refs", "2")),
                ("image_refs_wrong_len_3", lambda s: s["pages"][3].__setitem__("image_refs", ["coast-photo", "dial-photo", "clay-photo"]), ("compare-04", "image_refs", "2")),
                ("image_refs_duplicate", lambda s: s["pages"][3].__setitem__("image_refs", ["dial-photo", "dial-photo"]), ("compare-04", "image_refs", "duplicate")),
                ("image_refs_no_image_scene", lambda s: s["pages"][3].__setitem__("image_refs", ["dial-photo", "coast-horizon"]), ("compare-04", "image_refs", "coast-horizon")),
                ("image_refs_on_cover", lambda s: (s["pages"][0].__setitem__("image_ref", None), s["pages"][0].__setitem__("image_refs", ["dial-photo", "clay-photo"])), ("cover-01", "image_refs")),
                ("image_ref_on_interlude", lambda s: s["pages"][1].__setitem__("image_ref", "coast-photo"), ("pause-02", "image_ref")),
                ("invalid_photo_anchor", lambda s: s["pages"][4]["photo"].__setitem__("anchor", "bottom"), ("clay-05", "photo.anchor")),
                ("invalid_board_pages", lambda s: s.__setitem__("board_pages", ["cover-01", "ghost-page", "conclusion-06"]), ("board_pages", "ghost-page")),
            ]
            for label, mutator, needles in cases:
                with self.subTest(case=label):
                    st = json.loads(json.dumps(base))
                    mutator(st)  # type: ignore[operator]
                    p = folder / f"{label}.json"
                    p.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
                    with self.assertRaises(ValueError) as ctx:
                        stories.load_and_normalize_story(p)
                    msg = str(ctx.exception).lower()
                    for needle in needles:
                        self.assertIn(needle.lower(), msg, f"{label}: missing {needle!r} in {msg!r}")

    def test_light_essay_six_page_board_defaults_01_04_06_pacing_grayscale_distinction_and_dual_pptx(self) -> None:
        """Full 6-page light-essay builds 3-direction board (01/04/06 + 6-slide overview), distinct pacing & grayscale layouts, and accurate dual-image PPTX."""
        use_dom = bool(ru.find_browser())
        dial_sha, clay_sha, coast_sha = _sha256_file(DIAL_JPG), _sha256_file(CLAY_JPG), _sha256_file(COAST_JPG)

        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            board_html = folder / "board.html"
            pv_cmd = [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(LIGHT_ESSAY), "--out", str(board_html), "--json"]
            if not use_dom:
                pv_cmd.append("--no-browser")
            pv = subprocess.run(pv_cmd, capture_output=True, encoding="utf-8", check=True)
            manifest = json.loads(pv.stdout)
            self.assertEqual(manifest["total_pages"], 6)
            self.assertEqual(manifest["board_page_ids"], ["cover-01", "compare-04", "conclusion-06"])
            self.assertTrue(all(opt["selectable"] for opt in manifest["options"]))
            self.assertTrue(all(len(opt["pages"]) == 6 for opt in manifest["options"]))

            board_txt = board_html.read_text(encoding="utf-8")
            self.assertIn("01 / 06", board_txt)
            self.assertIn("04 / 06", board_txt)
            self.assertIn("06 / 06", board_txt)
            self.assertIn("board-overview", board_txt)
            for real_num in ("02 / 06", "03 / 06", "05 / 06"):
                self.assertIn(real_num, board_txt)

            # No fabricated technical units, benchmarks, or QR on visible copy
            visible = deck_css.extract_visible_html_text(board_txt.split("<main", 1)[1].split("<dialog", 1)[0])
            for fake_tok in ("dB", "GHz", "FPS", "ISO ", "f/1.", "f/2.", "%", "QR"):
                self.assertNotIn(fake_tok, visible)

            # Check explicit --board-pages override works
            ov_board = folder / "board-custom.html"
            ov_res = subprocess.run(
                [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(LIGHT_ESSAY), "--board-pages", "cover-01,dial-03,conclusion-06",
                 "--out", str(ov_board), "--no-browser", "--json"],
                capture_output=True, encoding="utf-8", check=True,
            )
            self.assertEqual(json.loads(ov_res.stdout)["board_page_ids"], ["cover-01", "dial-03", "conclusion-06"])

            # Check grayscale-recognizable composition differences on Page 04 across all 3 directions
            p4_ed = manifest["options"][0]["pages"][3]
            p4_res = manifest["options"][1]["pages"][3]
            p4_eng = manifest["options"][2]["pages"][3]
            self.assertEqual(len({p4_ed["layout_id"], p4_res["layout_id"], p4_eng["layout_id"]}), 3)
            # Editorial puts headline on right (>1200px); Swiss Research puts headline full-width top (x=112) & 2nd photo in col 2 (x>=950)
            self.assertGreater(p4_ed["layout_geom"]["title_box"]["x"], 1200)
            self.assertEqual(p4_res["layout_geom"]["title_box"]["x"], 112)
            self.assertGreaterEqual(p4_res["layout_geom"]["image_bounds_list"][1]["x"], 950)
            self.assertEqual(p4_eng["layout_geom"]["title_box"]["x"], 112)
            self.assertGreater(p4_eng["layout_geom"]["text_box"]["x"], 1100)

            # Check shared visual height / baseline & non-stretched widths on Page 04 AND pacing rhythm across 01/02/03/04/05/06
            for opt in manifest["options"]:
                p1, p2, p3, p4, p5, p6 = opt["pages"]
                # Pauses 02 & 06 have no images and no missing_image_typographic_fallback warning
                self.assertEqual(p2["asset_status"], "typographic-pause")
                self.assertFalse(any(d["code"] == "missing_image_typographic_fallback" for d in p2["diagnostics"]))
                self.assertIsNone(p6.get("image_ref"))
                # Subject size/position variation across 01, 03, 04, 05
                b1 = p1["layout_geom"]["image_bounds"]
                b3 = p3["layout_geom"]["image_bounds"]
                b4_list = p4["layout_geom"]["image_bounds_list"]
                b5 = p5["layout_geom"]["image_bounds"]
                self.assertEqual((b1["w"], b1["h"]), (1920.0, 1080.0))
                self.assertEqual(len(b4_list), 2)
                self.assertAlmostEqual(b4_list[0]["h"], b4_list[1]["h"], places=2)
                self.assertAlmostEqual(b4_list[0]["y"] + b4_list[0]["h"], b4_list[1]["y"] + b4_list[1]["h"], places=2)
                # Dial (3:2) must be twice as wide as Clay (3:4) at shared height — never stretched equal width
                self.assertAlmostEqual(b4_list[0]["w"] / b4_list[1]["w"], 2.0, places=2)
                # Page 05 portrait anchored right (x >= 1200) with distinct geometry from Page 03 horizontal dial
                self.assertGreaterEqual(b5["x"], 1200.0)
                self.assertGreater(b5["h"], b5["w"])
                self.assertGreater(b3["w"], b3["h"])

            # Export formal 6-page deck (Editorial) + lint + DOM/static PPTX + verify + partial --update-page on Page 04
            deck_html = folder / "web" / "index.html"
            deck_cmd = [
                sys.executable, "-B", str(DECK_CLI), "--from-story-preview", str(board_html.with_suffix(".json")),
                "--story", str(LIGHT_ESSAY), "--select", "editorial", "--out", str(deck_html), "--json",
            ]
            if not use_dom:
                deck_cmd.append("--no-browser")
            subprocess.run(deck_cmd, capture_output=True, encoding="utf-8", check=True)
            self.assertEqual(ld.lint_deck_file(deck_html, offline=True, strict_svg=True)["status"], "OK")

            lock_pages = json.loads((folder / "web" / "story-lock.json").read_text(encoding="utf-8"))["pages"]
            self.assertEqual([p["slide_number"] for p in lock_pages], [1, 2, 3, 4, 5, 6])

            for static_flag in ([True, False] if use_dom else [True]):
                tag = "static" if static_flag else "dom"
                pptx_p = folder / f"light-{tag}.pptx"
                comp = h2p.compile_html_to_pptx(deck_html, pptx_p, no_browser=static_flag, do_audit=True)
                self.assertTrue(comp["ok"], f"{tag}: {comp['audit']}")
                ext = epl.extract_pptx_package(pptx_p)
                self.assertEqual(len(ext["slides"]), 6)
                # Verify slide 1 full-bleed coast, slide 2 & 6 pure text (0 pics), slide 3 dial, slide 4 BOTH dial+clay, slide 5 clay
                self.assertEqual(ext["slides"][0]["bg_image"]["content_sha256"], coast_sha)
                self.assertEqual(len(ext["slides"][1]["images"]), 0)
                self.assertEqual(len(ext["slides"][5]["images"]), 0)
                self.assertEqual([im["content_sha256"] for im in ext["slides"][2]["images"]], [dial_sha])
                self.assertEqual([im["content_sha256"] for im in ext["slides"][3]["images"]], [dial_sha, clay_sha])
                self.assertEqual([im["content_sha256"] for im in ext["slides"][4]["images"]], [clay_sha])
                # Verify continuous page numbers 01 / 06 .. 06 / 06 and isolated speaker notes
                for sn in range(1, 7):
                    s_txt = " ".join(" ".join(ext["slides"][sn - 1]["texts"]).split())
                    self.assertIn(f"{sn:02d} / 06", s_txt)
                    self.assertIn(f"第 {sn:02d} 页备注", ext["slides"][sn - 1]["notes"])
                    for other in range(1, 7):
                        if other != sn:
                            self.assertNotIn(f"第 {other:02d} 页备注", ext["slides"][sn - 1]["notes"])
                # Verify Page 04 dual <p:pic> exact aspect ratios <= 0.5%, <= 1px x/y/w/h, captions, and @descr
                p4_pics = _pptx_foreground_pics(pptx_p, 4)
                self.assertEqual(len(p4_pics), 2)
                exp_b_list = lock_pages[3]["layout_geom"]["image_bounds_list"]
                for pic, exp_b, exp_r, exp_alt in zip(
                    p4_pics, exp_b_list, (1248 / 832, 864 / 1152),
                    ("银色桌面音量控制器，底座前端有一点橙色标记", "陶工双手在陶轮上塑造湿润泥坯，器口与轮盘完整可见"),
                ):
                    self.assertLessEqual(abs(float(pic["ratio"]) - exp_r) / exp_r, 0.005)
                    self.assertEqual(pic["descr"], exp_alt)
                    for ax in ("x", "y", "w", "h"):
                        self.assertLessEqual(abs(float(pic[ax]) - float(exp_b[ax])), 1.0)
                s4_txt = " ".join(" ".join(ext["slides"][3]["texts"]).split())
                self.assertIn("图 02 / 桌面音量控制器", s4_txt)
                self.assertIn("图 03 / 陶轮上的泥坯", s4_txt)
                ver = vd.verify_deliverables(deck_html, pptx_path=pptx_p, skip_render=True)
                self.assertTrue(ver["verification_ok"], f"{tag}: {ver['issues']}")

            # Verify partial --update-page on Page 04 preserves the other 5 fragments byte-for-byte
            slides_dir = folder / "web" / "slides"
            before_shas = {p.name: _sha256_file(p) for p in sorted(slides_dir.glob("*.html"))}
            edited_story = json.loads(LIGHT_ESSAY.read_text(encoding="utf-8"))
            for jpg in (COAST_JPG, DIAL_JPG, CLAY_JPG):
                (folder / jpg.name).write_bytes(jpg.read_bytes())
            edited_story["pages"][3]["headline"] = "金属与湿泥如何接住同一道光"
            ed_path = folder / "light-edited.json"
            ed_path.write_text(json.dumps(edited_story, ensure_ascii=False, indent=2), encoding="utf-8")
            subprocess.run(
                [sys.executable, "-B", str(DECK_CLI), "--slides-dir", str(slides_dir), "--theme", str(folder / "web" / "theme.json"),
                 "--story", str(ed_path), "--update-page", "compare-04", "--out", str(deck_html), "--no-browser"],
                capture_output=True, encoding="utf-8", check=True,
            )
            after_shas = {p.name: _sha256_file(p) for p in sorted(slides_dir.glob("*.html"))}
            self.assertNotEqual(before_shas["s04-compare-04.html"], after_shas["s04-compare-04.html"])
            for fname in before_shas:
                if fname != "s04-compare-04.html":
                    self.assertEqual(before_shas[fname], after_shas[fname], f"Unrelated slide {fname} changed!")

    def test_unshown_page_05_overflow_blocks_board_and_is_never_reported_passed(self) -> None:
        """If unshown Page 05 overflows (even though 3x3 board highlights 01/04/06), affected option(s) MUST be blocked."""
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            for jpg in (COAST_JPG, DIAL_JPG, CLAY_JPG):
                (folder / jpg.name).write_bytes(jpg.read_bytes())
            bad = json.loads(LIGHT_ESSAY.read_text(encoding="utf-8"))
            # Extreme locked headline ONLY on Page 05 (unshown in 01/04/06 3x3 grid)
            bad["pages"][4]["headline"] = "这是一段故意超长且在严格锁定文案策略下必然超出第五页标题安全框高度上限的陶工拉坯极限溢出演示长标题" * 3
            bad_path = folder / "light-p05-overflow.json"
            bad_path.write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
            board_html = folder / "board.html"
            res = subprocess.run(
                [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(bad_path), "--out", str(board_html), "--no-browser"],
                capture_output=True, encoding="utf-8",
            )
            self.assertEqual(res.returncode, 2, f"Unshown Page 05 overflow should fail closed, got rc={res.returncode}")
            self.assertFalse(board_html.exists())

    def test_ten_page_boundary_story_and_legacy_three_page_story_continuous_numbering_no_crosstalk(self) -> None:
        """Both legacy 3-page sample and 10-page boundary story assemble, lint, export PPTX, and preserve page order, captions, and notes."""
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            for jpg in (COAST_JPG, DIAL_JPG, CLAY_JPG):
                (folder / jpg.name).write_bytes(jpg.read_bytes())

            # Build a 10-page narrative story using all 3 existing JPGs + unique captions & unique notes per page
            scenes = [
                {"id": "img-coast", "heading": "海岸序幕", "body": "灯塔远景。", "image": COAST_JPG.name, "caption": "图 C / 海岸独有图注", "alt": "海岸灯塔"},
                {"id": "img-dial", "heading": "旋钮观察", "body": "金属滚花。", "image": DIAL_JPG.name, "caption": "图 D / 旋钮独有图注", "alt": "桌面旋钮"},
                {"id": "img-clay", "heading": "陶轮拉坯", "body": "湿泥器口。", "image": CLAY_JPG.name, "caption": "图 T / 陶工独有图注", "alt": "陶工双手"},
            ]
            for i in range(1, 9):
                scenes.append({"id": f"note-{i:02d}", "heading": f"观察节点 {i:02d}", "body": f"第 {i:02d} 组独立观察记录，不与其他页混淆。"})

            pages = [
                {"id": "p01-cover", "role": "cover", "headline": "十页长叙事边界测试", "takeaway": "覆盖 10 页连续编号与图注备注隔离。",
                 "image_ref": "img-coast", "photo": {"mode": "full-bleed", "allow_full_bleed": True, "allow_crop": False, "text_zone": "bottom-left", "subject_safe_zone": "right-horizon"},
                 "notes": "独有备注-P01"},
                {"id": "p02-pause", "role": "interlude", "headline": "第一处水平停顿", "takeaway": "十页测试", "image_ref": None, "scene_refs": ["note-01"], "notes": "独有备注-P02"},
                {"id": "p03-dial", "role": "evidence", "headline": "第三页旋钮单图", "image_ref": "img-dial", "scene_refs": ["note-02"], "notes": "独有备注-P03"},
                {"id": "p04-clay", "role": "evidence", "headline": "第四页陶工单图", "image_ref": "img-clay", "scene_refs": ["note-03"], "notes": "独有备注-P04"},
                {"id": "p05-dual", "role": "evidence", "headline": "第五页双图对照", "image_refs": ["img-dial", "img-clay"], "scene_refs": ["note-04", "note-05"], "notes": "独有备注-P05"},
                {"id": "p06-pause", "role": "interlude", "headline": "第六页中段停顿", "takeaway": "十页测试", "image_ref": None, "scene_refs": ["note-06"], "notes": "独有备注-P06"},
                {"id": "p07-coast", "role": "evidence", "headline": "第七页海岸单图", "image_ref": "img-coast", "scene_refs": ["note-07"], "notes": "独有备注-P07"},
                {"id": "p08-clay-r", "role": "evidence", "headline": "第八页右侧陶工", "image_ref": "img-clay", "scene_refs": ["note-08"], "photo": {"mode": "contain", "anchor": "right"}, "notes": "独有备注-P08"},
                {"id": "p09-dial-2", "role": "evidence", "headline": "第九页旋钮回望", "image_ref": "img-dial", "scene_refs": ["note-02"], "notes": "独有备注-P09"},
                {"id": "p10-end", "role": "conclusion", "headline": "十页收束结论", "takeaway": "全部十页连续无串页。", "image_ref": None, "notes": "独有备注-P10"},
            ]
            ten_story = {
                "schema_version": "0.6.0", "kind": "narrative", "lang": "zh-CN", "kicker": "十页边界测试",
                "title": "十页长叙事边界测试", "subtitle": "覆盖 10 页连续编号与图注备注隔离。",
                "scenes": scenes, "pages": pages, "source": "边界测试  /  AI 生成示意图",
                "conclusion": "十页收束结论", "takeaway": "全部十页连续无串页。",
            }
            ten_path = folder / "ten-page.json"
            ten_path.write_text(json.dumps(ten_story, ensure_ascii=False, indent=2), encoding="utf-8")

            board_10 = folder / "b10.html"
            pv10 = subprocess.run(
                [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(ten_path), "--out", str(board_10), "--no-browser", "--json"],
                capture_output=True, encoding="utf-8", check=True,
            )
            m10 = json.loads(pv10.stdout)
            self.assertEqual(m10["total_pages"], 10)
            # Default board highlights first (01), dual-image inner (05), and last (10)
            self.assertEqual(m10["board_page_ids"], ["p01-cover", "p05-dual", "p10-end"])

            deck_10 = folder / "web10" / "index.html"
            pptx_10 = folder / "ten.pptx"
            subprocess.run(
                [sys.executable, "-B", str(DECK_CLI), "--from-story-preview", str(board_10.with_suffix(".json")),
                 "--story", str(ten_path), "--select", "swiss-research", "--out", str(deck_10), "--no-browser"],
                capture_output=True, encoding="utf-8", check=True,
            )
            self.assertEqual(ld.lint_deck_file(deck_10, offline=True, strict_svg=True)["status"], "OK")
            comp10 = h2p.compile_html_to_pptx(deck_10, pptx_10, no_browser=True, do_audit=True)
            self.assertTrue(comp10["ok"], comp10["audit"])
            ext10 = epl.extract_pptx_package(pptx_10)
            self.assertEqual(len(ext10["slides"]), 10)
            for sn in range(1, 11):
                s_txt = " ".join(" ".join(ext10["slides"][sn - 1]["texts"]).split())
                self.assertIn(f"{sn:02d} / 10", s_txt)
                self.assertEqual(ext10["slides"][sn - 1]["notes"].strip(), f"独有备注-P{sn:02d}")
            # Slide 3 has ONLY dial caption; Slide 4 has ONLY clay caption; Slide 5 has BOTH
            s3_t = " ".join(" ".join(ext10["slides"][2]["texts"]).split())
            s4_t = " ".join(" ".join(ext10["slides"][3]["texts"]).split())
            s5_t = " ".join(" ".join(ext10["slides"][4]["texts"]).split())
            self.assertIn("图 D / 旋钮独有图注", s3_t)
            self.assertNotIn("图 T / 陶工独有图注", s3_t)
            self.assertIn("图 T / 陶工独有图注", s4_t)
            self.assertNotIn("图 D / 旋钮独有图注", s4_t)
            self.assertIn("图 D / 旋钮独有图注", s5_t)
            self.assertIn("图 T / 陶工独有图注", s5_t)

            # Confirm legacy 3-page sample still produces 3 continuous slides cleanly
            b3 = folder / "b3.html"
            d3 = folder / "web3" / "index.html"
            subprocess.run(
                [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(COAST_JSON), "--out", str(b3), "--no-browser"],
                capture_output=True, encoding="utf-8", check=True,
            )
            subprocess.run(
                [sys.executable, "-B", str(DECK_CLI), "--from-story-preview", str(b3.with_suffix(".json")),
                 "--story", str(COAST_JSON), "--select", "editorial", "--out", str(d3), "--no-browser"],
                capture_output=True, encoding="utf-8", check=True,
            )
            p3_out = folder / "coast3.pptx"
            self.assertTrue(h2p.compile_html_to_pptx(d3, p3_out, no_browser=True, do_audit=True)["ok"])
            ext3 = epl.extract_pptx_package(p3_out)
            self.assertEqual(len(ext3["slides"]), 3)
            for sn in range(1, 4):
                self.assertIn(f"{sn:02d} / 03", " ".join(" ".join(ext3["slides"][sn - 1]["texts"]).split()))

    def test_bc02_bc03_bc08_bc09_image_ref_matrix_static_overflow_dual_align_and_callout_ctx(self) -> None:
        """BC-02, BC-03, BC-08, BC-09: Mutual-exclusion matrix, static caption/body overflow, dual-image note alignment, and exact callout error page IDs."""
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            for jpg in (COAST_JPG, DIAL_JPG, CLAY_JPG):
                (folder / jpg.name).write_bytes(jpg.read_bytes())
            base = json.loads(LIGHT_ESSAY.read_text(encoding="utf-8"))

            for label, patch in (
                ("valid_ref_plus_empty_refs", {"image_ref": "dial-photo", "image_refs": []}),
                ("empty_str_ref_plus_valid_refs", {"image_ref": "", "image_refs": ["dial-photo", "clay-photo"]}),
                ("valid_ref_plus_valid_refs", {"image_ref": "dial-photo", "image_refs": ["dial-photo", "clay-photo"]}),
                ("empty_str_plus_empty_list", {"image_ref": "", "image_refs": []}),
            ):
                with self.subTest(bc02_reject=label):
                    s_bad = json.loads(json.dumps(base))
                    s_bad["pages"][2].pop("image_ref", None)
                    s_bad["pages"][2].pop("image_refs", None)
                    s_bad["pages"][2].update(patch)
                    p = folder / f"bc02-{label}.json"
                    p.write_text(json.dumps(s_bad, ensure_ascii=False), encoding="utf-8")
                    with self.assertRaises(ValueError) as cm:
                        stories.load_and_normalize_story(p)
                    self.assertIn("dial-03", str(cm.exception))
                    self.assertIn("mutually exclusive", str(cm.exception))

            for label, patch, exp_ref, exp_refs, exp_bind in (
                ("single_plus_null_refs", {"image_ref": "dial-photo", "image_refs": None}, "dial-photo", [], "explicit"),
                ("null_ref_plus_dual", {"image_ref": None, "image_refs": ["dial-photo", "clay-photo"]}, None, ["dial-photo", "clay-photo"], "explicit-dual"),
                ("both_null", {"image_ref": None, "image_refs": None}, None, [], "explicit-none"),
                ("only_empty_refs", {"image_refs": []}, None, [], "explicit-none"),
                ("only_empty_ref", {"image_ref": ""}, None, [], "explicit-none"),
            ):
                with self.subTest(bc02_ok=label):
                    s_ok = json.loads(json.dumps(base))
                    s_ok["pages"][2].pop("image_ref", None)
                    s_ok["pages"][2].pop("image_refs", None)
                    s_ok["pages"][2].update(patch)
                    p = folder / f"bc02-ok-{label}.json"
                    p.write_text(json.dumps(s_ok, ensure_ascii=False), encoding="utf-8")
                    norm = stories.load_and_normalize_story(p)
                    p3 = norm["pages_resolved"][2]
                    self.assertEqual(p3["image_ref"], exp_ref)
                    self.assertEqual(p3["image_refs"], exp_refs)
                    self.assertEqual(p3["image_binding"], exp_bind)

            def _set_scene_field(story_d: dict, sid: str, fld: str, val: str) -> None:
                for sc_i in story_d["scenes"]:
                    if sc_i["id"] == sid:
                        sc_i[fld] = val
                        return
                raise AssertionError(f"Scene {sid} not found")

            for label, mutator in (
                ("p05_huge_caption", lambda s: s["pages"][4].__setitem__("image_captions", {"clay-photo": "泥" * 2000})),
                ("p05_huge_body", lambda s: _set_scene_field(s, "clay-photo", "body", "湿泥纹理细密展开" * 180)),
                ("p05_huge_heading", lambda s: _set_scene_field(s, "clay-photo", "heading", "泥" * 2000)),
                ("p05_second_scene_huge_body", lambda s: _set_scene_field(s, "clay-rim", "body", "泥" * 2000)),
                ("p04_dual_huge_caption", lambda s: s["pages"][3].__setitem__("image_captions", {"dial-photo": "光" * 800})),
                ("p04_dual_huge_heading", lambda s: _set_scene_field(s, "compare-metal", "heading", "金" * 2000)),
            ):
                with self.subTest(bc03_r202_static_overflow=label):
                    s_ov = json.loads(json.dumps(base))
                    mutator(s_ov)
                    p = folder / f"bc03-{label}.json"
                    p.write_text(json.dumps(s_ov, ensure_ascii=False), encoding="utf-8")
                    norm_ov = stories.load_and_normalize_story(p)
                    pg_idx = 3 if label.startswith("p04_") else 4
                    for d_key in ("editorial", "swiss-research", "engineering"):
                        _, rec_ov = stories.render_story_page(norm_ov, direction=d_key, page_index=pg_idx, svg_prefix="ov")
                        self.assertEqual(rec_ov["fit_status"], "blocked", f"{label}/{d_key} must block")
                    res = subprocess.run(
                        [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(p), "--out", str(folder / f"b-{label}.html"), "--no-browser", "--json"],
                        capture_output=True, encoding="utf-8",
                    )
                    self.assertEqual(res.returncode, 2, f"{label} should block all 3 directions in --no-browser mode")

            # R2-07: Preview manifest aggregated static_fit & status distinguish all-passed, partial-blocked, and all-blocked
            import _story_preview as sp
            norm_base_p = folder / "base-ok.json"
            norm_base_p.write_text(json.dumps(base, ensure_ascii=False), encoding="utf-8")
            norm_base = stories.load_and_normalize_story(norm_base_p)
            meas_est = {"mode": "estimated", "browser": None, "viewports_checked": [], "skipped_checks": ["dom_fit"]}
            meas_dom = {"mode": "browser-cdp", "browser": "Chrome", "viewports_checked": [[1920, 1080]], "skipped_checks": []}
            part_opts = [{"id": "editorial", "selectable": False, "board_page_ids": ["cover-01"]}, {"id": "swiss-research", "selectable": False}, {"id": "engineering", "selectable": True}]
            mf_part_est = sp.build_story_preview_manifest_fields(norm_base, part_opts, meas_est)["verification_layers"]["preview"]
            self.assertEqual(mf_part_est["status"], "degraded_partial_blocked")
            self.assertEqual(mf_part_est["static_fit"], "partial_blocked")
            self.assertEqual(mf_part_est["passed_options"], ["engineering"])
            self.assertEqual(mf_part_est["blocked_options"], ["editorial", "swiss-research"])
            mf_part_dom = sp.build_story_preview_manifest_fields(norm_base, part_opts, meas_dom)["verification_layers"]["preview"]
            self.assertEqual(mf_part_dom["status"], "partial_blocked")
            self.assertEqual(mf_part_dom["static_fit"], "partial_blocked")
            all_blk_opts = [{"id": "editorial", "selectable": False, "board_page_ids": ["cover-01"]}, {"id": "swiss-research", "selectable": False}, {"id": "engineering", "selectable": False}]
            mf_blk = sp.build_story_preview_manifest_fields(norm_base, all_blk_opts, meas_est)["verification_layers"]["preview"]
            self.assertEqual(mf_blk["status"], "blocked")
            self.assertEqual(mf_blk["static_fit"], "blocked")
            self.assertEqual(mf_blk["passed_options"], [])

            # BC-08 / R2-06: Dual-photo Swiss Research column-slot alignment (reversed, only-first, only-second, both-same-image)
            s_swap = json.loads(json.dumps(base))
            s_swap["pages"][3]["image_refs"] = ["clay-photo", "dial-photo"]
            s_swap["pages"][3]["scene_refs"] = ["compare-metal", "compare-clay"]
            p_swap = folder / "bc08-swap.json"
            p_swap.write_text(json.dumps(s_swap, ensure_ascii=False), encoding="utf-8")
            norm_swap = stories.load_and_normalize_story(p_swap)
            html_sr, rec_sr = stories.render_story_page(norm_swap, direction="swiss-research", page_index=3, svg_prefix="sw")
            self.assertEqual(rec_sr["image_refs"], ["clay-photo", "dial-photo"])
            note1_pos = html_sr.index('data-fit-box="dual-note-1"')
            note2_pos = html_sr.index('data-fit-box="dual-note-2"')
            clay_pos = html_sr.index("湿泥：散开成柔和的波纹")
            metal_pos = html_sr.index("金属：收拢成清晰的边线")
            self.assertTrue(note1_pos < clay_pos < note2_pos < metal_pos)

            # Only 2nd image note -> MUST land in dual-note-2 (right column), NOT dual-note-1
            s_only2 = json.loads(json.dumps(base))
            s_only2["pages"][3]["image_refs"] = ["dial-photo", "clay-photo"]
            s_only2["pages"][3]["scene_refs"] = ["compare-clay"]
            p_only2 = folder / "r206-only2.json"
            p_only2.write_text(json.dumps(s_only2, ensure_ascii=False), encoding="utf-8")
            html_only2, _ = stories.render_story_page(stories.load_and_normalize_story(p_only2), direction="swiss-research", page_index=3, svg_prefix="o2")
            self.assertNotIn('data-fit-box="dual-note-1"', html_only2)
            self.assertIn('data-fit-box="dual-note-2"', html_only2)
            self.assertIn("湿泥：散开成柔和的波纹", html_only2)

            # Only 1st image note -> MUST land in dual-note-1 (left column), NOT dual-note-2
            s_only1 = json.loads(json.dumps(base))
            s_only1["pages"][3]["image_refs"] = ["dial-photo", "clay-photo"]
            s_only1["pages"][3]["scene_refs"] = ["compare-metal"]
            p_only1 = folder / "r206-only1.json"
            p_only1.write_text(json.dumps(s_only1, ensure_ascii=False), encoding="utf-8")
            html_only1, _ = stories.render_story_page(stories.load_and_normalize_story(p_only1), direction="swiss-research", page_index=3, svg_prefix="o1")
            self.assertIn('data-fit-box="dual-note-1"', html_only1)
            self.assertNotIn('data-fit-box="dual-note-2"', html_only1)
            self.assertIn("金属：收拢成清晰的边线", html_only1)

            # Two notes both pointing to 2nd image -> BOTH land in dual-note-2, dual-note-1 stays empty
            s_both2 = json.loads(json.dumps(base))
            s_both2["pages"][3]["image_refs"] = ["dial-photo", "clay-photo"]
            s_both2["pages"][3]["scene_refs"] = ["compare-clay", "clay-rim"]
            for sc_b in s_both2["scenes"]:
                if sc_b["id"] == "clay-rim":
                    sc_b["callout"] = {"image_ref": "clay-photo", "target": [0.5, 0.5], "label": [0.8, 0.25]}
            p_both2 = folder / "r206-both2.json"
            p_both2.write_text(json.dumps(s_both2, ensure_ascii=False), encoding="utf-8")
            html_both2, _ = stories.render_story_page(stories.load_and_normalize_story(p_both2), direction="swiss-research", page_index=3, svg_prefix="b2")
            self.assertNotIn('data-fit-box="dual-note-1"', html_both2)
            self.assertIn('data-fit-box="dual-note-2"', html_both2)
            self.assertIn("湿泥：散开成柔和的波纹", html_both2)

            s_c4 = json.loads(json.dumps(base))
            for sc in s_c4["scenes"]:
                if sc["id"] == "compare-clay":
                    sc["callout"]["image_ref"] = "nonexistent-photo"
            p_c4 = folder / "bc09-p4.json"
            p_c4.write_text(json.dumps(s_c4, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(ValueError) as cm4:
                stories.load_and_normalize_story(p_c4)
            self.assertIn("compare-04", str(cm4.exception))
            self.assertIn("compare-clay", str(cm4.exception))
            self.assertNotIn("dial-03", str(cm4.exception))

            s_sh = json.loads(json.dumps(base))
            for sc in s_sh["scenes"]:
                if sc["id"] == "dial-photo":
                    sc["callout"]["image_ref"] = "nonexistent-photo"
            p_sh = folder / "bc09-shared.json"
            p_sh.write_text(json.dumps(s_sh, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(ValueError) as cm_sh:
                stories.load_and_normalize_story(p_sh)
            self.assertIn("dial-03", str(cm_sh.exception))
            self.assertIn("compare-04", str(cm_sh.exception))

            s_unr = json.loads(json.dumps(base))
            s_unr["scenes"].append({
                "id": "orphan-note", "heading": "孤立场景", "body": "未被页面引用。",
                "callout": {"image_ref": "nonexistent-photo", "target": [0.5, 0.5], "label": [0.7, 0.3]},
            })
            p_unr = folder / "bc09-orphan.json"
            p_unr.write_text(json.dumps(s_unr, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(ValueError) as cm_u:
                stories.load_and_normalize_story(p_unr)
            self.assertIn("Unreferenced scene 'orphan-note'", str(cm_u.exception))
            self.assertNotIn("dial-03", str(cm_u.exception))


if __name__ == "__main__":
    unittest.main()
