"""Exercise the actual Chromium-to-editable-PPTX conversion seam."""
from pathlib import Path
import posixpath
import struct
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from zipfile import ZipFile
import zlib

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import deck_shell
import html_to_pptx as exporter
from verify_deck import verify_deliverables


class TestPptxDomText(unittest.TestCase):
    @unittest.skipUnless(exporter.HAS_PLAYWRIGHT, 'Playwright not installed')
    def test_positioned_labels_and_wrapped_inline_copy_are_editable(self):
        if not exporter.ru.find_browser() and not exporter.ru.find_playwright_cached_chromium():
            self.skipTest('Chromium not installed')
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / 'input.html'
            target = Path(td) / 'export.pptx'
            deck_shell.compose_deck_file([{
                'slide_number': 1,
                'html': '''<div style="position:absolute;left:100px;top:100px">产品简报</div>
                <h1 style="position:absolute;left:100px;top:220px">Editable<br><span style="color:#217542">architecture</span></h1>
                <div style="position:absolute;left:930px;top:410px;font:700 44px Arial;color:#123456"><strong>本机连接器</strong></div>
                <p style="position:absolute;left:100px;top:720px;width:360px;font:36px Arial">Independent reviewers confirm the complete workflow</p>
                <svg viewBox="0 0 400 220" role="img" aria-labelledby="s1t s1d" style="position:absolute;left:930px;top:540px;width:400px;height:220px">
                  <title id="s1t">Status diagram</title><desc id="s1d">One status label</desc>
                  <text x="20" y="80" font-size="32" fill="#123456">Diagram status</text>
                </svg><div hidden>Should not export</div>''',
                'notes': 'Speaker note',
            }], source)
            result = exporter.compile_html_to_pptx(source, target)
            self.assertEqual(result['mode'], 'dom-playwright', result)
            self.assertTrue(result['ok'], result)
            parity = verify_deliverables(source, pptx_path=target, skip_render=True)
            self.assertTrue(parity['verification_ok'], parity['issues'])
            with ZipFile(target) as zipf:
                xml = ET.fromstring(zipf.read('ppt/slides/slide1.xml'))
            ns = {'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
                  'p': 'http://schemas.openxmlformats.org/presentationml/2006/main'}
            shapes = {''.join(n.text or '' for n in s.findall('.//a:t', ns)): s
                      for s in xml.findall('.//p:sp', ns)}
            label = shapes['本机连接器']
            off = label.find('p:spPr/a:xfrm/a:off', ns)
            self.assertAlmostEqual(int(off.get('x')) / 6350, 930, delta=1)
            self.assertEqual(label.find('.//a:rPr/a:solidFill/a:srgbClr', ns).get('val'), '123456')
            self.assertEqual(shapes['architecture'].find('.//a:rPr/a:solidFill/a:srgbClr', ns).get('val'), '217542')
            self.assertIn('Diagram status', shapes)
            self.assertNotIn('Should not export', shapes)
            self.assertGreater(len(shapes), 5, 'wrapped paragraph should retain its rendered lines')

    @staticmethod
    def _make_png(rgb: bytes, w: int = 16, h: int = 16) -> bytes:
        def _chunk(tag: bytes, payload: bytes) -> bytes:
            crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
            return struct.pack('>I', len(payload)) + tag + payload + struct.pack('>I', crc)
        ihdr = struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0)
        idat = zlib.compress(b''.join(b'\x00' + (rgb * w) for _ in range(h)))
        return b'\x89PNG\r\n\x1a\n' + _chunk(b'IHDR', ihdr) + _chunk(b'IDAT', idat) + _chunk(b'IEND', b'')

    @staticmethod
    def _inspect_slide_xml(zipf: ZipFile, slide_num: int) -> dict:
        ns = {
            'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
            'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
            'mc': 'http://schemas.openxmlformats.org/markup-compatibility/2006',
            'p159': 'http://schemas.microsoft.com/office/powerpoint/2015/09/main',
        }
        raw = zipf.read(f'ppt/slides/slide{slide_num}.xml').decode('utf-8')
        root = ET.fromstring(raw)
        named_shapes: list[tuple[str, str, str]] = []
        for sp in root.findall('.//p:sp', ns):
            cnv = sp.find('p:nvSpPr/p:cNvPr', ns)
            ph = sp.find('p:nvSpPr/p:nvPr/p:ph', ns)
            name = cnv.get('name', '') if cnv is not None else ''
            ph_type = ph.get('type', '') if ph is not None else ''
            text = ''.join(n.text or '' for n in sp.findall('.//a:t', ns))
            named_shapes.append((name, text, ph_type))
        rels_path = f'ppt/slides/_rels/slide{slide_num}.xml.rels'
        rel_targets = {}
        if rels_path in zipf.namelist():
            for rel in ET.fromstring(zipf.read(rels_path)):
                if rel.get('Id') and rel.get('Target'):
                    rel_targets[rel.get('Id')] = posixpath.normpath(posixpath.join('ppt/slides', rel.get('Target')))
        r_embed = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed'
        pics: list[dict] = []
        pic_names: list[str] = []
        for pic in root.findall('.//p:pic', ns):
            cnv = pic.find('p:nvPicPr/p:cNvPr', ns)
            pname = cnv.get('name', '') if cnv is not None else ''
            pic_names.append(pname)
            blip = pic.find('p:blipFill/a:blip', ns)
            rid = blip.get(r_embed, '') if blip is not None else ''
            mpath = rel_targets.get(rid, '')
            mbytes = zipf.read(mpath) if mpath and mpath in zipf.namelist() else b''
            pics.append({'name': pname, 'rid': rid, 'media_path': mpath, 'media_bytes': mbytes})
        return {
            'raw': raw,
            'shapes': named_shapes,
            'pics': pics,
            'bang_shapes': [(n, t, ph) for n, t, ph in named_shapes if n.startswith('!!')],
            'bang_pics': [n for n in pic_names if n.startswith('!!')],
            'has_morph_xml': root.find('.//p159:morph', ns) is not None,
            'has_direct_fade': root.find('p:transition/p:fade', ns) is not None,
            'has_any_transition': (
                root.find('p:transition', ns) is not None
                or root.find('mc:AlternateContent', ns) is not None
            ),
        }

    @unittest.skipUnless(exporter.HAS_PLAYWRIGHT, 'Playwright not installed')
    def test_morph_exact_single_textbox_pairing_and_heading_anchor(self):
        if not exporter.ru.find_browser() and not exporter.ru.find_playwright_cached_chromium():
            self.skipTest('Chromium not installed')
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / 'paired.html'
            target = Path(td) / 'paired.pptx'
            deck_shell.compose_deck_file([
                {
                    'slide_number': 1,
                    'transition': 'none',
                    'html': '''<div>
                        <h1 data-morph-id="deck-hero" style="white-space:nowrap">服务器负责协调</h1>
                        <div class="coord"><span>02 / 协调</span><strong data-morph-id="steward">Steward</strong><p>事项账本、排期与派发</p></div>
                    </div>''',
                },
                {
                    'slide_number': 2,
                    'transition': 'morph',
                    'html': '''<div>
                        <h2 data-morph-id="deck-hero" style="white-space:nowrap">以导出功能为例</h2>
                        <div class="coord"><span>协调同一事项</span><strong data-morph-id="steward">Steward</strong><p>定顺序、收汇报、安排复核</p></div>
                    </div>''',
                },
            ], source)
            result = exporter.compile_html_to_pptx(source, target)
            self.assertEqual(result['mode'], 'dom-playwright', result)
            self.assertTrue(result['ok'], result)
            self.assertEqual(result['diagnostics'], [])
            self.assertEqual(result['audit']['morph_transitions'], 1)
            parity = verify_deliverables(source, pptx_path=target, skip_render=True)
            self.assertTrue(parity['verification_ok'], parity['issues'])

            with ZipFile(target) as zipf:
                s1 = self._inspect_slide_xml(zipf, 1)
                s2 = self._inspect_slide_xml(zipf, 2)

            self.assertFalse(s1['has_morph_xml'])
            self.assertTrue(s2['has_morph_xml'])
            s1_steward = [t for n, t, _ in s1['bang_shapes'] if n == '!!steward']
            s2_steward = [t for n, t, _ in s2['bang_shapes'] if n == '!!steward']
            self.assertEqual(s1_steward, ['Steward'])
            self.assertEqual(s2_steward, ['Steward'])
            self.assertEqual([(t, ph) for n, t, ph in s1['bang_shapes'] if n == '!!deck-hero'], [('服务器负责协调', 'title')])
            self.assertEqual([(t, ph) for n, t, ph in s2['bang_shapes'] if n == '!!deck-hero'], [('以导出功能为例', 'title')])

            # Also verify live Chromium DOM path preserves single-image <img data-morph-id="..."> pairing
            (Path(td) / 'hero.png').write_bytes(self._make_png(b'\x22\x88\x44', 16, 16))

            img_html = Path(td) / 'img-paired.html'
            img_pptx = Path(td) / 'img-paired.pptx'
            deck_shell.compose_deck_file([
                {'slide_number': 1, 'transition': 'none', 'html': '<h1>Image A</h1><img src="hero.png" data-morph-id="hero-img" style="width:240px;height:160px" alt="hero"/>'},
                {'slide_number': 2, 'transition': 'auto', 'html': '<h2>Image B</h2><img src="hero.png" data-morph-id="hero-img" style="width:360px;height:240px" alt="hero"/>'},
            ], img_html)
            img_res = exporter.compile_html_to_pptx(img_html, img_pptx)
            self.assertEqual(img_res['mode'], 'dom-playwright')
            self.assertTrue(img_res['ok'], img_res)
            self.assertEqual(img_res['diagnostics'], [])
            self.assertEqual(img_res['audit']['morph_transitions'], 1)
            with ZipFile(img_pptx) as zipf:
                is1 = self._inspect_slide_xml(zipf, 1)
                is2 = self._inspect_slide_xml(zipf, 2)
            self.assertEqual(is1['bang_pics'], ['!!hero-img'])
            self.assertEqual(is2['bang_pics'], ['!!hero-img'])
            self.assertFalse(is1['has_morph_xml'])
            self.assertTrue(is2['has_morph_xml'])

    @unittest.skipUnless(exporter.HAS_PLAYWRIGHT, 'Playwright not installed')
    def test_morph_rejects_ambiguous_duplicate_unpaired_and_respects_none_transition(self):
        if not exporter.ru.find_browser() and not exporter.ru.find_playwright_cached_chromium():
            self.skipTest('Chromium not installed')
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # 1. Container with multiple child text candidates -> no silent first-child !!steward, explicit morph degrades to fade
            multi_html = root / 'multi.html'
            multi_pptx = root / 'multi.pptx'
            deck_shell.compose_deck_file([
                {
                    'slide_number': 1,
                    'transition': 'none',
                    'html': '<div data-morph-id="steward"><span>02 / 协调</span><strong>Steward</strong><p>事项账本</p></div>',
                },
                {
                    'slide_number': 2,
                    'transition': 'morph',
                    'html': '<div data-morph-id="steward"><span>协调同一事项</span><strong>Steward</strong><p>定顺序</p></div>',
                },
            ], multi_html)
            res_multi = exporter.compile_html_to_pptx(multi_html, multi_pptx)
            self.assertTrue(res_multi['ok'], res_multi)
            self.assertEqual(res_multi['audit']['morph_transitions'], 0)
            self.assertTrue(verify_deliverables(multi_html, pptx_path=multi_pptx, skip_render=True)['verification_ok'])
            with ZipFile(multi_pptx) as zipf:
                ms1 = self._inspect_slide_xml(zipf, 1)
                ms2 = self._inspect_slide_xml(zipf, 2)
            self.assertEqual(ms1['bang_shapes'], [])
            self.assertEqual(ms2['bang_shapes'], [])
            self.assertFalse(ms2['has_morph_xml'])
            self.assertTrue(ms2['has_direct_fade'])
            multi_reasons = {(d['slide'], d['morph_id'], d['reason']) for d in res_multi['diagnostics']}
            self.assertIn((1, 'steward', 'multiple_candidates'), multi_reasons)
            self.assertIn((2, 'steward', 'multiple_candidates'), multi_reasons)
            self.assertIn((2, 'steward', 'no_valid_morph_pair'), multi_reasons)

            # 2. Text element split into multiple exported text boxes (line wrap & inline break)
            split_html = root / 'split.html'
            split_pptx = root / 'split.pptx'
            deck_shell.compose_deck_file([
                {
                    'slide_number': 1,
                    'transition': 'none',
                    'html': '''<h1 data-morph-id="split-head">First line<br><span>Second line</span></h1>
                        <p data-morph-id="wrapped" style="width:180px;font:36px Arial">Wrapped paragraph split across rendered lines</p>''',
                },
                {
                    'slide_number': 2,
                    'transition': 'auto',
                    'html': '<h2 data-morph-id="split-head" style="white-space:nowrap">Compact head</h2><p data-morph-id="wrapped" style="white-space:nowrap">Compact copy</p>',
                },
            ], split_html)
            res_split = exporter.compile_html_to_pptx(split_html, split_pptx)
            self.assertTrue(res_split['ok'], res_split)
            self.assertEqual(res_split['audit']['morph_transitions'], 0)
            self.assertTrue(verify_deliverables(split_html, pptx_path=split_pptx, skip_render=True)['verification_ok'])
            with ZipFile(split_pptx) as zipf:
                self.assertEqual(self._inspect_slide_xml(zipf, 1)['bang_shapes'], [])
                self.assertEqual(self._inspect_slide_xml(zipf, 2)['bang_shapes'], [])
                self.assertFalse(self._inspect_slide_xml(zipf, 2)['has_morph_xml'])
            split_reasons = {(d['slide'], d['morph_id'], d['reason']) for d in res_split['diagnostics']}
            self.assertIn((1, 'split-head', 'split_text_boxes'), split_reasons)
            self.assertIn((1, 'wrapped', 'split_text_boxes'), split_reasons)

            # 3. Duplicate data-morph-id on the same slide
            dup_html = root / 'dup.html'
            dup_pptx = root / 'dup.pptx'
            deck_shell.compose_deck_file([
                {
                    'slide_number': 1,
                    'transition': 'none',
                    'html': '<div><strong data-morph-id="dup">Alpha</strong><strong data-morph-id="dup">Beta</strong></div>',
                },
                {
                    'slide_number': 2,
                    'transition': 'auto',
                    'html': '<div><strong data-morph-id="dup">Alpha</strong></div>',
                },
            ], dup_html)
            res_dup = exporter.compile_html_to_pptx(dup_html, dup_pptx)
            self.assertTrue(res_dup['ok'], res_dup)
            self.assertEqual(res_dup['audit']['morph_transitions'], 0)
            self.assertTrue(verify_deliverables(dup_html, pptx_path=dup_pptx, skip_render=True)['verification_ok'])
            with ZipFile(dup_pptx) as zipf:
                self.assertEqual(self._inspect_slide_xml(zipf, 1)['bang_shapes'], [])
                self.assertEqual(self._inspect_slide_xml(zipf, 2)['bang_shapes'], [])
            dup_reasons = {(d['slide'], d['morph_id'], d['reason']) for d in res_dup['diagnostics']}
            self.assertIn((1, 'dup', 'duplicate_morph_id'), dup_reasons)

            # 4. Single-sided anchor with explicit transition='morph' -> degrades to fade, morph_transitions == 0
            solo_html = root / 'solo.html'
            solo_pptx = root / 'solo.pptx'
            deck_shell.compose_deck_file([
                {
                    'slide_number': 1,
                    'transition': 'none',
                    'html': '<div><strong data-morph-id="solo-anchor">Steward</strong></div>',
                },
                {
                    'slide_number': 2,
                    'transition': 'morph',
                    'html': '<div><strong>Steward</strong></div>',
                },
            ], solo_html)
            res_solo = exporter.compile_html_to_pptx(solo_html, solo_pptx)
            self.assertTrue(res_solo['ok'], res_solo)
            self.assertEqual(res_solo['audit']['morph_transitions'], 0)
            self.assertFalse(res_solo['compiled_slides'][1]['morph'])
            self.assertEqual(res_solo['compiled_slides'][1]['transition'], 'fade')
            self.assertTrue(verify_deliverables(solo_html, pptx_path=solo_pptx, skip_render=True)['verification_ok'])
            with ZipFile(solo_pptx) as zipf:
                ss1 = self._inspect_slide_xml(zipf, 1)
                ss2 = self._inspect_slide_xml(zipf, 2)
            self.assertEqual(ss1['bang_shapes'], [])
            self.assertEqual(ss2['bang_shapes'], [])
            self.assertFalse(ss2['has_morph_xml'])
            self.assertTrue(ss2['has_direct_fade'])
            solo_reasons = {(d['slide'], d['morph_id'], d['reason']) for d in res_solo['diagnostics']}
            self.assertIn((2, 'solo-anchor', 'unpaired_morph_id'), solo_reasons)

            # 5. Target slide transition='none' must never write Morph even when valid IDs match
            none_html = root / 'none.html'
            none_pptx = root / 'none.pptx'
            deck_shell.compose_deck_file([
                {
                    'slide_number': 1,
                    'transition': 'none',
                    'html': '<div><strong data-morph-id="steward">Steward</strong></div>',
                },
                {
                    'slide_number': 2,
                    'transition': 'auto',
                    'html': '<div><strong data-morph-id="steward">Steward</strong></div>',
                },
                {
                    'slide_number': 3,
                    'transition': 'none',
                    'html': '<div><strong data-morph-id="steward">Steward</strong></div>',
                },
            ], none_html)
            res_none = exporter.compile_html_to_pptx(none_html, none_pptx)
            self.assertTrue(res_none['ok'], res_none)
            self.assertEqual(res_none['diagnostics'], [])
            self.assertEqual(res_none['audit']['morph_transitions'], 1)
            with ZipFile(none_pptx) as zipf:
                ns1 = self._inspect_slide_xml(zipf, 1)
                ns2 = self._inspect_slide_xml(zipf, 2)
                ns3 = self._inspect_slide_xml(zipf, 3)
            self.assertEqual([t for n, t, _ in ns1['bang_shapes'] if n == '!!steward'], ['Steward'])
            self.assertEqual([t for n, t, _ in ns2['bang_shapes'] if n == '!!steward'], ['Steward'])
            self.assertTrue(ns2['has_morph_xml'])
            self.assertEqual(ns3['bang_shapes'], [])
            self.assertFalse(ns3['has_morph_xml'])
            self.assertFalse(ns3['has_any_transition'])

            pure_none_html = root / 'pure-none.html'
            pure_none_pptx = root / 'pure-none.pptx'
            deck_shell.compose_deck_file([
                {'slide_number': 1, 'transition': 'none', 'html': '<div><strong data-morph-id="steward">Steward</strong></div>'},
                {'slide_number': 2, 'transition': 'none', 'html': '<div><strong data-morph-id="steward">Steward</strong></div>'},
            ], pure_none_html)
            res_pure_none = exporter.compile_html_to_pptx(pure_none_html, pure_none_pptx)
            self.assertTrue(res_pure_none['ok'], res_pure_none)
            self.assertEqual(res_pure_none['audit']['morph_transitions'], 0)
            with ZipFile(pure_none_pptx) as zipf:
                self.assertEqual(self._inspect_slide_xml(zipf, 1)['bang_shapes'], [])
                self.assertEqual(self._inspect_slide_xml(zipf, 2)['bang_shapes'], [])
                self.assertFalse(self._inspect_slide_xml(zipf, 2)['has_morph_xml'])

    @unittest.skipUnless(exporter.HAS_PLAYWRIGHT, 'Playwright not installed')
    def test_hidden_image_does_not_steal_visible_image_morph_anchor(self):
        if not exporter.ru.find_browser() and not exporter.ru.find_playwright_cached_chromium():
            self.skipTest('Chromium not installed')

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            hidden_bytes = self._make_png(b'\xd9\x2d\x20', 20, 20)
            badge_bytes = self._make_png(b'\x64\x74\x8b', 24, 16)
            vis_s1_bytes = self._make_png(b'\x16\xa3\x4a', 32, 24)
            vis_s2_bytes = self._make_png(b'\x1d\x4e\xd8', 40, 30)
            (root / 'hidden.png').write_bytes(hidden_bytes)
            (root / 'badge.png').write_bytes(badge_bytes)
            (root / 'visible-s1.png').write_bytes(vis_s1_bytes)
            (root / 'visible-s2.png').write_bytes(vis_s2_bytes)

            source = root / 'hidden-precedes-visible.html'
            target = root / 'hidden-precedes-visible.pptx'
            deck_shell.compose_deck_file([
                {
                    'slide_number': 1,
                    'transition': 'none',
                    'html': '''<style>.ghost-img{display:none}</style><h1>Slide 1</h1>
                        <img src="hidden.png" data-morph-id="hero" hidden alt="hidden-attr"/>
                        <img class="ghost-img" src="hidden.png" data-morph-id="hero" alt="css-hidden"/>
                        <img src="hidden.png" data-morph-id="hero" style="display:none;width:120px;height:90px" alt="disp-none"/>
                        <div style="visibility:hidden"><img src="hidden.png" data-morph-id="hero" alt="vis-hidden"/></div>
                        <img src="hidden.png" data-morph-id="hero" style="opacity:0;width:120px;height:90px" alt="zero-op"/>
                        <img src="hidden.png" data-morph-id="hero" style="width:0;height:0" alt="zero-box"/>
                        <img src="badge.png" style="width:96px;height:64px" alt="badge"/>
                        <img src="visible-s1.png" data-morph-id="hero" style="width:240px;height:160px" alt="visible-1"/>''',
                },
                {
                    'slide_number': 2,
                    'transition': 'morph',
                    'html': '''<h2>Slide 2</h2>
                        <img src="hidden.png" data-morph-id="hero" style="display:none" alt="hidden-2"/>
                        <img src="visible-s2.png" data-morph-id="hero" style="width:360px;height:240px" alt="visible-2"/>''',
                },
            ], source)
            res = exporter.compile_html_to_pptx(source, target)
            self.assertEqual(res['mode'], 'dom-playwright', res)
            self.assertTrue(res['ok'], res)
            self.assertEqual(res['diagnostics'], [])
            self.assertEqual(res['audit']['morph_transitions'], 1)
            with ZipFile(target) as zipf:
                s1 = self._inspect_slide_xml(zipf, 1)
                s2 = self._inspect_slide_xml(zipf, 2)
            self.assertEqual(s1['bang_pics'], ['!!hero'])
            self.assertEqual(s2['bang_pics'], ['!!hero'])
            self.assertTrue(s2['has_morph_xml'])
            self.assertEqual(len(s1['pics']), 2)
            self.assertEqual([p['media_bytes'] for p in s1['pics'] if p['name'] == '!!hero'], [vis_s1_bytes])
            self.assertEqual([p['media_bytes'] for p in s2['pics'] if p['name'] == '!!hero'], [vis_s2_bytes])
            self.assertNotIn(hidden_bytes, [p['media_bytes'] for p in s1['pics'] + s2['pics']])

            # Hidden-only anchor on slide 1 must not satisfy explicit morph on slide 2
            only_hidden_html = root / 'only-hidden.html'
            only_hidden_pptx = root / 'only-hidden.pptx'
            deck_shell.compose_deck_file([
                {'slide_number': 1, 'transition': 'none', 'html': '<h1>S1</h1><img src="hidden.png" data-morph-id="hero" style="display:none" alt="h"/>'},
                {'slide_number': 2, 'transition': 'morph', 'html': '<h2>S2</h2><img src="visible-s2.png" data-morph-id="hero" style="width:300px;height:200px" alt="v"/>'},
            ], only_hidden_html)
            res_hidden = exporter.compile_html_to_pptx(only_hidden_html, only_hidden_pptx)
            self.assertTrue(res_hidden['ok'], res_hidden)
            self.assertEqual(res_hidden['audit']['morph_transitions'], 0)
            with ZipFile(only_hidden_pptx) as zipf:
                hs1 = self._inspect_slide_xml(zipf, 1)
                hs2 = self._inspect_slide_xml(zipf, 2)
            self.assertEqual(hs1['pics'], [])
            self.assertEqual(hs2['bang_pics'], [])
            self.assertTrue(hs2['has_direct_fade'])
            self.assertIn((2, 'hero', 'unpaired_morph_id'), {(d['slide'], d['morph_id'], d['reason']) for d in res_hidden['diagnostics']})
