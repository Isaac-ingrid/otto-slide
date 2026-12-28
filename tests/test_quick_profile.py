"""Profile isolation, content-driven layouts and editable table regression checks."""
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
import quick_start as quick
from _brief import route, paginate
from _quick_profile import read_defaults, profile_path, apply_brand, load_brand
from verify_contrast import contrast_ratio


class QuickProfileTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, OTTO_SLIDE_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)

    def test_remember_override_local_and_clear(self):
        data = self.root/"report.md"
        data.write_text("# 保密标题\n## 要点\n保密正文", encoding="utf8")
        brand = self.root/"company.json"
        brand.write_text('{"name":"甲"}', encoding="utf8")
        cmd = ["--content", str(data), "--out-dir", str(self.root / "draft")]
        with patch.object(quick, "build", return_value={"warnings":[]}) as build:
            quick.main(cmd+["--brief","极简，轻量动效", "--density","详细", "--brand", str(brand), "--remember"])
            saved = read_defaults()
            self.assertEqual(saved, dict(style="极简", motion="轻量", transition="轻量", density="详细", brand=str(brand.resolve())))
            self.assertNotIn("保密", profile_path().read_text("utf8"))
            quick.main(cmd)
            self.assertEqual(build.call_args.args[1], "swiss")
            self.assertEqual(build.call_args.args[3]["name"], "甲")
            (self.root/".otto-brand.json").write_text('{"name":"乙"}', encoding="utf8")
            quick.main(cmd+["--brief","商务，不要动画"])
            self.assertEqual(build.call_args.args[1], "consult")
            self.assertEqual(build.call_args.args[2]["motion"], "无")
            self.assertEqual(build.call_args.args[3]["name"], "乙")
            self.assertEqual(read_defaults(), saved)
            quick.main(cmd+["--fresh"])
            self.assertEqual(build.call_args.args[3], {})
            quick.main(["--forget"])
            self.assertFalse(profile_path().exists())

    def test_brand_contrast_and_bad_font(self):
        theme = quick.design("swiss", "无")
        apply_brand(theme, {"accent":"#FFFFFF"})
        self.assertEqual(theme["mark"], "#FFFFFF")
        self.assertGreaterEqual(contrast_ratio(theme["accent"], theme["bg"]), 4.5)
        file = self.root/"brand.json"
        file.write_text('{"font":"a; x"}')
        with self.assertRaises(ValueError):
            load_brand(file)

    def test_meaningful_layouts(self):
        for text, expected in [("甲：2 万元\n乙：4 万元","bars"),
                               ("甲：2 天\n乙：4 万元","ledger"),
                               ("观点一\n## 第二项\n观点二","paired")]:
            pages, _ = paginate("", "# 标题\n## 第一项\n"+text, route(""))
            self.assertEqual(pages[1]["layout"], expected)
        data = (ROOT/"assets/annual/brief.md").read_text("utf8")
        pages, _ = paginate("", data, route("", data))
        self.assertEqual([p["layout"] for p in pages].count("table"), 2)
        self.assertEqual([p["layout"] for p in pages].count("bars"), 2)

    def test_balance_orphans_and_detect_unmarked_caption(self):
        data = "## 进度\n延期两家。\n|区域|延期|\n" + "|南区|1|\n"*5
        pages, _ = paginate("", data, route(""))
        self.assertEqual([len(p["lines"]) for p in pages[1:]], [4, 3])
        self.assertEqual(pages[1]["note"], "延期两家。")
        self.assertEqual(pages[1]["layout"], "table")

    def test_native_styling(self):
        content = "# 标题\n## 指标\n|名称|完成|差额|\n|新开门店|12 家|−3 家|"
        plan = route("工作汇报")
        plan["pages"], _ = paginate("", content, plan)
        compiler = quick.compile_html_to_pptx
        with patch.object(quick, "compile_html_to_pptx",
                          side_effect=lambda *a, **kw: compiler(*a, **kw, no_browser=True)):
            quick.build(self.root, "consult", plan, {"font":"SimSun"})
        with ZipFile(self.root/"slides.pptx") as z:
            root = ET.fromstring(z.read("ppt/slides/slide2.xml"))
            self.assertEqual(len(root.findall("p:transition", quick.NS)), 1)
            cells = root.findall(".//a:tc", quick.NS)
            self.assertEqual(len(cells), 6)
            self.assertEqual(cells[-1].find(".//a:pPr", quick.NS).get("algn"), "r")
            self.assertEqual(cells[-1].find(".//a:ea", quick.NS).get("typeface"), "SimSun")
            self.assertIsNotNone(cells[-1].find("a:tcPr/a:solidFill", quick.NS))
