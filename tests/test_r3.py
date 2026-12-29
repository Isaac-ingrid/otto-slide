"""End-to-end regression gates for project revisions, proofreading and delivery."""
import base64
from copy import deepcopy
from importlib.util import find_spec
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import _deck_project as dp
import _project_edits as edits
import _project_render as render
import _runtime_utils as ru
from extract_pptx_lite import extract_pptx_package

MD="""# 交付复盘
## 进度
- 产品交付周期 12 天
- 交付包含系统安装
- 现场联调 3 天
## 变化
渠道	2025 Q3（万元）	2026 Q3（万元）	同比变化
直营	1080	1242	+15.0%
分销	2500	2030	-18.8%
线上	500	968	+93.6%
"""


class Revision(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.path=self.root/"deck.json"
        md=self.root/"outline.md"
        md.write_text(MD,"utf8")
        self.doc=dp.from_markdown(md,self.path)
        self.pid=self.doc["pages"][1]["id"]
        self.chart=self.doc["pages"][2]["id"]

    def test_split_merge_and_tighten(self):
        lines=self.doc["pages"][1]["items"]
        split=dp.edit_project(self.doc,"split",self.pid,at=1)
        self.assertEqual(len(split["pages"]),4)
        self.assertEqual(split["pages"][1]["items"]+split["pages"][2]["items"],lines)
        merged=dp.edit_project(split,"merge",self.pid)
        self.assertTrue(all(s in merged["pages"][1]["items"] for s in lines))
        short=dp.edit_project(self.doc,"tighten",self.pid)
        self.assertIn(lines[-1],short["pages"][1]["notes"])
        enriched=dp.edit_project(short,"enrich",self.pid)
        self.assertEqual(enriched["pages"][1]["layout"],"columns")
        self.assertEqual(enriched["pages"][2],self.doc["pages"][2])
        self.assertEqual(len(self.doc["pages"]),3)

    def test_diff_lock_and_focus(self):
        locked=dp.edit_project(self.doc,"lock-others",self.pid)
        with self.assertRaisesRegex(ValueError,"解锁"):
            dp.edit_project(locked,"chart-to-table",self.chart)
        new=dp.edit_project(locked,"emphasize-metric",self.pid,metric="12 天")
        diff=dp.diff_projects(locked,new)
        self.assertEqual(diff["unchanged"],2)
        self.assertEqual(diff["pages"][1]["changes"],["layout"])
        self.assertTrue(diff["pages"][2]["locked_preserved"])
        with self.assertRaises(ValueError):
            dp.edit_project(new,"emphasize-metric",self.pid,metric="123%")
        self.assertFalse(dp.edit_project(locked,"unlock",self.chart)["pages"][2]["locked"])

    def test_dataset_roundtrip(self):
        table=dp.edit_project(self.doc,"chart-to-table",self.chart)
        self.assertEqual(table["pages"][2]["layout"],"table")
        new=dp.edit_project(table,"table-to-chart",self.chart)
        self.assertEqual(new["assets"]["datasets"],self.doc["assets"]["datasets"])
        self.assertEqual(new["pages"][2]["layout"],"comparison")

    @unittest.skipUnless(find_spec("PIL"),"image support")
    def test_replace_image_copy_on_write(self):
        doc=deepcopy(self.doc)
        asset=dp.replacement_asset(self.root,ROOT/"assets/previews/bowls.png")
        doc["assets"]["images"]["photo"]=asset
        for pid in ("left","right"):
            doc["pages"].append(dict(id=pid,headline="配图",image_ref="photo",layout="photo",items=["图注"],locked=pid=="right"))
        old=dp.validate(doc)
        repl=dp.replacement_asset(self.root,ROOT/"assets/previews/desk.png")
        updated=dp.edit_project(old,"replace-image","left",asset=repl)
        self.assertEqual(updated["pages"][-1],old["pages"][-1])
        self.assertEqual(updated["pages"][-2]["items"],["图注"])
        self.assertNotEqual(updated["pages"][-2]["content_digest"],old["pages"][-2]["content_digest"])

    def test_conflict_bound_and_reordered_fields(self):
        pid=self.pid
        p=self.doc["pages"][1]
        token=next(k for k in edits.fields(p) if k.startswith("items."))
        change=dict(page_id=pid,field=token,before=p["items"][0],after="新进度")
        p["items"].reverse()
        self.doc["pages"].reverse()
        updated=dp.apply_proofread(self.doc,{"changes":[change]})
        self.assertEqual(updated["pages"][1]["items"][-1],"新进度")
        self.assertEqual(updated["pages"][0],self.doc["pages"][0])
        with self.assertRaises(ValueError):
            dp.apply_proofread(updated,[change])
        with self.assertRaisesRegex(ValueError,"数据源"):
            dp.apply_proofread(self.doc,[change,dict(change,page_id=self.chart,field="chart.values")])
        self.assertNotIn("新进度",p["items"])
        with self.assertRaisesRegex(ValueError,"锁定"):
            dp.apply_proofread(dp.edit_project(self.doc,"lock",pid),[change])


    def test_pptx_manifest(self):
        # Build a self-contained synthetic PPTX fixture (with chart cache, notes, SmartArt,
        # macro, external media, master animation, grouped shapes, and unsupported SVG image)
        # so the test never depends on untracked showcase files.
        source=self.root/"synthetic_legacy.pptx"
        with ZipFile(source,"w") as z:
            z.writestr("[Content_Types].xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>'
                '<Override PartName="/ppt/slides/slide1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
                '</Types>')
            z.writestr("_rels/.rels",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
                '</Relationships>')
            z.writestr("ppt/presentation.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<p:presentation xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<p:sldIdLst><p:sldId id="256" r:id="rId1"/></p:sldIdLst>'
                '<p:sldSz cx="12192000" cy="6858000"/>'
                '</p:presentation>')
            z.writestr("ppt/_rels/presentation.xml.rels",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide1.xml"/>'
                '</Relationships>')
            z.writestr("ppt/vbaProject.bin",b"FAKEVBA")
            z.writestr("ppt/slideMasters/slideMaster1.xml",
                '<p:sldMaster xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:timing/></p:sldMaster>')
            z.writestr("ppt/slides/slide1.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
                'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
                'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart">'
                '<p:cSld><p:spTree>'
                '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
                '<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title"/><p:cNvSpPr/><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr>'
                '<p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="1000000" cy="500000"/></a:xfrm></p:spPr>'
                '<p:txBody><a:bodyPr/><a:p><a:r><a:t>季度经营复盘</a:t></a:r></a:p></p:txBody></p:sp>'
                '<p:grpSp><p:nvGrpSpPr><p:cNvPr id="3" name="Grp"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
                '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="1000" cy="1000"/><a:chOff x="0" y="0"/><a:chExt cx="1000" cy="1000"/></a:xfrm></p:grpSpPr>'
                '<p:sp><p:nvSpPr><p:cNvPr id="4" name="Body"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
                '<p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="500" cy="500"/></a:xfrm></p:spPr>'
                '<p:txBody><a:bodyPr/><a:p><a:r><a:t>核心指标说明</a:t></a:r></a:p></p:txBody></p:sp></p:grpSp>'
                '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="5" name="Chart"/><p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>'
                '<p:xfrm><a:off x="0" y="0"/><a:ext cx="1000" cy="1000"/></p:xfrm>'
                '<a:graphic><a:graphicData><c:chart r:id="rIdChart"/></a:graphicData></a:graphic></p:graphicFrame>'
                '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="7" name="SmartArt"/><p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>'
                '<p:xfrm><a:off x="0" y="0"/><a:ext cx="1000" cy="1000"/></p:xfrm>'
                '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/diagram"/></a:graphic></p:graphicFrame>'
                '<p:pic><p:nvPicPr><p:cNvPr id="6" name="Svg"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
                '<p:blipFill><a:blip r:embed="rIdImg"/></p:blipFill>'
                '<p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="500" cy="500"/></a:xfrm></p:spPr></p:pic>'
                '</p:spTree></p:cSld></p:sld>')
            z.writestr("ppt/slides/_rels/slide1.xml.rels",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rIdChart" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart" Target="../charts/chart1.xml"/>'
                '<Relationship Id="rIdNotes" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide1.xml"/>'
                '<Relationship Id="rIdDiag" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/diagramData" Target="../diagrams/data1.xml"/>'
                '<Relationship Id="rIdExt" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/video" Target="https://example.invalid/v.mp4" TargetMode="External"/>'
                '<Relationship Id="rIdImg" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/vector.svg"/>'
                '</Relationships>')
            z.writestr("ppt/charts/chart1.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart">'
                '<c:chart><c:plotArea><c:barChart><c:ser>'
                '<c:tx><c:strRef><c:strCache><c:pt idx="0"><c:v>营收</c:v></c:pt></c:strCache></c:strRef></c:tx>'
                '<c:cat><c:strRef><c:strCache><c:pt idx="0"><c:v>Q1</c:v></c:pt><c:pt idx="1"><c:v>Q2</c:v></c:pt></c:strCache></c:strRef></c:cat>'
                '<c:val><c:numRef><c:numCache><c:formatCode>#,##0</c:formatCode>'
                '<c:pt idx="0"><c:v>100</c:v></c:pt><c:pt idx="1"><c:v>120</c:v></c:pt></c:numCache></c:numRef></c:val>'
                '</c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>')
            z.writestr("ppt/notesSlides/notesSlide1.xml",
                '<p:notes xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
                '<p:cSld><p:spTree><p:sp><p:nvSpPr><p:cNvPr id="2" name="Notes"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr/>'
                '<p:txBody><a:bodyPr/><a:p><a:r><a:t>内部备注</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:notes>')
            z.writestr("ppt/media/vector.svg",b"<svg xmlns='http://www.w3.org/2000/svg'/>")
        result=extract_pptx_package(source)
        rows=result["conservation_manifest"]
        self.assertEqual(len(rows),1)
        self.assertTrue(all({"preserved","converted","not_recovered","needs_review"}<=r.keys() for r in rows))
        self.assertIn("chart_caches",rows[0]["converted"])
        for hazard in ("macros","SmartArt","external_media","master_animations"):
            self.assertIn(hazard,rows[0]["not_recovered"])
        self.assertTrue(any("组合形状" in s for s in rows[0]["needs_review"]))
        self.assertEqual(result["slides"][0]["images"][0]["ext"],"svg")

    @unittest.skipUnless(ru.find_browser(),"local browser")
    def test_live_patch_and_reader(self):
        import _cdp_dom
        out=self.root/"preview"
        render.run(self.path,out,preview=True)
        with _cdp_dom.CdpBrowserSession(1080,650,offline=True) as c:
            c.goto_slide((out/"index.html").as_uri(),2)
            patch=c.evaluate_json("""(()=>{
              document.body.classList.remove('capture-mode');
              deckApi.toggleEditMode(true);
              const el=document.querySelector('.slide.is-active [data-field-id="headline"]');
              if(!el.isContentEditable)return null;
              el.textContent='验收进度';
              return deckApi.proofreadPatch()
            })()""")
            self.assertEqual(dp.apply_proofread(self.doc,patch)["pages"][1]["headline"],"验收进度")
            c.goto_slide((out/"index.html").as_uri(),3)
            state=c.evaluate_json("""(()=>{
              document.body.classList.remove('capture-mode');
              deckApi.toggleEditMode(true);
              const bound=[...document.querySelectorAll('.slide.is-active [data-data-bound]')];
              const writable=bound.some(el=>el.isContentEditable);
              deckApi.toggleEditMode(false);
              document.dispatchEvent(new KeyboardEvent('keydown',{key:'?'}));
              const help=document.getElementById('deck-help').open;
              document.getElementById('deck-read-open').click();
              return [bound.length, writable, help,
                      document.querySelector('#deck-reader article').innerText.includes('-18.8%')]
            })()""")
            self.assertGreater(state[0],0)
            self.assertEqual(state[1:],[False,True,True])

    @unittest.skipUnless(ru.find_browser(),"local browser")
    def test_groups_auto_animation_and_packages(self):
        doc=dp.edit_project(self.doc,"emphasize-metric",self.pid)
        doc["pages"][1]["notes"]="内部批注"
        dp.atomic_json(self.path,doc)
        folder=self.root/"delivered"
        result=render.run(self.path,folder,preview=False)
        self.assertTrue(result["checks"][0]["text_parity"]["ok"])
        with ZipFile(folder/"slides.pptx") as z:
            self.assertIn(b"text-grouping=auto",z.read("docProps/app.xml"))
            page=ET.fromstring(z.read("ppt/slides/slide2.xml"))
            groups=[g.get("name") for g in page.findall(".//{*}grpSp/{*}nvGrpSpPr/{*}cNvPr")]
            self.assertIn("核心指标组",groups)
            ids=[e.get("id") for e in page.findall(".//{*}cNvPr")]
            self.assertEqual(len(ids),len(set(ids)))
            grouped_child_ids={n.get("id") for g in page.findall(".//{*}grpSp") for ch in g
                               if ch.tag.split("}")[-1] not in ("nvGrpSpPr","grpSpPr")
                               for n in ch.findall(".//{*}cNvPr")}
            spids={e.get("spid") for e in page.iter() if e.get("spid")}
            self.assertTrue(spids <= set(ids))
            self.assertEqual(grouped_child_ids & spids, set())
        if result["checks"][0]["native_charts"]:
            self.assertIn("同比徽章",(folder/"审稿记录.txt").read_text("utf-8-sig"))
        saved=dp.load(folder/"deck.json")
        self.assertEqual(saved["pages"][1]["notes"],"内部批注")

