"""Check WPS-sensitive native chart settings and editable text on the final package."""
import sys
import unittest
from importlib.util import find_spec
from tempfile import TemporaryDirectory

from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import _runtime_utils as ru
from _cjk_fit import heading_pair
from _pptx_copy_gate import _chart_key
import _series
import _deck_project as dp
import _project_render as render
import _quick_charts as charts
from zipfile import ZipFile
from xml.etree import ElementTree as ET

TITLE="2026年Q3 华东经营复盘与系统升级"
TREND=[["月份","A","B"]]+[[f"{i}月",f"{a}.0",f"{b}.0"] for i,(a,b) in enumerate(
    [(380,310),(325,365),(415,365),(390,405),(420,411),(450,490),(430,410),(442,465),(467,420)],1)]
YOY=[["渠道","2025 Q3（万元）","2026 Q3（万元）","同比变化"],
     ["直营","1080","1242","+15.0%"],["分销","2500","2030","-18.8%"],["线上","500","968","+93.6%"]]
DELTA=[["团队","偏差"],["甲","+4.2%"],["乙","+2.6%"],["丙","-3.8%"],["丁","-6.4%"]]


def example():
    pages=[
        dict(layout="cover",headline=TITLE),
        dict(layout="trend",headline="营收",dataset_ref="t",chart=dict(kind="trend",target=dict(value=430,label="盈亏线"))),
        dict(layout="comparison",headline="渠道同比",dataset_ref="c",chart=dict(kind="comparison")),
        dict(layout="diverging",headline="团队偏差",dataset_ref="d",chart=dict(kind="diverging")),
        dict(layout="before_after",headline="上线耗时",before=dict(metric="6.5 天"),after=dict(metric="2.4 天")),
        dict(layout="tradeoff",headline="方案评审",dimensions=["上线周期","峰值吞吐","固定成本"],options=[
            dict(name="自建",dimensions=["6 个月","高","高"],pros="灵活",cons="开发周期长"),
            dict(name="采购",dimensions={"上线周期":"2 个月","峰值吞吐":"中","固定成本":"低"}),
            dict(name="混合",scores=["3 个月","高","中"])]),
        dict(layout="timeline",headline="落地计划",milestones=[dict(date=f"{m}月",title=f"阶段{m}",owner="王林",
                                                         deadline=f"{m}月28日") for m in (10,11,12)])]
    return dict(schema_version="1.0",project_id="wps",title=TITLE,intent=dict(delivery_mode="editable"),
                theme=dict(key="consult"),assets=dict(datasets={k:dict(rows=r) for k,r in zip("tcd",(TREND,YOY,DELTA))}),
                pages=[dict(id=f"p{i}",**p) for i,p in enumerate(pages)])


