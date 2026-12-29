#!/usr/bin/env python3
"""Publish the nine editable visual-style decks and a matching offline gallery."""
import argparse
from collections import Counter
import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import deck_shell
import html_to_pptx
from _study_timing import NS, PROFILES, animate_study, synchronized_copy
from _visual_style_preview import _PAGES, _VS_ROOT, generate_visual_styles_preview


def inspect_deck(path):
    content = []
    with ZipFile(path) as doc:
        for i in range(1, 9):
            root = ET.fromstring(doc.read(f"ppt/slides/slide{i}.xml"))
            tree = root.find("p:cSld/p:spTree", NS)
            ids = [e.get("id") for e in tree.findall(".//p:cNvPr", NS)]
            targets = {e.get("spid") for e in root.findall(".//p:spTgt", NS)}
            direct = {e.find(".//p:cNvPr", NS).get("id") for e in list(tree)[2:]}
            if len(ids) != len(set(ids)) or not targets <= direct:
                raise ValueError(f"{path} page {i}: invalid shape references")
            content.append(Counter(e.text for e in tree.findall(".//a:t", NS)))
    return content


def timed_slide(slide, theme):
    """Start the headline with the switch. Keep manual steps and SVG choreography intact."""
    _, _, duration, gap = PROFILES[theme]
    evidence = iter((.62, 1.47, 2.32))
    beats = {"vs-display":0, "vs-title":0, "vs-thesis":0, "vs-note":.32,
             "vs-lede":.32, "vs-metric-hero":1.2, "vs-terminal-col":.72}

    def annotate(match):
        classes = match[2].split()
        beat = next((beats[c] for c in classes if c in beats), None)
        if "vs-evidence" in classes:
            beat = next(evidence)
        if beat is None:
            return match[0]
        return (f'{match[0]} data-anim="fade" data-anim-delay="{round(beat*gap)}" '
                f'data-anim-dur="{duration}" data-anim-order="1"')

    return dict(slide, html=re.sub(r'<(h1|h2|p|div) class="([^"]+)"', annotate, slide["html"]))


def build(out):
    out = out.resolve()
    board = generate_visual_styles_preview(
        out / "index.html", title="从云端提问，在本机做事", deck_links=True)
    slides = [deck_shell.parse_slide_fragment_html(
        (_VS_ROOT / "layouts" / filename).read_text(encoding="utf-8"),
        default_slide_number=i, source_name=filename)
        for i, (_, _, _, filename) in enumerate(_PAGES, 1)]
    for item in board["options"]:
        name, theme = item["id"], item["theme"]
        theme = dict(theme, sample_profile="study/"+name)
        folder = out / name
        html, deck = folder / "index.html", folder / "slides.pptx"
        deck_shell.compose_deck_file([timed_slide(s,name) for s in slides], html, theme=theme, lang="zh-CN")
        (folder / "theme.json").write_text(json.dumps(theme, ensure_ascii=False, indent=2), encoding="utf-8")
        report = html_to_pptx.compile_html_to_pptx(html, deck, do_audit=True)
        if not report["ok"]:
            raise RuntimeError(f"{name}: {report.get('audit')}")
        before = inspect_deck(deck)
        animate_study(deck, name)
        sync = folder / "sync.pptx"
        synchronized_copy(deck, sync)
        if before != inspect_deck(deck) or before != inspect_deck(sync):
            raise ValueError(f"{name}: text changed during animation pass")
        print(f"{name}: 8 slides, editable text preserved", flush=True)


if __name__ == "__main__":
    import _runtime_utils as ru
    ru.configure_utf8_stdio()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", required=True, type=Path)
    build(parser.parse_args().out_dir)
