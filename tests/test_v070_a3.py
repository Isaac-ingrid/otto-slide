"""Shared export contract and actual serialized round trips."""
from contextlib import nullcontext, redirect_stdout
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import _deck_project as dp
import _runtime_utils as ru
import deck_project
import quick_start
from test_editorial import MEMO
from test_first_run import TRAFFIC


def cli(module, *args):
    with redirect_stdout(io.StringIO()) as stdout:
        code = module.main([*map(str,args), "--json"])
    result = json.loads(stdout.getvalue())
    if code or not result.get("ok", True):
        raise AssertionError(result)
    return result


def read(result, key):
    return json.loads(Path(result["outputs"][key]).read_text("utf8"))


class ProjectExport(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.md = self.root / "outline.md"
        self.path = self.root / "deck.json"

    def test_copy_policy(self):
        self.md.write_text(MEMO, "utf8")
        for policy in ("strict", "condense", "editorial"):
            args = [] if policy == "strict" else ["--copy-policy",policy]
            result = cli(deck_project, "from-markdown", self.md, "--out", self.path, *args)
            self.assertEqual(result["copy_policy"],policy)
            doc = dp.load(self.path)
            self.assertEqual(doc["intent"]["copy_policy"],policy)
            self.assertEqual("会议室设在" in str(doc["pages"][1]["items"]),policy!="condense")
            preview = cli(deck_project,"preview",self.path,"--out-dir",self.root/policy)
            manifest = preview["content_conservation"]["pages"][1]["fields"]
            self.assertEqual(manifest.get("original_text")=="condensed",policy=="condense")
        quick = cli(quick_start,"--content",self.md,"--fresh","--full-text","--preview-only","--out-dir",self.root/"full")
        self.assertEqual(read(quick,"deck")["intent"]["copy_policy"],"strict")

    def test_warning_chain_and_static_delivery(self):
        self.md.write_text(TRAFFIC.replace("312","31%"),"utf8")
        init = cli(deck_project,"from-markdown",self.md,"--brief","第2页用折线图","--out",self.path)
        warnings = init["request_warnings"]
        self.assertTrue(warnings)
        doc = dp.load(self.path)
        self.assertEqual(doc["request_warnings"],warnings)
        self.assertEqual(dp.to_plan(doc)[0]["request_warnings"],warnings)
        with patch.object(quick_start,"quick_browser",side_effect=AssertionError("browser")):
            for mode,args in [("preview",[]),("export",["--no-browser"])]:
                result = cli(deck_project,mode,self.path,"--out-dir",self.root/mode,*args)
                self.assertTrue(set(warnings)<=set(result["warnings"]))
                self.assertEqual(read(result,"deck")["request_warnings"],warnings)
        layers=result["verification_layers"]
        self.assertEqual(layers["preview"]["status"],"degraded_static_only")
        self.assertEqual(layers["html_stage"]["status"],"degraded_static_only")
        self.assertEqual(layers["pptx_structure"]["status"],"passed")
        self.assertEqual(layers["pptx_structure"]["compile_mode"],"static-ooxml")
        self.assertEqual(layers["office_render"]["status"],"skipped")
        self.assertTrue(all(Path(v).is_file() for v in result["outputs"].values()))
        self.assertEqual(result["build"]["version"],"0.7.0")

    def test_browser_required(self):
        self.md.write_text(TRAFFIC,"utf8")
        dp.from_markdown(self.md,self.path)
        with patch.object(quick_start,"quick_browser",return_value=nullcontext()):
            with self.assertRaisesRegex(AssertionError,"浏览器校准"):
                cli(deck_project,"export",self.path,"--out-dir",self.root/"bad")
        self.assertFalse((self.root/"bad").exists())

    def roundtrip(self,*flags):
        first = cli(quick_start,"--demo","--out-dir",self.root/"first",*flags)
        second = cli(deck_project,"export",first["outputs"]["deck"],"--out-dir",self.root/"second",*flags)
        for key in ("copy_policy","delivery_mode","size_preset","request_warnings","warnings","native_charts",
                    "verified_values","diff","edit_sync_checklist","content_conservation","verification_layers"):
            self.assertEqual(first[key], second[key],key)
        self.assertEqual(first["copy_policy"],"condense")
        self.assertEqual(read(first,"deck"),read(second,"deck"))
        self.assertEqual(read(first,"resolved_layout")["pages"],read(second,"resolved_layout")["pages"])
        self.assertEqual(read(first,"plan")["pages"],read(second,"plan")["pages"])
        self.assertEqual([p["layout"] for p in read(first,"plan")["pages"]],["cover","trend","table"])
        return first

    def test_static_roundtrip(self):
        self.roundtrip("--no-browser")

    @unittest.skipUnless(ru.find_browser(), "requires a browser")
    def test_measured_roundtrip(self):
        result = self.roundtrip()
        self.assertEqual(result["verification_layers"]["html_stage"]["layout_measurement"],"passed")