class LayoutTests(unittest.TestCase):
    def test_floor_and_crossings(self):
        self.assertEqual(charts.editable_trend_floor([[310,None,490],[430]*3]),260)
        for data in ([[310,490],[0,0]], [[-20,30]], [[40,100]]):
            self.assertIsNone(charts.editable_trend_floor(data))
        self.assertGreater(charts.editable_trend_floor([[.062,.075]]),0)
        self.assertGreater(charts.editable_trend_floor([[88,88]]),0)
        values=[[400,401,410],[310,418,413],[430]*3]
        self.assertEqual(charts.trend_label_side(values,2,0,0,266),"BELOW")
        self.assertEqual(charts.trend_label_side(values,2,1,1,266),"ABOVE")
        self.assertEqual(charts.trend_label_side(values,2,0,2,266),"BELOW")

    def test_zero_only_when_needed(self):
        theme={"accent":"#00796F","ink_muted":"#333333"}
        page=dict(layout="comparison",lines=YOY)
        self.assertEqual(_series.plot(page,theme)[4],0)
        page["lines"]=[["分区","金额"],["华东","-50"],["华南","38"]]
        self.assertLess(_series.plot(page,theme)[4],0)

    def test_heading_breaks(self):
        self.assertEqual(heading_pair(TITLE,105,1010,bold=True)[0],TITLE.split())
        self.assertEqual(heading_pair("减少交付等待，提升协作效率",88,820,bold=True)[0],
                         ["减少交付等待，","提升协作效率"])
        self.assertIsNone(heading_pair("交付 时间分析",74,660,bold=True,protected_terms=["交付 时间"]))
        self.assertIsNone(heading_pair("一 超长标题不应产生单字孤行",100,740,bold=True))

    @unittest.skipUnless(find_spec("pptx") and find_spec("xlsxwriter") and ru.find_browser(),"native Office and browser")
    def test_wps_package(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)
            dp.atomic_json(root/"deck.json",example())
            report=render.run(root/"deck.json",root/"out")
            check=report["checks"][0]
            self.assertEqual(check["native_charts"],3)
            self.assertTrue(check["text_parity"]["ok"])
            with ZipFile(root/"out"/"slides.pptx") as z:
                trend,comparison,delta=[ET.fromstring(z.read(f"ppt/charts/chart{i}.xml")) for i in (1,2,3)]
                def slide(n):
                    return ET.fromstring(z.read(f"ppt/slides/slide{n}.xml"))
                def styles(n):
                    return {r.findtext("./{*}t"):r.find("./{*}rPr") for r in slide(n).findall(".//{*}r")}
                def color(e):
                    return e.find(".//{*}srgbClr").get("val")
                scale=trend.find(".//{*}valAx/{*}scaling")
                self.assertEqual(float(scale.find("{*}min").get("val")),260)
                self.assertIsNone(scale.find("{*}max"))
                for chart in (comparison,delta):
                    self.assertIsNone(chart.find(".//{*}valAx/{*}scaling/{*}min"))
                a,b,guide=trend.findall(".//{*}ser")
                self.assertIsNone(guide.find("{*}dLbls"))
                self.assertEqual(a.findall(".//{*}dLbl")[0].find("{*}dLblPos").get("val"),"t")
                self.assertEqual(a.findall(".//{*}dLbl")[1].find("{*}dLblPos").get("val"),"b")
                self.assertIsNotNone(a.find(".//{*}dLbl/{*}spPr/{*}solidFill"))
                self.assertEqual(b.findall(".//{*}dLbl")[5].find("{*}dLblPos").get("val"),"t")
                fmt=delta.find(".//{*}ser/{*}dLbls/{*}numFmt").get("formatCode")
                self.assertEqual(fmt,"+#,##0.0%;-#,##0.0%;0.0%")
                self.assertEqual(_chart_key("+4.2%"),_chart_key("0.042",fmt))
                self.assertNotEqual(_chart_key("-4.2%"),_chart_key("0.042",fmt))
                for tag in ("dPt","dLbl"):
                    self.assertEqual({e.find("{*}idx").get("val"):color(e)
                                      for e in delta.findall(".//{*}"+tag)},{"2":"B63132","3":"B63132"})
                self.assertNotIn("0",styles(3))
                self.assertIn("同比变化 -18.8%",styles(3))
                self.assertTrue(set(TITLE.split())<=styles(1).keys())
                self.assertIsNotNone(slide(1).find(".//{*}br"))
                sides=styles(5)
                self.assertNotEqual(color(sides["6.5 天"]),color(sides["2.4 天"]))
                self.assertTrue({"上线周期：6 个月","峰值吞吐：高","固定成本：高"}<=styles(6).keys())
                timeline=styles(7)
                title,meta=timeline["阶段10"],timeline["负责人 王林 · 截止 10月28日"]
                self.assertEqual(title.get("b"),"1")
                self.assertGreater(int(title.get("sz")),int(meta.get("sz")))
                self.assertNotEqual(color(title),color(meta))

            # WPS can push the leading sign under the bar when all labels use two decimals.
            doc=example()
            doc["pages"]=doc["pages"][3:4]
            doc["assets"]["datasets"]["d"]["rows"]=[["团队","偏差"],["甲","+2.45%"],["乙","0.00%"],["丙","-6.42%"]]
            dp.atomic_json(root/"signed.json",doc)
            render.run(root/"signed.json",root/"signed")
            with ZipFile(root/"signed"/"slides.pptx") as z:
                native=ET.fromstring(z.read("ppt/charts/chart1.xml"))
                labels=native.find(".//{*}ser/{*}dLbls")
                self.assertEqual(labels.find("{*}numFmt").get("formatCode"),"+#,##0.00%;-#,##0.00%;0.00%")
                self.assertTrue(all(int(font.get("sz"))<=1200 for font in labels.findall(".//{*}defRPr")))

