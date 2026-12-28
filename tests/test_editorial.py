"""Check extraction, context retention and layout rhythm on unformatted input."""
from pathlib import Path
import sys
import unittest
import re

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from _outline_fixture import prepare
from _reading_motion import page_transition
from _editorial import overview

MEMO = """渠道项目会议纪要
一、试点复盘
本次会议讨论渠道项目的试点结果。会议室设在园区的东侧，大家提前到了现场。主持人先向到场同事介绍了会议安排。试点收入为 1,230.50 万元，同比下降 2.7%。该数据仅统计已结算订单，不含退款。暂未批准正式推广。
二、行动项
会上讨论了后续安排。参会同事依次作了自我介绍。记录员将发言稿按顺序整理后放在桌上。李敏负责在 2027 年 1 月 8 日前交付报告。如未通过审核，不得扩大试点。费用上限为十二万元。"""


def visible(plan):
    return "".join("".join(p["runs"]) for p in plan["pages"] if "runs" in p)


class Editorial(unittest.TestCase):
    def test_protected_facts(self):
        plan=prepare(dict(content=MEMO))
        self.assertEqual(plan["pages"][0]["title"],"渠道项目会议纪要")
        self.assertTrue(any("".join(p.get("runs", [])) != p.get("source", "") for p in plan["pages"]))
        for phrase in ("1,230.50 万元","同比下降 2.7%","不含退款","暂未批准","李敏负责","2027 年 1 月 8 日","如未通过审核，不得扩大试点","十二万元"):
            self.assertIn(phrase,visible(plan))
        self.assertNotIn("会议室设在",visible(plan))
        self.assertIn("会议室设在",plan["pages"][1]["source"])

    def test_complete_original(self):
        plan=prepare(dict(content=MEMO,full_text=True))
        self.assertTrue(all("".join(p["runs"]) == p["source"] for p in plan["pages"] if "runs" in p))
        original="".join(MEMO.splitlines()[2::2])
        self.assertEqual(visible(plan),original)

    def test_numeric_preservation(self):
        for density in ("精简","标准","详细"):
            body=("预计到期日为 2027-06-15。样本 A-123 共 3,760 份，变化 -4.12%。"
                  "前期进行了充分的交流。预算为人民币￥3.5 万元。")*13
            plan=prepare(dict(content="# 通报\n## 进度\n"+body,density=density))
            self.assertEqual(re.findall(r"\d+",visible(plan)),re.findall(r"\d+",body))
            self.assertEqual("".join(p["source"] for p in plan["pages"][1:]),body)

    def test_status(self):
        rows=[["项目","状态"]]+[[str(i),"通过" if i%2 else "待定"] for i in range(9)]
        self.assertEqual(overview(rows),[("记录总数","9"),("待定","5"),("通过","4")])
        self.assertIsNone(overview(rows+[["分区小计","通过"]]))
        self.assertIsNone(overview(rows+[["乙",""]]))

    def test_table_rhythm(self):
        data="名称\t数量\n"+"测试\t5\n"*12
        a,b=prepare(dict(content=data))["pages"][1:3]
        self.assertLess(page_transition(b,"consult",300)[1],page_transition(a,"consult",300)[1])
        self.assertEqual(page_transition(b,"consult",0),("none",0))

    def test_valid_references(self):
        body="申请人提交了盖章的材料。"+"当天大厅比较安静。"*8+"现场的审批人员检查了申请人的身份证明。这项检查必须保留。"
        text=visible(prepare(dict(content=body)))
        self.assertIn("检查了申请人的身份证明。这项检查必须保留。",text)
