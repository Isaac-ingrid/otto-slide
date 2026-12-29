"""Studio inputs and synchronized feature spreads."""
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree as ET
from html.parser import HTMLParser

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from studio import prepare
from _reading_motion import page_transition, transition_xml, reading_cues
from quick_start import design, apply_brand, slide


class Marks(HTMLParser):
    def __init__(self):
        super().__init__()
        self.groups={}

    def handle_starttag(self, tag, attrs):
        attrs=dict(attrs)
        if name:=attrs.get("data-reading-group"):
            self.groups.setdefault(name,[]).append((int(attrs["data-anim-delay"]),int(attrs["data-anim-dur"])))


class StudioTests(unittest.TestCase):
    def setUp(self):
        self.plan=prepare(dict(content=(ROOT/"assets/annual/review.md").read_text(encoding="utf8"),compare=True))

    def test_paste_and_validation(self):
        plan=prepare(dict(content="# 计划\n## 进度\n区域\t计划\t结果\n一部\t12\t10\n二部\t8\t8"))
        self.assertEqual(plan["pages"][1]["layout"],"table")
        self.assertEqual(plan["pages"][1]["lines"][1],["一部","12","10"])
        with self.assertRaises(ValueError):
            prepare(dict(content=""))
        with self.assertRaises(ValueError):
            prepare(dict(content="# 汇报",theme="unknown"))

    def test_independent_playback(self):
        plan=prepare(dict(brief="不要转场",content="# 汇报",motion="增强"))
        self.assertEqual((plan["transition"],plan["motion"]),("无","增强"))
        plan=prepare(dict(brief="只保留转场",content="# 汇报",transition="推入"))
        self.assertEqual((plan["transition"],plan["motion"]),("推入","无"))
        with self.assertRaises(ValueError):
            prepare(dict(content="# 汇报",transition="invalid"))

    def test_shared_beats(self):
        for key in self.plan["themes"]:
            theme=design(key,"轻量")
            apply_brand(theme,{})
            for number in (1,2,8,12):
                page=self.plan["pages"][number-1]
                anchors={}
                result=slide(page,number,12,self.plan,key,theme,anchors)
                cue=reading_cues(page,key,300)
                marks=Marks()
                marks.feed(result["html"])
                self.assertTrue(marks.groups)
                for group,pairs in marks.groups.items():
                    self.assertEqual(set(pairs),{(cue[group].start,cue[group].duration)})
                    self.assertEqual(len(pairs),list(anchors.values()).count(group))
                if number==8:
                    for index in range(3):
                        self.assertGreaterEqual(len(marks.groups[f"goal-{index}"]),2)
                if number==12:
                    self.assertLess(cue["event-1"].start,cue["summary"].start)

    def test_transition_parity(self):
        for key in self.plan["themes"]:
            for i,page in enumerate(self.plan["pages"],1):
                kind,ms=page_transition(page,key,300,i==12)
                xml=ET.fromstring('<s xmlns:p="urn:pres">'+transition_xml(kind,ms)+'</s>')[0]
                self.assertEqual(xml[0].tag,"{urn:pres}"+kind)
                self.assertEqual(int(xml.get("{http://schemas.microsoft.com/office/powerpoint/2010/main}dur")),ms)
                self.assertEqual(transition_xml(*page_transition(page,key,0)),"")
                self.assertFalse(reading_cues(page,key,0))
