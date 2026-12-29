"""R0 end-to-end boundaries. Browser and Office dependencies remain optional."""
import base64
from contextlib import nullcontext, redirect_stdout
import io
import json
import re
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import _brief
import _cdp_dom as cdp
import _personal
from _pptx_copy_gate import check_copy
import doctor
from extract_pptx_lite import _chart_labels
import quick_start as quick


def _prepare(content, *, auto_charts=True):
    plan = _brief.route("", content)
    plan["auto_charts"] = auto_charts
    plan["pages"], plan["scaffold"] = _brief.paginate("", content, plan)
    return plan


class Runtime(unittest.TestCase):
    def test_taskkill_timeout_still_kills_and_waits(self):
        session = cdp.CdpBrowserSession(800, 600)
        session.ws = ws = Mock()
        session._proc = proc = Mock(pid=321)
        timeout = subprocess.TimeoutExpired("taskkill", 2)
        proc.wait.side_effect = [timeout, 1]
        start = time.monotonic()
        with patch.object(cdp.ru, "is_windows", return_value=True), \
                patch.object(cdp.subprocess, "run", side_effect=timeout) as run:
            session._cleanup()
        self.assertLess(time.monotonic()-start, 1)
        ws.call.assert_called_once_with("Browser.close", timeout=1.0)
        self.assertIn("taskkill", run.call_args.args[0])
        proc.kill.assert_called_once()
        self.assertEqual(proc.wait.call_count, 2)
        self.assertTrue(all(c.kwargs["timeout"] <= 2 for c in proc.wait.call_args_list))
        proc.stderr.close.assert_not_called()
        self.assertTrue(session.forced_exit)
        self.assertTrue(session.cleanup_warnings)

    def test_reuse_page_navigate_without_api_and_reload_on_retry(self):
        sess = cdp.CdpBrowserSession(800, 600)
        sess.ws = Mock()
        sess.ws.call.return_value = {"result": {"value": True}}
        url = "file:///deck/index.html"
        with patch.object(sess, "evaluate_json", side_effect=[True, False]) as evaluate:
            for n in (1, 2, 3):
                sess.goto_slide(url, n)
            sess.goto_slide(url, 1, reload=True)
        self.assertIn("goTo(2", evaluate.call_args_list[0].args[0])
        self.assertIn("settle()", evaluate.call_args_list[0].args[0])
        self.assertEqual([c.args[1]["url"] for c in sess.ws.call.call_args_list if c.args[0]=="Page.navigate"],
                         [url+"?slide=1", url+"?slide=3", url+"?slide=1"])

    def test_playwright_collision_measured_before_single_compile(self):
        plan = _prepare("# 简报\n## 交接\n清点材料")
        goto = Mock()
        evaluate = Mock(side_effect=[dict(errors=e, dom={}) for e in ([], ["交接"], [], [])])
        with TemporaryDirectory() as tmp, patch.object(quick, "compile_html_to_pptx") as compile_deck:
            compile_deck.side_effect = ValueError("stop after measurement")
            with self.assertRaisesRegex(ValueError, "stop after measurement"):
                quick.build(Path(tmp), "consult", plan, browser=("dom-playwright", goto, evaluate))
            self.assertEqual(compile_deck.call_count, 1)
            self.assertEqual(compile_deck.call_args.kwargs["measured"], ("dom-playwright", [{}, {}]))
        self.assertEqual([c.kwargs["reload"] for c in goto.call_args_list], [True, False]*2)
        self.assertIn("compact", plan["pages"][1])

    def test_capabilities_and_read_only_versions(self):
        with TemporaryDirectory() as tmp, patch.object(doctor.Path, "home", return_value=Path(tmp)):
            skill = Path(tmp)/".agents/skills/otto-slide/SKILL.md"
            skill.parent.mkdir(parents=True)
            skill.write_text('  version: "0.0.1"', encoding="utf8")
            with patch.object(doctor, "_probe_pkg", return_value={"installed": False, "version": None}):
                report = doctor.collect_environment_report()
            self.assertEqual(skill.read_text("utf8"), '  version: "0.0.1"')
        self.assertIn("0.0.1", report["version_alignment"]["warnings"][0])
        caps = report["capabilities"]
        self.assertTrue(caps["native_pptx_shapes_text"]["ready"])
        for task, dep in (("editable_chart_workbooks","xlsxwriter"), ("import_pdf","pypdfium2"),
                          ("import_docx","defusedxml"), ("import_xlsx","openpyxl")):
            self.assertIn(dep, caps[task]["missing"])



