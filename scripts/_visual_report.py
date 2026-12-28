"""Subject-aware typography over full bleed plates for the nine report themes."""
import re
from typing import NamedTuple

from _brief import units


class Plate(NamedTuple):
    # Copy-safe bounds in stage pixels, followed by type scale and credit baseline.
    left: int
    width: int
    top: int
    size: int
    second: int
    credit: int
    align: str
    subject: str
    alt: str


PLATES = {
    "ice-fog": Plate(134,1200,175,109,62,459,"left","bottom","雾中雪峰与晨光"),
    "mint-glass": Plate(134,722,220,94,53,829,"left","right","薄荷色光学玻璃与折射光"),
    "deep-aurora": Plate(875,896,302,94,67,829,"right","left","极光与静水倒影"),
    "titanium": Plate(128,723,260,98,56,844,"left","right","折叠的拉丝钛金属"),
    "amber": Plate(142,951,315,101,62,817,"left","right","日落时的琥珀色沙丘"),
    "cobalt": Plate(864,921,242,96,72,830,"right","left","钴蓝色建筑与光影"),
    "orchid": Plate(196,1528,188,118,72,538,"center","bottom","淡紫色半透明纱幕"),
    "rose": Plate(959,839,315,92,61,796,"center","left","玫瑰铜色花瓣与露珠"),
    "aurora-silk": Plate(122,1108,192,119,70,581,"left","bottom","暗色背景上的暖金色流光"),
}


def fit(text, width, cap, rows=1):
    return min(cap,int(width*(.94 if rows==1 else rows*.85)/max(1,units(text))))


def feature(page,key,last):
    if key not in PLATES or page.get("alternate") or page.get("compact") or page.get("lead_photo"):
        return False
    layout=page["layout"]
    if layout=="cover":
        return units(page["title"])<=29
    return last and layout=="timeline" and len(page["lines"])==2 and units(page["title"])<=22


def cover(page,key,label,rect,brand,scene,logo):
    p=PLATES[key]
    x,w,y,align=p.left,p.width,p.top,p.align
    title=page["title"].strip()
    spans=re.split(r"(?=暨)|(?<=：)|(?=——)",title,maxsplit=1)
    if min(map(units,spans))<2 or max(map(units,spans))>17:
        spans=[title]
    byline=brand.get("name",scene)
    offset=150 if logo else 0
    if logo:
        logo(x,62)
    label(byline,x+offset,78,w-offset,fit(byline,w-offset,34),"ink",True,align)
    if key in ("titanium","cobalt","mint-glass"):
        rect(x,151,w,2,"accent",group="rule")
    serif=key in ("rose","amber")
    year=re.fullmatch(r"(\d{4})\s*(.+)",spans[0])
    if year and key in ("mint-glass","titanium","cobalt") and units(year[2])<=10:
        z={"mint-glass":183,"titanium":202,"cobalt":222}[key]
        label(year[1],x,y-50,w,z,"accent" if key!="titanium" else "ink",key!="mint-glass",
              align,group="title-0")
        label(year[2],x,y-32+int(z*1.32),w,fit(year[2],w,p.size),"ink",True,align,"h1",group="title-0")
        if len(spans)>1:
            label(spans[1],x,y+int(z*1.32)+121,w,fit(spans[1],w,p.second),
                  "ink_muted",False,align,group="title-1")
    else:
        single=len(spans)==1
        multi=single and units(title)*p.size>w*.95
        rows=3 if multi and units(title)>20 else 2 if multi else 1
        z=min(fit(spans[0],w,p.size,rows),int((p.credit-y-24)/(rows*1.34)))
        label(spans[0],x,y,w,z,"ink",not serif,align,"h1",group="title-0")
        if not single:
            label(spans[1],x,y+round(z*1.43)+12,w,fit(spans[1],w,p.second),
                  "accent" if key not in ("ice-fog","rose") else "ink_muted",False,align,group="title-1")
    if page["lines"]:
        t=re.sub(r"\s+"," ",page["lines"][0]).strip()
        rows=1 if p.subject=="bottom" or units(t)*26<w*.94 else 2
        # Break at the byline separator, never between the year and the month.
        breaks=[m.end() for m in re.finditer(r"\s+[/／|｜·]\s+",t)]
        if rows==2 and breaks:
            cut=min(breaks,key=lambda i:max(units(t[:i]),units(t[i:])))
            z=min(fit(t[:cut],w,32),fit(t[cut:],w,32))
            if z>=25:
                for i,part in enumerate((t[:cut].strip(),t[cut:].strip())):
                    label(part,x,p.credit+48*i,w,z,"ink_muted",align=align,group="credit")
                return
        label(t,x,p.credit,w,fit(t,w,32,rows),"ink_muted",align=align,group="credit")


