"""First run regressions. No network or package installation required."""
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import _cdp_dom as cdp
from _brief import paginate, route

TRAFFIC = """# 书店一季度客流
## 客流连续两个月增长
|月份（人次）|客流量|
|1 月|180|
|2 月|312|
|3 月|468|
## 各月明细
|月份|客流（人次）|比上月增加（人次）|
|1 月|180|—|
|2 月|312|132|
|3 月|468|156|
"""
BRIEF = "做三页中文汇报，第二页用折线图，第三页用表格列出客流。"


def layouts(brief, source=TRAFFIC, theme="linen"):
    plan = route(brief, source, theme=theme)
    pages, _ = paginate(brief, source, plan)
    return [p["layout"] for p in pages], plan


class FirstRun(unittest.TestCase):
    def test_line_and_table(self):
        for theme in ("linen", "consult", "cobalt", "light-trails"):
            with self.subTest(theme=theme):
                self.assertEqual(layouts(BRIEF, theme=theme)[0], ["cover", "trend", "table"])

    def test_intent_without_page_number(self):
        self.assertEqual(layouts("画一张客流折线图")[0][1], "trend")
        self.assertEqual(layouts("按月做柱状图")[0][1], "comparison")
        self.assertEqual(layouts("不要折线图，保留表格", theme="light-trails")[0][1], "table")

    def test_reject_ambiguous_data(self):
        for data in (TRAFFIC.replace("2 月", "4 月"), TRAFFIC.replace("312", "31%"),
                     TRAFFIC.replace("客流量", "编号"), TRAFFIC.replace("312", "待定")):
            result, plan = layouts(BRIEF, data)
            self.assertEqual(result[1], "table")
            self.assertTrue(any("折线" in m for m in plan["request_warnings"]))

    def test_page_and_table_requests(self):
        result, plan = layouts("做 4 页，第 2 页用表格，第三页用折线图")
        self.assertEqual(result[1:], ["table", "table"])
        self.assertEqual(len(plan["request_warnings"]), 2)

    def test_graceful_shutdown(self):
        browser = cdp.CdpBrowserSession(960, 540)
        proc = browser._proc = Mock()
        proc.poll.return_value = None
        ws = browser.ws = Mock()
        with patch.object(cdp.ru, "is_windows", return_value=True), patch.object(cdp.subprocess, "run") as run:
            browser._cleanup()
            browser._cleanup()
        ws.call.assert_called_once_with("Browser.close", timeout=1.0)
        ws.close.assert_called_once()
        run.assert_not_called()
        proc.stderr.close.assert_not_called()

    def test_stuck_browser(self):
        browser = cdp.CdpBrowserSession(960, 540)
        proc = browser._proc = Mock()
        proc.poll.return_value = None
        proc.wait.side_effect = subprocess.TimeoutExpired("browser", 1)
        ws = browser.ws = Mock()
        ws.call.side_effect = TimeoutError()
        with patch.object(cdp.ru, "is_windows", return_value=True), patch.object(cdp.subprocess, "run",
                side_effect=subprocess.TimeoutExpired("taskkill", 1)):
            browser._cleanup()
        proc.kill.assert_called_once()
        proc.stderr.close.assert_not_called()
        self.assertTrue(browser.cleanup_warnings)

    def test_monthly_intent_and_negative(self):
        self.assertEqual(layouts("第二页：按月做折线图，第三页：表格")[0][1], "trend")
        self.assertEqual(layouts("不要折线图")[0][1], "table")
        self.assertEqual(layouts("保留表格")[0][1], "table")
        self.assertEqual(layouts("")[0][1], "trend")
        crossed = """# 客流
## 各季度
|季度（人次）|2025 年|2026 年|
|一季度|150|163|
|二季度|152|141|
|三季度|147|182|"""
        self.assertEqual(layouts("第2页用折线图", crossed)[0][1], "trend")

    def test_missing_installation(self):
        import _first_run
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as tmp:
            result = _first_run.installation(Path(tmp))
            self.assertFalse(result["ready"])
            self.assertIn("SKILL.md", result["missing"])
        self.assertTrue(_first_run.installation()["ready"])

    def test_no_implicit_installer(self):
        import _first_run
        with patch.object(_first_run, "workbook_status", return_value="missing"), \
                patch.object(subprocess, "run") as install:
            self.assertIn("--install-charts", _first_run.prepare_charts())
            install.assert_not_called()
            install.side_effect = subprocess.TimeoutExpired("pip", 120)
            self.assertIn("超时", _first_run.prepare_charts(True))
            self.assertEqual(install.call_args.args[0][0], sys.executable)
        with patch.object(_first_run, "workbook_status", return_value="ready"), \
                patch.object(subprocess, "run") as install:
            self.assertEqual(_first_run.prepare_charts(True), "")
            install.assert_not_called()

    def test_demo_matches_guide(self):
        from _first_run import DEMO, DEMO_BRIEF
        from html import unescape
        import re
        source = DEMO.read_text("utf8")
        self.assertEqual(layouts(DEMO_BRIEF, source)[0], ["cover", "trend", "table"])
        doc = (ROOT / "docs/index.html").read_text("utf8")
        prompt = unescape(re.search(r'<blockquote id="example">([^<]+)</blockquote>', doc)[1])
        self.assertIn(prompt, (ROOT / "README.zh-CN.md").read_text("utf8"))
        self.assertIn("街区书店经营回顾", prompt)
        for value in ("102", "115", "133", "152", "118", "136", "158", "186", "2,160", "82%"):
            self.assertIn(value, source)

    def test_demo_cold_export(self):
        import json
        from tempfile import TemporaryDirectory
        from _first_run import workbook_status
        from zipfile import ZipFile
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "first run"
            subprocess.run([sys.executable, str(ROOT/"scripts/quick_start.py"), "--demo", "--out-dir", str(out)],
                           check=True, timeout=60, cwd=tmp, stdout=subprocess.PIPE)
            plan = json.loads((out / "plan.json").read_text("utf8"))
            check = plan["checks"][0]
            self.assertEqual([p["layout"] for p in plan["pages"]], ["cover", "trend", "table"])
            self.assertEqual(plan["request_warnings"], [])
            native = workbook_status() == "ready"
            self.assertEqual(check["verified_values"], 8 if native else 0)
            self.assertEqual(check["native_charts"], int(native))
            self.assertTrue((out/"index.html").is_file())
            with ZipFile(out/"slides.pptx") as deck:
                self.assertIn(b"<a:tbl>", deck.read("ppt/slides/slide3.xml"))
                self.assertEqual(sum(n.endswith(".xlsx") for n in deck.namelist()), int(native))
                for i in range(1,4):
                    page = deck.read(f"ppt/slides/slide{i}.xml")
                    self.assertIn(b"<p:timing", page)
                    self.assertNotIn(b"<p:transition", page)

    def test_explicit_chart_type_checks_units_and_identity(self):
        base = """# 经营复盘
## 销售情况
> 数据来自季度汇总。
|季度（万元）|上年金额|今年数量|
|一季度|100|130|
|二季度|120|160|
|三季度|150|170|
"""
        pages, plan = layouts("第2页用折线图", base)
        self.assertEqual(pages[1], "table")
        self.assertTrue(plan["request_warnings"])
        pages, plan = layouts("第2页保留表格", base.replace("今年数量", "今年金额"))
        self.assertEqual(pages[1], "table")
        self.assertFalse(plan["request_warnings"])

    def test_requested_native_chart_type_is_verified(self):
        from _review import verify_charts
        from io import BytesIO
        from zipfile import ZipFile
        with ZipFile(BytesIO(), "w") as z:
            z.writestr("ppt/slides/slide1.xml",
                '<s xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<c:chart r:id="chart"/></s>')
            z.writestr("ppt/slides/_rels/slide1.xml.rels",
                       '<rels><rel Id="chart" Target="../charts/chart1.xml"/></rels>')
            z.writestr("ppt/charts/chart1.xml", "<chart><barChart/></chart>")
            with self.assertRaisesRegex(ValueError, "图表类型"):
                verify_charts(z, [{"layout":"trend"}], require_native=True)
