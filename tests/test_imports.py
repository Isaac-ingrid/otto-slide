"""Regression checks for local Studio intake and chart selection."""
import base64
import datetime
import io
from pathlib import Path
import sys
import unittest
from zipfile import ZipFile
from importlib.util import find_spec

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from _imports import cell_text,import_files
from _quick_charts import simple_chart
from studio import prepare


def item(name,raw):
    return dict(name=name,data=base64.b64encode(raw).decode())


@unittest.skipUnless(find_spec("PIL"), "Studio needs Pillow")
class Intake(unittest.TestCase):
    def test_quoted_csv(self):
        data=import_files([item("实收.csv",'渠道,实收金额\n东区,"1,234"\n北区,1300\n华南,1400'.encode())])
        self.assertEqual(prepare(dict(**data,auto_charts=True))["pages"][1]["layout"],"comparison")
        self.assertEqual(prepare(data)["pages"][1]["lines"][1],["东区","1,234"])

    def test_dates_codes_and_rates(self):
        self.assertEqual(cell_text(.0815,"0%"),"8.15%")
        self.assertEqual(cell_text(312,"000000"),"000312")
        self.assertEqual(cell_text(datetime.datetime(2027,1,3),"yyyy-mm-dd"),"2027-01-03")

    def test_series_guards(self):
        matrix=[["季度","客流量"],["一季度","125"],["二季度","174"],["三季度","182"]]
        self.assertEqual(simple_chart(matrix),"trend")
        for value in ("合计","小计"):
            self.assertIsNone(simple_chart(matrix+[[value,"481"]]))
        for value in ("","—","001","9%","-1"):
            self.assertIsNone(simple_chart(matrix+[["四季度",value]]))

    @unittest.skipUnless(find_spec("defusedxml"), "document dependencies unavailable")
    def test_office_blocks(self):
        buf=io.BytesIO()
        with ZipFile(buf,'w') as z:
            z.writestr("word/_rels/document.xml.rels",'<Relationships/>')
            z.writestr("word/document.xml",'''<w:document xmlns:w="urn:w"><w:body>
            <w:p><w:pPr><w:pStyle w:val="Title"/></w:pPr><w:r><w:t>资料</w:t></w:r></w:p>
            <w:p><w:r><w:t>仅限本周。</w:t></w:r></w:p>
            <w:tbl><w:tr><w:tc><w:t>事项</w:t></w:tc><w:tc><w:t>数量</w:t></w:tc></w:tr>
            <w:tr><w:tc><w:t>复核</w:t></w:tc><w:tc><w:t>18</w:t></w:tc></w:tr></w:tbl>
            </w:body></w:document>''')
        plan=prepare(import_files([item("原稿.docx",buf.getvalue())]))
        self.assertEqual(plan["pages"][0]["title"],"资料")
        self.assertEqual(plan["pages"][1]["lines"][1],["复核","18"])

    def test_bad_files(self):
        for name in ("空.docx","空.xls","不可读.png"):
            with self.assertRaises(ValueError):
                import_files([item(name,b"broken")])

    @unittest.skipUnless(find_spec("openpyxl") and find_spec("defusedxml"),"needs Excel dependencies")
    def test_missing_formula_result(self):
        stream=io.BytesIO()
        with ZipFile(stream,"w") as z:
            z.writestr("xl/worksheets/sheet1.xml",'<sheet xmlns="urn:w"><row><c r="D8"><f>SUM(A1:A3)</f><v/></c></row></sheet>')
        with self.assertRaisesRegex(ValueError,"D8"):
            import_files([item("金额.xlsx",stream.getvalue())])
