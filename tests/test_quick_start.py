"""Exercise the brief router without requiring an installed browser."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import quick_start as quick
from _brief import route, paginate, split_line


class QuickStartTests(unittest.TestCase):
    def test_scene_defaults(self):
        for phrase, key in zip(["周报", "年终述职", "新品发布会", "架构分享", "论文答辩", "摄影作品集"],
                               ["consult", "swiss", "keynote", "titanium", "ice-fog", "linen"]):
            with self.subTest(phrase=phrase):
                self.assertEqual(route(phrase)["themes"], [key])
                self.assertEqual(len(set(route(phrase, compare=True)["themes"])), 3)

    def test_explicit_preferences(self):
        self.assertEqual(route("炫酷技术分享，不要动画")["motion"], "无")
        self.assertEqual(route("技术分享，文艺", style="商务")["themes"], ["consult"])
        self.assertEqual(route("极简", theme="现代金融")["themes"], ["finance"])
        self.assertEqual(route("苹果式极简")["themes"], ["keynote"])
        with self.assertRaises(ValueError):
            route("", theme="missing")

    def test_scaffold_and_facts(self):
        pages, scaffold = paginate("做《云海》摄影集", "", route("摄影集"))
        self.assertTrue(scaffold)
        self.assertEqual(pages[0]["title"], "云海")
        self.assertTrue(all("待补充" in p["lines"][0] for p in pages))
        pages, scaffold = paginate("周报：已签约两家；下周交付。", "", route("周报"))
        self.assertFalse(scaffold)
        self.assertEqual(pages[1]["lines"], ["已签约两家；", "下周交付。"])

    def test_density_and_repeated_table_header(self):
        content = "# 标题\n## 详情\n|名称|数量|\n|---|---|\n" + "|甲|2|\n"*5
        pages, _ = paginate("", content, route("", density="精简"))
        self.assertEqual(len(pages), 3)
        self.assertEqual(pages[2]["lines"][0], ["名称", "数量"])
        self.assertEqual(len(paginate("", content, route("", density="详细"))[0]), 2)
        line = "一"*32 + "，" + "长句测试。"*24
        lines = list(split_line(line, 32))
        self.assertEqual("".join(lines), line)
        self.assertTrue(all(s[0] not in "，。" for s in lines))

    def test_native_output(self):
        content = "# 总结\n## 成果\n|指标|目标|\n|门店|十二家|"
        with tempfile.TemporaryDirectory() as folder, patch(
            "quick_start.compile_html_to_pptx",
            side_effect=lambda *a, **kw: compiler(*a, **kw, no_browser=True)
        ):
            for motion in ["无", "轻量"]:
                plan = route("工作汇报", motion=motion)
                plan["pages"], _ = paginate("", content, plan)
                quick.build(Path(folder), "consult", plan)
                with ZipFile(Path(folder)/"slides.pptx") as z:
                    root = ET.fromstring(z.read("ppt/slides/slide2.xml"))
                    self.assertIsNotNone(root.find(".//a:tbl", quick.NS))
                    self.assertEqual(root.find("p:timing", quick.NS) is None, motion == "无")
                    ids = {e.get("id") for e in root.findall(".//p:cNvPr", quick.NS)}
                    for target in root.findall(".//p:spTgt", quick.NS):
                        self.assertIn(target.get("spid"), ids)


compiler = quick.compile_html_to_pptx
