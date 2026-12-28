"""Browser marks and Office builds must share a clock and native target IDs."""
import sys
from pathlib import Path
from html.parser import HTMLParser
import unittest
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from _brief import paginate, route
from _chart_motion import chart_cues, point_cue, segment_cue
from _edition_timing import _timing, NS
from quick_start import slide, design, apply_brand


class Groups(HTMLParser):
    def __init__(self):
        super().__init__()
        self.groups = {}

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "data-chart-group" in a:
            self.groups.setdefault(a["data-chart-group"], []).append(
                (tag,a["data-anim-delay"],a["data-anim-dur"]))


class ChartMotionTests(unittest.TestCase):
    def test_node_times(self):
        for key in ("swiss","consult","deep-aurora"):
            for duration in (300,460,680):
                trend = chart_cues("trend", key, 4, duration)
                self.assertLess(trend[0].start, trend[1].start)
                for series in trend:
                    for i in range(3):
                        self.assertEqual(segment_cue(series,i,4).end,point_cue(series,i+1,4).start)
                bridge=chart_cues("bridge",key,4,duration)
                self.assertTrue(all(a.end<=b.start for a,b in zip(bridge,bridge[1:])))
                self.assertEqual(chart_cues("bridge",key,4,0),[])

    def test_html_sync(self):
        text=(ROOT/"assets/annual/review.md").read_text(encoding="utf8")
        plan=route("",text,compare=True)
        plan["pages"],_=paginate("",text,plan)
        for key in plan["themes"]:
            theme=design(key,plan["motion"])
            apply_brand(theme,{})
            for i, expected in ((3,8),(4,6),(9,4)):
                parser=Groups()
                parser.feed(slide(plan["pages"][i-1],i,12,plan,key,theme)["html"])
                pairs=[g for g in parser.groups.values() if any(t[0]=="p" for t in g)]
                self.assertEqual(len(pairs),expected)
                for mark,number in pairs:
                    self.assertEqual(mark[1:],number[1:])

    def test_office_builds(self):
        for layout,kind,n in [("comparison","category",3),("trend","series",2),("bridge","category",4)]:
            cues=chart_cues(layout,"consult",4 if layout=="trend" else n,300)
            xml=_timing([(0,245,"2","fade")],chart_builds={"7":(kind,cues)})
            root=ET.fromstring(f'<p:sld xmlns:p="{NS["p"]}" xmlns:a="{NS["a"]}">{xml}</p:sld>')
            self.assertEqual(root.find(".//a:bldChart",NS).get("bld"),kind)
            self.assertEqual([p.get("spid") for p in root.findall(".//p:bldP",NS)],["2"])
            targets=root.findall(".//p:animEffect//a:chart",NS)
            self.assertEqual([int(t.get(kind+"Idx")) for t in targets],list(range(n)))
            self.assertTrue(all(t.get("bldStep")==kind for t in targets))
