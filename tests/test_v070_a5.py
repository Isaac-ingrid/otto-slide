"""Recursively inspect both packages, including the embedded workbook."""
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile, is_zipfile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import _deck_project as dp
from _delivery_pack import audit_share_zip
from _first_run import DEMO, DEMO_BRIEF
from test_editorial import MEMO
from test_v070_a4 import cli, _make_rgb_png


def scan(test,blob):
    test.assertNotIn(b"SECRET_",blob)
    if is_zipfile(BytesIO(blob)):
        with ZipFile(BytesIO(blob)) as z:
            test.assertIsNone(z.testzip())
            for name in z.namelist():
                test.assertNotIn("SECRET_",name)
                scan(test,z.read(name))


class Delivery(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.path=self.root/"deck.json"
        self.out=self.root/"out"

    def test_share_and_reopen(self):
        source=self.root/"memo.md"
        source.write_text(MEMO,"utf8")
        doc=dp.from_markdown(source,self.path,copy_policy="condense")
        # Inject after extraction. Uppercase identifiers are deliberately protected by the ranker.
        page=doc["pages"][1]
        self.assertIn("condensed_source",page)
        page["notes"]=page["notes"].replace("会议室设在","SECRET_CONDENSE_X会议室设在")
        page["condensed_source"]=dp.digest(page["notes"].strip())
        self.assertIn("SECRET_CONDENSE_X",doc["pages"][1]["notes"])
        self.assertNotIn("SECRET_CONDENSE_X",str(doc["pages"][1]["items"]))
        doc["pages"][0]["notes"]='SECRET_NOTE_X "私密"\n<标题> & 说明'
        media=self.root/"media"
        media.mkdir()
        (media/"draft.png").write_bytes(_make_rgb_png()+b"SECRET_DRAFT_X")
        doc["assets"]["images"]["unused"]=dict(path="media/draft.png")
        dp.atomic_json(self.path,doc)
        first=cli("export",self.path,"--out-dir",self.out,"--no-browser","--pack")
        self.assertTrue(first["privacy_audit"]["ok"])
        scan(self,Path(first["outputs"]["share_zip"]).read_bytes())
        html=self.out/"index.html"
        text=html.read_text("utf8").replace('data-field-before="','data-field-before="SECRET_PROOF_X',1)
        self.assertIn("SECRET_PROOF_X",text)
        html.write_text(text.replace("</body>",'<aside class="notes"><b>SECRET_NOTE_ASIDE</b></aside></body>'),"utf8")
        (self.out/"审稿记录.txt").write_text("SECRET_REVIEW_X","utf8")
        pptx=self.out/"slides.pptx"
        with ZipFile(pptx) as z:
            parts={n:z.read(n) for n in z.namelist()}
        parts["ppt/comments/comment1.xml"]=b"<comment>SECRET_COMMENT_X</comment>"
        parts["docProps/core.xml"]=b"<properties>SECRET_CORE_X</properties>"
        with ZipFile(pptx,"w") as z:
            for name,raw in parts.items():
                z.writestr(name,raw)
        packed=cli("pack",self.path,"--from-dir",self.out,"--out-dir",self.root/"packed")
        share=Path(packed["outputs"]["share_zip"])
        self.assertTrue(audit_share_zip(share)["ok"])
        scan(self,share.read_bytes())
        with ZipFile(share) as z:
            html=z.read("index.html")
            for token in (b"data-field-",b"data-notes",b"data-page-id",b"data-project-id",b"data-proof-",
                          b"deck-edit-btn",b"deck-notes-btn",b"deck-proofbar",b"countEditedNodes",b"buildExportedHtml"):
                self.assertNotIn(token,html)
        extracted=self.root/"unpacked"
        with ZipFile(packed["outputs"]["project_zip"]) as z:
            z.extractall(extracted)
            self.assertIn(b"SECRET_PROOF_X",z.read("index.html"))
            self.assertIn(b"SECRET_REVIEW_X",z.read("审稿记录.txt"))
            self.assertIn(b"SECRET_DRAFT_X",z.read("media/draft.png"))
        project=extracted/"deck.json"
        cli("validate",project)
        self.assertIn("SECRET_NOTE_X",project.read_text("utf8"))
        dp.patch_page(project,"p-0001",dict(headline="复核后的会议纪要"))
        cli("export",project,"--out-dir",self.root/"reopened","--no-browser")
        with ZipFile(share,"a") as z:
            z.writestr("media/unused.png",b"unreferenced")
        with self.assertRaises(ValueError):
            audit_share_zip(share)

    def test_compare_preserves_workbooks(self):
        dp.from_markdown(DEMO,self.path,DEMO_BRIEF)
        result=cli("export",self.path,"--out-dir",self.out,"--compare","--pack","--no-browser")
        shares=result["outputs"]["share_zips"]
        self.assertEqual(len(shares),3)
        for theme,path in shares.items():
            with ZipFile(path) as z, ZipFile(BytesIO(z.read("slides.pptx"))) as clean, \
                    ZipFile(self.out/theme/"slides.pptx") as original:
                self.assertIsNone(clean.testzip())
                for part in original.namelist():
                    if part.startswith(("ppt/embeddings/","ppt/charts/","ppt/slides/slide")):
                        self.assertEqual(clean.read(part),original.read(part))
            self.assertTrue(audit_share_zip(path)["ok"])
