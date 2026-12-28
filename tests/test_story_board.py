"""Exercise story comparison and CLI handoff in an offline browser."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from _cdp_dom import CdpBrowserSession
from _runtime_utils import find_browser


@unittest.skipUnless(find_browser(), "requires a Chromium browser")
class StoryBoardTests(unittest.TestCase):
    def test_compare_and_copy_mixed_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "board.html"
            subprocess.run([
                sys.executable, str(ROOT / "scripts/preview_styles.py"),
                "--story", str(ROOT / "assets/previews/light-essay.zh-CN.json"),
                "--out", str(path), "--no-browser",
            ], check=True, capture_output=True)
            # Simulate a direction rejected by the final DOM audit.
            html = path.read_text(encoding="utf-8")
            path.write_text(html.replace('data-selectable="true"', 'data-selectable="false"', 1), encoding="utf-8")
            with CdpBrowserSession(844, 390, offline=True) as browser:
                browser.ws.call("Page.navigate", {"url": path.as_uri()})
                result = browser.evaluate_json("""(async () => {
                  if (document.readyState !== 'complete') await new Promise(r => window.addEventListener('load', r));
                  const q = selector => document.querySelector(selector);
                  Object.defineProperty(navigator, 'clipboard', {value:null});
                  q('.specimen .open').click();
                  const dialog = q('dialog');
                  for (const key of ['ArrowRight', 'C']) dialog.dispatchEvent(new KeyboardEvent('keydown', {key}));
                  const slide = q('dialog .slide').dataset.pageId;
                  const style = q('[aria-pressed=true]').textContent;
                  const fits = dialog.scrollHeight <= dialog.clientHeight && dialog.scrollWidth <= dialog.clientWidth;
                  q('#override').value = 'option-c';
                  q('#override').dispatchEvent(new Event('change'));
                  dialog.close();
                  q('.overview-card .open').click();
                  q('.copy').click();
                  await Promise.resolve();
                  return [slide, style, fits, q('dialog input').value, q('#override').value];
                })()""")
                self.assertEqual(result, [
                    "pause-02", "C", True, "--select option-b --page-override pause-02=option-c", "",
                ])
