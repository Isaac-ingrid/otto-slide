"""Exercise the report composer outside the annual example."""
import re
import sys
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from _brief import NAMES, CREATIVE, paginate, route
from _theme_direction import DIRECTIONS
from _quick_table import table_bounds, table_spec
from _reading_motion import reading_cues
from _quick_charts import chart_data
from quick_start import design, apply_brand, slide, foreground_title

SAMPLE="""# 社区图书馆夜读
延时开放评估
## 试行前需要确认什么
排班：安排晚班人员
门禁：统计晚十点后的入馆人次
复盘：两周后评估
## 记录表
|项目|责任人|状态|
|排班|李明|待确认|
|门禁|王琴|待核对|
|复盘|馆务组|待安排|"""


class ThemeDirectionTests(unittest.TestCase):
    def test_composition_and_motion(self):
        self.assertEqual(set(DIRECTIONS),set(NAMES)-set(CREATIVE))
        plan=route("工作汇报",SAMPLE,motion="标准")
        plan["pages"],_=paginate("",SAMPLE,plan)
        layouts=[set() for p in plan["pages"]]
        tempos=set()
        for key in DIRECTIONS:
            theme=design(key,plan["motion"])
            apply_brand(theme,{})
            for i,page in enumerate(plan["pages"]):
                anchors={}
                html=slide(page,i+1,3,plan,key,theme,anchors)["html"]
                # Exclude palette, font, brand and animation properties.
                geometry=re.findall(r'(?:left|top|font-size|text-align|width|height):[^;"]+| d="[^"]+"',html)
                layouts[i].add(tuple(geometry))
                groups=reading_cues(page,key,460)
                self.assertTrue(set(anchors.values())<=groups.keys())
                if i==0:
                    tempos.add(tuple(groups.values()))
                    self.assertIn("title-0",anchors.values())
                if i==1:
                    self.assertIn("part-2",anchors.values())
                off=slide(page,i+1,3,dict(plan,motion="无"),key,theme,{})
                self.assertNotIn("data-reading-group",off["html"])
                self.assertIn(off["transition"],("fade","push"))
                cut=slide(page,i+1,3,dict(plan,transition="无"),key,theme,{})
                self.assertEqual(cut["transition"],"none")
                self.assertEqual(cut["html"],html)
                static=slide(page,i+1,3,dict(plan,motion="无",transition="无"),key,theme,{})
                self.assertEqual(static["transition"],"none")
                self.assertEqual(static["html"],off["html"])
            table=plan["pages"][2]
            x,top,width,_=table_bounds(table,key)
            y,cols,h,_=table_spec(table,theme,key)
            self.assertEqual((top,width),(y,sum(cols)))
            self.assertLessEqual(x+width,1792)
            self.assertLessEqual(y+h*len(table["lines"]),955)
            self.assertEqual(table_bounds(dict(table,limits=[5,5,6]),key)[2],1664)
        self.assertEqual(len(tempos),15)
        for actual,minimum in zip(layouts,(15,6,8)):
            self.assertGreaterEqual(len(actual),minimum)

    def test_title_order_and_chart_reflow(self):
        xml=b'<p:spTree xmlns:p="mock"><p:sp><p:ph type="title"/></p:sp><p:sp><p:fill/></p:sp></p:spTree>'
        self.assertIsNotNone(ET.fromstring(foreground_title(xml))[-1].find("{mock}ph"))
        raw=(ROOT/"assets/annual/review.md").read_text("utf8")
        plan=route("",raw)
        pages,_=paginate("",raw,plan)
        for i in (2,3,8):
            plots=set()
            for key in DIRECTIONS:
                theme=design(key,plan["motion"])
                apply_brand(theme,{})
                plots.add(chart_data(pages[i],key,theme)[-1])
            self.assertGreaterEqual(len(plots),3)

    def test_editorial_background_and_reading_order(self):
        from _visual_report import PLATES
        raw=(ROOT/"assets/annual/review.md").read_text("utf8")
        for key in PLATES:
            plan=route("",raw,theme=key,motion="标准")
            pages,_=paginate("",raw,plan)
            plan["pages"]=pages
            theme=design(key,"标准")
            apply_brand(theme,{})
            for n in (1,2,8,12):
                p=pages[n-1]
                marks={}
                frame=slide(p,n,12,plan,key,theme,marks)
                self.assertEqual("bg_image" in frame,n in (1,12))
                self.assertNotIn("<path ",frame["html"])
                self.assertTrue(set(marks.values())<=reading_cues(p,key,460).keys())
                if n==1:
                    self.assertEqual(frame["bg_image"],f"media/otto-styles/{key}/hero.png")
                    self.assertTrue((ROOT/"assets/visual-styles"/key/"hero.png").is_file())
                    self.assertIn("2026 年 12 月",frame["html"])
                if n==8:
                    self.assertTrue({"goal-0","goal-1","goal-2"}<=set(marks.values()))
                if n==12:
                    self.assertTrue({"event-0","event-1","path"}<=set(marks.values()))

    def test_visual_selection_and_non_annual_cover(self):
        from _visual_report import PLATES,feature
        from tempfile import TemporaryDirectory
        from quick_start import comparison
        plan=route("",SAMPLE)
        plan["pages"],_=paginate("",SAMPLE,plan)
        plan["themes"]=list(PLATES)
        for key in PLATES:
            page=plan["pages"][0]
            self.assertTrue(feature(page,key,False))
            self.assertFalse(feature(dict(page,lead_photo=1),key,False))
            self.assertFalse(feature(dict(page,alternate=True),key,False))
        with TemporaryDirectory() as folder:
            comparison(Path(folder),plan)
            html=(Path(folder)/"compare.html").read_text("utf8")
            self.assertIn("09 视觉主题",html)
            self.assertIn("社区图书馆夜读",html)
