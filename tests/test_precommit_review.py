"""Regression tests for all pre-commit deep review security, runtime, PPTX, Stage & Studio fixes."""
import base64
from copy import deepcopy
from http.client import HTTPConnection
from importlib.util import find_spec
import io
import json
from pathlib import Path
import sys
from threading import Thread
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_LZMA

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import _cdp_dom
import _deck_project as dp
import _layout_guards as lg
import _pptx_parts as pptx_parts
import _personal as personal
import _pptx_copy_gate as copy_gate
import _pptx_ooxml as ooxml
import _project_edits as edits
import _project_render as render
import _quick_charts as qc
import _review as review
import _runtime_utils as ru
import _project_store as sp
import _series
import _template_styles as tstyles
import deck_project
import extract_pptx_lite as epl
import lint_deck
import quick_start as qs


def _base_deck(pages, *, datasets=None, images=None, theme=None):
    return {
        "schema_version": "1.0",
        "project_id": "review-test-01",
        "title": "复核测试",
        "intent": {"delivery_mode": "editable", "copy_policy": "strict"},
        "theme": theme or {"key": "consult", "motion": "轻量", "transition": "淡入淡出"},
        "assets": {"images": images or {}, "datasets": datasets or {}},
        "pages": pages,
    }


def _png_bytes(w=120, h=90, color=(20, 90, 160)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


class SecurityAndHardeningTests(unittest.TestCase):
    def test_html_fragment_blocks_svg_title_xss_offline_bypass_and_breakout(self):
        payloads = [
            '<svg viewBox="0 0 100 100" role="img" aria-labelledby="t d"><title id="t"><img src=x onerror=alert(1)></title><desc id="d">ok</desc></svg>',
            '<svg viewBox="0 0 100 100"><desc><script>alert(1)</script></desc></svg>',
            '<table background="https://attacker.invalid/t.png"><tr><td>x</td></tr></table>',
            '<div style="background-image: image-set(\'https://attacker.invalid/t.png\' 1x)">x</div>',
            '<div style="background-image: -webkit-image-set(\'https://attacker.invalid/t.png\' 1x)">x</div>',
            '</section><div>breakout</div>',
            '<title>not inside svg</title>',
            '<!DOCTYPE html><div>x</div>',
        ]
        for html in payloads:
            doc = _base_deck([{"id": "p1", "layout": "fragment", "headline": "片段", "html_fragment": html}])
            with self.assertRaises(dp.ProjectError, msg=f"StaticFragment failed to reject: {html}"):
                dp.validate(doc)

    def test_lint_deck_blocks_svg_title_xss_and_offline_background_image_set(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad.html"
            p.write_text(
                '<!DOCTYPE html><html><head><style>.a{background:image-set("https://evil.invalid/a.png" 1x)}</style></head>'
                '<body><section class="slide" data-slide="1">'
                '<svg viewBox="0 0 100 100" role="img" aria-labelledby="t d">'
                '<title id="t"><img src=x onerror=alert(1)></title><desc id="d">ok</desc></svg>'
                '<table background="https://evil.invalid/b.png"><tr><td>ok</td></tr></table>'
                '<div style="background-image:image-set(\'https://evil.invalid/c.png\' 1x)">ok</div>'
                '</section></body></html>',
                encoding="utf8",
            )
            res = lint_deck.lint_deck_file(p, offline=True, strict_svg=True, check_contrast=False)
            self.assertEqual(res["status"], "FAIL")
            joined = "\n".join(res["errors"])
            self.assertIn("RCDATA", joined)
            self.assertIn("background", joined)
            self.assertIn("image-set", joined)

    def test_lzma_zip_rejected_across_readers(self):
        buf = io.BytesIO()
        with ZipFile(buf, "w", compression=ZIP_LZMA) as z:
            z.writestr("OttoSlide/release.json", "{}")
            z.writestr("ppt/slides/slide1.xml", "<p:sld/>")
        raw = buf.getvalue()
        with ZipFile(io.BytesIO(raw)) as z:
            with self.assertRaises(ValueError):
                pptx_parts.safe_zip_check(z)
            with self.assertRaises(ValueError):
                pptx_parts.safe_zip_read(z, "ppt/slides/slide1.xml", part_limit=1024)
        with TemporaryDirectory() as tmp:
            f = Path(tmp) / "lzma.pptx"
            f.write_bytes(raw)
            with self.assertRaises(ValueError):
                tstyles._pptx(f)


class PptxAndCopyGateTests(unittest.TestCase):
    def test_group_components_preserves_zorder_and_rejects_grouped_spid(self):
        # Two header shapes with an overlapping <p:pic> between them must NOT be grouped across the pic.
        xml = (
            b'<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            b'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:cSld><p:spTree>'
            b'<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
            b'<p:sp><p:nvSpPr><p:cNvPr id="2" name="A"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
            b'<p:spPr><a:xfrm><a:off x="0" y="63500"/><a:ext cx="635000" cy="190500"/></a:xfrm></p:spPr>'
            b'<p:txBody><a:bodyPr/><a:p><a:r><a:t>A</a:t></a:r></a:p></p:txBody></p:sp>'
            b'<p:pic><p:nvPicPr><p:cNvPr id="3" name="Pic"/><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
            b'<p:blipFill/><p:spPr><a:xfrm><a:off x="63500" y="63500"/><a:ext cx="635000" cy="190500"/></a:xfrm></p:spPr></p:pic>'
            b'<p:sp><p:nvSpPr><p:cNvPr id="4" name="B"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
            b'<p:spPr><a:xfrm><a:off x="127000" y="63500"/><a:ext cx="635000" cy="190500"/></a:xfrm></p:spPr>'
            b'<p:txBody><a:bodyPr/><a:p><a:r><a:t>B</a:t></a:r></a:p></p:txBody></p:sp>'
            b'</p:spTree></p:cSld></p:sld>'
        )
        out = ooxml.group_components(xml, {"layout": "rows", "lines": ["a"]})
        self.assertNotIn(b"<p:grpSp>", out)

        # If <p:timing> already targets a child shape that gets grouped, group_components must fail loudly.
        xml_timed = (
            b'<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
            b'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:cSld><p:spTree>'
            b'<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
            b'<p:sp><p:nvSpPr><p:cNvPr id="2" name="A"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
            b'<p:spPr><a:xfrm><a:off x="0" y="63500"/><a:ext cx="635000" cy="190500"/></a:xfrm></p:spPr>'
            b'<p:txBody><a:bodyPr/><a:p><a:r><a:t>A</a:t></a:r></a:p></p:txBody></p:sp>'
            b'<p:sp><p:nvSpPr><p:cNvPr id="3" name="B"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>'
            b'<p:spPr><a:xfrm><a:off x="700000" y="63500"/><a:ext cx="635000" cy="190500"/></a:xfrm></p:spPr>'
            b'<p:txBody><a:bodyPr/><a:p><a:r><a:t>B</a:t></a:r></a:p></p:txBody></p:sp>'
            b'</p:spTree></p:cSld><p:timing><p:bldLst><p:bldP spid="2" grpId="0"/></p:bldLst></p:timing></p:sld>'
        )
        with self.assertRaises(ValueError):
            ooxml.group_components(xml_timed, {"layout": "rows", "lines": ["a"]})

    def test_multiseries_chart_labels_not_duplicated_and_numfmt_edge_cases(self):
        chart = ET.fromstring("""<chart><plotArea><lineChart>
          <ser>
            <cat><strRef><strCache><pt idx="0"><v>Q1</v></pt><pt idx="1"><v>Q2</v></pt></strCache></strRef></cat>
            <dLbls><showVal val="1"/><numFmt formatCode="General" sourceLinked="1"/>
              <dLbl><idx val="1"/><delete val="1"/></dLbl></dLbls>
            <val><numRef><numCache><formatCode>0.0%</formatCode>
              <pt idx="0"><v>0.25</v></pt><pt idx="1"><v>0.50</v></pt>
            </numCache></numRef></val>
          </ser>
          <ser>
            <cat><strRef><strCache><pt idx="0"><v>Q1</v></pt><pt idx="1"><v>Q2</v></pt></strCache></strRef></cat>
            <dLbls><showVal val="1"/><numFmt formatCode='0"%"'/></dLbls>
            <val><numLit><pt idx="0"><v>40</v></pt></numLit></val>
          </ser>
        </lineChart></plotArea></chart>""")
        items = list(epl._chart_labels(chart))
        cats = [raw for raw, code in items if code is None]
        self.assertEqual(cats, ["Q1", "Q2"])  # not ["Q1","Q2","Q1","Q2"]
        vals = [(raw, code) for raw, code in items if code is not None]
        self.assertEqual(vals, [("0.25", "0.0%"), ("40", '0"%"')])  # idx=1 deleted; sourceLinked General fell back to 0.0%
        # Quoted literal "%" must not scale 40 as 4000%
        self.assertEqual(copy_gate._chart_key("40", '0"%"'), (copy_gate.Decimal("40"), False))
        # Dropped body text "Q1" cannot borrow phantom duplicate category from series 2
        slide = dict(chart_labels=[r for r, _ in items], chart_label_formats=[c for _, c in items], texts=[])
        html = '<section class="slide"><p>Q1</p><p>Q1</p><p>Q2</p><p>25.0%</p><p>40</p></section>'
        self.assertFalse(copy_gate.check_copy(html, [slide], None)["ok"])

    def test_layout_guards_br_line_height_and_group_transform(self):
        ns = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main",
              "a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
        # Two boxes that collide only when <p:grpSp> offset (x=100px) and <a:br/> multi-line height are honored
        emu = int(ooxml.EMU_PER_PX)
        sroot = ET.fromstring(f"""
        <p:sld xmlns:p="{ns['p']}" xmlns:a="{ns['a']}"><p:cSld><p:spTree>
          <p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>
          <p:grpSp>
            <p:nvGrpSpPr><p:cNvPr id="2" name="G"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>
            <p:grpSpPr><a:xfrm><a:off x="{100*emu}" y="{100*emu}"/><a:ext cx="{400*emu}" cy="{300*emu}"/>
              <a:chOff x="0" y="0"/><a:chExt cx="{400*emu}" cy="{300*emu}"/></a:xfrm></p:grpSpPr>
            <p:sp><p:nvSpPr><p:cNvPr id="3" name="T1"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
              <p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{300*emu}" cy="{200*emu}"/></a:xfrm></p:spPr>
              <p:txBody><a:bodyPr/><a:p><a:r><a:rPr sz="2400"/><a:t>第一行内容</a:t></a:r><a:br/><a:r><a:rPr sz="2400"/><a:t>第二行内容</a:t></a:r></a:p></p:txBody>
            </p:sp>
          </p:grpSp>
          <p:sp><p:nvSpPr><p:cNvPr id="4" name="T2"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr>
            <p:spPr><a:xfrm><a:off x="{100*emu}" y="{165*emu}"/><a:ext cx="{300*emu}" cy="{60*emu}"/></a:xfrm></p:spPr>
            <p:txBody><a:bodyPr/><a:p><a:r><a:rPr sz="2400"/><a:t>重叠文本内容</a:t></a:r></a:p></p:txBody>
          </p:sp>
        </p:spTree></p:cSld></p:sld>""")
        issues = lg.audit_ooxml_slide_overlaps(sroot, 1, ns, canvas_w_px=1920, canvas_h_px=1080)
        self.assertTrue(any("overlap" in msg for msg in issues), issues)


class DeckProjectChartsAndEditsTests(unittest.TestCase):
    def test_bridge_empty_note_percent_and_decimal_parity(self):
        rows = [["渠道", "贡献"], ["线上", "40%"], ["线下", "60%"], ["合计", "100%"]]
        doc = _base_deck(
            [{"id": "p1", "layout": "bridge", "headline": "增量分解", "dataset_ref": "d1"}],
            datasets={"d1": {"rows": rows}},
            theme={"key": "deep-aurora", "motion": "无", "transition": "无"},
        )
        plan, _ = dp.to_plan(doc)
        # Empty note on deep-aurora must not raise ZeroDivisionError, and HTML keeps "%"
        page = dict(plan["pages"][0], note="")
        theme = qs.design("deep-aurora", "无")
        qs.apply_brand(theme, {})
        html = qs.slide(page, 1, 1, plan, "deep-aurora", theme)["html"]
        self.assertIn("40%", html)
        self.assertIn("100%", html)
        # Decimal bridge avoids float 0.30000000000000004 drift
        dec_rows = [["项", "增量"], ["A", "0.1"], ["B", "0.2"], ["合计", "0.3"]]
        dec_doc = _base_deck([{"id": "p1", "layout": "bridge", "headline": "小数瀑布", "dataset_ref": "d1"}],
                             datasets={"d1": {"rows": dec_rows}})
        dec_plan, _ = dp.to_plan(dec_doc)
        _, values, *_ = qc.chart_data(dec_plan["pages"][0], "consult", qs.design("consult", "无"))
        self.assertEqual([str(v) for v in values[1]], ["0.1", "0.2", "0.3"])
        self.assertEqual(str(values[0][1]), "0.1")

    def test_whitespace_padded_numeric_cells_and_bidirectional_ref_percent(self):
        self.assertTrue(_series.percent([" 10% ", " — ", " 20% "]))
        page = {"layout": "trend", "lines": [["月份", "比率"], ["1月", " 10% "], ["2月", " — "], ["3月", " 20% "]]}
        self.assertTrue(_series.extended(page))
        info = review.chart_insight([["渠道", "去年", "今年"], ["直营", " 10% ", " 15% "], ["线上", " 5% ", " 8% "]])
        self.assertEqual(info["value"], "15%")
        # Percent trend series with plain target line must be rejected
        with self.assertRaises(ValueError):
            _series.validate([["月份", "完成率"], ["1月", "80%"], ["2月", "85%"], ["3月", "90%"]],
                             "trend", {"target": "85"})

    def test_review_pages_non_cover_first_slide_does_not_crash(self):
        pages = [
            {"layout": "table", "title": "总表", "lines": [["列A", "列B"], ["1", "2"]], "fixes": []},
            {"layout": "photo", "title": "图一", "lines": ["说明"], "fixes": [], "image": {"file": "a.png", "ratio": 1.5}},
            {"layout": "photo", "title": "图二", "lines": ["说明"], "fixes": [], "image": {"file": "b.png", "ratio": 1.5}},
        ]
        review.review_pages(pages, dp.brief.units)
        self.assertNotIn("lead_photo", pages[0])

    def test_duplicate_dataset_ref_auto_expansion_reloads_cleanly(self):
        rows = [["编号", "区域", "指标", "数值", "状态", "备注"]] + [[f"R{i}", "华东", "营收", str(i * 10), "正常", "说明"] for i in range(1, 16)]
        doc = _base_deck(
            [
                {"id": "p1", "layout": "table", "headline": "表一", "dataset_ref": "big"},
                {"id": "p2", "layout": "table", "headline": "表二", "dataset_ref": "big"},
            ],
            datasets={"big": {"rows": rows}},
        )
        doc["intent"]["table_strategy"] = "summary_appendix"
        first = dp.validate(doc)
        second = dp.validate(first)
        self.assertEqual(len(first["pages"]), len(second["pages"]))

    def test_six_validated_deck_crash_regressions(self):
        # 1. layout_override to process must not KeyError
        d1 = _base_deck([{"id": "p1", "layout": "rows", "layout_override": "process", "headline": "步骤",
                          "items": ["1. 准备", "2. 执行", "3. 验收"]}])
        plan1, _ = dp.to_plan(d1)
        t1 = qs.design("consult", "无")
        qs.apply_brand(t1, {})
        qs.slide(plan1["pages"][0], 1, 1, plan1, "consult", t1)

        # 2. metric_focus on non-text layout rejected
        d2 = _base_deck([{"id": "p1", "layout": "table", "headline": "完成 95%", "dataset_ref": "t", "metric_focus": "95%"}],
                        datasets={"t": {"rows": [["项", "值"], ["A", "1"]]}})
        with self.assertRaises(dp.ProjectError):
            dp.validate(d2)

        # 3. ordered: true must not bypass bars check
        d3 = _base_deck([{"id": "p1", "layout": "bars", "ordered": True, "headline": "对比", "items": []}])
        with self.assertRaises(dp.ProjectError):
            dp.validate(d3)

        # 4. bars regex mismatch rejected
        d4 = _base_deck([{"id": "p1", "layout": "bars", "headline": "对比", "items": ["华东：说明：120"]}])
        with self.assertRaises(dp.ProjectError):
            dp.validate(d4)

        # 5. photo_compare with 1-line body rejected
        d5 = _base_deck([{"id": "p1", "layout": "photo_compare", "headline": "双图", "body": "只有一条"}])
        with self.assertRaises(dp.ProjectError):
            dp.validate(d5)

        # 6. empty split with long title renders safely
        d6 = _base_deck([{"id": "p1", "layout": "split", "headline": "这是一段超过二十二个字符长度的独立标题测试内容", "items": []}])
        plan6, _ = dp.to_plan(d6)
        qs.slide(plan6["pages"][0], 1, 1, plan6, "consult", t1)

    def test_thesis_evidence_inset_diverging_labels_never_collide(self):
        rows = [["区域", "同比"], ["华东大区", "-20%"], ["华北大区", "+15%"], ["华南大区", "-8%"]]
        doc = _base_deck(
            [{"id": "p1", "layout": "thesis_evidence", "headline": "区域分化明显",
              "dataset_ref": "d1", "evidence": {"kind": "chart"}, "chart": {"kind": "diverging"},
              "explanation": "华东承压", "action": "聚焦华东"}],
            datasets={"d1": {"rows": rows}},
        )
        plan, _ = dp.to_plan(doc)
        boxes = []
        def rec_label(txt, x, y, w, *args, **kwargs):
            boxes.append((txt, x, y, x + w))
        _series.draw(_series.chart_view(plan["pages"][0]), qs.design("consult", "无"),
                     rec_label, lambda *a, **k: None, [])
        cat_box = next(b for b in boxes if b[0] == "华东大区")
        val_box = next(b for b in boxes if b[0] == "-20%")
        self.assertGreater(val_box[1], cat_box[3], f"Overlap: cat={cat_box}, val={val_box}")

    def test_proofread_guards_edits_and_cli_commit_edit(self):
        rows = [["季度", "2025", "2026"], ["Q1", "100", "120"], ["Q2", "80", "110"], ["Q3", "95", "130"]]
        doc = _base_deck(
            [
                {"id": "p1", "layout": "bars", "headline": "业绩分布", "items": ["华东：100", "华北：80"]},
                {"id": "p2", "layout": "trend", "headline": "走势观察", "dataset_ref": "d1",
                 "chart": {"kind": "trend", "target": "115"}},
                {"id": "p3", "layout": "rows", "headline": "结论 42%", "items": ["A 指标 10", "B 指标 42%"],
                 "metric_focus": "42%", "protected_terms": ["核心词"]},
            ],
            datasets={"d1": {"rows": rows}},
        )
        valid = dp.validate(doc)
        # bars items are data-bound
        self.assertEqual(list(edits.fields(valid["pages"][0]).keys()), ["headline"])
        # explicit empty project_id rejected
        with self.assertRaises(dp.ProjectError):
            dp.apply_proofread(valid, {"project_id": "", "changes": [{"page_id": "p1", "field": "headline", "before": "业绩分布", "after": "新标题"}]})
        # injecting number into chart headline rejected
        with self.assertRaises(dp.ProjectError):
            dp.apply_proofread(valid, {"project_id": valid["project_id"],
                                       "changes": [{"page_id": "p2", "field": "headline", "before": "走势观察", "after": "增长 99%"}]})
        # split preserves metric_focus on second half
        sp_doc = dp.edit_project(valid, "split", "p3", at=1)
        self.assertEqual(sp_doc["pages"][3].get("metric_focus"), "42%")
        # chart-to-table -> table-to-chart drops incompatible target
        tbl = dp.edit_project(valid, "chart-to-table", "p2")
        cmp_doc = dp.edit_project(tbl, "table-to-chart", "p2", kind="comparison")
        self.assertEqual(cmp_doc["pages"][1]["layout"], "comparison")
        self.assertNotIn("target", cmp_doc["pages"][1]["chart"])

        # CLI action + diff + commit_edit stale check
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            p_path = root / "deck.json"
            sp.atomic_json(p_path, valid)
            orig = dp.load(p_path)
            self.assertEqual(deck_project.main(["action", str(p_path), "lock", "--page", "p1", "--json"]), 0)
            with self.assertRaises(dp.ProjectError):
                dp.commit_edit(p_path, orig, orig)  # stale snapshot rejected
            # patch_page replace-image on locked page creates NO orphan file
            img = root / "sample (1).png"
            img.write_bytes(_png_bytes())
            with self.assertRaises(dp.ProjectError):
                dp.patch_page(p_path, "p1", {"action": "replace-image", "image": "sample (1).png"})
            self.assertFalse((root / "media").exists())


class PersonalImportsAndStudioTests(unittest.TestCase):
    @unittest.skipUnless(find_spec("PIL"), "Pillow required")
    def test_parentheses_filename_exif_orientation_and_hardlink_fallback(self):
        from PIL import Image
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Create a 200x100 JPEG with EXIF Orientation=6 (90 deg CW -> displayed as 100x200 portrait, ratio 0.5)
            jpg = root / "portrait (1).jpg"
            im = Image.new("RGB", (200, 100), (10, 40, 80))
            exif = im.getexif()
            exif[274] = 6
            im.save(jpg, "JPEG", exif=exif)
            info = personal.probe_image(jpg)
            self.assertAlmostEqual(info["ratio"], 0.5, places=2)
            # Test write() fallback when hardlink_to raises OSError (FAT32/exFAT/SMB)
            spec = {"schema": personal.VERSION, "name": "test-tpl", "theme": "consult", "motion": "轻量", "density": "标准"}
            dest = root / "tpl.json"
            with patch.object(Path, "hardlink_to", side_effect=OSError("unsupported")):
                personal.write(spec, dest, replace=False)
                self.assertTrue(dest.is_file())
                with self.assertRaises(ValueError):
                    personal.write(spec, dest, replace=False)


@unittest.skipUnless(ru.find_browser(), "local Chrome/Edge required")
class BrowserStageAndDomTests(unittest.TestCase):
    def test_stage_shortcuts_dialog_and_dom_auto_dedupe_and_pptx_timing_invariant(self):
        import _pptx_dom
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1. Stage Ctrl+P, ? inside input, dialog click isolation, and buildExportedHtml
            doc = _base_deck([
                {"id": "p1", "layout": "cover", "headline": "标题一", "items": ["副标题"]},
                {"id": "p2", "layout": "rows", "headline": "第二页", "items": ["要点 12 天", "补充说明"]},
            ])
            p_path = root / "deck.json"
            sp.atomic_json(p_path, doc)
            out = root / "preview"
            render.run(p_path, out, preview=True)
            with _cdp_dom.CdpBrowserSession(1280, 720, offline=True) as c:
                c.goto_slide((out / "index.html").as_uri(), 1)
                res = c.evaluate_json("""(() => {
                  document.body.classList.remove('capture-mode');
                  // Ctrl+P must NOT be prevented
                  const ctrlP = new KeyboardEvent('keydown', {key:'p', ctrlKey:true, cancelable:true});
                  document.dispatchEvent(ctrlP);
                  // '?' inside <input> must NOT open #deck-help
                  const inp = document.createElement('input');
                  document.body.appendChild(inp);
                  inp.dispatchEvent(new KeyboardEvent('keydown', {key:'?', bubbles:true, cancelable:true}));
                  const helpAfterInput = document.getElementById('deck-help').open;
                  inp.remove();
                  // Open help, click document -> must NOT advance slide from 1 to 2
                  document.getElementById('deck-help').showModal();
                  document.body.dispatchEvent(new MouseEvent('click', {clientX: 1100, bubbles:true}));
                  const slideWhileModal = Number(document.querySelector('.slide.is-active').dataset.slide);
                  // beforeprint must close help dialog
                  window.dispatchEvent(new Event('beforeprint'));
                  const helpAfterPrint = document.getElementById('deck-help').open;
                  return {ctrlPPrevented: ctrlP.defaultPrevented, helpAfterInput, slideWhileModal, helpAfterPrint};
                })()""")
                self.assertEqual(res, {"ctrlPPrevented": False, "helpAfterInput": False, "slideWhileModal": 1, "helpAfterPrint": False})

                # 2. _pptx_dom auto mode inline data-data-bound span must not duplicate text
                inline_html = root / "inline.html"
                inline_html.write_text(
                    '<!DOCTYPE html><html><body><div id="deck-stage">'
                    '<section class="slide is-active" data-slide="1" style="position:relative;width:1920px;height:1080px">'
                    '<p style="position:absolute;left:120px;top:120px;font-size:36px">收入增长 <span data-data-bound="true">12%</span></p>'
                    '</section></div></body></html>',
                    encoding="utf8",
                )
                c.goto_slide(inline_html.as_uri(), 1, reload=True)
                extracted = c.evaluate_json(f"({_pptx_dom.EXTRACT_JS})(1, 'auto')")
                hits_12 = [item for item in extracted["text"] if "12%" in item["text"]]
                self.assertEqual(len(hits_12), 1, extracted["text"])

            # 3. Exported PPTX must have ZERO <p:spTgt>/<p:bldP> pointing to shapes nested inside <p:grpSp>
            #    and --size-preset light must run cleanly via deck_project.main CLI
            doc2 = dp.edit_project(dp.load(p_path), "emphasize-metric", "p2", metric="12 天")
            sp.atomic_json(p_path, doc2)
            out_exp = root / "export"
            rc = deck_project.main(["export", str(p_path), "--out-dir", str(out_exp), "--size-preset", "light", "--json"])
            self.assertEqual(rc, 0)
            resolved = json.loads((out_exp / "resolved-layout.json").read_text("utf8"))
            self.assertEqual(resolved["size_preset"], "light")
            with ZipFile(out_exp / "slides.pptx") as z:
                s2 = ET.fromstring(z.read("ppt/slides/slide2.xml"))
                grouped_ids = {
                    n.get("id")
                    for grp in s2.findall(".//{*}grpSp")
                    for child in grp
                    if child.tag.split("}")[-1] not in ("nvGrpSpPr", "grpSpPr")
                    for n in child.findall(".//{*}cNvPr")
                }
                timed_spids = {el.get("spid") for el in s2.iter() if el.get("spid")}
                self.assertTrue(grouped_ids, "Expected at least one <p:grpSp> on slide 2")
                self.assertEqual(grouped_ids & timed_spids, set(),
                                 f"PresentationML violation: timing targets inside <p:grpSp>: {grouped_ids & timed_spids}")


if __name__ == "__main__":
    unittest.main()
