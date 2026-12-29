"""Semantic projects, conservative inference and editable Office representations."""
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile
from xml.etree import ElementTree as ET

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import _brief as brief
import _deck_project as dp
import _project_render as render
import _series as series
import _quick_charts as charts
from _review import verify_charts
from _pptx_copy_gate import _chart_key
import quick_start as quick


def document(*pages,rows=None,**intent):
    assets={"datasets":{"d":{"rows":rows}}} if rows else {}
    return dict(schema_version="1.0",project_id="trial",title="验证",intent=intent,
                theme={"key":"consult"},assets=assets,
                pages=[dict(id=f"p{i}",headline="输入结论",**p) for i,p in enumerate(pages)])


def outline(body,**intent):
    md="# 验证\n## 数据\n"+body
    plan=brief.route("",md)
    plan.update(intent=intent)
    plan["pages"],_=brief.paginate("",md,plan)
    return dp.from_plan(plan)


def as_text(rows):
    return "\n".join("\t".join(row) for row in rows)


def preview(doc):
    with TemporaryDirectory() as folder:
        root=Path(folder)
        dp.atomic_json(root/"deck.json",doc)
        result=render.run(root/"deck.json",root/"preview",preview=True)
        return (root/"preview"/"index.html").read_text("utf8"),result


MONTHS=[["月份","A（ms）","B（ms）","C（ms）"]]+[
    [f"{i}月",str(i-7),str(6-i),"—" if i==4 else str(i-6)] for i in range(1,13)]
YOY=[["渠道","2025 Q3（万元）","2026 Q3（万元）","同比变化"],
     ["直营","1080","1242","+15.0%"],["分销","2500","2030","-18.8%"],["线上","500","968","+93.6%"]]
WIDE=[["编号","成功率",*[f"字段{i}" for i in range(8)]]]+[
    [f"R{i:03}",f"{i}% ",*[f"{j}-{i}" for j in range(8)]] for i in range(52)]
DELTAS=[["团队","偏差"],["甲","-18.80%"],["乙","+10.25%"],["丙","0%"]]


