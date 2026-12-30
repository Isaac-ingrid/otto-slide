"""Creative edition layouts. Content, data, artwork and timing stay independent."""
import base64
import re
from functools import lru_cache

from _asset_root import ASSETS
from _brief import CREATIVE, units
from _chart_motion import Cue

LIGHT, PRESS, SUN, METAL = "light-trails", "avant-collage", "sunset-story", "liquid-chrome"

# Layers are cropped to their own bounds in the original 920 × 890 print.
# Each origin also identifies a distinct editable picture in the Office file.
PAPERS = (
    ("dots",     75,  27, 777, 804,    0, 330, "fade"),
    ("record",  177,  39, 706, 718,   90, 685, "drop-right"),
    ("print",    30, 308, 681, 515,  340, 680, "drop-left"),
    ("tape",     56, 200, 281, 233,  870, 265, "wipe(right)"),
    ("badge",   532, 454, 354, 356,  970, 405, "box(out)"),
    ("asterisk",  6,  77, 156, 155, 1100, 290, "box(out)"),
)


def palette(key):
    theme = {k: CREATIVE[key][k] for k in ("bg", "ink", "accent", "ink_muted")}
    theme.update(polarity="dark" if key == LIGHT else "light",
                 paper="#fffdf2", night="#24101b", white="#ffffff",
                 flare={LIGHT:"#72edff", PRESS:"#ff5125", SUN:"#ff642e", METAL:"#ff540f"}[key])
    return theme


def choreography(key, page, duration, groups):
    """One timeline for stage playback and editable Office objects."""
    if not duration:
        return groups
    pace, effect, artwork = {
        LIGHT: (1.05, "fade", "fade"),
        PRESS: (.78, "box(out)", "box(out)"),
        SUN: (1.23, "fade", "fade"),
        METAL: (.95, "wipe(right)", "wipe(right)"),
    }[key]
    rate = pace * (duration/460)**.28

    def put(name, start, length, fx=effect):
        groups[name] = Cue(round(start*rate), round(length*rate), fx)

    put("art", 0, 1080 if key != PRESS else 590, artwork)
    put("heading", 60, 435)
    put("title-0", 115, 560)
    put("credit", 590, 390, "fade")
    put("caption", 70, 350)
    put("metric", 235, 550, "wipe(up)" if key == SUN else effect)
    put("detail", 650, 320, "fade")
    put("rule", 180, 490, "wipe(right)")
    for i in range(len(page["lines"])):
        put(f"line-{i}", 230+i*190, 380, "wipe(up)" if key == SUN else effect)
    if key == PRESS:
        for name, *_, start, length, fx in PAPERS:
            put("art" if name=="dots" else name, start, length, fx)
        put("title-0", 160, 430, "paper-row")
        put("credit", 830, 335, "fade")
        for i in range(len(page["lines"])):
            put(f"line-{i}", 205+i*235, 470, "paper-row")
            put(f"tape-{i}", 578+i*235, 220, "wipe(right)")
    elif key == SUN:
        put("title-0", 190, 680)
        put("credit", 765, 480)
        for i in range(len(page["lines"])):
            put(f"line-{i}", 225+i*235, 505, "daybreak")
    elif key == METAL:
        put("title-0", 260, 540)
        put("art", 10, 830, "wipe(up)")
        for i in range(7):
            put(f"scan-{i}", 220+54*i, 230, "wipe(down)")
    return groups


@lru_cache(maxsize=12)
def _image(name):
    return base64.b64encode((ASSETS / "themes/creative" / (name+".png")).read_bytes()).decode("ascii")



def _split_cover_title(text):
    """Split long cover titles cleanly into two balanced lines for poster-grade hierarchy."""
    if units(text) <= 10:
        return (text, "")
    for sep in ("暨", "：", ":", "—", " - "):
        idx = text.find(sep)
        if 3 <= idx <= len(text) - 3:
            if sep == "暨":
                return (text[:idx].strip(), text[idx:].strip())
            return (text[:idx].strip(), text[idx + len(sep):].strip())
    return (text, "")


def fit(text, width, cap):
    return min(cap, int(width*.95 / max(1, units(text))))


