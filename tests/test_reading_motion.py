"""Keep table rows, workflow steps and dated events together on both stages."""
from html.parser import HTMLParser
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
from _brief import route, paginate
from _reading_motion import reading_cues, office_cues
from _edition_timing import NS
from quick_start import design, apply_brand, slide


class Reader(HTMLParser):
    def __init__(self):
        super().__init__()
        self.groups = {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "data-reading-group" in a:
            self.groups.setdefault(a["data-reading-group"], []).append(
                (tag, int(a["data-anim-delay"]), int(a["data-anim-dur"])))


class ReadingMotionTests(unittest.TestCase):
    def setUp(self):
        text=(ROOT/"assets/annual/review.md").read_text(encoding="utf8")
        self.plan = route("", text, compare=True)
        self.plan["pages"], _ = paginate("", text, self.plan)

    def render(self, n, key):
        page=self.plan["pages"][n-1]
        theme=design(key,self.plan["motion"])
        apply_brand(theme,{})
        anchors={}
        reader=Reader()
        reader.feed(slide(page,n,12,self.plan,key,theme,anchors)["html"])
        return reader.groups,anchors

    def test_row_sync_and_total(self):
        for key in self.plan["themes"]:
            for n in [5,11]:
                groups,_=self.render(n,key)
                self.assertEqual(len(groups),5)
                self.assertTrue(all(len(v)==1 and v[0][0]=="tr" for v in groups.values()))
                cues=reading_cues(self.plan["pages"][n-1],key,300)
                self.assertEqual(cues["table"].end,cues["row-4"].end)
                if n==11:
                    self.assertGreater(cues["row-4"].start,cues["row-3"].end)

    def test_html_and_office_groups(self):
        for key in self.plan["themes"]:
            for n,name,size in [(6,"step",4),(12,"event",3)]:
                groups,anchors=self.render(n,key)
                cues=reading_cues(self.plan["pages"][n-1],key,300)
                tree=ET.Element("slide")
                shapes=ET.SubElement(ET.SubElement(tree,"{"+NS["p"]+"}cSld"),"{"+NS["p"]+"}spTree")
                expected=[]
                for i,((x,y),group) in enumerate(reversed(list(anchors.items()))):
                    # Reverse the shape order to exercise geometry-based binding.
                    elem=ET.fromstring(f'<p:sp xmlns:p="{NS["p"]}" xmlns:a="{NS["a"]}">'
                        f'<p:nvSpPr><p:cNvPr id="{i+2}"/></p:nvSpPr>'
                        f'<p:spPr><a:xfrm><a:off x="{x*6350}" y="{y*6350}"/></a:xfrm></p:spPr></p:sp>')
                    shapes.append(elem)
                    c=cues[group]
                    expected.append((c.start,c.duration,str(i+2),c.effect))
                self.assertCountEqual(office_cues(tree,cues,anchors,[],245,"fade"),expected)
                for group, members in groups.items():
                    if group.startswith(name):
                        self.assertEqual(len(members),size)
                    self.assertEqual({v[1:] for v in members},{(cues[group].start,cues[group].duration)})
                if n==12:
                    self.assertLessEqual(abs(cues["event-1"].start-cues["path"].end),1)

    def test_no_motion(self):
        self.plan["motion"]="无"
        for n in [5,6,11,12]:
            self.assertEqual(self.render(n,"swiss"),({},{}))
