"""Customer-service regression, local draft recovery and portable upgrades."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from _brief import ACTION, split_line
from _quick_charts import simple_chart
from _studio_projects import atomic_json, identify, project_file, recent, read_project
import _studio_release as release


class PilotTests(unittest.TestCase):
    def test_months_and_ids(self):
        rows = [["月份","满意度"],["8月","92.6%"],["9月","93.8%"],["10月","94.5%"],["11月","94.2%"]]
        self.assertEqual(simple_chart(rows), "trend")
        self.assertIsNone(simple_chart(rows[:2] + rows[3:] + rows[2:3]))
        self.assertIsNone(simple_chart([["月份","客户编号"], *rows[1:]]))
        self.assertIsNone(simple_chart(rows[:-1]+[["11月","94.2"]]))
        self.assertEqual(simple_chart([["月份","满意度"],["8 月","95%"],["9 月","90%"],["10 月","88%"]]), "trend")

    def test_deadlines_and_units(self):
        actions = ["12 月 5 日前由陈敏复核未处理工单", "12 月 12 日前由张宇提交培训计划。"]
        self.assertEqual(ACTION.split("，".join(actions)), actions)
        for atom in ["12 月 12 日前", "2026-12-05", "1,280 件", "94.2%"]:
            for width in range(12,32):
                s = "这份工作报告中的数据已经核实，确认"+atom+"需要复核下月的统计结果。"
                chunks = list(split_line(s,width))
                self.assertEqual("".join(chunks),s)
                self.assertTrue(any(atom in line for line in chunks),chunks)

    def test_stable_choices(self):
        base = dict(layout="prose", title="报告",lines=["正文"],fixes=[])
        pages = [deepcopy(base),deepcopy(base)]
        identify(pages,{})
        second = pages[1]["page_id"]
        self.assertNotEqual(pages[0]["page_id"],second)
        pages.insert(0,dict(base,title="年度"))
        identify(pages,{second:True})
        self.assertEqual([p["alternate"] for p in pages],[False,False,True])
        pages[2]["lines"]=["修改正文"]
        old_digest=pages[2]["content_digest"]
        identify(pages,{second:True})
        self.assertEqual(pages[2]["page_id"],second)
        self.assertNotEqual(pages[2]["content_digest"],old_digest)
        self.assertTrue(pages[2]["alternate"])
        pages[2]["layout"]="table"
        identify(pages,{second:True})
        self.assertFalse(pages[2]["alternate"])
        self.assertIn("结构变化",pages[2]["fixes"][-1])

    def test_local_projects(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            key = "draft-0123456789abcdef"
            dest = project_file(root,key)
            atomic_json(dest,{"content":"# 客服月报\n正文"})
            with self.assertRaises(TypeError):
                atomic_json(dest,{"bad": object()})
            self.assertEqual(recent(root)[0]["title"],"客服月报")
            self.assertIn("正文",read_project(root,key)["content"])
            for bad in ["..", "draft-../../demo", "20261201-120101-000aaa/.."]:
                with self.assertRaises(ValueError):
                    project_file(root,bad)

    def test_updates(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root/"test.zip"
            for name in release.BINARIES:
                (root/name).write_bytes(b"fixture")
            release.package(root,target)
            same=target.read_bytes()
            self.assertTrue(release.inspect_update(same)["identical"])
            with self.assertRaises(ValueError):
                release.inspect_update(same,stage_root=root)
            with patch.object(release,"VERSION","0.8.0"):
                release.package(root,target)
            raw = target.read_bytes()
            result=release.inspect_update(raw,stage_root=root)
            self.assertEqual((Path(result["folder"])/"OttoSlide.exe").read_bytes(),b"fixture")
            with self.assertRaises(ValueError):
                release.inspect_update(raw,stage_root=root)
            broken=BytesIO()
            with ZipFile(BytesIO(raw)) as z, ZipFile(broken,"w") as out:
                for name in z.namelist():
                    out.writestr(name,b"modified" if name.endswith(".exe") else z.read(name))
            for data in [broken.getvalue(),b"invalid"]:
                with self.assertRaises(ValueError):
                    release.inspect_update(data)
            with ZipFile(target,"a") as z:
                z.writestr("../another.txt","extra")
            with self.assertRaises(ValueError):
                release.inspect_update(target.read_bytes())
