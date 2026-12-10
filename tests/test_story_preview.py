import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from lint_deck import lint_deck_file

SAMPLE = ROOT / 'assets/previews/global-ev-sales.zh-CN.json'
CLI = ROOT / 'scripts/preview_styles.py'


class TestStoryPreview(unittest.TestCase):
    def test_cli_renders_shared_story_in_three_directions(self):
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / 'board.html'
            result = subprocess.run(
                [sys.executable, '-B', str(CLI), '--story', str(SAMPLE), '--out', str(target), '--json'],
                capture_output=True, encoding='utf-8', check=True,
            )
            manifest = json.loads(result.stdout)
            self.assertEqual([item['id'] for item in manifest['options']], ['option-a', 'option-b', 'option-c'])
            self.assertTrue(all(item['theme']['motion'] == 'none' for item in manifest['options']))
            page = target.read_text(encoding='utf-8')
            for role in ('cover', 'evidence', 'conclusion'):
                self.assertEqual(page.count(f'data-page="{role}"'), 3)
            self.assertEqual(page.count('近 1,400'), 3)
            self.assertEqual(page.count('三年销量阶梯式上升'), 3)
            self.assertEqual(page.count('全球销量在涨，下一步看各地区'), 3)
            rep = lint_deck_file(target, offline=True, strict_svg=True)
            self.assertEqual(rep['status'], 'OK', rep['errors'])

    def test_custom_copy_is_escaped_and_invalid_chart_does_not_write(self):
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            story_path, target = folder / 'input.json', folder / 'out.html'
            data = json.loads(SAMPLE.read_text(encoding='utf-8'))
            data.update(lang='en', title='Latency <p95> & throughput', highlight=0)
            data['observations'] = [
                {'label': 'Baseline', 'value': 0, 'display': '0 ms'},
                {'label': 'Follow-up', 'value': 42.5, 'display': '42.5 ms'},
            ]
            cmd = [sys.executable, '-B', str(CLI), '--story', str(story_path), '--out', str(target)]
            story_path.write_text(json.dumps(data), encoding='utf-8')
            result = subprocess.run(cmd, capture_output=True, encoding='utf-8')
            self.assertEqual(result.returncode, 0, result.stderr)
            page = target.read_text(encoding='utf-8')
            self.assertIn('Latency &lt;p95&gt; &amp; throughput', page)
            self.assertNotIn('<p95>', page)
            self.assertEqual(page.count('42.5 ms'), 3)
            for value in (-1, float('inf'), True):
                with self.subTest(value=value):
                    data['observations'][1]['value'] = value
                    story_path.write_text(json.dumps(data), encoding='utf-8')
                    result = subprocess.run(cmd, capture_output=True, encoding='utf-8')
                    self.assertEqual(result.returncode, 2)
                    self.assertIn('nonnegative number', result.stderr)
                    self.assertEqual(target.read_text(encoding='utf-8'), page)
            result = subprocess.run(cmd + ['--ratio', '3:4'], capture_output=True, encoding='utf-8')
            self.assertEqual(result.returncode, 2)
            self.assertIn('only the 16:9 canvas', result.stderr)
