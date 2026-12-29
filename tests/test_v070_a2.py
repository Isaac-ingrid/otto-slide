"""Semantic copy, import conflicts and transitive rendering dependencies."""
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path
import sys
import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import _deck_project as dp
import _project_render as render
import quick_start
from test_r2 import WIDE, as_text, document, outline, preview


class SemanticCopy(unittest.TestCase):
    def test_evidence(self):
        doc = document(
            dict(layout="thesis_evidence", evidence=dict(value="31 ms"), items=["复测三轮", "排除缓存"],
                 notes="内部复盘", explanation="仅含请求", action="继续跟踪", source="日志", scope="华北", conditions="离线"),
            dict(layout="thesis_evidence", dataset_ref="d", body="保留原表解读"),
            dict(layout="thesis_evidence", dataset_ref="d", chart=dict(kind="trend"), items=["图表解读"]),
            rows=[["月份","人数"],["1月","9"],["2月","11"],["3月","12"]])
        html, result = preview(doc)
        for token in ("复测三轮", "排除缓存", "保留原表解读", "图表解读"):
            self.assertIn(token, html)
        manifest = result["content_conservation"]
        self.assertEqual(manifest["unrendered"], [])
        self.assertEqual(manifest["pages"][0]["fields"]["items[1]"], "rendered")
        self.assertEqual(manifest["pages"][0]["fields"]["notes"], "notes")

    def test_relation_supplements(self):
        cases = [
            dict(layout="before_after", before="现状", after="目标", delta="减少三次"),
            dict(layout="tradeoff", dimensions=["成本"], options=[dict(name=n, dimensions=[v]) for n,v in zip("甲乙","高低")]),
            dict(layout="photo_compare", captions=["原图", "新图"]),
            dict(layout="process", steps=["登记", "结束"]),
            dict(layout="timeline", milestones=[dict(date="Q1",title="调研"),dict(date="Q2",title="推广")]),
            dict(layout="causality", chain=["成因", "传导", "结果"])]
        for i, page in enumerate(cases):
            page["body" if i % 2 else "items"] = [f"额外说明{i}"]
        html, result = preview(document(*cases))
        for i in range(len(cases)):
            self.assertIn(f"额外说明{i}", html)
        self.assertTrue(result["content_conservation"]["ok"])

    def test_missing_copy_blocks_even_with_proof_attribute_or_notes(self):
        doc = document(dict(layout="rows", items=["不能漏掉"], notes="不能漏掉"))
        original = quick_start.slide
        def broken(*args):
            spec = original(*args)
            spec["html"] = spec["html"].replace(">不能漏掉<", ">被删<")
            return spec
        with patch.object(quick_start, "slide", broken), self.assertRaisesRegex(ValueError, r"page_id=p0.*items\[0\]"):
            preview(doc)

    def test_foreign_fields_cannot_pass_as_footer_copy(self):
        doc = document(dict(layout="cover"), dict(layout="focus", action="验证"))
        with self.assertRaises(dp.ProjectError) as err:
            preview(doc)
        self.assertEqual(err.exception.content_conservation["unrendered"],[dict(page_id="p1",field="action")])

    def test_summary_and_manual_review(self):
        old = outline(as_text(WIDE))
        for legacy in (False, True):
            doc = deepcopy(old)
            if legacy:
                doc["pages"][1].pop("auto_summary")
            rows = next(iter(doc["assets"]["datasets"].values()))["rows"]
            rows.pop()
            updated = dp.validate(doc)
            self.assertIn("51 条", updated["pages"][1]["headline"])
            self.assertEqual(updated["pages"][1]["evidence"]["records"], 51)
            html, result = preview(updated)
            self.assertIn("51 条", html)
            self.assertNotIn("52 条", html)
            self.assertEqual(result["content_conservation"]["pages"][2]["fields"]["headline"], "appendix")
            diff = dp.diff_projects(old, updated)
            self.assertEqual(len(diff["derived_affected_pages"]), len(old["pages"])-1)
        doc["pages"][1]["headline"] = "作者复查 52 条异常"
        html, result = preview(doc)
        self.assertIn("作者复查 52 条异常", html)
        self.assertIn("旧计数", str(result["warnings"]))
        self.assertEqual(result["edit_sync_checklist"][0]["page_id"], doc["pages"][1]["id"])


