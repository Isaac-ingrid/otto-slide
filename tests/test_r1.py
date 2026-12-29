"""R1 shared project, stable identity and preview/export boundary tests."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
import unittest
from unittest.mock import patch
import urllib.request
from urllib.error import HTTPError

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import _deck_project as dp
import _project_render as render
import deck_project
import quick_start

MONTH="""客户服务中心 11 月运营月报
一、核心结论
本月收到工单 1,280 件，环比增长 6.7%。首次响应的中位时长从 18 分钟缩短至 12 分钟。客户满意度达到 94.2%，仍低于 95% 的目标。样本仅包含主动回访客户，不含未接通电话。
二、各渠道处理进度
渠道	收到工单	已处理	待处理
在线客服	680	652	28
电话	420	405	15
邮件	180	171	9
三、近四个月的客户满意度
月份	满意度
8月	92.6%
9月	93.8%
10月	94.5%
11月	94.2%
四、下月行动
12 月 5 日前由陈敏复核未处理工单，12 月 12 日前由张宇提交培训计划。
若回访样本少于 200 份，暂缓发布当月排名。"""


class Projects(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.md=self.root/"月报.md"
        self.md.write_text(MONTH,"utf8")
        self.path=self.root/"deck.json"
        self.assertEqual(self.cli("from-markdown",self.md,"--out",self.path)["pages"],5)
        self.doc=dp.load(self.path)
        self.fourth=self.doc["pages"][3]

    def cli(self,*args,ok=True):
        with redirect_stdout(io.StringIO()) as result:
            code=deck_project.main([*map(str,args),"--json"])
        out=json.loads(result.getvalue())
        self.assertEqual(code,0 if ok else 1,out)
        return out

    def test_precise_validation(self):
        self.cli("validate",self.path)
        for key,bad in (("dataset_ref","unknown"),("headline",12),("locked","false"),("layout","never")):
            doc=deepcopy(self.doc)
            doc["pages"][3][key]=bad
            dp.atomic_json(self.path,doc)
            result=self.cli("validate",self.path,ok=False)
            self.assertEqual(result["page_id"],self.fourth["id"])
            self.assertEqual(result["field"],"pages[3]."+key)
        self.assertNotIn("items",self.fourth)

    def test_patch_only_target_and_lock(self):
        path=self.root/"patch.json"
        dp.atomic_json(path,dict(alternate=True,locked=True))
        with patch.object(dp,"content_digest",wraps=dp.content_digest) as hashed:
            self.cli("patch",self.path,"--page",self.fourth["id"],"--patch-file",path)
            self.assertEqual(hashed.call_count,1)
        raw=json.loads(self.path.read_text("utf8"))
        self.assertEqual(raw["pages"][3]["content_digest"],self.fourth["content_digest"])
        self.assertEqual(raw["pages"][:3]+raw["pages"][4:],self.doc["pages"][:3]+self.doc["pages"][4:])
        with self.assertRaisesRegex(ValueError,"解锁"):
            dp.patch_page(self.path,self.fourth["id"],dict(headline="修订"))
        dp.patch_page(self.path,self.fourth["id"],dict(headline="修订",locked=False))
        self.assertNotEqual(dp.load(self.path)["pages"][3]["content_digest"],self.fourth["content_digest"])

    def test_pilot_title_and_value_keep_choice(self):
        dp.patch_page(self.path,self.fourth["id"],dict(alternate=True))
        for old,new in [("客户满意度","客户满意度趋势"),("94.5%","94.1%")]:
            self.md.write_text(MONTH.replace(old,new,1) if old.startswith("94") else
                               MONTH.replace("近四个月的"+old,"近四个月的"+new),"utf8")
            dest=self.root/"edited.json"
            self.cli("from-markdown",self.md,"--existing",self.path,"--out",dest)
            doc=dp.load(dest)
            self.assertEqual(doc["project_id"],self.doc["project_id"])
            for i,(a,b) in enumerate(zip(self.doc["pages"],doc["pages"],strict=True)):
                self.assertEqual(a["id"],b["id"])
                self.assertEqual(a["content_digest"]!=b["content_digest"],i==3)
            self.assertTrue(doc["pages"][3]["alternate"])


    def test_dual_entry_same_pages_and_zero_browser(self):
        dp.patch_page(self.path,self.fourth["id"],dict(alternate=True))
        with patch("quick_start.quick_browser",side_effect=AssertionError("browser")), \
                patch("quick_start.compile_html_to_pptx",side_effect=AssertionError("PPTX")):
            out=self.root/"cli"
            other=self.root/"quick-preview"
            self.cli("preview",self.path,"--out-dir",out)
            with redirect_stdout(io.StringIO()):
                quick_start.main(["--project",str(self.path),"--out-dir",str(other),"--preview-only"])
            self.assertEqual(json.loads((out/"plan.json").read_text("utf8"))["pages"],
                             json.loads((other/"plan.json").read_text("utf8"))["pages"])
            for folder in (out,other):
                self.assertFalse((folder/"slides.pptx").exists())
                snap=render.snapshot(folder/"resolved-layout.json")
                self.assertTrue(snap["pages"][3]["alternate"])
                self.assertTrue(snap["pages"][3]["geometry"])
                self.assertFalse(snap["environment"]["measured"])
            self.assertEqual((out/"index.html").read_bytes(),(other/"index.html").read_bytes())

    def test_compare_and_quick_project(self):
        dest=self.root/"quick"
        with redirect_stdout(io.StringIO()):
            quick_start.main(["--project",str(self.path),"--out-dir",str(dest),"--preview-only","--compare"])
        self.assertTrue((dest/"compare.html").is_file())
        self.assertNotIn("slides.pptx",(dest/"compare.html").read_text("utf8"))
        self.assertEqual(len(list(dest.glob("*/index.html"))),3)
        self.assertFalse(list(dest.rglob("*.pptx")))

    def test_semantic_fragment_and_safety(self):
        self.doc["pages"]=[dict(id="free",role="custom",headline="定制",
            html_fragment='<h2 style="position:absolute;top:130px;left:140px">定制</h2>')]
        dp.atomic_json(self.path,self.doc)
        self.cli("preview",self.path,"--out-dir",self.root/"fragment")
        self.assertIn(">定制</h2>",(self.root/"fragment/index.html").read_text("utf8"))
        with self.assertRaisesRegex(ValueError,"html_fragment"):
            dp.patch_page(self.path,"free",dict(html_fragment="<script>alert(1)</script>"))

    def test_speaker_notes_do_not_change_prose(self):
        self.doc["pages"]=[dict(id="summary",role="prose",headline="结论",
                                body="用户活跃度上升。",notes="内部备注，12 月 5 日由林岚确认，暂缓发布。")]
        page=dp.to_plan(self.doc)[0]["pages"][0]
        self.assertEqual(page["runs"],["用户活跃度上升。"])
        self.assertIn("内部备注",page["source"])

    def test_diff_content_geometry_and_missing_photo(self):
        self.cli("preview",self.path,"--out-dir",self.root/"preview")
        before=render.snapshot(self.root/"preview/resolved-layout.json")
        after=deepcopy(before)
        key=next(iter(after["themes"]))
        page=after["themes"][key][3]
        page["geometry"][0]["x"]+=1
        self.assertEqual(render.compare_layout(before,after),[])
        page["line_counts"][0]+=1
        page["content_digest"]="different"
        self.assertEqual({m["type"] for m in render.compare_layout(before,after)},{"reflow","content_changed"})
        before["themes"][key][3]["image_refs"]=["hero"]
        with self.assertRaisesRegex(ValueError,"第 4 页.*主图"):
            render.compare_layout(before,after)

    def test_missing_asset_stops_before_browser_or_publication(self):
        doc=self.doc
        doc["assets"]["images"]["hero"]={"path":"hero.png"}
        doc["pages"]=[{"id":"visual","headline":"主图","layout":"photo","image_ref":"hero"}]
        dp.atomic_json(self.path,doc)
        with patch.object(quick_start,"quick_browser",side_effect=AssertionError("no browser")):
            failed=self.cli("export",self.path,"--out-dir",self.root/"bad",ok=False)
        self.assertEqual(failed["field"],"assets.images.hero.path")
        self.assertFalse((self.root/"bad").exists())

    def test_native_required_never_silently_downgrades(self):
        self.fourth["chart"]["require_native"]=True
        plan,media=dp.to_plan(self.doc)
        def mock_build(folder,key,work,brand,**kwargs):
            kwargs["records"].extend(render.capture(key,work["pages"],[{"html":""}]*5,[]))
            return dict(theme=key,mode="dom-cdp",native_charts=0,warnings=[])
        with patch.object(quick_start,"quick_browser"),patch("verify_deck.verify_deliverables",
                return_value=dict(verification_ok=True,pptx_text_parity={})):
            with self.assertRaisesRegex(ValueError,"第 4 页要求原生图表"):
                render.render(self.root,plan,self.doc,media,build=mock_build)

