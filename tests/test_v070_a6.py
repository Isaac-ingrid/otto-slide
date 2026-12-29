"""Run actual eval attachments, all R2 theme combinations and released OOXML samples."""
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/"evals/fixtures"
sys.path.insert(0,str(ROOT/"scripts"))
import _deck_project as dp
import _project_render as render
from quick_start import NAMES
from verify_contrast import contrast_ratio
from test_v070_a4 import cli, _make_rgb_png
from test_v070_a5 import scan
from test_wps import example


def matrix_doc(folder):
    doc=example()
    doc["pages"].pop(0)
    images=doc["assets"]["images"]={}
    for key,rgb in (("before",(125,65,12)),("after",(23,86,128))):
        path=folder/(key+".png")
        path.write_bytes(_make_rgb_png(rgb=rgb))
        images[key]=dict(path=path.name,sha256=dp.sha(path))
    doc["assets"]["datasets"]["sign"]=dict(rows=[
        ["区域","差额"],["华北","-7"],["华南","+2"],["合计","-5"]])
    doc["pages"].extend([
        dict(id="p7",layout="thesis_evidence",headline="差额收窄",dataset_ref="sign",items=["含调拨"]),
        dict(id="p8",layout="photo_compare",headline="门店改造",image_refs=list(images),captions=["改造前","改造后"]),
        dict(id="p9",layout="process",headline="交接",steps=["签收","核对","归档"],body="每日闭店前"),
        dict(id="p10",layout="causality",headline="晚高峰",chain=["客流上升","排队变长","增开收银台"])])
    return doc

class Contrast(HTMLParser):
    """Sample text against its slide, an enclosing SVG badge or an explicit table fill."""
    def __init__(self):
        super().__init__()
        self.rows=[]
        self.page=None
        self.current=None

    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="section" and "data-slide" in a:
            self.page=int(a["data-slide"])
            self.bg=a["data-bg"]
            self.rects=[]
        if not self.page:
            return
        if tag=="rect" and re.fullmatch("#[0-9a-fA-F]{6}",a.get("fill","")):
            x,y,w,h=(float(a.get(key,0)) for key in ("x","y","width","height"))
            if h>=45:
                self.rects.append((x,y,w,h,a["fill"]))
        if tag not in ("p","h1","h2","td","th"):
            return
        style=dict(re.findall(r"([\w-]+)\s*:\s*([^;]+)",a.get("style","")))
        if "color" not in style:
            return
        bg=style.get("background",self.bg)
        if "left" in style:
            x,y,w,size=(float(style[k][:-2]) for k in ("left","top","width","font-size"))
            for left,top,width,height,fill in self.rects:
                if (width>=.95*w and left<=x+w/2<=left+width and top<=y+.6*size<=top+height):
                    bg=fill
        self.current=(self.page,tag,style["color"],bg)

    def handle_data(self,data):
        if self.current and data.strip():
            self.rows.append((*self.current,data.strip()))

    def handle_endtag(self,tag):
        if self.current and tag==self.current[1]:
            self.current=None
        if tag=="section":
            self.page=None