class Revisions(unittest.TestCase):
    source = "# 复盘\n## 报价\n- 金额 88 元\n- 数量 3 件\n## 明细\n|区域|金额|\n|华北|38|\n|华南|50|"

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.md = self.root / "in.md"
        self.path = self.root / "deck.json"
        self.md.write_text(self.source, "utf8")
        self.doc = dp.from_markdown(self.md, self.path)

    def test_reimport_locked(self):
        for p in self.doc["pages"]:
            p["locked"] = True
        dp.atomic_json(self.path, self.doc)
        dp.from_markdown(self.md, self.path, existing=self.path)
        original = self.path.read_bytes()
        for source, field in [(self.source.replace("88","89"),"items"), (self.source.replace("38","39"),"dataset"),
                              (self.source.split("## 明细")[0],"deleted"), (self.source.replace("报价","新报价"),"headline"),
                              (self.source.replace("- 金额 88 元\n- 数量 3 件","金额 88 元"),"layout")]:
            self.md.write_text(source, "utf8")
            with self.assertRaises(dp.LockedConflict) as err:
                dp.from_markdown(self.md, self.path, existing=self.path)
            self.assertIn(field, err.exception.locked_conflicts[0]["fields"])
            self.assertEqual(original, self.path.read_bytes())

    def test_metadata_retained(self):
        meta = dict(notes="讲者提示", source_refs=["附件"], protected_terms=["金额"], layout_override="rows", alternate=True)
        self.doc["pages"][1].update(meta)
        dp.atomic_json(self.path, self.doc)
        self.md.write_text(self.source.replace("88", "89"), "utf8")
        saved = dp.from_markdown(self.md, self.path, existing=self.path)
        self.assertEqual({k:saved["pages"][1][k] for k in meta}, meta)
        # When an unlocked page changes structural layout, stale alternate toggle resets cleanly.
        from _project_store import identify
        sample = [dict(layout="prose", title="报告", lines=["正文"], fixes=[])]
        identify(sample, {})
        pid = sample[0]["page_id"]
        identify(sample, {pid: True})
        self.assertTrue(sample[0]["alternate"])
        sample[0]["layout"] = "table"
        identify(sample, {pid: True})
        self.assertFalse(sample[0]["alternate"])
        self.assertIn("结构变化", sample[0]["fixes"][-1])

    @unittest.skipUnless(find_spec("PIL"), "requires image support")
    def test_photo_reimport(self):
        for name in ("desk", "bowls"):
            (self.root / f"{name}.png").write_bytes((ROOT / f"assets/previews/{name}.png").read_bytes())
        self.md.write_text("# 本地\n## 配图\n![原图](desk.png)", "utf8")
        doc = dp.from_markdown(self.md,self.path)
        doc["pages"][1]["locked"] = True
        dp.atomic_json(self.path,doc)
        self.md.write_text("# 本地\n## 配图\n![新图](bowls.png)", "utf8")
        with self.assertRaisesRegex(dp.LockedConflict, "image"):
            dp.from_markdown(self.md,self.path,existing=self.path)

    def test_photo_and_deck_dependencies(self):
        doc = document(dict(layout="cover"), dict(layout="photo", image_ref="a", items=["图注"]),
                       dict(layout="photo", image_ref="b"))
        doc["assets"]["images"] = {k:dict(path=k+".png") for k in ("a","b")}
        new = dp.edit_project(doc,"replace-image","p1",asset=dict(path="new.png"))
        delta = dp.diff_projects(doc,new)
        self.assertEqual(delta["derived_affected_pages"], [dict(page_id="p0",render_dependencies=["lead_photo"])])
        new["pages"].pop()
        new["title"] = "修订版"
        new["theme"]["key"] = "swiss"
        delta = dp.diff_projects(doc,new)
        self.assertTrue({"page_count","title","theme","lead_photo"} <= delta["deck_changes"].keys())
        doc["pages"][0]["locked"] = True
        with self.assertRaisesRegex(dp.LockedConflict, "lead_photo"):
            dp.can_replace_image(dp.validate(doc),"p1")
        with self.assertRaisesRegex(dp.LockedConflict, "lead_photo"):
            dp.edit_project(doc,"replace-image","p1",asset=dict(path="new.png"))
