"""Decorative linework shared by the style board and the assembled slide."""
from __future__ import annotations

import math
import re


def _linework(style: str) -> str:
    paths: list[str] = []
    if style == "ice-fog":
        # Offset drafting planes in an isometric projection.
        for i in range(11):
            y = 52 + i * 24
            paths.append(f"M250 {y} l222 104 -222 104 -222 -104 Z")
    elif style == "mint-glass":
        for i in range(15):
            x, y = 36 + i * 10, 93 + i * 8
            paths.append(f"M{x+70} {y} h158 q70 0 70 70 v122 q0 70 -70 70 h-158 q-70 0 -70 -70 v-122 q0 -70 70 -70 Z")
    elif style == "titanium":
        for i in range(12):
            x = 22 + 11 * i
            paths.append(f"M{x} 466 V{212-i*10} L{357+i*11} 74 V{328+i*10} Z")
    elif style == "amber":
        for i in range(72):
            a = math.tau * i / 72
            r = 146 if i % 6 == 0 else 194
            paths.append(f"M{250+r*math.cos(a):.1f} {280+r*math.sin(a):.1f} L{250+228*math.cos(a):.1f} {280+228*math.sin(a):.1f}")
    elif style == "cobalt":
        for i in range(17):
            inset = i * 10
            paths.append(f"M{15+inset} {45+inset} h{470-2*inset} v{470-2*inset} h{-470+2*inset} Z")
    elif style == "orchid":
        for i in range(16):
            a = math.tau * i / 16
            def point(x: float, y: float) -> str:
                return f"{250+x*math.cos(a)-y*math.sin(a):.1f} {280+x*math.sin(a)+y*math.cos(a):.1f}"
            paths.append(f"M250 280 C{point(280,-200)} {point(305,60)} {point(126,60)} Q{point(60,60)} 250 280 Z")
    elif style == "rose":
        for i in range(18):
            x, y = 29+i*9, 56+i*6
            paths.append(f"M{x} 503 V277 C{x} {y} {500-x} {y} {500-x} 277 V503")
    elif style == "aurora-silk":
        for i in range(28):
            paths.append(f"M6 {410-i*9} C155 {550-i*13} 322 {15+i*16} 494 {120+i*10}")
    lines = "".join(
        f'<path stroke="{"currentColor" if i < len(paths)/2 else "var(--accent-2, currentColor)"}" d="{path}"/>'
        for i, path in enumerate(paths)
    )
    weight = 4 if style == "amber" else 1.8
    return f'<g class="vs-art" fill="none" stroke-width="{weight}" stroke-opacity="0.62" aria-hidden="true">{lines}</g>'


_ENTRANCES = {
    "ice-fog": ("float-left", 540),
    "mint-glass": ("float-up", 640),
    "deep-aurora": ("scale-in", 620),
    "titanium": ("wipe", 420),
    "amber": ("float-up", 380),
    "cobalt": ("scale-in", 400),
    "orchid": ("spring-scale", 780),
    "rose": ("fade", 740),
    "aurora-silk": ("wipe", 820),
}


def _step_pipeline(fragment: str, offsets: tuple[int, int, int]) -> str:
    """Shift nodes and their notes together. Pulse paths stay in the pipeline coordinate space."""
    def shift(match: re.Match[str]) -> str:
        shift_y = offsets[int(match[2]) - 1]
        return f'<g transform="translate(0 {shift_y})">{match[1]}</g>'

    start, marker, rest = fragment.partition('<g data-gauge-part="pipeline">')
    if not marker:
        return fragment
    pipeline, end, tail = rest.partition("</svg>")
    pipeline = re.sub(r'(<g data-(?:focus-step|step-callout)="([123])">.*?</g>)', shift, pipeline, flags=re.S)
    for i, (x, x_end) in enumerate(((786, 882), (1208, 1304))):
        source, target = 213 + offsets[i], 213 + offsets[i + 1]
        pipeline = pipeline.replace(f'd="M{x} 213 H{x_end}"', f'd="M{x} {source} L{x_end} {target}"')
        pipeline = pipeline.replace(f'cx="{x_end}" cy="213"', f'cx="{x_end}" cy="{target}"')
    return start + marker + pipeline + end + tail


def _compose_charts(fragment: str, style: str) -> str:
    # Move the illustration independently of its labels so text is never mirrored.
    if 'data-stack-part=' in fragment and style in {"rose", "titanium", "cobalt"}:
        for part, transform in (("plane", "translate(716 0)"), ("wire", "translate(1696 0) scale(-1 1)"),
                                ("legend", "translate(-1038 0)")):
            token = f'data-stack-part="{part}"'
            fragment = fragment.replace(token, f'{token} transform="{transform}"')
    if "<!-- gauge-graduations -->" in fragment:
        if style in {"rose", "ice-fog", "aurora-silk", "cobalt"}:
            for part, x in (("dial", 1260), ("pipeline", -420)):
                token = f'data-gauge-part="{part}"'
                fragment = fragment.replace(token, f'{token} transform="translate({x} 0)"')
        offsets = {"amber": (72, 0, -72), "orchid": (22, -64, 22), "aurora-silk": (-38, 0, 38)}
        if style in offsets:
            fragment = _step_pipeline(fragment, offsets[style])
        # The graduations are independent from the arc that encodes the pass rate.
        count = {"amber": 60, "orchid": 16, "titanium": 24, "cobalt": 32}.get(style, 12)
        ticks = []
        for i in range(count):
            angle = math.tau * i / count
            r = 116 if i % (count // 4) == 0 else 126
            x, y = math.sin(angle), math.cos(angle)
            ticks.append(f'M{218+r*x:.1f} {246+r*y:.1f} L{218+136*x:.1f} {246+136*y:.1f}')
        fragment = fragment.replace("<!-- gauge-graduations -->",
                                    f'<path d="{" ".join(ticks)}" fill="none" stroke="var(--accent-2)" stroke-width="3"/>')
    return fragment


def compose_fragment(fragment: str, style: str) -> str:
    """Resolve explicit study markers without changing the copy or semantic diagram."""
    fragment = _compose_charts(fragment, style)
    if 'data-study-step="lane"' in fragment:
        kind, duration = _ENTRANCES[style]
        fragment = fragment.replace('data-study-step="lane"', f'data-anim="{kind}" data-anim-dur="{duration}"')
    if style == "deep-aurora" or "<!-- study-art -->" not in fragment:
        return fragment
    return re.sub(r"<!-- study-art -->.*?<!-- /study-art -->", lambda _: _linework(style), fragment, flags=re.S)
