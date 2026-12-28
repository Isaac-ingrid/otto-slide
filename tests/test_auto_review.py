"""Content, chart, density and final-package checks for locally generated decks."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile
from importlib.util import find_spec

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from _outline_fixture import prepare
from _review import chart_insight,omitted,fit_photos,verify_charts
from _brief import units
from _quick_charts import simple_chart
import quick_start


class Review(unittest.TestCase):
    def test_missing_owner(self):
        para="本次会议讨论下一轮验收。"+"与会人员在大厅交换了各自的意见。"*5+"由林澄牵头。资料需在本周内完成归档。"
        plan=prepare(dict(content="# 简报\n## 交接\n"+para))
        body="".join("".join(p["runs"]) for p in plan["pages"][1:])
        self.assertIn("由林澄牵头。",body)
        self.assertTrue(any("恢复原段" in s for p in plan["pages"] for s in p["fixes"]))
        self.assertTrue(omitted("仅含已结算订单。仅含已结算订单。","仅含已结算订单。"))

    def test_density(self):
        content="# 纪要\n## 验收\n"+"交接时必须复核 10 项材料，登记执行人并保留原件。"*15
        plan=prepare(dict(content=content))
        self.assertGreater(len(plan["pages"]),3)
        self.assertTrue(all(units("".join(p["runs"]))<=150 for p in plan["pages"][1:]))

    def test_mismatched_measures(self):
        rows=[["区域","计划金额","实际数量"],["北","253","270"],["南","325","445"],["西","333","412"]]
        self.assertIsNone(simple_chart(rows))
        rows[0][2]="实际金额"
        self.assertEqual(simple_chart(rows),"comparison")

    def test_unsorted(self):
        raw="月份\t销量\n3月\t230\n1月\t420\n2月\t630"
        plan=prepare(dict(content=raw,auto_charts=True))
        self.assertEqual(plan["pages"][1]["layout"],"table")
        self.assertEqual(plan["pages"][1]["lines"][1][0],"3月")

    def test_ties(self):
        info=chart_insight([["区域","数量"],["甲","200"],["乙","200"],["丙","150"]])
        self.assertIn("并列",info["category"])
        self.assertEqual(info["change"],"")

    def test_photo_fit(self):
        pages=[dict(layout="photo",image=dict(ratio=1.75),lines=["说明"*n],fixes=[]) for n in [4,33]]
        fit_photos(pages,units)
        self.assertGreater(pages[0]["figure_width"],pages[1]["figure_width"])

    @unittest.skipUnless(find_spec("pptx"),"needs editable chart dependencies")
    def test_edited_values_rejected(self):
        from pptx import Presentation
        from _quick_charts import native_charts
        raw="月份\t销量\n1月\t230\n2月\t420\n3月\t630"
        plan=prepare(dict(content=raw,auto_charts=True))
        pages=plan["pages"][1:]
        with TemporaryDirectory() as tmp:
            file=Path(tmp)/"test.pptx"
            prs=Presentation()
            prs.slides.add_slide(prs.slide_layouts[6])
            prs.save(file)
            theme=quick_start.design("consult","轻量")
            quick_start.apply_brand(theme,{})
            native_charts(file,pages,"consult",theme)
            with ZipFile(file) as z:
                self.assertEqual(verify_charts(z,pages),3)
                pages[0]["lines"][1][1]="231"
                with self.assertRaises(ValueError):
                    verify_charts(z,pages)

    def test_measured_retry(self):
        plan=prepare(dict(content="# 汇报\n## 结果\n本周完成复核。"))
        with TemporaryDirectory() as tmp, patch.object(quick_start,"check_layout",side_effect=[[[2,"结果"]],[]]) as check:
            original=quick_start.compile_html_to_pptx
            def compiled(*args,**kwargs):
                return dict(original(*args,**kwargs),mode="dom-cdp")
            with patch.object(quick_start,"compile_html_to_pptx",side_effect=compiled):
                quick_start.build(Path(tmp),"consult",plan)
            self.assertEqual(check.call_count,2)
            self.assertIn("compact",plan["pages"][1])
            self.assertNotIn("compact",plan["pages"][0])
