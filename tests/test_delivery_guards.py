"""Cross-check the final delivery, not just the intermediate page model."""
import io
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout
from xml.etree import ElementTree as ET
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import _personal as store
from _brief import paginate, route
from _output_run import staged_output
from _review import verify_charts
from _source_tables import verify_source_tables
from _template_styles import describe
import quick_start
import templates

PINE = str(ROOT / "assets/annual/pine.otto.json")
TABLE = """|门店|订单|
|---|---|
|上海|10|
|北京|15|
|广州|12|
|成都|18|"""
ROWS = [["门店","订单"],["上海","10"],["北京","15"],["广州","12"],["成都","18"]]


class DeliveryGuards(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict(os.environ, OTTO_SLIDE_HOME=str(self.root / "home"))
        env.start()
        self.addCleanup(env.stop)

    def test_existing_preview_and_overlapping_exports(self):
        out = self.root / "choices"
        out.mkdir()
        sentinel = out / "1.json"
        sentinel.write_bytes(b"original")
        with staged_output(out) as a:
            (a.stage / "1.json").write_bytes(b"A")
            with staged_output(out) as b:
                (b.stage / "1.json").write_bytes(b"B")
        self.assertEqual((a.path.name, b.path.name), ("choices-003", "choices-002"))
        self.assertEqual((a.path / "1.json").read_bytes(), b"A")
        self.assertEqual((b.path / "1.json").read_bytes(), b"B")
        with self.assertRaisesRegex(ValueError, "模拟"):
            with staged_output(out) as run:
                (run.stage / "1.json").write_bytes(b"unfinished")
                raise ValueError("模拟失败")
        self.assertFalse(run.stage.exists())
        self.assertFalse((self.root / "choices-004").exists())
        self.assertEqual(sentinel.read_bytes(), b"original")
        with self.assertRaisesRegex(ValueError, "空目录"):
            quick_start.build(out, "keynote", {}, template=store.load(PINE))

    def test_picker_respects_inherited_roles(self):
        spec = store.load(PINE)
        pages = [dict(layout=k) for k in ("cover","timeline","trend","table","photo","metric")]
        variants = templates.candidates(spec)
        options = templates.role_options(variants, pages)
        for role, key in (("cover","linen"),("chart","consult"),("table","finance")):
            self.assertEqual(list(options[role]), [key])
            self.assertEqual(options[role][key]["labels"], list("ABC"))
        self.assertEqual(len(options["picture"]), 3)
        self.assertNotIn("process", options)
        spec["closing"] = "finance"
        groups = templates.role_options(templates.candidates(spec), pages)
        self.assertEqual(groups["cover"]["linen|finance"]["patch"],
                         {"cover":"linen","closing":"finance"})
        store.presentation(spec, {"pages":pages})
        self.assertEqual([p["template_theme"] for p in pages[:4]],
                         ["linen","finance","consult","finance"])

    def test_replacing_identity_and_preserving_style(self):
        spec = dict(store.load(PINE), company="甲公司", footer="甲内部专用", logo_png="old")
        self.assertEqual(store.presentation(spec, {"pages":[]})["name"], "甲公司")
        self.assertEqual(store.presentation(spec, {"pages":[]}, {}), {"accent":"#075944"})
        store.attach_brand(spec, {"name":"乙公司"})
        self.assertEqual(store.brand_of(spec), {"name":"乙公司","accent":"#075944"})
        self.assertNotIn("logo_png", spec)

    def test_motion_precedence(self):
        for phrase in ("关闭所有动画","不用加动效","静态","完全静态","关闭转场和页内动画"):
            with self.subTest(phrase=phrase):
                self.assertEqual(describe(phrase)["motion"], "无")
                self.assertEqual(describe(phrase)["transition"], "无")
                self.assertEqual(route(phrase, defaults={"motion":"增强"})["motion"], "无")
                self.assertEqual(route(phrase, motion="标准")["motion"], "标准")
        for phrase in ("不要太多动效", "不要增强动效", "避免太强的动画"):
            self.assertEqual(describe(phrase)["motion"], "轻量")

    def test_table_after_image_and_long_heading(self):
        title = "华东华南门店复盘与库存调整方案" * 5
        marker = "![门店](photo.png)"
        plan = route("")
        pages, _ = paginate("", f"# 季报\n## {title}\n{marker}\n{TABLE}", plan,
                            {marker:dict(file="photo.png",ratio=1)})
        self.assertEqual(plan["source_tables"], dict(tables=1,cells=10))
        self.assertEqual([p["lines"] for p in pages if p["layout"]=="table"], [ROWS])
        self.assertEqual(sum(p["layout"]=="photo" for p in pages), 1)
        with self.assertRaisesRegex(ValueError, "至少一行"):
            paginate("", "# 报告\n|省|市|\n|---|---|", route(""))

    def test_reassembled_wide_table_and_chart(self):
        rows = [["地区"] + [f"考评指标{i}" for i in range(11)]]
        rows += [[str(i), "长期跟进，" * 32, "", r"一\|二"] + [str(i*j) for j in range(8)]
                 for i in range(3)]
        table = ["|" + "|".join(row) + "|" for row in rows]
        chart = TABLE.replace("订单", "订单量").splitlines()
        sections = [("考评",table), ("订单",chart)]
        plan = dict(route(""), auto_charts=True)
        pages, _ = paginate("", "# 汇报\n## 考评\n" + "\n".join(table)
                            + "\n## 订单\n" + "\n".join(chart), plan)
        self.assertEqual(plan["source_tables"], dict(tables=2, cells=58))
        tables = [p for p in pages if p["layout"]=="table"]
        self.assertGreater(len({tuple(p["columns"]) for p in tables}), 1)
        self.assertEqual(pages[-1]["layout"], "comparison")
        for broken in (pages[:-1], [p for p in pages if p is not tables[0]]):
            with self.assertRaises(ValueError):
                verify_source_tables(sections, broken)
        pages[-1]["lines"][-1][-1] = "999"
        with self.assertRaises(ValueError):
            verify_source_tables(sections, pages)
        with ZipFile(io.BytesIO(),"w") as pkg:
            pkg.writestr("ppt/slides/slide1.xml",'<slide xmlns:p="urn:animation"><p:chart/></slide>')
            with self.assertRaisesRegex(ValueError, "原生图表缺失"):
                verify_charts(pkg, [pages[-1]], require_native=True)

    def test_reuse_input_directory_with_different_brand(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow required for local photos")
        out = self.root / "out"
        media = out / "media"
        media.mkdir(parents=True)
        for f, color in (("figure-1","red"),("figure-2","green"),("private","black")):
            Image.new("RGB",(180,240),color).save(media / (f+".png"))
        originals = {p.name:p.read_bytes() for p in media.iterdir()}
        Image.new("RGB",(30,30),"yellow").save(self.root/"logo.png")
        for name, brand in (("old",dict(name="甲公司",footer="甲内部专用",logo="logo.png")),
                            ("new",dict(name="乙公司"))):
            (self.root/(name+".json")).write_text(json.dumps(brand),"utf8")
        src = self.root / "test.md"
        src.write_text("# 试点\n## 方案一\n![一](out/media/figure-2.png)\n"+TABLE+
                       "\n## 方案二\n![二](out/media/figure-1.png)\n主题二。","utf8")
        log = io.StringIO()
        with redirect_stdout(log):
            templates.main(["save","旧牌","--base",PINE,"--brand",str(self.root/"old.json")])
            quick_start.main(["--template","旧牌","--content",str(src),"--out-dir",str(out),
                              "--brand",str(self.root/"new.json"),"--brief","不要转场"])
        dest = self.root / "out-002"
        self.assertIn(str(dest/"index.html"), log.getvalue())
        self.assertEqual(originals, {p.name:p.read_bytes() for p in media.iterdir()})
        self.assertEqual({p.name:p.read_bytes() for p in (dest/"media").iterdir()},
                         {"figure-1.png":originals["figure-2.png"],
                          "figure-2.png":originals["figure-1.png"]})
        self.assertIn("logo_png",store.load("旧牌"))
        plan = json.loads((dest/"plan.json").read_text("utf8"))
        self.assertEqual(plan["brand"]["name"],"乙公司")
        self.assertEqual(plan["motion"],"轻量")
        self.assertEqual(plan["transition"],"无")
        self.assertEqual(plan["source_tables"],dict(tables=1,cells=10))
        text = (dest/"index.html").read_text("utf8") + json.dumps(plan,ensure_ascii=False)
        values = []
        with ZipFile(dest/"slides.pptx") as pkg:
            colors = set()
            for item in pkg.namelist():
                if item.startswith("ppt/media/") and item.lower().endswith((".png",".jpg",".jpeg")):
                    with Image.open(io.BytesIO(pkg.read(item))) as image:
                        colors.add(image.convert("RGB").getpixel((image.width//2,image.height//2)))
            self.assertTrue({(255,0,0),(0,128,0)} <= colors)
            self.assertNotIn((255,255,0), colors)
            for i in range(1,len(plan["pages"])+1):
                xml = pkg.read(f"ppt/slides/slide{i}.xml").decode()
                text += xml
                slide = ET.fromstring(xml)
                self.assertIsNone(slide.find(".//{*}transition"))
                self.assertIsNotNone(slide.find("{*}timing"))
                for row in slide.findall(".//{*}tbl/{*}tr"):
                    values.append(["".join(c.itertext()) for c in row.findall("{*}tc")])
        self.assertEqual(values, ROWS)
        for stale in ("甲公司","甲内部专用","media/brand.png",".otto-build-"):
            self.assertFalse(stale in text, stale)
