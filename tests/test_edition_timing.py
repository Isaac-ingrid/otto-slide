"""Regression checks for editable photo layers and native drawing effects."""
from pathlib import Path
import sys
import unittest
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from _edition_timing import NS, _cues, _photo_layer, _separate_lines, _timing


def xml(fragment):
    ns = " ".join(f'xmlns:{key}="{uri}"' for key, uri in NS.items())
    return ET.fromstring(f"<root {ns}>{fragment}</root>")


class EditionAnimationTests(unittest.TestCase):
    def test_camera_moves_only_the_photo(self):
        slide = xml('<p:cSld name="海岸"><p:bg><p:bgPr><a:blipFill><a:blip r:embed="rId1"/>'
                    '</a:blipFill></p:bgPr></p:bg><p:spTree><p:nvGrpSpPr/><p:grpSpPr/>'
                    '<p:sp><p:cNvPr id="2" name="Title 1"/><a:off x="300" y="400"/>'
                    '<a:t>潮线以外</a:t></p:sp></p:spTree></p:cSld>')
        tree = slide.find(".//p:spTree", NS)
        _photo_layer(slide, tree, (12192000, 6858000), 3)
        timing = xml(_timing(_cues(tree, "coast", 1)))
        self.assertEqual(tree[2].tag, "{%s}pic" % NS["p"])
        self.assertEqual(tree[2].find(".//a:blip", NS).get("{%s}embed" % NS["r"]), "rId1")
        self.assertEqual(tree[3].find("a:t", NS).text, "潮线以外")
        scale = timing.find(".//p:animScale", NS)
        self.assertEqual(scale.find(".//p:spTgt", NS).get("spid"), "3")
        self.assertEqual(scale.find(".//p:cTn", NS).get("dur"), "4800")
        self.assertAlmostEqual(int(tree[2].find(".//a:ext", NS).get("cx")) *
                               int(scale.find("p:by", NS).get("x")) / 100000, 12192000, delta=80)

    def test_wide_label_does_not_spin(self):
        tree = xml('<p:sp><p:cNvPr id="2" name="SVG Label 2"/><a:off x="0" y="2500000"/>'
                   '<a:ext cx="1900000" cy="300000"/><a:rPr sz="1708"/></p:sp>')
        self.assertEqual(list(_cues(tree, "dial", 3))[0][-1], "fade")

    def test_callouts_are_independent_and_keep_coordinates(self):
        tree = xml('<p:sp><p:cNvPr id="4" name="SVG path 4"/><a:off x="100" y="200"/>'
                   '<a:ext cx="1000" cy="500"/><a:custGeom><a:pathLst><a:path w="100" h="50">'
                   '<a:moveTo><a:pt x="42" y="0"/></a:moveTo><a:lnTo><a:pt x="0" y="0"/></a:lnTo>'
                   '<a:moveTo><a:pt x="58" y="20"/></a:moveTo><a:lnTo><a:pt x="100" y="50"/></a:lnTo>'
                   '</a:path></a:pathLst></a:custGeom></p:sp>')
        _separate_lines(tree, 5)
        self.assertEqual(tree[1].find("a:off", NS).attrib, {"x": "680", "y": "400"})
        cues = list(_cues(tree, "dial", 3))
        self.assertEqual([c[2:] for c in cues], [(4, "wipe(right)"), (5, "wipe(left)")])
        self.assertLess(cues[0][0], cues[1][0])
