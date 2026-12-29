#!/usr/bin/env python3
"""Build the three Chinese layout editions, their editable decks and a local contact sheet."""
from __future__ import annotations

import argparse
import base64
from html import escape
from pathlib import Path

import deck_shell
import html_to_pptx
from _edition_timing import animate_edition
from _cdp_dom import CdpBrowserSession

ASSETS = Path(__file__).resolve().parents[1] / "assets"
EDITIONS = (
    ("clay", "土与手", "陶艺杂志", "轻翻纸页，沿着线稿看碗成形。"),
    ("dial", "一格", "产品提案", "切入特写，沿旋钮边缘描出操作位置。"),
    ("coast", "潮线以外", "摄影随笔", "海面慢慢靠近，文字在潮声之后浮现。"),
)


def thumbnails(deck: Path, count: int) -> None:
    with CdpBrowserSession(1280, 720, offline=True) as browser:
        assert browser.ws is not None
        browser.ws.call("Page.navigate", {"url": deck.as_uri() + "?slide=1"})
        browser.evaluate_json("""(async () => {
          if (document.readyState !== 'complete') await new Promise(r => addEventListener('load',r,{once:true}));
          await document.fonts.ready;
          await Promise.all(Array.from(document.images, img => img.decode()));
          return true;
        })()""")
        for i in range(1, count + 1):
            active = browser.evaluate_json(f"""(async () => {{
              window.deckApi.goTo({i}, {{instant:true, revealAll:true}});
              window.deckApi.settle();
              await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
              return Number(document.querySelector('.slide.is-active').dataset.slide);
            }})()""")
            if active != i:
                raise RuntimeError(f"{deck}: expected slide {i}, got {active}")
            shot = browser.ws.call("Page.captureScreenshot", {"format": "jpeg", "quality": 88})
            (deck.parent / f"{i:02}.jpg").write_bytes(base64.b64decode(shot["data"]))


def build(out: Path) -> None:
    columns = []
    for slug, title, kind, note in EDITIONS:
        src = ASSETS / "layouts" / "editions" / slug
        deck = out.resolve() / slug / "index.html"
        result = deck_shell.assemble_from_slides_dir(
            src, deck, theme_path=ASSETS / "themes" / f"edition-{slug}.json", lang="zh-CN",
        )
        count = result["slide_count"]
        thumbnails(deck, count)
        report = html_to_pptx.compile_html_to_pptx(deck, deck.with_name("slides.pptx"), do_audit=True)
        if not report["ok"]:
            raise RuntimeError(f"{slug}: {report.get('audit')}")
        animate_edition(deck.with_name("slides.pptx"), slug)
        pages = "".join(
            f'<button aria-label="{title}第 {i} 页"><img src="{slug}/{i:02}.jpg" alt="{title} · {i:02}"></button>'
            for i in range(1, count + 1)
        )
        columns.append(f"""<article><header><small>{kind}　/　{count:02} 页</small>
          <h2>{escape(title)}</h2><p>{escape(note)}</p>
          <nav><a href="{slug}/index.html">播放整套 ↗</a><a href="{slug}/slides.pptx" download>下载 PPTX</a></nav>
          </header><iframe src="{slug}/index.html?compare" title="{title}动效预览" tabindex="-1"></iframe>{pages}</article>""")
        print(f"{slug}: {count} slides, {report['mode']}", flush=True)
    template = (ASSETS / "previews" / "editions.html").read_text(encoding="utf8")
    (out / "index.html").write_text(template.replace("<!-- editions -->", "".join(columns)), encoding="utf8")


if __name__ == "__main__":
    import _runtime_utils as ru
    ru.configure_utf8_stdio()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", required=True, type=Path)
    build(parser.parse_args().out_dir)
