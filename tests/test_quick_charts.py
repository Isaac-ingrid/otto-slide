"""Regression tests for chart detection, data integrity and slide rhythm."""
from pathlib import Path
import sys
import unittest
import importlib.util
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from io import BytesIO
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
from _brief import paginate, route
from _quick_charts import chart_kind, chart_data, native_charts, CHARTS
from _quick_profile import apply_brand
from quick_start import design, cadence, goal_entries


class QuickChartTests(unittest.TestCase):
    def setUp(self):
        content = (ROOT/"assets/annual/review.md").read_text(encoding="utf8")
        self.pages, _ = paginate("", content, route("", content))
        self.theme = design("consult", "轻量")
        apply_brand(self.theme, {})

    def test_sequence(self):
        self.assertEqual([p["layout"] for p in self.pages], [
            "cover","metric","trend","comparison","table","process","ledger",
            "metric","bridge","ledger","table","timeline"])
        self.assertEqual(len(goal_entries(self.pages[7]["lines"][0])),3)
        self.assertFalse(goal_entries("不含数值的说明。"))
        self.assertGreater(cadence("swiss","trend",300)[0],cadence("swiss","table",300)[0])
        self.assertEqual(cadence("consult","comparison",0)[0],0)

    def test_data(self):
        _, series, *_ = chart_data(self.pages[2],"consult",self.theme)
        _, channels, *_ = chart_data(self.pages[3],"consult",self.theme)
        self.assertEqual(list(map(sum,series)), [11200,12600])
        self.assertEqual(list(map(sum,series)), list(map(sum,channels)))
        _, bridge, *_ = chart_data(self.pages[8],"consult",self.theme)
        self.assertEqual(bridge, [[0,720,1332,0],[720,612,180,1512]])
        rows=self.pages[8]["lines"]
        rows[-1][1]="1511"
        with self.assertRaises(ValueError):
            chart_kind(rows)
        rows[2][1]="未定"
        self.assertIsNone(chart_kind(rows))

    @unittest.skipUnless(importlib.util.find_spec("pptx"),"optional python-pptx")
    def test_native_workbooks(self):
        from pptx import Presentation
        pages=[p for p in self.pages if p["layout"] in CHARTS]
        with TemporaryDirectory() as tmp:
            file=Path(tmp)/"test.pptx"
            prs=Presentation()
            for _ in pages:
                prs.slides.add_slide(prs.slide_layouts[6])
            prs.save(str(file))
            self.assertEqual(native_charts(file,pages,"consult",self.theme),3)
            with ZipFile(file) as z:
                books=sorted(n for n in z.namelist() if n.endswith(".xlsx"))
                self.assertEqual(len(books),3)
                with ZipFile(BytesIO(z.read(books[-1]))) as book:
                    sheet=ET.fromstring(book.read("xl/worksheets/sheet1.xml"))
                    self.assertEqual([f.text for f in sheet.findall(".//{*}f")],
                                     ["SUM(C2:C2)","SUM(C2:C3)","SUM(C2:C4)"])