def compose(page, key, theme, number, total, label, rect, parts, motion):
    """Draw short-form spreads. Hand dense material back to the shared layout engine."""
    title, lines, layout = page["title"], page["lines"], page["layout"]
    note = page.get("note")
    close = number == total and layout in ("focus", "split")
    hero = layout == "cover" or close or layout == "metric"
    if page.get("lead_photo") or page.get("compact") or page.get("alternate"):
        return False
    if hero and (note or len(lines)>1 or units(title)>19 or
                 (layout=="metric" and lines and units(lines[0])>30)):
        return False

    def art(name, x, y, w, h):
        if name == "press":
            sheets = []
            for piece, left, top, width, height, *_ in PAPERS:
                px, py = x+round(left*w/920), y+round(top*h/890)
                attr = motion("art" if piece=="dots" else piece, px, py)
                if 'data-anim="none"' not in attr:
                    attr = re.sub(r'data-anim="[^"]+"', f'data-anim="paper-{piece}"', attr)
                sheets.append(f'<img class="creative-art" data-pptx-layer="behind-title" alt="" '
                              f'aria-hidden="true" {attr} src="data:image/png;base64,{_image("press-"+piece)}" '
                              f'style="position:absolute;left:{px}px;top:{py}px;width:{round(width*w/920)}px;'
                              f'height:{round(height*h/890)}px">')
            parts[:0] = sheets
            return
        attr = motion("art", x, y)
        special = {LIGHT:"orbit-light", SUN:"sunrise", METAL:"chrome-scan"}[key]
        if 'data-anim="none"' not in attr:
            attr = re.sub(r'data-anim="[^"]+"', f'data-anim="{special}"', attr)
            if key in (LIGHT, SUN, METAL) and layout != "table":
                attr += f' data-light-trail="{name}"'
        parts.insert(0, f'<img class="creative-art" data-pptx-layer="behind-title" alt="" aria-hidden="true" {attr} '
                     f'src="data:image/png;base64,{_image(name)}" '
                     f'style="position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h}px">')

    def bars(x, y, count, h):
        for i in range(count):
            rect(x+i*12, y, (7, 2, 4, 8, 3)[i%5], h, "ink", group=f"scan-{i//4}")

    if hero:
        metric = layout == "metric"
        caption, value = title.rsplit(None, 1) if metric else ("", title)
        sub = lines[0] if lines else ""
        align = "left"
        x, y, width, cap, sub_y = 128, 338, 929, 162, 642
        if key == LIGHT:
            if metric:
                art("wave", 0, 179, 1920, 729)
                x, y, width, align = 128, 315, 1664, "center"
                rect(792, 718, 336, 5, "flare", group="rule")
                sub_y = 773
            else:
                art("knot", 949 if not close else 0, 123, 966, 815)
                if close:
                    x, width = 995, 805
                else:
                    width = 837
                rect(x, 591, 184, 7, "flare", group="rule")
        elif key == PRESS:
            if not metric:
                art("press", 1010 if not close else 68, 127, 845, 817)
            x = 990 if close else 125
            width = 820 if close else 883
            if metric:
                rect(128, 197, 961, 677, "ink", group="metric")
                label(value, 163, 342, 891, fit(value, 890, 272), "bg", True, "center", group="metric")
                label(caption, 1154, 314, 635, fit(caption, 618, 67), bold=True, group="caption")
                label(sub, 1154, 538, 630, 43, group="detail")
                return True
            rect(x, 276, width, 268, "ink", group="title-0")
            t1, t2 = _split_cover_title(value) if not close else (value, "")
            if t2:
                sz1 = fit(t1, width-68, 86)
                sz2 = min(int(sz1 * 0.60), fit(t2, width-68, 48))
                label(t1, x+32, 304, width-64, sz1, "bg", True, tag="h1", group="title-0")
                label(t2, x+32, 304 + int(sz1 * 1.48), width-64, sz2, "bg", False, tag="p", group="title-0")
            else:
                label(value, x+28, 328, width-56, fit(value, width-65, 144), "bg", True,
                      tag="h2" if close else "h1", group="title-0")
            rect(x+2, 560, 221, 18, "flare", group="rule")
        elif key == SUN:
            if metric:
                art("city", 887, 290, 986, 630)
                width, y, sub_y = 790, 336, 716
            else:
                art("sky", 0, 0, 1920, 1080)
                width, y, sub_y = 1102, 196, 452
                if close:
                    width = 1185
        else:
            if not metric:
                art("stack", 1040 if not close else 76, 148, 806, 761)
                x = 937 if close else 128
                width = 856
                bars(x, 221, 23, 52)
                rect(x, 589, 235, 12, "flare", group="rule")
            else:
                bars(1464, 725, 27, 93)
                width, sub_y = 1280, 758
                rect(128, 690, 1664, 4, "ink", group="rule")
        if metric:
            label(caption, x, 179, width, fit(caption, width, 69), bold=True, align=align, group="caption")
            label(value, x, y, width, fit(value, width, 258), "accent", True, align, group="metric")
        elif key != PRESS:
            t1, t2 = _split_cover_title(value) if not close else (value, "")
            if t2:
                sz1 = fit(t1, width, min(cap, 92))
                sz2 = min(int(sz1 * 0.60), fit(t2, width, 52))
                top_y = y - 34 if key != SUN else y
                label(t1, x, top_y, width, sz1, bold=True, align=align, tag="h1", group="title-0")
                label(t2, x, top_y + int(sz1 * 1.48), width, sz2,
                      color="ink_muted" if key == LIGHT else "ink", bold=False, align=align, tag="p", group="title-0")
            else:
                label(value, x, y, width, fit(value, width, cap), bold=True, align=align,
                      tag="h2" if close else "h1", group="title-0")
        if sub:
            sub_sz = min(32, fit(sub, width * 1.35, 34)) if not metric else min(46, fit(sub, width * 2, 46))
            label(sub, x, sub_y, width, sub_sz, "ink" if key!=LIGHT else "ink_muted",
                  key in (PRESS, SUN), align, group="detail" if metric else "credit")
        return True

    if layout=="table" and units(title)<=16:
        if key==METAL:
            bars(1488, 170, 25, 69)
        elif key==PRESS:
            rect(1528, 165, 230, 82, "ink", group="rule")
            rect(1542, 180, 230, 82, "flare", group="rule")
        elif key==SUN:
            art("city", 1535, 144, 246, 157)
        elif key==LIGHT:
            art("wave", 1355, 136, 437, 166)
        return False
    if layout not in ("ledger", "columns", "rows", "process") or note or not 2<=len(lines)<=4:
        return False
    entries = []
    for line in lines:
        match = re.fullmatch(r"([^：:]{1,10})[：:]\s*(.+)", line)
        entries.append(match.groups() if match else ("", line))
    if units(title)>23 or any(units(text)>31 for _, text in entries):
        return False
    index = page.get("creative_spread", 0)
    stacked = len(entries)!=3 or index%3==2
    path = index%3==1 and not stacked
    n = len(entries)
    if key == METAL:
        bars(1516, 198, 23, 61)
    heading_width = 1320 if key == METAL else 1664
    center = key==LIGHT and not stacked
    label(title, 128, 174, heading_width, fit(title, heading_width, 83),
          bold=True, align="center" if center else "left", tag="h2", group="heading")
    if n==3 and ((path and key in (SUN,PRESS)) or (stacked and key in (LIGHT,METAL))):
        left = 128
        if key == SUN:
            art("city", 60, 430, 768, 491)
            left = 888
        if key == LIGHT:
            art("wave", 0, 207, 1920, 729)
            left = 496
        if key == METAL:
            art("stack", 1212, 332, 580, 548)
        for i, (head, body) in enumerate(entries):
            g, y = f"line-{i}", 335+203*i
            if key == PRESS:
                x = left+i*81
                rect(x+12, y+14, 1444, 157, "ink", group=g)
                rect(x, y, 1444, 157, "paper", group=g)
                label(chr(65+i), x+38, y+23, 110, 76, bold=True, group=g)
                if head:
                    label(head, x+179, y+46, 318, fit(head,318,47), bold=True, group=g)
                label(body, x+528, y+50, 889, fit(body,889,37), group=g)
                continue
            rect(left, y, 911 if key==SUN else 950, 3, "mark" if i==0 else "rule", group=g)
            label(f"{i+1:02}", left, y+44, 149, 75, "accent", True, group=g)
            if head:
                label(head,left+165,y+20,734,47,bold=True,group=g)
            label(body,left+165,y+(91 if head else 52),735,fit(body,1390,35),group=g)
        return True
    if stacked:
        step = 565//n
        for i, (head, body) in enumerate(entries):
            g = f"line-{i}"
            y = 355+i*step
            rect(128, y-13, 1664, 3, "ink" if key==PRESS else "rule", group=g)
            if key == PRESS:
                rect(128, y, 108, 88, "ink", group=g)
            label(f"{i+1:02}", 135, y+9, 92, 51, "bg" if key==PRESS else "accent", True, "center", group=g)
            if head:
                label(head, 296, y+14, 345, fit(head, 345, 50), bold=True, group=g)
            left = 675 if head else 298
            label(body, left, y+20, 1790-left, min(40, fit(body,(1790-left)*1.85,45)), group=g)
        return True
    if path:
        rect(141, 569, 1149, 5, "mark", group="rule")
    for i, (head, body) in enumerate(entries):
        x = 128+i*570
        g = f"line-{i}"
        if path:
            y = 344
        else:
            y = 365 + {PRESS:[36,0,48], METAL:[0,0,0], LIGHT:[0,0,0], SUN:[94,47,0]}[key][i]
        color, fg, pad = "accent", "ink", 0
        if key == PRESS and not path:
            rect(x+12, y+12, 502, 468, "ink", group=g)
            rect(x, y, 502, 468, "paper", group=g)
            rect(x+167, y-14, 156, 35, "flare", group=f"tape-{i}")
            color, pad = "ink", 33
        elif key == METAL and not path:
            rect(x, y, 504, 11, "flare" if i==0 else "ink", group=g)
        elif key == SUN and not path:
            rect(x, y+154, 484, 6, "mark", group=g)
        elif key == LIGHT and not path:
            rect(x, y+171, 484, 3, "flare", group=g)
        if path:
            rect(x, 552, 39, 39, "accent", group=g)
            head_y, body_y = 454, 649
        else:
            head_y, body_y = y+189, y+288
        marker = chr(65+i) if key==PRESS else f"{i+1:02}"
        label(marker, x+pad, y+(22 if not path else -23), 484-pad*2,
              92 if path else 101, color, True, group=g)
        if head:
            label(head, x+pad, head_y, 494-pad*2, fit(head, 494-pad*2, 52), fg, True, group=g)
        else:
            body_y = 630 if path else y+195
        width = 490-pad*2
        label(body, x+pad, body_y, width, fit(body,width*2.8,38), fg, not head, group=g)
    return True
