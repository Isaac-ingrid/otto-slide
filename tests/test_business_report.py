"""Regression tests for business art direction and the offline comparison entry point."""
import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import _business_report as business
from quick_start import apply_brand, comparison, design, main, paginate, route, slide
from _reading_motion import reading_cues


class BusinessReportTests(unittest.TestCase):
    def test_business_gallery(self):
        output = io.StringIO()
        with redirect_stdout(output):
            main(["--fresh", "--content", str(ROOT/"assets/annual/review.md"),
                  "--compare-business", "--plan-only"])
        plan = json.loads(output.getvalue())
        self.assertEqual(plan["themes"], list(business.JACKETS))
        with TemporaryDirectory() as folder:
            comparison(Path(folder), plan)
            gallery = (Path(folder)/"compare.html").read_text("utf8")
            self.assertIn("06 商务主题", gallery)
            self.assertIn("2027 年工作计划", gallery)

    def test_live_text_and_marks(self):
        raw = (ROOT/"assets/annual/review.md").read_text("utf8")
        plan = route("", raw, motion="标准")
        pages, _ = paginate("", raw, plan)
        plan["pages"] = pages
        for key in business.THEMES:
            theme = design(key, "标准")
            apply_brand(theme, {})
            original = theme.copy()
            for i in (1, 2, 8, 12):
                with self.subTest(key=key, page=i):
                    marks = {}
                    p = pages[i-1]
                    frame = slide(p, i, 12, plan, key, theme, marks)
                    self.assertEqual(theme, original)
                    self.assertTrue(set(marks.values()) <= reading_cues(p, key, 460).keys())
                    if key != "swiss" and i in (1, 12):
                        self.assertEqual(frame["bg_image"], f"media/otto-business/{key}.png")
                        self.assertTrue((ROOT/f"assets/annual/plates/{key}.png").is_file())
                    else:
                        self.assertNotIn("bg_image", frame)
                    if i == 1:
                        self.assertIn("2026", frame["html"])
                        self.assertIn("2027", frame["html"])
                        self.assertTrue({"credit","title-0","title-1"} <= set(marks.values()))
                    if i == 8:
                        self.assertTrue({"goal-0","goal-1","goal-2"} <= set(marks.values()))
                    if i == 12:
                        self.assertTrue({"event-0","event-1","path"} <= set(marks.values()))

    def test_user_photos_and_long_title(self):
        p = dict(layout="cover", title="城市图书馆夜读计划", lines=["试点复盘"])
        for key in business.THEMES:
            self.assertTrue(business.feature(p, key, False))
            for extra in (dict(lead_photo=1), dict(title="长标题"*18), dict(compact=.92),
                          dict(alternate=True), dict(lines=["一", "二"])):
                self.assertFalse(business.feature(dict(p, **extra), key, False))
