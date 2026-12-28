"""Six business directions for the automatic composer. Artwork contains no text."""
import re
from typing import NamedTuple

from _brief import STYLES, units
from _visual_report import fit


THEMES = tuple(row[0] for row in STYLES)


class Jacket(NamedTuple):
    x: int
    width: int
    top: int
    size: int
    sub: int
    credit: int
    alt: str


JACKETS = {
    "swiss":   Jacket(118,1684,243,151,93,916,""),
    "consult": Jacket(133,1010,323,109,72,842,"玻璃幕墙的锐角与垂直线条"),
    "keynote": Jacket(123,1674,229,141,77,931,"黑色背景上的弧形晨光"),
    "blue":    Jacket(145,1630,211,119,85,590,"江面、跨江大桥与城市天际线"),
    "linen":   Jacket(165,982,284,97,65,756,"窗边的秋叶、陶瓶和亚麻书册"),
    "finance": Jacket(136,988,237,108,63,739,"深绿色立面与古铜色曲线"),
}


def feature(page,key,last):
    if key not in JACKETS or page.get("lead_photo") or page.get("alternate") or page.get("compact"):
        return False
    if page["layout"]=="cover":
        return (units(page["title"])<=33 and len(page["lines"])<=1 and not page.get("note")
                and (not page["lines"] or units(page["lines"][0])<=60))
    return (last and page["layout"]=="timeline" and len(page["lines"])==2
            and units(page["title"])<=22 and units(page.get("note",""))<=39
            and all(re.search(r"[：:]",line) for line in page["lines"])
            and max(map(units,page["lines"]))<=35)


def plate(key):
    if key=="swiss":
        return {}
    data=dict(bg_image=f"media/otto-business/{key}.png",bg_alt=JACKETS[key].alt)
    if key in ("finance","keynote"):
        data.update(polarity="dark",bg="#001E15" if key=="finance" else "#000000")
    return data


def colors(theme,key):
    if key=="keynote":
        return dict(theme,ink="#FFFFFF",accent="#C6D8FF",ink_muted="#D3D6DF",rule="#5F6674")
    if key=="finance":
        return dict(theme,ink="#FFFDF3",accent="#F1CC91",ink_muted="#E2E9DE",rule="#818F7D")
    if key=="linen":
        return dict(theme,ink="#34261B",ink_muted="#483421")
    return theme


def masthead(key,brand,scene,label,logo):
    p=JACKETS[key]
    centered=key in ("blue","keynote") and not logo
    if logo:
        logo(p.x,62)
    start=152 if logo else 0
    name=brand.get("name",scene)
    label(name,p.x+start,78,p.width-start,fit(name,p.width-start,34),
          "accent" if key=="finance" else "ink",key!="linen","center" if centered else "left")


def cover(page,key,label,rect,brand,scene,logo):
    masthead(key,brand,scene,label,logo)
    p=JACKETS[key]
    x,w,y=p.x,p.width,p.top
    title=page["title"].strip()
    parts=re.split(r"(?=暨)|(?<=：)|(?=——)",title,maxsplit=1)
    if min(map(units,parts))<2 or max(map(units,parts))>18:
        parts=[title]
    lead=parts[0]
    pair=len(parts)==2
    year=re.fullmatch(r"(\d{4})\s*(年?.{2,12})",lead)
    centered=key in ("keynote","blue")
    align="center" if centered else "left"

    if key=="swiss":
        rect(x,161,w,5,"ink",group="rule")
        rect(1682,62,120,64,"accent",group="art-0")
    elif key=="consult":
        rect(x,249,119,9,"accent",group="rule")
    elif key=="finance":
        rect(x,169,97,4,"accent",group="rule")

    if key=="swiss" and year:
        # The year is the main graphic; it and the words remain live text.
        label(year[1],x-14,155,1160,330,"accent",True,group="title-0")
        label(year[2],x,612,998,fit(year[2],998,133),bold=True,tag="h1",group="title-0")
        if pair:
            rect(1161,623,4,160,"ink",group="rule")
            label(parts[1],1210,636,592,fit(parts[1],592,61,2),bold=True,group="title-1")
    elif key=="finance" and year:
        label(year[1],x,188,w,176,"accent",False,group="title-0")
        label(year[2],x,430,w,fit(year[2],w,105),bold=True,tag="h1",group="title-0")
        if pair:
            label(parts[1],x,595,w,fit(parts[1],w,59),"ink_muted",group="title-1")
    else:
        count=1 if pair or units(title)*p.size<=w*.94 else 2 if units(title)<23 or centered else 3
        cap={ "keynote":368, "blue":333, "linen":403, "finance":410 }.get(key,450)
        size=min(fit(lead,w,p.size,count),int(cap/(count*1.35)))
        if not pair and count==1:
            y+=45
        label(lead,x,y,w,size,"ink",key!="linen",align,"h1",group="title-0")
        if pair:
            y+=round(size*1.47)+16
            tone="ink" if key in ("blue","linen") else "accent"
            label(parts[1],x,y,w,fit(parts[1],w,p.sub),tone,key=="blue",align,group="title-1")
        if key=="linen":
            rect(x,688,103,3,"ink_muted",group="rule")
    if page["lines"]:
        credit=re.sub(r"\s+"," ",page["lines"][0]).strip()
        room=770 if key=="finance" else min(w,870) if key=="consult" else w
        rows=2 if units(credit)*25>room*.93 else 1
        label(credit,x,p.credit,room,fit(credit,room,32,rows),"ink_muted",align=align,group="credit")


