"""Stdlib photo intake and bounded PowerPoint recovery."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZIP_DEFLATED

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import _personal
import deck_project
import doctor
from test_v060_m4_matrix_and_docs import _make_rgb_png, _write_legacy_q3_pptx


def cli(*args):
    with redirect_stdout(io.StringIO()) as out:
        code=deck_project.main([*map(str,args),"--json"])
    result=json.loads(out.getvalue())
    if code:
        raise AssertionError(result)
    return result


def legacy(path, broken=False):
    _write_legacy_q3_pptx(path)
    with ZipFile(path) as z:
        parts={n:z.read(n) for n in z.namelist()}
    if broken:
        parts["ppt/media/image1.png"]=b"invalid"
    ns="http://schemas.openxmlformats.org/"
    chart=ns+"drawingml/2006/chart"
    rel=ns+"officeDocument/2006/relationships/"
    diagram=ns+"drawingml/2006/diagram"
    first="ppt/slides/slide1.xml"
    parts[first]=parts[first].replace(b"</p:sld>",b"<p:timing><p:tnLst/></p:timing></p:sld>")
    name="ppt/slides/slide2.xml"
    frames=(f'<p:sp><p:txBody><a:p><a:r><a:t>补充说明</a:t></a:r></a:p></p:txBody></p:sp>'
            f'<p:graphicFrame><a:graphic><a:graphicData uri="{chart}"><c:chart xmlns:c="{chart}" r:id="rChart"/>'
            f'</a:graphicData></a:graphic></p:graphicFrame><p:graphicFrame><a:graphic><a:graphicData uri="{diagram}"/>'
            '</a:graphic></p:graphicFrame>')
    parts[name]=parts[name].replace(b'</p:spTree>',frames.encode()+b'</p:spTree>')
    name="ppt/slides/_rels/slide2.xml.rels"
    links=(f'<Relationship Id="rChart" Type="{rel}chart" Target="../charts/chart1.xml"/>'
           f'<Relationship Id="rExternal" Type="{rel}image" TargetMode="External" Target="https://example.invalid/never.png"/>')
    parts[name]=parts[name].replace(b'</Relationships>',links.encode()+b'</Relationships>')
    parts["ppt/charts/chart1.xml"]=(f'<c:chartSpace xmlns:c="{chart}"><c:chart><c:plotArea><c:barChart><c:ser>'
        '<c:cat><c:strLit><c:pt idx="0"><c:v>华南</c:v></c:pt></c:strLit></c:cat>'
        '<c:val><c:numLit><c:pt idx="0"><c:v>102</c:v></c:pt></c:numLit></c:val>'
        '</c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>').encode()
    parts["[Content_Types].xml"]=parts["[Content_Types].xml"].replace(b"</Types>",
        b'<Override PartName="/ppt/charts/chart1.xml" ContentType="application/vnd.openxmlformats-officedocument.drawingml.chart+xml"/></Types>')
    with ZipFile(path,"w",ZIP_DEFLATED) as z:
        for name,blob in parts.items():
            z.writestr(name,blob)
    return path


class Recovery(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)

    def test_headers(self):
        path=self.root/"image"
        with patch.dict(sys.modules,{"PIL":None}):
            path.write_bytes(_make_rgb_png(32,16))
            self.assertEqual(_personal.probe_image(path),dict(format="PNG",ext=".png",ratio=2))
            data=(ROOT/"assets/previews/blue_hour_lighthouse_coastal.jpg").read_bytes()
            path.write_bytes(data)
            ratio=_personal.probe_image(path)["ratio"]
            for order,magic in [("<",b"II"),(">",b"MM")]:
                exif=b"Exif\0\0"+magic+struct.pack(order+"HIHHHIHHI",42,8,1,0x112,3,1,6,0,0)
                path.write_bytes(data[:2]+b"\xff\xe1"+struct.pack(">H",2+len(exif))+exif+data[2:])
                self.assertAlmostEqual(_personal.probe_image(path)["ratio"],1/ratio)
            for blob in (b"bad",data[:256],_make_rgb_png()[:25],_make_rgb_png(0,1)):
                path.write_bytes(blob)
                with self.assertRaises(ValueError):
                    _personal.probe_image(path)

    def test_capabilities(self):
        with patch.object(doctor,"_probe_pkg",return_value={"installed":False}):
            caps=doctor.collect_environment_report()["capabilities"]
        for key in ("import_pptx_images","markdown_images"):
            self.assertTrue(caps[key]["ready"])
            self.assertEqual(caps[key]["probe"],"stdlib_headers")

    def test_recovery(self):
        src=legacy(self.root/"old.pptx")
        path=self.root/"project/deck.json"
        result=cli("from-pptx",src,"--out",path)
        doc=json.loads(path.read_bytes())
        manifest=doc["source_import"]["conservation_manifest"]
        self.assertEqual(result["conservation_manifest"],manifest)
        self.assertEqual(doc["intent"]["copy_policy"],"strict")
        self.assertEqual(doc["pages"][0]["source_refs"],["old.pptx#slide-1"])
        self.assertIn("原始口径",str(doc["pages"][0]["items"]))
        self.assertIn("停机",doc["pages"][0]["notes"])
        self.assertEqual(doc["pages"][1]["note"],"补充说明")
        self.assertEqual(len(list((path.parent/"media/pptx-import").glob("*.png"))),1)
        self.assertIn("slide_animations",manifest[0]["not_recovered"])
        self.assertTrue({"slide_master","SmartArt","external_media"}<=set(manifest[1]["not_recovered"]))
        self.assertEqual(manifest[1]["converted"]["chart_caches"],1)
        self.assertIn("未恢复原 Excel 工作簿与公式",str(result["warnings"]))
        cache=next(v for v in doc["assets"]["datasets"].values() if v["source_kind"]=="pptx_chart_cache")
        self.assertEqual(cache["rows"][1],["华南","102"])
        cli("validate",path)
        for cmd,flags in [("preview",[]),("export",["--no-browser"])]:
            report=cli(cmd,path,"--out-dir",self.root/cmd,*flags)
            self.assertTrue(report["content_conservation"]["ok"])
            self.assertEqual(report["native_charts"],0)

    def test_bad_image(self):
        path=self.root/"deck.json"
        report=cli("from-pptx",legacy(self.root/"bad.pptx",True),"--out",path)
        self.assertIn("unsupported_or_invalid_image",str(report["conservation_manifest"]))
        self.assertEqual(json.loads(path.read_bytes())["assets"]["images"],{})
        cli("export",path,"--out-dir",self.root/"out","--no-browser")

    def test_layout_change_keeps_reset(self):
        source=self.root/"test.md"
        path=self.root/"deck.json"
        source.write_text("# 标题\n## 测试\n普通正文","utf8")
        cli("from-markdown",source,"--out",path)
        doc=json.loads(path.read_bytes())
        doc["pages"][1]["alternate"]=True
        path.write_text(json.dumps(doc),"utf8")
        source.write_text("# 标题\n## 测试\n|名称|金额|\n|甲|5|","utf8")
        cli("from-markdown",source,"--out",path,"--existing",path)
        self.assertFalse(json.loads(path.read_bytes())["pages"][1]["alternate"])