class PublicEvals(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.path=self.root/"deck.json"

    def export(self,*args):
        report=cli("export",self.path,"--out-dir",self.root/"out","--no-browser",*args)
        self.assertTrue(report["content_conservation"]["ok"])
        return report

    def test_attachments(self):
        entries=json.loads((ROOT/"evals/evals.json").read_bytes())["evals"]
        files={int(e["id"]):e["files"] for e in entries}
        self.assertTrue(all(files[i] for i in (7,8,9,10,11,13,14)))
        paths={ROOT/name for group in files.values() for name in group}
        self.assertTrue(all(p.is_file() and p.parent==FIX for p in paths))
        self.assertEqual(paths,set(FIX.iterdir()))
        self.assertLess(sum(p.stat().st_size for p in paths),200_000)
        with ZipFile(ROOT/"docs/otto-slide.zip") as z:
            self.assertFalse(any("evals/" in n for n in z.namelist()))

    def test_meeting(self):
        source=FIX/"meeting-memo.md"
        self.assertGreater(len(source.read_text("utf8")),2700)
        cli("from-markdown",source,"--out",self.path,"--copy-policy","condense")
        self.assertEqual(self.export()["pages"],6)
        pages=dp.load(self.path)["pages"][1:]
        for page,facts in zip(pages,[
            ("周岚","10 月 15 日","18.6 万元","仍未决定"),
            ("陈宁","10 月 28 日","6.8 万元","尚未批准"),
            ("赵晨","11 月 6 日","23.4 万元","未决事项"),
            ("罗蕾","11 月 20 日","4.2 万元","待出版方书面确认"),
            ("孙妍","12 月 12 日","3.5 万元","尚未表决")],strict=True):
            self.assertGreater(len(page["notes"]),400)
            for token in facts:
                self.assertIn(token,"".join(page["items"]))

    def test_wide_table(self):
        source=FIX/"wide-audit-52x10.md"
        cli("from-markdown",source,"--out",self.path)
        doc=dp.load(self.path)
        self.assertEqual(doc["source_tables"],dict(tables=1,cells=530))
        self.assertTrue(all(p["role"]=="appendix" for p in doc["pages"][2:]))
        lines=[s for s in source.read_text("utf8").splitlines() if s.startswith("|")]
        plan,_=dp.to_plan(doc)
        self.assertEqual(dp.brief.verify_source_tables([("巡检",lines)],plan["pages"]),doc["source_tables"])
        self.assertEqual(self.export()["pages"],len(doc["pages"]))

    def test_legacy(self):
        manifest=cli("from-pptx",FIX/"legacy-assets.pptx","--out",self.path)["conservation_manifest"]
        self.assertEqual(manifest[0]["converted"]["grouped_shapes"],1)
        self.assertEqual(manifest[0]["preserved"]["images"],1)
        self.assertTrue({"slide_animations","external_media"}<=set(manifest[0]["not_recovered"]))
        self.assertEqual(manifest[1]["preserved"]["tables"],1)
        self.assertEqual(manifest[2]["converted"]["chart_caches"],1)
        self.assertTrue(all(p["notes"] for p in dp.load(self.path)["pages"]))
        self.assertEqual(self.export()["pages"],3)

    def test_revise_and_share(self):
        source=FIX/"quarter-deck.json"
        doc=dp.load(source)
        values=doc["assets"]["datasets"]["survey"]["rows"][-1]
        self.assertEqual(values,["9月","94.5%"])
        values[-1]="94.1%"
        dp.atomic_json(self.path,doc)
        diff=cli("diff",source,self.path)
        self.assertEqual(diff["changed"],1)
        self.assertEqual(diff["derived_affected_pages"],[
            dict(page_id="p-0004",render_dependencies=["dataset:survey"])])
        result=cli("apply-proofread",self.path,"--patch",FIX/"proofread-patch.json")
        self.assertEqual(result["diff"]["changed"],1)
        report=self.export("--pack")
        saved=dp.load(Path(report["outputs"]["deck"]))
        self.assertEqual(len(saved["pages"]),12)
        self.assertEqual(saved["pages"][3]["layout"],"trend")
        self.assertTrue(saved["pages"][3]["alternate"])
        self.assertIn("SECRET_NOTE_QUARTER",saved["pages"][1]["notes"])
        share=Path(report["outputs"]["share_zip"])
        scan(self,share.read_bytes())
        with ZipFile(share) as z:
            check=Contrast()
            check.feed(z.read("index.html").decode())
            text="".join(row[-1] for row in check.rows)
            self.assertIn("94.1%",text)
            self.assertNotIn("94.5%",text)
            self.assertIn("河畔店先试行周末轮班",text)
        if report["native_charts"]:
            self.assertEqual(report["native_charts"],3)
            self.assertEqual(report["verified_values"],12)

    def test_theme_matrix(self):
        doc=matrix_doc(self.root)
        self.assertEqual(len(NAMES),19)
        expected=["trend","comparison","diverging","before_after","tradeoff","timeline",
                  "thesis_evidence","photo_compare","process","causality"]
        for key in NAMES:
            with self.subTest(theme=key):
                doc["theme"]["key"]=key
                dp.atomic_json(self.path,doc)
                out=self.root/key
                # run() also rejects offline, strict SVG and structural lint errors.
                report=render.run(self.path,out,preview=True)
                self.assertEqual(report["pages"],10)
                self.assertTrue(report["content_conservation"]["ok"])
                self.assertEqual(len(report["content_conservation"]["pages"]),10)
                resolved=json.loads((out/"resolved-layout.json").read_bytes())["themes"][key]
                self.assertEqual([p["layout"] for p in resolved],expected)
                self.assertEqual(resolved[7]["images"],2)
                check=Contrast()
                check.feed((out/"index.html").read_text("utf8"))
                self.assertEqual({r[0] for r in check.rows},set(range(1,11)))
                for page,token in [(1,"430.0"),(2,"同比变化 -18.8%"),(3,"-6.4%"),(7,"合计"),(7,"-7")]:
                    self.assertTrue(any(n==page and text==token for n,_,_,_,text in check.rows),token)
                for n,tag,fg,bg,text in check.rows:
                    self.assertGreaterEqual(contrast_ratio(fg,bg),4.5,(expected[n-1],tag,fg,bg,text))

    def test_public_pptx(self):
        for key in ["demo",*NAMES]:
            path=ROOT/("docs/demo.pptx" if key=="demo" else f"docs/showcase/{key}.pptx")
            with self.subTest(theme=key),ZipFile(path) as z:
                self.assertIsNone(z.testzip())
                self.assertIn(b"otto-slide:text-grouping=auto",z.read("docProps/app.xml"))
                slides=[n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml",n)]
                charts=[n for n in z.namelist() if re.fullmatch(r"ppt/charts/chart\d+\.xml",n)]
                self.assertEqual((len(slides),len(charts)),(3,1) if key=="demo" else (12,3))
                self.assertTrue(any(b"<p:grpSp>" in z.read(n) for n in slides))
                for chart in charts:
                    self.assertFalse(ET.fromstring(z.read(chart)).findall(".//{*}valAx/{*}scaling/{*}max"))
                if key=="light-trails":
                    self.assertLess(path.stat().st_size,21_000_000)
