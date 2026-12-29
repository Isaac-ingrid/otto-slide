"""Offline consistency checks for the public quick-start page and install ZIP."""
from pathlib import Path
import hashlib
import io
import json
import subprocess
import re
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / 'docs'
GUIDE = 'https://isaac-ingrid.github.io/otto-slide/'
INSTALL = 'npx skills add https://github.com/Isaac-ingrid/otto-slide/tree/codex%2Flite'


class QuickStartReleaseTest(unittest.TestCase):
    def test_guide_links_and_checksum(self):
        archive = DOC / 'otto-slide.zip'
        page = (DOC / 'index.html').read_text('utf-8')
        self.assertIn(hashlib.sha256(archive.read_bytes()).hexdigest(), page)
        self.assertIn(f'bytes={archive.stat().st_size},', page)
        self.assertIn(f'{archive.stat().st_size / 1048576:.2f} MiB', page)
        self.assertIn(INSTALL, page)
        for href in re.findall('href="([^"]+)"', page):
            if not href.startswith(('https://', '#')):
                self.assertTrue((DOC / href).is_file(), href)
        for path in ('README.md', 'README.zh-CN.md', 'docs/showcase/promo/README.md'):
            doc = (ROOT / path).read_text('utf-8')
            self.assertIn(GUIDE, doc)
            self.assertIn(INSTALL, doc)

    def test_package_and_runtime(self):
        with zipfile.ZipFile(DOC / 'otto-slide.zip') as package:
            self.assertIsNone(package.testzip())
            paths = package.namelist()
            self.assertEqual(len(paths), len(set(paths)))
            for name in paths:
                self.assertTrue(name.startswith('otto-slide/'))
                self.assertNotIn('..', name.split('/'))
                self.assertNotIn('\\', name)
                self.assertIn(name.split('/')[1], {
                    'LICENSE', 'SKILL.md', 'README.md', 'THIRD_PARTY_LICENSES.txt',
                    'scripts', 'assets', 'references', 'build-info.json'})
            # Compare a published ZIP with its committed sources, including during
            # development between releases. Older packages predate build-info.json.
            meta = 'otto-slide/build-info.json'
            ref = (json.loads(package.read(meta))['source_commit'] if meta in paths else
                   subprocess.check_output(['git', 'log', '-1', '--format=%H', '--', 'docs/otto-slide.zip'],
                                           cwd=ROOT, text=True).strip())
            self.assertRegex(ref, r'^[0-9a-f]{40,64}$')
            snapshot = subprocess.check_output(['git', 'archive', '--format=zip', ref, '--',
                                                'scripts', 'LICENSE', 'THIRD_PARTY_LICENSES.txt'], cwd=ROOT)
            with zipfile.ZipFile(io.BytesIO(snapshot)) as source:
                scripts = {n for n in source.namelist() if n.endswith('.py')}
                self.assertEqual(scripts, {n.removeprefix('otto-slide/') for n in paths if n.endswith('.py')})
                for name in scripts | {'LICENSE', 'THIRD_PARTY_LICENSES.txt'}:
                    self.assertEqual(package.read('otto-slide/' + name).replace(b'\r\n', b'\n'),
                                     source.read(name).replace(b'\r\n', b'\n'), name)
            self.assertIn('otto-slide/assets/previews/bowls.png', paths)
            self.assertEqual(sum(n.endswith('/hero.png') for n in paths), 9)
        with zipfile.ZipFile(DOC / 'demo.pptx') as sample:
            self.assertIsNone(sample.testzip())
            self.assertEqual(sum(n.endswith('.xlsx') for n in sample.namelist()), 1)
            self.assertIn(b'<a:tbl>', sample.read('ppt/slides/slide3.xml'))
            for i in range(1, 4):
                xml = sample.read(f'ppt/slides/slide{i}.xml')
                self.assertIn(b'<p:timing', xml)
                self.assertNotIn(b'<p:transition', xml)
