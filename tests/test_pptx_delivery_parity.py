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
