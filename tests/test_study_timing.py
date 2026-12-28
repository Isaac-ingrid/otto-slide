"""Integration tests for animated native chart components."""
from pathlib import Path
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import preview_study as study
from _study_timing import NS, animate_study, synchronized_copy


class StudyTimingTest(unittest.TestCase):
    def test_chart_labels_use_one_native_build(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            html, deck, sync = (folder / n for n in ("index.html", "slides.pptx", "sync.pptx"))
            cfg = folder / "theme.json"
            cfg.write_text('{"visual_style":"cobalt","motion":"cinematic"}', encoding="utf8")
            study.deck_shell.assemble_from_slides_dir(
                study._VS_ROOT / "layouts", html,
                theme_path=cfg)
            report = study.html_to_pptx.compile_html_to_pptx(html, deck, do_audit=True)
            self.assertTrue(report["ok"])
            original = study.inspect_deck(deck)
            animate_study(deck, "cobalt")
            synchronized_copy(deck, sync)
            for path in (deck, sync):
                self.assertEqual(original, study.inspect_deck(path))
                with ZipFile(path) as archive:
                    for page, name, terms in (
                        (3, "证据 1", ("2.1", "OAUTH", "PKCE")),
                        (6, "仪表读数与说明", ("99.4%", "GUARD PASS")),
                        (7, "耗时数值与标签 2", ("-190ms", "目录剪枝")),
                    ):
                        root = ET.fromstring(archive.read(f"ppt/slides/slide{page}.xml"))
                        group = next(g for g in root.findall(".//p:grpSp", NS)
                                     if g.find("p:nvGrpSpPr/p:cNvPr", NS).get("name") == name)
                        for term in terms:
                            self.assertIn(term, "".join(group.itertext()))
                        target = group.find("p:nvGrpSpPr/p:cNvPr", NS).get("id")
                        effects = root.findall(".//p:animEffect", NS)
                        self.assertEqual(sum(e.find(".//p:spTgt", NS).get("spid") == target
                                             for e in effects), 1)
                        if path == sync:
                            for effect in effects:
                                self.assertEqual(effect.get("filter"), "fade")
                                self.assertEqual(effect.find(".//p:cTn", NS).get("dur"), "520")
                            for cue in root.findall(".//p:cTn[@presetClass='entr']", NS):
                                self.assertEqual(cue.find("p:stCondLst/p:cond", NS).get("delay"), "0")
