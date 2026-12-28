"""Adaptive compositions for pasted outlines. Fall back to the roomy layout for dense data."""
import re

from _brief import units
from _theme_art import signature
from _visual_report import PLATES
from _theme_direction import DIRECTIONS
from _quick_feature import size_for, cover, metric, closing


def fit(text, width, cap, lines=1):
    return size_for(text, width*(.94 if lines==1 else lines*.84), cap)


def opening(page, key, label, rect, art):
    form = DIRECTIONS[key].opening
    title, lines = page["title"], page["lines"]
    if form=="grid" and re.fullmatch(r"\d{4}.{1,10}暨\s*\d{4}.{1,10}",title):
        cover(page,key,"left",label,rect)
        return
    spans = re.split(r"(?=暨|：|——)", title, maxsplit=1)
    if len(spans)==2 and spans[1].startswith("："):
        spans=[spans[0]+"：",spans[1][1:]]
    if min(map(units,spans))<3 or max(map(units,spans))>18:
        spans=[title]
    center=form in ("orbit","stage","silk")
    right=form in ("arch","planes")
    wide=center or form=="horizon"
    x,w=(128,1664) if wide else (816,976) if right else (128,975)
    align="center" if center else "left"
    if wide:
        art(135,580,1650,269)
    elif form=="grid":
        rect(1210,240,545,545,"mark",group="art-0")
        rect(1468,230,24,570,"bg",group="art-1")
        rect(1200,495,565,24,"bg",group="art-2")
    else:
        art(128 if right else 1145,182,637,637)
    z=fit(max(spans,key=units), w, 133 if wide else 117, 2 if len(spans)==1 else 1)
    if len(spans)==1 and units(title)>28:
        z=fit(title,w,77,3)
    y=(333 if len(spans)==1 and units(title)*z<w*.94 else 226) if wide else (
        431 if len(spans)==1 and units(title)*z<w*.94 else 315)
    if form=="steps":
        rect(x,y+6,10,round(z*1.32*len(spans)),"mark",group="rule")
        x+=55
        w-=55
        z=min(z,fit(max(spans,key=units),w,113,1 if len(spans)>1 else 2))
    if form in ("sun","arch","fan","alloy","fold"):
        rect(x,241,254 if form!="fan" else 835,3 if form in ("sun","arch") else 8,"mark",group="rule")
    for i,t in enumerate(spans):
        label(t,x,y+i*round(z*1.45),w,z,"accent" if i and form not in ("sun","horizon") else "ink",
              form not in ("sun","arch"),align,"h1" if not i else "p",group=f"title-{i}")
    if lines:
        label(lines[0],x,857 if wide else 797,w,fit(lines[0],w,36,1 if wide else 2),
              "ink_muted",align=align,group="credit")


def highlight(page,key,label,rect,goals,art):
    style=DIRECTIONS[key].metric
    title, value = page["title"].rsplit(None,1)
    detail = page["lines"][0] if page["lines"] else ""
    if style=="brief" and key=="consult":
        metric(page,key,"left",label,rect,goals)
        return
    if style=="center":
        label(title,128,180,1664,fit(title,1664,67),bold=True,align="center",tag="h2",group="caption")
        label(value,128,273,1664,fit(value,1664,242),"accent",True,"center",group="metric")
        art(430,605,1060,94)
    elif style in ("cut","band"):
        band=style=="band"
        if band:
            rect(128,202,1664,413,"tint",group="rule")
            rect(128,202,13,413,"mark",group="rule")
        else:
            rect(128,627,1664,5,"ink",group="rule")
        x=208 if band else 128
        label(title,x,320,710,fit(title,710,80,2),bold=True,tag="h2",group="caption")
        label(value,926,235,793 if band else 866,fit(value,780,233),"accent",True,"right",group="metric")
    else:
        flip=style=="margin"
        x=993 if flip else 128
        if not goals:
            art(193 if flip else 1206,276,489,489)
        else:
            art(262 if flip else 1285,181,410,410)
        if style=="panel":
            rect(x,186,865,428,"tint",group="rule")
            x+=54
        label(title,x,232,785,fit(title,785,65),bold=True,tag="h2",group="caption")
        label(value,x,335,784,fit(value,784,194),"accent",True,group="metric")
        if not goals and detail:
            rect(x,653,742,3,"mark",group="rule")
            label(detail,x,705,755,fit(detail,755,43,3),group="detail")
            return
    center=style=="center"
    if goals:
        for i,pair in enumerate(goals):
            x=128+564*i
            group=f"goal-{i}"
            align="center" if center else "left"
            rect(x,713,526,3,"rule",group=group)
            label(pair[1],x,738,526,fit(pair[1],526,34),"ink_muted",align=align,group=group)
            label(pair[2],x,798,526,fit(pair[2],526,78),bold=True,align=align,group=group)
    elif detail:
        label(detail,128,749,1664,fit(detail,1664,51,2),align="center" if center else "left",group="detail")


