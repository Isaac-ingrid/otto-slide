"""Editorial spreads for openings, headline results and dated commitments."""
import re
from _brief import units


def size_for(text, width, maximum):
    return min(maximum, int(width / max(1, units(text))))


def cover(page, key, align, label, rect):
    title = page["title"]
    parts = re.split(r"(?=暨)", title, maxsplit=1)
    split = len(parts)==2 and all(0 < units(t) < 13 for t in parts)
    years = [re.fullmatch(r"暨?\s*(\d{4})\s*(.+)", t) for t in parts]
    if split and all(years) and key=="swiss":
        rect(128, 473, 1664, 3, "ink", group="rule")
        for i, pair in enumerate(years):
            group = f"title-{i}"
            label(pair[1], 128, 210+i*270, 536, 177, "accent", True, group=group)
            label(pair[2], 732, 285+i*270, 1060, size_for(pair[2],1020,98),
                  bold=True, tag="h1" if not i else "p", group=group)
    elif split and key=="consult":
        rect(128, 258, 14, 338, "mark", group="rule")
        for i, text in enumerate(parts):
            label(text,199,225+i*185,1565,size_for(text,1500,120),
                  "ink" if not i else "accent",True,tag="h1" if not i else "p",group=f"title-{i}")
    elif split and align=="center":
        for i, text in enumerate(parts):
            label(text,128,246+i*175,1664,size_for(text,1590,121),
                  "accent" if i else "ink",True,"center","h1" if not i else "p",group=f"title-{i}")
        rect(805,697,310,4,"mark",group="rule")
    else:
        label(title,128,294,1664,size_for(title,3010,126),bold=True,
              align=align,tag="h1",group="title-0")
        rect(826 if align=="center" else 128,721,268,9,"mark",group="rule")
    if page["lines"]:
        label(page["lines"][0],128,796,1664,37,"ink_muted",align=align,group="credit")


def metric(page, key, align, label, rect, goals):
    title, number = page["title"].rsplit(None,1)
    lines=page["lines"]
    if key=="consult":
        label(title,128,187,1664,size_for(title,1600,76),bold=True,tag="h2",group="caption")
        rect(128,333,1664,4,"mark",group="rule")
        label(number,128,411,808,size_for(number,790,221),"accent",True,group="metric")
        if goals:
            for i,pair in enumerate(goals):
                group=f"goal-{i}"
                y=402+160*i
                label(pair[1],980,y+24,346,size_for(pair[1],334,38),"ink_muted",group=group)
                label(pair[2],1332,y,460,size_for(pair[2],440,61),bold=True,align="right",group=group)
                rect(980,y+114,812,2,group=group)
        elif lines:
            label(lines[0],986,467,806,48,group="detail")
        return
    label(title,128,175,1664,size_for(title,1590,73),bold=True,align=align,tag="h2",group="caption")
    label(number,128,285,1664,size_for(number,1540,241 if goals else 265),
          "accent",True,align,group="metric")
    if goals:
        rect(128,637,1664,3,group="rule")
        for i,pair in enumerate(goals):
            x=128+i*565
            group=f"goal-{i}"
            label(pair[1],x,691,530,34,"ink_muted",align=align,group=group)
            label(pair[2],x,766,530,size_for(pair[2],510,76),bold=True,align=align,group=group)
    elif lines:
        if align=="center":
            rect(805,686,310,4,"mark",group="rule")
        else:
            rect(128,686,1664,3,"ink",group="rule")
        label(lines[0],128,763,1664,48,align=align,group="detail")


def closing(page, key, align, label, rect):
    label(page["title"],128,159,1664,size_for(page["title"],1590,83),
          bold=True,align=align,tag="h2",group="closing")
    consult=key=="consult"
    offset=380 if align=="center" else 0
    if consult:
        rect(157,408,5,215,"mark",group="path")
    else:
        rect(162+offset,523,817,4,"mark",group="path")
    for i, item in enumerate(page["lines"]):
        date,action=re.split(r"[：:]",item,maxsplit=1)
        group=f"event-{i}"
        if consult:
            y=349+i*249
            rect(143,y+25,34,34,"mark",group=group)
            label(date,226,y-9,476,71,"accent",True,group=group)
            label(action,748,y,1044,43,bold=True,group=group)
        else:
            x=128+i*851
            label(date,x,354,787,91,"accent",True,align,group=group)
            rect(x+offset,508,34,34,"mark",group=group)
            label(action,x,596,768,45,bold=True,align=align,group=group)
    note=page.get("note")
    if note:
        rect(128,827,1664,2,"rule",group="summary")
        label(note,128,864,1664,size_for(note,1590,38),"ink_muted",align=align,group="summary")
