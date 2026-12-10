"""Verify editable copy round-trips independently of the HTML compiler."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
from deck_shell import compose_deck_file
from html_to_pptx import build_pptx_from_manifest


class TestPptxCopyGate(unittest.TestCase):
    def test_gate_checks_copy_per_slide_and_excludes_non_content(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / 'source.html'
            pptx = root / 'deck.pptx'
            manifest = root / 'manifest.json'
            title = 'Service reliability & incident report'
            compose_deck_file([
                {'slide_number': 1, 'html': f'''<h1>{title.replace('&', '&amp;')}</h1>
                    <div><span>Coordinator</span><strong>本机执行</strong></div>
                    <p>Preserve <strong>entire</strong> sentences</p><p>Repeat label</p><p>Repeat label</p>
                    <svg viewBox="0 0 400 220" role="img" aria-labelledby="chart-title chart-desc">
                      <title id="chart-title">SVG metadata title</title><desc id="chart-desc">ARIA metadata</desc>
                      <text x="20" y="80">99.95%</text></svg>
                    <table><tr><th>Region</th><th>Availability</th></tr><tr><td>West</td><td>99.99%</td></tr></table>
                    <p hidden>Hidden copy</p><span aria-hidden="true">→</span>
                    <aside class="notes">Private speaker notes</aside>'''},
                {'slide_number': 2, 'html': '<h1>Appendix</h1><p>Coordinator</p>'},
            ], source)

            def verify(slide_one, *extra):
                manifest.write_text(json.dumps({'slides': [slide_one, {'title': 'Appendix', 'texts': ['Coordinator']}]}), encoding='utf-8')
                build_pptx_from_manifest(manifest, pptx)
                run = subprocess.run([sys.executable, '-B', str(SCRIPTS / 'verify_deck.py'),
                                      '--html', str(source), '--pptx', str(pptx), '--skip-render', '--json', *extra],
                                     capture_output=True, encoding='utf-8')
                self.assertIn(run.returncode, (0, 1), run.stderr)
                return run.returncode, json.loads(run.stdout)

            good = {'title': title, 'texts': ['Coordinator', '本机 执行', 'Preserve entire', 'sentences', 'Repeat label', 'Repeat label', '99.95%'],
                    'tables': [[['Region', 'Availability'], ['West', '99.99%']]]}
            broken = {'title': 'Service reliability & incident', 'texts': ['本机 执行', 'Preserve entire', 'sentences', 'Repeat label', '99.15%'],
                      'tables': [[['Region', 'Availability'], ['West', '99.89%']]], 'notes': 'Coordinator'}
            code, failed = verify(broken)
            self.assertEqual(code, 1, failed)
            self.assertEqual(failed['pptx_text_parity']['checked_slides'], [1, 2])
            missing = failed['pptx_text_parity']['missing']
            self.assertEqual({item['text'] for item in missing}, {title, 'Coordinator', 'Repeat label', '99.95%', '99.99%'})
            self.assertTrue(all(item['slide'] == 1 for item in missing))
            code, passed = verify(good)
            self.assertEqual(code, 0, passed)
            self.assertIn('pptx_text_parity', passed['verified_tiers'])
            code, filtered = verify(broken, '--slides', '2')
            self.assertEqual(code, 0, filtered)
            self.assertEqual(filtered['pptx_text_parity']['checked_slides'], [2])
