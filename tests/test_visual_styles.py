from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import deck_shell
import html_to_pptx
import verify_deck


class VisualStyleTest(unittest.TestCase):
    def test_style_assets_follow_roles_and_survive_native_export(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / 'index.html'
            target = root / 'deck.pptx'
            slides = [{'html': '<h1>Controlled workspace</h1>'},
                      {'visual_role': 'diagram', 'html': '<h2>Connection path</h2>'},
                      {'html': '<h2>Permission boundary</h2>'}]
            deck_shell.compose_deck_file(slides, source, theme={'visual_style': 'ice-fog'})
            plates = list(root.glob('media/otto-styles/ice-fog/*.png'))
            self.assertEqual({p.name for p in plates}, {'cover.png', 'diagram.png', 'reading.png'})
            self.assertEqual(len({p.read_bytes() for p in plates}), 3)
            self.assertNotIn('bg_image', slides[0])
            self.assertTrue(html_to_pptx.compile_html_to_pptx(source, target, no_browser=True)['ok'])
            with zipfile.ZipFile(target) as zf:
                self.assertEqual(len([n for n in zf.namelist() if n.startswith('ppt/media/')]), 3)
            report = verify_deck.verify_deliverables(source, pptx_path=target, skip_render=True)
            self.assertTrue(report['verification_ok'], report['issues'])

    def test_all_eight_presets_can_assemble_and_do_not_replace_custom_backgrounds(self):
        names = 'ice-fog mint-glass deep-aurora titanium amber cobalt orchid rose'.split()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for name in names:
                with self.subTest(name=name):
                    source = root / name / 'index.html'
                    deck_shell.compose_deck_file([
                        {'bg_image': '', 'html': '<h1>Plain cover</h1>'},
                        {'visual_role': 'diagram', 'html': '<h2>Flow</h2>'},
                        {'bg_image': 'my-background.png', 'html': '<h3>Custom page</h3>'},
                    ], source, theme={'visual_style': name})
                    assets = source.parent / f'media/otto-styles/{name}'
                    self.assertEqual([p.name for p in assets.iterdir()], ['diagram.png'])
                    self.assertIn('my-background.png', source.read_text(encoding='utf-8'))
            changed = root / 'ice-fog/media/otto-styles/ice-fog/diagram.png'
            changed.write_bytes(b'user asset')
            with self.assertRaisesRegex(ValueError, 'conflicts with an existing file'):
                deck_shell.compose_deck_file([{'visual_role': 'diagram', 'html': '<h1>Test</h1>'}],
                                             root / 'ice-fog/other.html', theme={'visual_style': 'ice-fog'})
            self.assertEqual(changed.read_bytes(), b'user asset')

    def test_unknown_preset_role_and_unsupported_aspect_fail_before_writes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for style, role, ratio, error in [('invalid', 'cover', '16:9', 'Unknown visual_style'),
                                               ('ice-fog', 'typo', '16:9', 'Invalid visual_role'),
                                               ('ice-fog', 'cover', '3:4', '16:9')]:
                with self.subTest(style=style, role=role, ratio=ratio):
                    with self.assertRaisesRegex(ValueError, error):
                        deck_shell.compose_deck_file([{'visual_role': role, 'html': '<h1>Test</h1>'}], root / 'index.html',
                                                     theme={'visual_style': style}, ratio=ratio)
                    self.assertEqual(list(root.iterdir()), [])