class Content(unittest.TestCase):
    def test_one_bullet_one_group_all_19_themes(self):
        self.assertEqual(len(quick.NAMES), 19)
        items = ["甲"*33, "甲"*31+"册。", "甲"*32+"册。",
                 "请检查接口标识与发布版本是否一致 API_GATEWAY_MAIN_FALLBACK_2026_V2"]
        items += ["调整陈列和动线之后顾客进店停留时长由 3.2 "+u+" 提升至 5.8 "+u+"。"
                  for u in ("分钟","秒","kg","kWh")]
        for item in items:
            plan = _prepare("# 记录\n## 事项\n- "+item+"\n\n- 确认")
            page = plan["pages"][1]
            self.assertEqual(page["lines"], [item, "确认"])
            for key in quick.NAMES:
                with self.subTest(key=key, item=item):
                    theme = quick.design(key, plan["motion"])
                    quick.apply_brand(theme, {})
                    html = quick.slide(page, 2, 2, plan, key, theme)["html"]
                    group = "line-0" if key in quick.CREATIVE else "part-0"
                    texts = re.findall(r'<p [^>]*data-reading-group="'+group+r'"[^>]*>(.*?)</p>', html)
                    self.assertEqual(len(texts), 2)  # number and body, excluding decorative rules
                    self.assertNotIn(">03</p>", html)
                    self.assertNotIn("5.8<br>", html)
                    self.assertNotIn("<br>。", html)
                    if "API_" in item:
                        self.assertIn("API_GATEWAY_MAIN_FALLBACK_2026_V2", html)
                    self.assertIn(item.replace(" ",""), html.replace("<br>", "").replace(" ",""))

    def test_short_blank_and_unmarked_33_chars(self):
        self.assertNotIn("", list(_brief.split_line("乙"*33, 32)))
        long_item = "复核数据后请记录。" * 15
        plan = _prepare("# 稿件\n## 要点\n- "+long_item+"\n- 归档")
        self.assertEqual(plan["pages"][1]["lines"], [long_item])
        self.assertEqual(plan["pages"][1]["layout"], "rows")
        for item in ("", "一", "乙"*33, "丁"*32+"。"):
            plan = _prepare("# 测试\n## 章节\n\n"+item+"\n\n")
            self.assertEqual(plan["pages"][1]["lines"], [item] if item else [])
            for key in quick.NAMES:
                theme = quick.design(key, plan["motion"])
                quick.apply_brand(theme, {})
                quick.slide(plan["pages"][1], 2, 2, plan, key, theme)

    def plan(self, md, *flags):
        with redirect_stdout(io.StringIO()) as out:
            quick.main(["--fresh", "--content", str(md), "--plan-only", *flags])
        return json.loads(out.getvalue())

    def test_auto_charts_off_disables_legacy_and_automatic_rules(self):
        md = ROOT/"assets/annual/review.md"
        for enabled in (False, True):
            cli = self.plan(md, "--auto-charts" if enabled else "--no-auto-charts")
            ui = _prepare(md.read_text("utf8"), auto_charts=enabled)
            for p in (cli, ui):
                layouts = [page["layout"] for page in p["pages"]]
                self.assertEqual(bool(set(layouts) & set(quick.CHARTS)), enabled)
                if not enabled:
                    self.assertGreaterEqual(layouts.count("table"), 5)

    def test_ordinary_cli_markdown_photo(self):
        samples = ROOT/"assets/previews"
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"图").mkdir()
            md = root/"outline.md"
            for path in ("图/照片.jpg", "a.png", "b.jpeg"):
                name = "bowls.png" if path.endswith(".png") else "blue_hour_lighthouse_coastal.jpg"
                (root/path).write_bytes((samples/name).read_bytes())
                md.write_text(f"![说明]({path})\n\n现场记录", "utf8")
                page = self.plan(md)["pages"][1]
                self.assertEqual(page["layout"], "photo")
                self.assertNotIn("![", str(page))

    def test_missing_and_unsafe_images_have_line_number(self):
        with TemporaryDirectory() as tmp:
            for raw in ("![说明](missing.png)", "![说明](../x.jpg)", "![说明](https://example.org/a.png)",
                        "![说明](C:/x.png)", "![说明](a.svg)", "正文 ![说明](x.png)", "![说明]()"):
                with self.assertRaisesRegex(ValueError, "第 2 行"):
                    _personal.images("# 稿件\n"+raw, Path(tmp))



class ChartParity(unittest.TestCase):
    def test_chart_labels_are_formatted_and_consumed_exactly_once(self):
        chart = ET.fromstring("""<chart><plotArea><lineChart>
          <ser><dLbls><showVal val="1"/><numFmt formatCode="#,##0"/></dLbls>
            <val><numLit><pt idx="0"><v>2480</v></pt></numLit></val></ser>
          <ser><dLbls><showVal val="1"/></dLbls><val><numRef><numCache>
            <formatCode>0.0%</formatCode><pt idx="0"><v>0.926</v></pt>
          </numCache></numRef></val></ser></lineChart></plotArea></chart>""")
        raw, codes = zip(*_chart_labels(chart))
        slide = dict(chart_labels=list(raw), chart_label_formats=codes, texts=["共计2,480件"])
        def check(a="2,480", b="92.60%", body="共计2,480件", extra=""):
            html = f'<section class="slide"><p>{body}</p><p>{a}</p><p>{b}</p>{extra}</section>'
            return check_copy(html, [slide], None)["ok"]
        self.assertTrue(check())
        self.assertFalse(check("2,481"))
        self.assertFalse(check("248"))
        self.assertFalse(check(b="92.7%"))
        self.assertFalse(check(b="0.926"))
        self.assertFalse(check(body="共计2480件"))
        self.assertFalse(check(extra="<p>92.6%</p>"))
        slide["chart_labels"][0] = "12480"
        self.assertFalse(check())
