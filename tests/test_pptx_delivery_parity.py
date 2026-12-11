"""Source-driven PPTX parity, with valid packages and deliberately wrong counterparts."""
from __future__ import annotations

import re
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import deck_shell
import html_to_pptx
import verify_deck
from test_review_regressions import _minimal_png


def _compile(root, slides, *, steps=False):
    source, target = root / 'source.html', root / 'deck.pptx'
    deck_shell.compose_deck_file(slides, source, theme={'motion': 'refined'})
    report = html_to_pptx.compile_html_to_pptx(source, target, no_browser=True, expand_click_steps=steps)
    if not report['ok']:
        raise AssertionError(report)
    return source, target, report


def _rewrite(source, target, rewrite):
    with zipfile.ZipFile(source) as zin, zipfile.ZipFile(target, 'w') as zout:
        for name in zin.namelist():
            zout.writestr(name, rewrite(name, zin.read(name)))


def _verify(source, target):
    return verify_deck.verify_deliverables(source, pptx_path=target, skip_render=True)


class TestPptxDeliveryParity(unittest.TestCase):
    def test_same_name_different_types_can_be_named_by_other_neighbors(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / 'a.png').write_bytes(_minimal_png())
            slides = [{'html': f'<h1 data-morph-id="hero">Heading {i}</h1>'} for i in (1, 2)]
            slides += [{'html': f'<h1>Image {i}</h1><img src="a.png" alt="picture" data-morph-id="hero">'} for i in (3, 4)]
            src, pptx, compiled = _compile(root, slides)
            self.assertEqual([x['transition'] for x in compiled['compiled_slides']], ['none', 'morph', 'none', 'morph'])
            report = _verify(src, pptx)
            self.assertTrue(report['verification_ok'], report['issues'])

    def test_removing_morph_and_both_anchors_cannot_justify_fade(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src, pptx, _ = _compile(root, [
                {'html': '<h1 data-morph-id="hero">Alpha</h1>'},
                {'html': '<h1 data-morph-id="hero">Beta</h1>', 'transition': 'morph'},
            ])
            self.assertTrue(_verify(src, pptx)['verification_ok'])
            changed = root / 'lost-morph.pptx'

            def rewrite(name, data):
                if name.startswith('ppt/slides/slide') and name.endswith('.xml'):
                    data = data.replace(b'name="!!hero"', b'name="Heading"')
                    data = re.sub(rb'<mc:AlternateContent.*?</mc:AlternateContent>', b'<p:transition><p:fade/></p:transition>', data, flags=re.S)
                return data

            _rewrite(pptx, changed, rewrite)
            result = _verify(src, changed)
            self.assertFalse(result['verification_ok'], result['issues'])
            self.assertTrue(any('pptx-transition-mismatch' in issue for issue in result['issues']))
            self.assertTrue(any('pptx-morph-anchor-mismatch' in issue for issue in result['issues']))

    def test_same_picture_count_cannot_hide_premature_image(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            a, b = _minimal_png(b'\x10\x20\x30'), _minimal_png(b'\x30\x20\x10')
            (root / 'a.png').write_bytes(a)
            (root / 'b.png').write_bytes(b)
            src, pptx, compiled = _compile(root, [{'html': '<h1>Architecture</h1>'
                '<img src="a.png" alt="current"><img src="b.png" alt="next" data-anim-trigger="click">'}], steps=True)
            self.assertEqual([x['pictures'] for x in compiled['compiled_slides']], [1, 2])
            self.assertTrue(_verify(src, pptx)['verification_ok'])
            changed = root / 'wrong-image.pptx'
            _rewrite(pptx, changed, lambda name, data: b if name.startswith('ppt/media/') and data == a else data)
            result = _verify(src, changed)
            self.assertFalse(result['verification_ok'], result['issues'])
            self.assertTrue(any('slide 1:' in issue and 'pptx-image-identity-mismatch' in issue for issue in result['issues']))

    def test_same_media_at_swapped_positions_is_rejected_on_the_correct_frame(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / 'a.png').write_bytes(_minimal_png())
            (root / 'b.png').write_bytes(_minimal_png(b'\x30\x20\x10'))
            src, pptx, _ = _compile(root, [{'html': '<h1>Before and after</h1>'
                '<img src="a.png" alt="before" style="left:200px;top:350px;width:400px;height:260px">'
                '<img src="b.png" alt="after" style="left:1050px;top:350px;width:400px;height:260px" data-anim-trigger="click">'}], steps=True)
            self.assertTrue(_verify(src, pptx)['verification_ok'])
            changed = root / 'swapped.pptx'

            def rewrite(name, data):
                if name == 'ppt/slides/_rels/slide2.xml.rels':
                    self.assertIn(b'/image1.png', data)
                    self.assertIn(b'/image2.png', data)
                    return re.sub(rb'/image([12])\.png', lambda m: b'/image2.png' if m[1] == b'1' else b'/image1.png', data)
                return data

            _rewrite(pptx, changed, rewrite)
            result = _verify(src, changed)
            self.assertFalse(result['verification_ok'], result['issues'])
            self.assertTrue(any('slide 2:' in issue and 'pptx-image-position-mismatch' in issue for issue in result['issues']))
            self.assertFalse(any('pptx-image-identity-mismatch' in issue for issue in result['issues']))

    def test_repeated_pictures_allow_reordered_shapes_and_small_position_drift(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / 'a.png').write_bytes(_minimal_png())
            src, pptx, _ = _compile(root, [{'html': '<h1>Same image twice</h1>'
                '<img src="a.png" alt="left" style="left:200px;top:350px;width:400px;height:260px">'
                '<img src="a.png" alt="right" style="left:1050px;top:350px;width:400px;height:260px">'}])
            changed = root / 'reordered.pptx'

            def rewrite(name, data):
                if name == 'ppt/slides/slide1.xml':
                    pics = list(re.finditer(rb'<p:pic>.*?</p:pic>', data))
                    self.assertEqual(len(pics), 2)
                    first, last = pics
                    nudged = first[0].replace(b'<a:off x="1270000"', b'<a:off x="1301750"')  # 5px
                    self.assertNotEqual(first[0], nudged)
                    return data[:first.start()] + last[0] + nudged + data[last.end():]
                return data

            _rewrite(pptx, changed, rewrite)
            result = _verify(src, changed)
            self.assertTrue(result['verification_ok'], result['issues'])
            moved = root / 'duplicate-position.pptx'
            _rewrite(pptx, moved, lambda name, data: data.replace(b'<a:off x="6667500"', b'<a:off x="1270000"')
                     if name == 'ppt/slides/slide1.xml' else data)
            result = _verify(src, moved)
            self.assertTrue(any('pptx-image-position-mismatch' in issue for issue in result['issues']), result['issues'])

    def test_repeated_pictures_and_background_are_checked_independently(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            a, b = _minimal_png(b'\x10\x20\x30'), _minimal_png(b'\x30\x20\x10')
            (root / 'a.png').write_bytes(a)
            (root / 'b.png').write_bytes(b)
            src, pptx, _ = _compile(root, [{'bg_image': 'b.png', 'html': '<h1>Repeated</h1>'
                '<img src="a.png" alt="left"><img src="a.png" alt="right">'}])
            self.assertTrue(_verify(src, pptx)['verification_ok'])
            changed = root / 'wrong-background.pptx'
            _rewrite(pptx, changed, lambda name, data: a if name.startswith('ppt/media/') and data == b else data)
            result = _verify(src, changed)
            self.assertEqual(result['issues'], ['slide 1: pptx-bg-image-identity-mismatch'])

    def test_webp_parity_uses_embeddable_png_not_source_bytes(self):
        from _pptx_parts import HAS_PILLOW, Image
        if not HAS_PILLOW or Image is None:
            self.skipTest('Pillow is not installed')
        from PIL import features
        if not features.check('webp'):
            self.skipTest('Pillow was built without WebP')
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            with Image.new('RGBA', (8, 8), (10, 20, 30, 128)) as image:
                image.save(root / 'a.webp', format='WEBP', lossless=True)
            src, pptx, _ = _compile(root, [{'html': '<h1>Converted</h1><img src="a.webp" alt="picture">'}])
            with zipfile.ZipFile(pptx) as zf:
                self.assertIn('ppt/media/image1.png', zf.namelist())
            self.assertTrue(_verify(src, pptx)['verification_ok'])

    def test_dom_replay_uses_measured_visibility_and_detects_missing_morph(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / 'first.png').write_bytes(_minimal_png())
            (root / 'later.png').write_bytes(_minimal_png(b'\x10\x20\x30'))
            src, target = root / 'source.html', root / 'deck.pptx'
            deck_shell.compose_deck_file([
                {'html': '<h1 data-morph-id="hero">Alpha</h1><div data-disabled>'
                         '<img src="missing.png" alt="draft"></div><img src="first.png" alt="current">'
                         '<img src="later.png" alt="later" data-anim-trigger="click">',
                 'css': '[data-disabled] img { display: none; }'},
                {'html': '<h1 data-morph-id="hero">Beta</h1>', 'transition': 'morph'},
            ], src, theme={'motion': 'refined'})

            def measure(path, slides, width, height, *, text_grouping, **kwargs):
                self.assertEqual(text_grouping, 'block')
                self.assertEqual(path.parent, root)
                self.assertEqual(len(slides), 3)
                self.assertIn('data-slide="3"', path.read_text(encoding='utf-8'))
                for slide in slides:
                    slide['elements'] = [e for e in slide['elements'] if e.get('src') != 'missing.png']
                return True

            with mock.patch.object(html_to_pptx, '_try_enrich_with_playwright', return_value=False), \
                 mock.patch.object(html_to_pptx, '_try_enrich_with_cdp', side_effect=measure) as runner:
                compiled = html_to_pptx.compile_html_to_pptx(src, target, expand_click_steps=True, text_grouping='block')
                self.assertEqual(compiled['actual_mode'], 'dom-cdp')
                report = verify_deck.verify_deliverables(src, pptx_path=target)
                self.assertEqual(runner.call_count, 2)
                self.assertTrue(report['verification_ok'], report['issues'])
                for tier in ('pptx_transition_parity', 'pptx_media_parity'):
                    self.assertEqual(report['tier_status'][tier]['status'], 'passed')
                corrupt = root / 'wrong.pptx'
                def rewrite(name, data):
                    if name == 'ppt/slides/slide3.xml':
                        return re.sub(rb'<mc:AlternateContent.*?</mc:AlternateContent>', b'<p:transition><p:fade/></p:transition>', data, flags=re.S)
                    return data
                _rewrite(target, corrupt, rewrite)
                checked = verify_deck.verify_deliverables(src, pptx_path=corrupt)
                self.assertTrue(any('pptx-transition-mismatch' in issue for issue in checked['issues']))
                skipped = _verify(src, target)
                self.assertTrue(skipped['verification_ok'], skipped['issues'])
                self.assertEqual(skipped['tier_status']['pptx_media_parity']['status'], 'skipped')
                self.assertEqual(runner.call_count, 3)
            with mock.patch.object(html_to_pptx, '_try_enrich_with_cdp', return_value=False) as cdp, \
                 mock.patch.object(html_to_pptx, '_try_enrich_with_playwright') as playwright:
                unavailable = verify_deck.verify_deliverables(src, pptx_path=target)
                cdp.assert_called_once()
                playwright.assert_not_called()
                self.assertTrue(unavailable['verification_ok'], unavailable['issues'])
                for tier in ('pptx_media_parity', 'pptx_transition_parity'):
                    self.assertEqual(unavailable['tier_status'][tier]['reason'], 'source_dom_engine_unavailable')
            self.assertEqual(list(root.glob('.otto-steps-*.html')), [])

    def test_dom_morph_is_explicitly_unverified_without_source_measurement(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src, pptx, _ = _compile(root, [
                {'html': '<h1 data-morph-id="hero">Alpha</h1>'},
                {'html': '<h1 data-morph-id="hero">Beta</h1>'},
            ])
            with mock.patch.object(verify_deck.lg, 'read_pptx_app_metadata', return_value={'compile_mode': 'dom-cdp', 'step_expanded': False}):
                result = _verify(src, pptx)
            self.assertTrue(result['verification_ok'], result['issues'])
            self.assertEqual(result['tier_status']['pptx_transition_parity']['status'], 'skipped')
            self.assertIn('pptx_transition_parity', result['unverified_tiers'])