def closing(page,key,label,rect,brand,scene,logo):
    masthead(key,brand,scene,label,logo)
    title,note=page["title"],page.get("note","")
    p=JACKETS[key]
    wide=key in ("swiss","keynote","blue")
    center=key=="keynote"
    align="center" if center else "left"
    x=p.x
    room=p.width if wide else min(p.width,944)
    top=166 if wide else 189
    label(title,x,top,room,fit(title,room,89 if wide else 71),bold=key!="linen",
          align=align,tag="h2",group="closing")
    if wide:
        gap=70
        width=(room-gap)//2
        y=459 if key=="swiss" else 345
        rect(x,y-45,room,4 if key=="swiss" else 2,"rule",group="path")
    else:
        gap=0
        width=room
        y=340
        rect(x,529,width,2,"rule",group="path")
    for i,line in enumerate(page["lines"]):
        date,action=re.split(r"[：:]",line,maxsplit=1)
        name=f"event-{i}"
        left=x+(width+gap)*i if wide else x
        ty=y if wide else y+220*i
        rect(left+(width//2-28 if center else 0),ty-23,56 if not wide else 88,
             6 if key=="swiss" else 4,"accent",group=name)
        label(date,left,ty,width,fit(date,width,111 if key=="swiss" else 68),"accent",
              key!="linen",align,group=name)
        label(action,left,ty+(153 if key=="swiss" else 94),width,
              fit(action,width,43 if key=="swiss" else 36,2),"ink",key=="swiss",align,group=name)
    if note:
        foot={"blue":595,"keynote":906,"swiss":882,"linen":794,"consult":803,"finance":802}[key]
        width=room if wide else 740 if key=="finance" else 857
        label(note,x,foot,width,fit(note,width,34,1 if wide else 2),"ink_muted",align=align,group="summary")

def metric(page,key,label,rect,goals):
    caption,value=page["title"].rsplit(None,1)
    detail=page["lines"][0] if page["lines"] else ""
    if key=="keynote":
        label(caption,128,178,1664,fit(caption,1664,61),align="center",tag="h2",group="caption")
        label(value,128,260,1664,fit(value,1664,306),"ink",True,"center",group="metric")
        if detail and not goals:
            label(detail,173,726,1574,fit(detail,1574,49,2),"ink_muted",align="center",group="detail")
    elif key=="swiss":
        label(value,110,210,1000,fit(value,1000,296),"accent",True,group="metric")
        label(caption,1176,328,616,fit(caption,616,72,2),bold=True,tag="h2",group="caption")
        rect(128,633,1664,6,"ink",group="rule")
        if detail and not goals:
            label(detail,128,719,1664,fit(detail,1664,57,2),bold=True,group="detail")
    elif key=="blue":
        rect(128,188,1664,447,"tint")
        rect(128,188,14,447,"accent",group="rule")
        label(caption,207,344,769,fit(caption,769,61,2),"ink",True,tag="h2",group="caption")
        label(value,987,271,762,fit(value,762,201),"accent",True,"center",group="metric")
        if detail and not goals:
            label(detail,128,735,1664,fit(detail,1664,52,2),align="center",group="detail")
    elif key=="finance":
        rect(128,185,1664,462,"ink")
        rect(128,647,1664,7,"gold",group="rule")
        label(caption,198,364,671,fit(caption,671,58,2),"bg",True,tag="h2",group="caption")
        label(value,880,256,838,fit(value,838,235),"gold",False,"right",group="metric")
        if detail and not goals:
            label(detail,128,744,1664,fit(detail,1664,51,2),group="detail")
    elif key=="linen":
        label(caption,128,206,1664,fit(caption,1664,76),tag="h2",group="caption")
        label(value,128,347,838,fit(value,838,196),"accent",group="metric")
        rect(970,345,2,287,"rule",group="rule")
        if detail and not goals:
            label(detail,1044,397,748,fit(detail,748,49,4),group="detail")
    else:
        label(caption,128,178,1664,fit(caption,1664,76),bold=True,tag="h2",group="caption")
        rect(128,310,1664,4,"accent",group="rule")
        label(value,128,379,806,fit(value,806,223),"accent",True,group="metric")
        if detail and not goals:
            label(detail,1004,433,788,fit(detail,788,49,4),bold=True,group="detail")
    if not goals:
        return
    vertical=key in ("consult","linen")
    for i,pair in enumerate(goals):
        g=f"goal-{i}"
        if vertical:
            y=(338 if key=="linen" else 398)+160*i
            rect(1034,y,758,2,"rule",group=g)
            label(pair[1],1034,y+43,325,fit(pair[1],325,36),"ink_muted",group=g)
            label(pair[2],1368,y+23,424,fit(pair[2],424,60),bold=key!="linen",align="right",group=g)
        else:
            left=128+i*564
            align="center" if key in ("keynote","blue") else "left"
            if key=="blue" and i:
                rect(left-19,714,2,158,"rule",group=g)
            label(pair[1],left,712,526,fit(pair[1],526,35),"ink_muted",align=align,group=g)
            label(pair[2],left,780,526,fit(pair[2],526,72),bold=True,align=align,group=g)
