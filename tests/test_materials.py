"""Content-preservation regressions for imported Chinese material."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from _outline_fixture import prepare


class Materials(unittest.TestCase):
    def pages(self, text, **opts):
        return prepare(dict(content="# 演示\n## 明细\n"+text, **opts))["pages"][1:]

    def test_long_copy(self):
        text = "本周先测试导入流程，再逐项复核数据。"*50
        for density in ("精简","标准","详细"):
            pages = self.pages(text,density=density)
            self.assertEqual("".join(p["lines"][0] for p in pages),text)
            self.assertTrue(all(p["layout"]=="prose" for p in pages))

    def test_table_roundtrip(self):
        for n in (2,6,7,8,12,24):
            rows = [[f"列{j}" for j in range(n)]]
            rows.extend([[f"{i}-{j}" for j in range(n)] for i in range(11)])
            pages = self.pages("\n".join("\t".join(r) for r in rows))
            actual = {}
            for page in pages:
                self.assertEqual(page["layout"],"table")
                self.assertEqual(page["columns"][0],0)
                self.assertEqual(page["lines"][0],[rows[0][j] for j in page["columns"]])
                for row in page["lines"][1:]:
                    for j,value in zip(page["columns"][1:], row[1:]):
                        self.assertNotIn((row[0],j),actual)
                        actual[row[0],j] = value
            self.assertEqual(actual,{(r[0],j):r[j] for r in rows[1:] for j in range(1,n)})

    def test_quoted_excel(self):
        pages = self.pages('项目\t差异\t备注\n甲\t-2\t"按 A|B\n分组"\n乙\t0\t\n后续复核')
        self.assertEqual(pages[0]["lines"][1:], [["甲","-2","按 A|B 分组"],["乙","0",""]])
        self.assertEqual(pages[-1]["lines"],["后续复核"])

    def test_multiline_notes(self):
        text = "有新增需求时，请及时与客户确认范围。"*8
        tables = self.pages("说明\n编号\t备注\n甲\t"+text)
        rows = [r for p in tables for r in p["lines"][1:]]
        self.assertTrue(all(r[0]=="甲" for r in rows))
        self.assertEqual("".join(r[1] for r in rows),text)

    def test_photo_and_table(self):
        pages = self.pages("【插图 1】\n一张照片\n区域\t户数\n东\t4",images={"【插图 1】":True})
        self.assertEqual([p["layout"] for p in pages],["photo","table"])

    def test_bad_table(self):
        with self.assertRaisesRegex(ValueError,"第 2 行"):
            self.pages("区域\t复核\t总数\n北\t12")