def result(page,key,label,rect,goals):
    """Clear the artwork on evidence pages. Use type and whitespace for the main figure."""
    heading,value=page["title"].rsplit(None,1)
    detail=page["lines"][0] if page["lines"] else ""
    centered=key in ("deep-aurora","orchid","aurora-silk")
    right=key in ("ice-fog","cobalt","titanium")
    soft=key in ("rose","mint-glass","amber","orchid")
    if goals and key in ("mint-glass","titanium","aurora-silk"):
        # A wide chapter divider, leaving a single baseline for the three commitments.
        label(heading,128,326,930,fit(heading,930,75,2),bold=True,tag="h2",group="caption")
        label(value,1116,227,676,fit(value,676,250),"accent",not soft,"right",group="metric")
    elif centered:
        label(heading,128,172,1664,fit(heading,1664,62),"ink",False,"center","h2",group="caption")
        label(value,128,263,1664,fit(value,1664,302),"accent",not soft,"center",group="metric")
        if not goals and detail:
            label(detail,152,753,1616,fit(detail,1616,44,2),"ink_muted",align="center",group="detail")
    elif goals:
        flip=key in ("rose","cobalt")
        x=1094 if flip else 128
        left=128 if flip else 956
        label(heading,x,320,698,fit(heading,698,58),bold=True,tag="h2",group="caption")
        label(value,x,428,698,fit(value,698,225),"accent",not soft,group="metric")
        for i,pair in enumerate(goals):
            y=250+i*195
            g=f"goal-{i}"
            rect(left,y-7,818,3,"rule",group=g)
            label(pair[1],left,y+57,353,fit(pair[1],353,39),"ink_muted",group=g)
            label(pair[2],left+362,y+26,456,fit(pair[2],456,73),bold=True,align="right",group=g)
        return
    else:
        number_x,copy_x=(883,128) if right else (128,1115)
        y=293 if key in ("rose","amber") else 348
        label(value,number_x,y,909,fit(value,909,268),"accent",not soft,
              "right" if right else "left",group="metric")
        label(heading,copy_x,y+2,672,fit(heading,672,71,2),bold=True,tag="h2",group="caption")
        if detail:
            rect(copy_x,y+202,657,3,"rule",group="rule")
            label(detail,copy_x,y+251,668,fit(detail,668,43,4),"ink_muted",group="detail")
    if goals:
        rect(128,697,1664,2,"rule",group="rule")
        for i,pair in enumerate(goals):
            x=128+563*i
            g=f"goal-{i}"
            align="center" if centered else "left"
            label(pair[1],x,735,533,fit(pair[1],533,34),"ink_muted",align=align,group=g)
            label(pair[2],x,798,533,fit(pair[2],533,69),bold=not soft,align=align,group=g)


def closing(page,key,label,rect,brand,scene,logo):
    side=PLATES[key].subject
    # Reprise just a portion of the cover. The text field is an editable shape.
    horizontal=side=="bottom"
    start=0 if side!="left" else 710
    width=1920 if horizontal else 1210
    rect(start,0,width,692 if horizontal else 1080,"bg")
    x=start+112
    if logo:
        logo(x,52)
    label(brand.get("name",scene),x+(151 if logo else 0),70,736,31,"ink_muted")
    title=page["title"]
    w=width-224
    label(title,x,151 if horizontal else 193,w,fit(title,w,79 if horizontal else 75),bold=True,
          tag="h2",group="closing")
    for i,entry in enumerate(page["lines"]):
        when,what=re.split("[：:]",entry,maxsplit=1)
        g=f"event-{i}"
        left=x+865*i if horizontal else x
        top=315 if horizontal else 377+228*i
        room=795 if horizontal else w
        rect(left,top-24,room,3,"rule",group=g)
        if i:
            rect(left,top-25,110,5,"accent",group="path")
        label(when,left,top,room,fit(when,room,64),"accent",True,group=g)
        label(what,left,top+98,room,fit(what,room,38,2),group=g)
    if page.get("note"):
        note=page["note"]
        label(note,x,588 if horizontal else 884,w,fit(note,w,33,1 if horizontal else 2),
              "ink_muted",group="summary")
