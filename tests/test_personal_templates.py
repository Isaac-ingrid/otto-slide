import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import templates
import quick_start
import _personal as store
from _template_styles import reference, describe, body_palette
from _quick_profile import apply_brand
from verify_contrast import contrast_ratio


class PersonalTemplates(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        env=patch.dict(os.environ,OTTO_SLIDE_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(self.enter_output())

    def enter_output(self):
        redirect=redirect_stdout(io.StringIO())
        redirect.__enter__()
        return lambda:redirect.__exit__(None,None,None)

    def test_template_management(self):
        templates.main(["save","春晓","--brief","暖白，墨绿色，苹果式极简，动效克制","--chart","咨询公司风"])
        original=store.load("春晓")
        self.assertEqual((original["theme"],original["chart"],original["motion"]),("keynote","consult","轻量"))
        self.assertEqual(original["accent"],"#075944")
        self.assertEqual(len(templates.candidates(original)),3)
        with self.assertRaises(ValueError):
            templates.main(["save","春晓"])
        templates.main(["save","春晓","--base","春晓","--cover","linen","--replace"])
        templates.main(["rename","春晓","冬至"])
        self.assertFalse(store.location("春晓").exists())
        file=self.home/"copy.otto.json"
        templates.main(["export","冬至",str(file)])
        templates.main(["import",str(file),"--name","春晓"])
        templates.main(["delete","冬至"])
        self.assertEqual(store.load("春晓"),dict(original,cover="linen"))
        self.assertFalse((self.home/"preferences.json").exists())

    def test_unsafe_and_unknown_fields(self):
        spec=dict(name="清风",schema=store.VERSION,theme="linen",motion="轻量",density="标准")
        for bad in [dict(name="../a"),dict(name="NUL"),dict(name="A:"),dict(schema="v9"),
                    dict(background="#12345"),dict(theme="bad"),dict(logo="outside"),
                    dict(chart=1),dict(font="</style>"),dict(logo_png="abcd"),dict(source="hidden")]:
            with self.assertRaises(ValueError):
                store.write(dict(spec,**bad))
        with self.assertRaises(ValueError):
            store.images("![插图](../other.jpg)",self.home)

    def test_brand_share_and_preserve_source(self):
        logo=ROOT/"assets/previews/bowls.png"
        if logo.stat().st_size>5_000_000:
            self.skipTest("example above logo limit")
        file=self.home/"brand.json"
        (self.home/"pic.png").write_bytes(logo.read_bytes())
        file.write_text(json.dumps(dict(name="花间",footer="内部",logo="pic.png")),"utf8")
        templates.main(["save","花间年报","--theme","finance","--brand",str(file)])
        spec=store.load("花间年报")
        self.assertEqual(store.logo_bytes(spec["logo_png"]),logo.read_bytes())
        shared=self.home/"share.json"
        templates.main(["export","花间年报",str(shared),"--anonymous"])
        out=shared.read_text("utf8")
        for k in ("花间","logo_png","内部",str(self.home)):
            self.assertNotIn(k,out)
        self.assertEqual(store.load("花间年报"),spec)

    def test_reference_only_styles(self):
        file=self.home/"ref.pptx"
        with ZipFile(file,"w") as z:
            z.writestr("ppt/slides/slide1.xml",'''<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"
             xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">
             <a:rPr><a:ea typeface="SimSun"/></a:rPr><a:t>保密数值 4790</a:t>
             <a:solidFill><a:srgbClr val="008466"/></a:solidFill></p:sld>''')
        spec=reference(file)
        self.assertEqual(spec["font"],"SimSun")
        self.assertEqual(spec["accent"],"#008466")
        self.assertNotIn("4790",str(spec))
        self.assertNotIn(str(file),str(spec))
        with ZipFile(file,"w") as z:
            z.writestr("ppt/slides/slide1.xml",'<!DOCTYPE xml><xml/>')
        with self.assertRaises(ValueError):
            reference(file)

    def test_picture_reference(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("needs Pillow")
        im=Image.new("RGB",(120,80),"#FAF8EA")
        im.paste("#176A49",(75,0,120,80))
        path=self.home/"test.png"
        im.save(path)
        spec=reference(path)
        self.assertEqual((spec["photo"],spec["accent"],spec["background"]),("right","#176A49","#FAF8EA"))

    def test_layouts_and_overrides(self):
        templates.main(["save","我的汇报","--theme","swiss","--cover","冰雾","--chart","consult",
                        "--motion","增强","--table","finance","--density","详细"])
        args=["--template","我的汇报","--content",str(ROOT/"assets/annual/review.md"),"--plan-only","--motion","无"]
        with redirect_stdout(io.StringIO()) as output:
            quick_start.main(args)
        plan=json.loads(output.getvalue())
        self.assertEqual(plan["motion"],"无")
        self.assertEqual(plan["density"],"详细")
        self.assertEqual(store.load("我的汇报")["motion"],"增强")
        families={p["layout"]:p.get("template_theme") for p in plan["pages"]}
        self.assertEqual(families["cover"],"ice-fog")
        self.assertEqual(families["timeline"],"ice-fog")
        self.assertEqual(families["table"],"finance")
        self.assertEqual(families["trend"],"consult")
        self.assertEqual(families["metric"],"swiss")
        with self.assertRaises(SystemExit),patch("sys.stderr",io.StringIO()):
            quick_start.main(args+["--compare"])

    def test_contrast_and_motion(self):
        self.assertEqual(describe("暖白，关闭动画")["motion"],"无")
        for bg in ["#090909","#FFFFFF","#808080","#E8F5EB"]:
            t=quick_start.design("consult","标准")
            body_palette(t,dict(background=bg,ink=bg))
            apply_brand(t,dict(accent=bg))
            for k in ("ink","ink_muted","accent"):
                self.assertGreaterEqual(contrast_ratio(t[k],bg),4.5)

    def test_month_series_and_mixed_measures(self):
        from _quick_charts import simple_chart,period_order
        rows=[["月份（单）","去年","今年"],["一月","12","13"],["二月","13","15"],["三月","15","19"]]
        self.assertEqual(simple_chart(rows),"trend")
        self.assertTrue(period_order(["9月","十月","十一月","十二月"]))
        self.assertFalse(period_order(["十月","二月"]))
        rows[0]=["月份","去年金额","今年数量"]
        self.assertIsNone(simple_chart(rows))