def sequence(page,style,label,rect):
    """One item = one motion group. Keep 4 marks per process step."""
    title,lines,note=page["title"],page["lines"],page.get("note","")
    steps=page["layout"]=="process"
    pairs=[re.split(r"[：:]\s*",s,maxsplit=1) for s in lines]
    if any(len(p)!=2 for p in pairs) or len(pairs)>4 or max(units(p[1]) for p in pairs)>39:
        return False
    if len(pairs)>3 and style not in ("brief","index","margin"):
        style="index"
    if style in ("brief","margin"):
        reverse=style=="margin"
        x=1273 if reverse else 128
        if not reverse:
            rect(x,186,517,717,"tint")
            x+=37
        else:
            rect(1197,192,3,697,"rule")
        label(title,x,253,463,fit(title,463,57,3),bold=True,tag="h2")
        if note:
            label(note,x,596,445,fit(note,445,36,5),"ink_muted")
        start=128 if reverse else 712
        width=1007 if reverse else 1080
    else:
        center=style=="center"
        align="center" if center else "left"
        label(title,128,157,1664,fit(title,1664,73),bold=True,align=align,tag="h2")
        if note:
            label(note,128,279,1664,fit(note,1664,36),"ink_muted",align=align)
    for i,(name,detail) in enumerate(pairs):
        g=f"step-{i}" if steps else f"part-{i}"
        index=f"{i+1:02}"
        if style in ("margin","brief"):
            dy=726//len(pairs)
            y=190+i*dy
            rect(start,y,width,3,"rule",group=g)
            label(index,start,y+20,128,57,"accent",True,group=g)
            label(name,start+141,y+20,width-141,48,bold=True,group=g)
            label(detail,start+141,y+96,width-141,fit(detail,width-141,35 if dy>190 else 29,2),group=g)
        elif style=="index":
            y=376+i*(548//len(pairs))
            rect(128,y,1664,3,group=g)
            label(index,128,y+19,164,78 if len(pairs)<4 else 59,"accent",True,group=g)
            label(name,340,y+35,408,fit(name,408,48),bold=True,group=g)
            label(detail,809,y+30,983,fit(detail,983,39,2),group=g)
        else:
            dx=1700//len(pairs)
            x=128+i*dx
            off=(i*51 if style=="ladder" else 0)
            y=370+off
            if style=="panels":
                rect(x,y,dx-36,537,"tint",group=g)
                x+=31
            else:
                rect(x,y+148,dx-64,4,"mark",group=g)
            width=dx-100
            label(index,x,y+9,width,95,"accent",True,align,group=g)
            label(name,x,y+173,width,fit(name,width,51),bold=True,align=align,group=g)
            label(detail,x,y+269,width,fit(detail,width,36,4 if off else 5),align=align,group=g)
            if steps and i<len(pairs)-1 and style!="panels":
                label("→",x+dx-94,y+42,78,54,"ink_muted",group=f"arrow-{i}")
    return True


def ending(page,key,label,rect):
    style=DIRECTIONS[key].closing
    if style in ("list","center","rail"):
        closing(page,"consult" if style=="list" else key,"center" if style=="center" else "left",label,rect)
        return
    title=page["title"]
    diary=style=="diary"
    x=128 if diary else 1164
    if not diary:
        rect(1110,175,682,714,"tint",group="closing")
    label(title,x,267,567,fit(title,567,75,3),bold=True,tag="h2",group="closing")
    if page.get("note"):
        label(page["note"],x,648,560,fit(page["note"],560,36,4),"ink_muted",group="summary")
    x=832 if diary else 128
    rect(x,506,897,3,"rule",group="path")
    for i,line in enumerate(page["lines"]):
        date,action=re.split(r"[：:]",line,maxsplit=1)
        g=f"event-{i}"
        y=207+i*362
        rect(x,y+21,12,76,"mark",group=g)
        label(date,x+49,y,818,fit(date,818,88),"accent",True,group=g)
        label(action,x+49,y+157,830,fit(action,830,42,2),bold=True,group=g)


def compose(page,key,theme,number,plan,label,rect,decorations,motion,goals):
    if key not in DIRECTIONS or page.get("alternate") or page.get("compact"):
        return False
    d=DIRECTIONS[key]
    kind=page["layout"]
    title=page["title"]
    lines=page["lines"]

    def art(x,y,w,h):
        if key not in PLATES and d.opening!="grid":
            signature(d.opening,x,y,w,h,theme,decorations.append,motion)

    if kind=="cover" and not page.get("lead_photo") and units(title)<=29:
        opening(page,key,label,rect,art)
    elif kind=="metric":
        highlight(page,key,label,rect,goals,art)
    elif kind=="timeline":
        ending(page,key,label,rect)
    elif kind in ("process","ledger"):
        style=d.sequence
        if kind=="ledger":
            prior=sum(p["layout"]=="ledger" for p in plan["pages"][:number-1])
            if prior%2:
                style={"brief":"index","margin":"center","index":"panels","panels":"brief",
                       "ladder":"margin","center":"index"}[style]
            elif number>1 and plan["pages"][number-2]["layout"]=="process":
                style={"center":"brief","panels":"index","ladder":"panels","index":"ladder",
                       "margin":"brief","brief":"center"}[style]
        return sequence(page,style,label,rect)
    elif kind in ("focus","split") and units(title)<=22 and (not lines or units(lines[0])<=42):
        if key in PLATES:
            align="center" if d.metric=="center" or key in ("orchid","rose") else "left"
            label(title,128,254,1664,fit(title,1664,104,2),bold=True,tag="h2",align=align,group="heading")
            rect(852 if align=="center" else 128,579,216,4,"mark",group="heading")
            if lines:
                label(lines[0],128,646,1664,fit(lines[0],1664,49,3),"ink_muted",align=align,group="part-0")
            return True
        if key in ("consult","finance","linen") and lines:
            left=key!="linen"
            x=128 if left else 1040
            rect(957,263,3,521,"rule",group="heading")
            label(title,x,304,751,fit(title,751,86,3),bold=key!="linen",tag="h2",group="heading")
            label(lines[0],1040 if left else 128,329,751,fit(lines[0],751,48,5),"ink_muted",group="part-0")
        else:
            center=key in ("keynote","blue")
            align="center" if center else "left"
            label(title,128,225 if lines else 350,1664,fit(title,1664,113,2),bold=True,tag="h2",align=align,group="heading")
            if lines:
                rect(868 if center else 128,568,184 if center else 1664,5,"accent",group="heading")
                label(lines[0],128,636,1664,fit(lines[0],1664,51,3),"ink_muted",align=align,group="part-0")
    elif kind in ("columns","rows") and 2<=len(lines)<=4 and max(map(units,lines))<=32:
        centered=d.sequence=="center"
        align="center" if centered else "left"
        label(title,128,168,1664,fit(title,1664,76),bold=True,align=align,tag="h2",group="heading")
        across=d.sequence in ("center","panels","ladder") and len(lines)<4
        for i,line in enumerate(lines):
            g=f"part-{i}"
            if across:
                dx=1680//len(lines)
                x=128+i*dx
                y=329+(49*i if d.sequence=="ladder" else 0)
                rect(x,y+158,dx-70,5,"mark",group=g)
                label(f"{i+1:02}",x,y,dx-70,102,"accent",True,align,group=g)
                label(line,x,y+205,dx-70,fit(line,dx-70,51,4),bold=True,align=align,group=g)
            else:
                y=346+i*(516//len(lines))
                rect(128,y,1664,3,group=g)
                label(f"{i+1:02}",128,y+18,183,56,"accent",True,group=g)
                label(line,381,y+22,1411,fit(line,1411,56),bold=i==page.get("emphasis",0),group=g)
    else:
        return False
    return True