class R2(unittest.TestCase):
    def test_trend_inference(self):
        for n in (3,9,12):
            for width in (2,3,4):
                rows=[r[:width] for r in MONTHS[:n+1]]
                self.assertEqual(charts.simple_chart(rows),"trend")
                doc=outline(as_text(rows))
                self.assertEqual([p["layout"] for p in doc["pages"]],["cover","trend"])
                self.assertEqual(dp.to_plan(doc)[0]["pages"][1]["lines"],rows)
        self.assertEqual(charts.simple_chart([["日期","净流量"],*[ [f"2026-{i:02}",str(i)] for i in range(1,13)]]),"trend")
        self.assertEqual(charts.simple_chart([["月份","收入"],*[[str(i),str(i)] for i in range(1,10)]]),"trend")
        self.assertIsNone(charts.simple_chart(MONTHS+[["13月","1","2","3"]]))
        self.assertIsNone(charts.simple_chart([MONTHS[0],*reversed(MONTHS[1:])]))
        self.assertIsNone(charts.simple_chart([["月份","A（ms）","B（kg）"],*[r[:3] for r in MONTHS[1:]]]))

    def test_highlight_including_gap_and_crossings(self):
        rows=[["月份","延迟"],["1月","1"],["2月","-7"],["3月","—"],["4月","2"],["5月","1"]]
        for h,i in [("peak",3),("low",1),("latest",4),("change_point",1),("2月",1),(0,0)]:
            self.assertEqual(series.highlight(rows,{"highlight":h}),(0,i))
        self.assertEqual(series.highlight(MONTHS,{"highlight":{"series":"B（ms）","index":1}}),(1,1))
        for h in ("3月",99,"不存在"):
            with self.assertRaisesRegex(dp.ProjectError,"chart.highlight"):
                dp.validate(document(dict(layout="trend",chart=dict(highlight=h),dataset_ref="d"),rows=rows))
        self.assertTrue(series.above([[4,2],[2,4]],0,0))
        self.assertFalse(series.above([[4,2],[2,4]],0,1))
        self.assertEqual(series.chart_info(dict(lines=rows))["category"],"5月")

    def test_signed_zero_reference_and_sparse_data(self):
        doc=document(dict(layout="trend",chart=dict(baseline={"label":"SLO","value":-2}),dataset_ref="d"),rows=deepcopy(MONTHS))
        doc["assets"]["datasets"]["d"]["rows"][4][-1]=None
        plan,_=dp.to_plan(doc)
        _,values,_,_,low,high,_=series.plot(plan["pages"][0],quick.design("consult","标准"))
        self.assertLess(low,0)
        self.assertGreater(high,0)
        self.assertIsNone(values[2][3])
        self.assertEqual(values[-1],[-2]*12)
        html,_=preview(doc)
        self.assertIn("SLO -2",html)
        self.assertEqual(html.count("<circle "),35)
        self.assertEqual(_chart_key("−18.80%"),_chart_key("-0.188","0.0%"))
        self.assertNotEqual(_chart_key("-18.81%"),_chart_key("-0.188","0.0%"))

    def test_yoy_badges_separate_scale(self):
        doc=outline(as_text(YOY))
        self.assertEqual(doc["pages"][1]["layout"],"comparison")
        plan,_=dp.to_plan(doc)
        self.assertEqual(len(series.plot(plan["pages"][1],quick.design("consult","标准"))[1]),2)
        html,_=preview(doc)
        for row in YOY[1:]:
            self.assertIn("同比变化 "+row[-1],html)
        self.assertIn("#B63132",html)
        bad=deepcopy(YOY)
        bad[1][-1]="12.2"
        self.assertIsNone(charts.simple_chart(bad))

    def test_diverging_and_alias(self):
        self.assertEqual(charts.simple_chart(DELTAS),"diverging")
        doc=dp.validate(document(dict(layout="delta",dataset_ref="d"),rows=DELTAS))
        self.assertEqual(doc["pages"][0]["layout"],"diverging")
        html,_=preview(doc)
        self.assertIn("-18.80%",html)
        self.assertIn("+10.25%",html)
        with self.assertRaises(dp.ProjectError):
            dp.validate(document(dict(layout="delta",dataset_ref="d"),rows=YOY))

    @unittest.skipUnless(find_spec("pptx") and find_spec("xlsxwriter"),"optional chart engine")
    def test_native_cache_workbook_gap_and_badge_edit(self):
        from pptx import Presentation
        pages=[dict(layout=k,title=k,lines=deepcopy(rows),chart={"target":0} if k=="trend" else {})
               for k,rows in [("trend",MONTHS),("comparison",YOY),("diverging",DELTAS)]]
        theme=quick.design("consult","标准")
        quick.apply_brand(theme,{})
        with TemporaryDirectory() as folder:
            file=Path(folder)/"native.pptx"
            prs=Presentation()
            for _ in pages:
                prs.slides.add_slide(prs.slide_layouts[6])
            prs.save(file)
            self.assertEqual(charts.native_charts(file,pages,"consult",theme),3)
            with ZipFile(file) as z:
                self.assertEqual(verify_charts(z,pages,require_native=True),59)
                chart=ET.fromstring(z.read("ppt/charts/chart1.xml"))
                self.assertEqual(len(chart.findall(".//{*}ser")),4)
                self.assertNotIn("3",[pt.get("idx") for pt in chart.findall(".//{*}ser")[2].findall("./{*}val//{*}pt")])
                for i,col,wrong in [(0,1,"-6.1"),(1,-1,"-18.7%"),(2,1,"18.80%")]:
                    changed=deepcopy(pages)
                    changed[i]["lines"][2][col]=wrong
                    with self.assertRaisesRegex(ValueError,"不一致"):
                        verify_charts(z,changed,require_native=True)

    def test_appendix_source_conservation_and_missing_slice(self):
        doc=outline(as_text(WIDE),target_pages=3)
        self.assertEqual(doc["source_tables"],{"tables":1,"cells":530})
        self.assertEqual(len(doc["assets"]["datasets"]),1)
        self.assertEqual(doc["pages"][1]["evidence"],dict(kind="summary",records=52,fields=10))
        self.assertTrue(all(p["role"]=="appendix" for p in doc["pages"][2:]))
        plan,_=dp.to_plan(doc)
        lines=["|"+"|".join(c.strip() for c in r)+"|" for r in WIDE]
        self.assertEqual(brief.verify_source_tables([("巡检",lines)],plan["pages"]),doc["source_tables"])
        html,_=preview(doc)
        self.assertIn("完整记录见附录",html)
        self.assertNotIn("合计",html)
        doc["pages"].pop()
        with self.assertRaisesRegex(dp.ProjectError,"附录"):
            dp.validate(doc)

    def test_explicit_and_budget_strategy(self):
        doc=outline(as_text(YOY),table_strategy="summary_appendix")
        self.assertEqual([p["layout"] for p in doc["pages"]],["cover","thesis_evidence","table"])
        for intent in (dict(table_strategy="summary_appendix"),dict(duration_min=1),dict(target_pages=2)):
            doc=dp.validate(document(dict(layout="table",dataset_ref="d"),rows=WIDE[:8],**intent))
            self.assertEqual(doc["pages"][0]["layout"],"thesis_evidence")
            self.assertEqual(dp.validate(doc),doc)
        self.assertEqual(outline(as_text(WIDE),table_strategy="detail")["pages"][1]["layout"],"table")

    def test_thesis_uses_only_author_evidence(self):
        doc=document(dict(layout="thesis_evidence",evidence=dict(label="响应耗时",value="31 ms"),source="压测日志",scope="并发 12"),
                     dict(layout="thesis_evidence",evidence=dict(kind="chart",dataset_ref="d",chart=dict(kind="line")),action="补测缺失点"),
                     rows=MONTHS)
        html,_=preview(doc)
        for token in ("压测日志","并发 12","补测缺失点","31 ms"):
            self.assertIn(token,html)
        self.assertNotIn("依据与说明",html)
        with self.assertRaisesRegex(dp.ProjectError,"过密"):
            dp.validate(document(dict(layout="thesis_evidence",dataset_ref="d"),rows=WIDE))
        with self.assertRaisesRegex(dp.ProjectError,"evidence.value"):
            dp.validate(document(dict(layout="thesis_evidence")))

    def test_photo_fallback_does_not_relax_primary(self):
        doc=document(dict(layout="photo_compare",image_refs=["a","b"],captions=["旧原型","新原型"]))
        doc["assets"]["images"]={k:dict(path=k+".png") for k in ("a","b")}
        html,result=preview(doc)
        self.assertIn("旧原型",html)
        self.assertIn("新原型",html)
        self.assertIn("文字对照",str(result["warnings"]))
        del doc["assets"]["images"]["b"]
        self.assertIn("文字对照",str(preview(doc)[1]["warnings"]))
        doc["pages"][0].update(layout="photo",image_refs=["a"])
        with self.assertRaisesRegex(dp.ProjectError,"图片不存在"):
            preview(doc)

    @unittest.skipUnless(find_spec("PIL"),"image support")
    def test_photo_compare_uses_common_height_in_office(self):
        import _runtime_utils as ru
        if not ru.find_browser():
            self.skipTest("requires a local browser")
        doc=document(dict(layout="photo_compare",image_refs=["a","b"],captions=["外观","实拍"]))
        doc["assets"]["images"]={k:dict(path=k+".png") for k in ("a","b")}
        assets=Path(__file__).resolve().parents[1]/"assets"/"previews"
        with TemporaryDirectory() as folder:
            root=Path(folder)
            (root/"a.png").write_bytes((assets/"dial-concept.png").read_bytes())
            (root/"b.png").write_bytes((assets/"desk.png").read_bytes())
            dp.atomic_json(root/"deck.json",doc)
            render.run(root/"deck.json",root/"preview",preview=True)
            result=render.run(root/"deck.json",root/"export")
            self.assertTrue(result["checks"][0]["text_parity"]["ok"])
            with ZipFile(root/"export"/"slides.pptx") as z:
                page=ET.fromstring(z.read("ppt/slides/slide1.xml"))
            boxes=page.findall(".//p:pic/p:spPr/a:xfrm/a:ext",quick.NS)
            self.assertEqual(len(boxes),2)
            self.assertEqual(boxes[0].get("cy"),boxes[1].get("cy"))
            for box,ratio in zip(boxes,[1536/1024,1672/941]):
                self.assertLessEqual(abs(int(box.get("cx"))/int(box.get("cy"))/ratio-1),.005)
            (root/"b.png").unlink()
            result=render.run(root/"deck.json",root/"text")
            self.assertIn("文字对照",str(result["warnings"]))

    def test_before_after_and_tradeoffs(self):
        doc=document(dict(layout="before_after",before=dict(value="42 ms",items=["排队"]),after=dict(value="31 ms",items=["并行"]),delta="−11 ms"),
                     dict(layout="tradeoff",dimensions=["时延","成本"],recommended="乙",
                          options=[dict(name="甲",dimensions=["高","低"]),dict(name="乙",pros="吞吐高",cons="需扩容"),dict(name="丙")]))
        html,_=preview(doc)
        for t in ("−11 ms","并行","乙 · 推荐","吞吐高","需扩容","时延"):
            self.assertIn(t,html)
        with self.assertRaisesRegex(dp.ProjectError,"options"):
            dp.validate(document(dict(layout="tradeoff",options=[dict(name="孤例")])))

    def test_process_timeline_and_explicit_causality(self):
        for body,layout in [("1. 开工 / 2. 审查 / 3. 上线","process"),("第一步：开发\n第二步：验收","process"),
                            ("阶段一：采样\n阶段二：分析","process"),("10月：立项\n11月：试点\n12月：发布","timeline"),
                            ("Q1：培训\nQ2：上线","timeline"),("原因：过期 → 机制：回源 → 影响：排队","causality")]:
            doc=outline(body)
            self.assertEqual(doc["pages"][1]["layout"],layout)
            preview(doc)
        self.assertNotEqual(outline("样本变多\n延迟增大\n并发增大")["pages"][1]["layout"],"causality")
        with self.assertRaisesRegex(dp.ProjectError,"因果"):
            dp.validate(document(dict(layout="causality",chain=["A","B"])))

    def test_structured_steps_and_owner(self):
        doc=document(dict(layout="timeline",items=[dict(date="Q1",title="试验",owner="郑宁",deadline="2月"),dict(date="Q2",title="交付")]),
                     dict(layout="process",orientation="vertical",steps=["开发","验收","发布"]))
        doc["pages"][0]["role"]=doc["pages"][0].pop("layout")
        html,_=preview(doc)
        for token in ("负责人 郑宁","截止 2月","验收"):
            self.assertIn(token,html)
        with self.assertRaisesRegex(ValueError,"过密"):
            preview(document(dict(layout="process",steps=["验收"*500,"交付"])))

