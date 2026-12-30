"""Generate an offline deck from a brief and optional UTF-8 outline."""
import argparse
import sys
from contextlib import contextmanager
from _first_run import DEMO, DEMO_BRIEF, installation
from copy import deepcopy
import math
import shutil
from _quick_profile import apply_brand, load_brand, read_defaults, remember, profile_path
from _chart_motion import chart_cues
from _reading_motion import reading_cues, office_cues, attributes, page_transition, transition_xml
from _quick_feature import cover, metric, closing
from _quick_charts import CHARTS, draw_chart, native_charts
from _cjk_fit import heading_pair, wrap_semantic_lines
import _series
import _relations as relations
from _quick_table import html_table, native_table, table_heading
from html import escape
import json
from pathlib import Path
from _asset_root import ASSETS
import re
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

import deck_shell
import _creative
import _theme_layout
import _visual_report as editorial
import _business_report as business
import _personal as personal
from _template_styles import body_palette
from _brief import CREATIVE
from _brief import (CATALOG, STYLES, NAMES, SCENES, MOTIONS, DENSITIES,
                    STYLES_BY_NAME, route, paginate, units, ATOM)
from _motion_preferences import TRANSITIONS, playback_request, preference_text
from _pptx_ooxml import audit_compiled_pptx, EMU_PER_PX
from _edition_timing import NS, _timing
from html_to_pptx import compile_html_to_pptx, quick_browser
from _pptx_dom import EXTRACT_JS
from lint_deck import lint_deck_file


def _safe_units(text):
    return max(1e-6, units(text))


def design(key, motion):
    if key in CREATIVE:
        theme = _creative.palette(key)
    elif key in CATALOG:
        theme = dict(CATALOG[key]["theme"], visual_style=key)
    else:
        palette = next(s[2:6] for s in STYLES if s[0] == key)
        theme = dict(zip(("bg", "ink", "accent", "ink_muted"), ["#"+c for c in palette]))
    if key=="finance":
        theme["gold"]="#F1CC91"
    theme.update(progress_bar=False, motion={"无": "none", "增强": "cinematic"}.get(motion, "refined"))
    return theme


def goal_entries(text):
    entries = [re.fullmatch(r"(.{1,12}?)\s*([\d,]+(?:\.\d+)?\s*(?:[a-zA-Z%％\u4e00-\u9fff]{1,6}))", part)
               for part in text.rstrip("。").split("，")]
    return entries if len(entries) == 3 and all(entries) else []


def page_cues(page,key,duration):
    rows=page["lines"]
    count=len(rows[0])-1+int(bool(_series.reference(page.get("chart",{})))) if page["layout"]=="trend" else 0
    return chart_cues(page["layout"],key,len(rows)-1,duration,series_count=count)


def cadence(key, layout, duration):
    if not duration:
        return 0, "fade"
    if layout == "table":
        return min(duration, 300), "fade"
    if layout in ("cover", "metric", "timeline", *CHARTS):
        return round(duration*1.35), {"swiss":"wipe(left)", "consult":"wipe(up)",
                                     "deep-aurora":"box(out)"}.get(key,"fade")
    return duration, "fade"


def slide(page, number, total, plan, key, theme, anchors=None):
    key=page.get("template_theme",key)
    alt=bool(page.get("alternate"))
    centered = (key in ("keynote", "linen", "deep-aurora")) != alt
    swiss = key == "swiss"
    serif=key=="linen" or (key=="rose" and page["layout"] in ("cover","metric","timeline"))
    font = theme["brand"].get("font", "SimSun" if serif else "Microsoft YaHei")
    layout, title, lines = page["layout"], page["title"], page["lines"]
    duration = MOTIONS[plan["motion"]]
    setting = plan.get("transition",plan["motion"])
    transition, ms = page_transition(page,key,MOTIONS.get(setting,MOTIONS["标准"]),number==total,
                                     override=setting,entrances=bool(duration))
    if layout=="fragment":
        return dict(slide_number=number,page_id=page.get("page_id"),project_id=plan.get("project_id"),
                    notes=page.get("source",""),include_header=False,
                    html=page["html_fragment"],transition=transition,transition_dur=ms or None)
    groups = reading_cues(page,key,duration)
    cues = page_cues(page,key,duration)
    duration, entrance = cadence(key,layout,duration)
    if cues or groups:
        duration, entrance = 245, "fade"
    effect = {"wipe(left)":"wipe","wipe(up)":"float-up","box(out)":"scale-in"}.get(entrance,"fade")
    anim = (f'data-anim="{effect}" data-anim-order="1" data-anim-delay="0" data-anim-dur="{duration}"'
            if duration else 'data-anim="none"')
    parts = []

    def grouped_motion(name, x, y):
        if anchors is not None and groups:
            anchors[(round(x),round(y))] = name
        return attributes(groups, name)

    def protected(text):
        terms = [m[0] for m in ATOM.finditer(text)]
        terms.extend(v for v in plan.get("protected_terms",[])+page.get("protected_terms",[]) if v and v in text)
        return terms

    def line_parts(text,size,w,bold):
        if units(text)*size > w*.96 and len(text)>7:
            terms = protected(text)
            wrapped, broken = wrap_semantic_lines(text,size,w*.95,protected_terms=terms,bold=bold)
            if not broken and len(wrapped)>1 and "".join("".join(wrapped).split())=="".join(text.split()):
                return wrapped
        return [text]

    def row_size(text, width, height, maximum, bold):
        # Keep all visual lines inside one label and one animation group.
        for size in range(maximum, 29, -1):
            rows = line_parts(text, size, width, bold)
            n = sum(max(1, math.ceil(units(r)*size/(width*.98))) for r in rows)
            if n*size*1.34 <= height:
                return size
        return 30

    proof=dict(page.get("proof_fields",{}))
    proof_spans={}
    def proof_attributes(text,y):
        if y<120 or y>=965 or not text.strip():
            return ""
        for k,before in proof.items():
            if text==before and k not in proof_spans:
                proof_spans[k]=[(0,len(before))]
                return f' data-field-id="{k}" data-field-before="{escape(before,quote=True)}"'
        # Some designs show a single semantic sentence as heading/value or key/detail.
        if layout in ("cover","metric","ledger","process","timeline","causality","prose"):
            for k,before in proof.items():
                if re.fullmatch(r"\d{2}",text) or not text.strip():
                    continue
                found=re.search(r"\s+".join(map(re.escape,text.split())),before)
                if not found or any(a<found.end() and found.start()<b for a,b in proof_spans.get(k,[])):
                    continue
                start,end=found.span()
                proof_spans.setdefault(k,[]).append((start,end))
                return (f' data-field-id="{k}" data-field-before="{escape(before,quote=True)}"'
                        f' data-field-start="{start}" data-field-end="{end}"')
        return ""
    def label(text, x, y, w, size, color="ink", bold=False, align="left", tag="p", motion=None, group=None, chrome=False):
        if group:
            motion = grouped_motion(group,x,y)
        if page.get("compact") and 145<=y<955 and size>30:
            size=max(30,round(size*page["compact"]))
        rows=line_parts(text,size,w,bold)
        natural=heading_pair(text,size,w,bold=bold,protected_terms=protected(text)) if tag in ("h1","h2") and len(rows)>1 else None
        if natural:
            rows,size=natural
        elif (key in editorial.PLATES or key in business.THEMES) and tag=="h2" and len(rows)>1:
            clauses=re.split(r"(?<=[，。！？])",text)
            if len(clauses)==2 and all(clauses) and max(map(units,clauses))*size<=w*.94:
                rows=clauses
        body="<br>".join(escape(line) for line in rows)
        css = (f"position:absolute;left:{x}px;top:{y}px;width:{w}px;margin:0;padding:0;"
               f"font-family:'{font}',sans-serif;font-size:{size}px;font-weight:{700 if bold else 400};"
               f"line-height:1.32;letter-spacing:0;color:{theme[color]};text-align:{align};"
               "line-break:strict;overflow-wrap:anywhere;text-wrap:balance")
        attrs=""
        if page.get("page_id"):
            attrs=proof_attributes(text,y)
            if not attrs and (layout in (*CHARTS,"overview","table","bars") or page.get("evidence_kind") in ("chart","table","summary") or page.get("metric_focus")==text):
                attrs=' data-data-bound="true"'
            if page.get("locked"):
                attrs+=' data-proof-locked="true"'
        if chrome:
            attrs+=' data-project-chrome="true"'
        parts.append(f'<{tag}{attrs} {motion or anim} style="{css}">{body}</{tag}>')

    brand = theme["brand"]
    decorations = []

    def rect(x, y, w, h, color="rule", motion="", group=None):
        if group:
            motion = grouped_motion(group,x,y)
        decorations.append(f'<rect {motion} x="{x}" y="{y}" width="{w}" height="{h}" fill="{theme[color]}"/>')

    dark = theme.get("polarity") == "dark"
    jacket=not relations.active(page) and business.feature(page,key,number==total)
    full_bleed=jacket or (not relations.active(page) and editorial.feature(page,key,number==total))
    stage=(key=="keynote" and layout=="metric" and not alt and not page.get("compact")
           and not plan.get("template",{}).get("background"))
    if full_bleed and plan.get("template"):
        # Printed cover artwork needs its own contrast, even for a custom body palette.
        original = design(key,plan["motion"])
        apply_brand(original,theme["brand"])
        theme=original
    if jacket or stage:
        theme=business.colors(theme,key)
    skyline=False
    if full_bleed:
        def logo(x,y):
            parts.append(f'<img src="media/brand.png" alt="企业标志" style="position:absolute;left:{x}px;top:{y}px;'
                         'width:128px;height:76px;object-fit:contain">')
        book=business if jacket else editorial
        render=book.cover if layout=="cover" else book.closing
        render(page,key,label,rect,brand,plan["scene"],logo if brand.get("logo") else None)
    else:
        if key in CREATIVE:
            for j in range(3):
                rect(128+j*14, 92-j*10, 10, 16+j*10, "ink" if key==_creative.SUN else "mark")
        elif swiss:
            rect(128, 76, 32, 32, "mark")
        if brand.get("logo"):
            parts.append('<img src="media/brand.png" alt="企业标志" style="position:absolute;left:128px;top:50px;'
                         'width:128px;height:76px;object-fit:contain">')
            decorations.clear()
        label(brand.get("name", plan["scene"]), 280 if brand.get("logo") else 184 if decorations else 128, 68, 920, 30 if key in editorial.PLATES else 33, bold=True, chrome=True)
        label(f"{number:02}  /  {total:02}", 1450, 68, 342, 31, "ink_muted", align="right", chrome=True)
        skyline = (key==_creative.SUN and (layout=="cover" or (number==total and layout in ("focus","split")))
                   and not page.get("lead_photo") and not page.get("compact") and not alt and not page.get("note")
                   and len(lines)<=1 and units(title)<=19)
        rect(128, 968, 1664, 2, "ink_muted" if skyline else "rule")
        if swiss or key in CREATIVE:
            rect(128, 968, round(1664*number/total), 4, "flare" if skyline else "mark")
        if layout != "cover":
            if page.get("role")=="appendix":
                label("附录",1210,72,210,29,"accent",True,"right",chrome=True)
            label(brand.get("footer", plan["scene"] if brand.get("name") else plan.get("deck_title",plan["pages"][0]["title"])[:35]),
                  128, 990, 1480, 24, "paper" if skyline else "ink_muted",chrome=True)
    align = "center" if centered else "left"
    note = page.get("note", "")
    def picture(image,x,y,w,h,group):
        motion=grouped_motion(group,x,y) if groups else anim
        parts.append(f'<img {motion} src="media/{image["file"]}" alt="{escape(title)}" '
                     f'style="position:absolute;left:{x}px;top:{y}px;width:{w}px;height:{h}px">')

    if full_bleed:
        pass
    elif page.get("metric_focus") and layout in ("focus","rows","columns","split","prose","ledger"):
        focus=page["metric_focus"]
        label(title,128,158,1664,min(68,int(1540/_safe_units(title))),bold=True,tag="h2")
        rect(128,315,588,520,"tint")
        label(focus,148,475,548,min(125,int(510/_safe_units(focus))),"accent",True,"center")
        for i,line in enumerate(lines):
            h=536//len(lines)
            label(line,782,325+i*h,1004,row_size(line,1004,h-16,44,False))
    elif relations.active(page):
        relations.draw_relation(page,theme,key,label,rect,picture,decorations,parts,anim)
    elif key in business.THEMES and layout=="metric" and not alt and not page.get("compact"):
        business.metric(page,key,label,rect,goal_entries(lines[0]) if lines else [])
    elif key in editorial.PLATES and layout=="metric" and not alt and not page.get("compact"):
        editorial.result(page,key,label,rect,goal_entries(lines[0]) if lines else [])
    elif key in CREATIVE and _creative.compose(page,key,theme,number,total,label,rect,parts,grouped_motion):
        pass
    elif _theme_layout.compose(page,key,theme,number,plan,label,rect,decorations,grouped_motion,
                               goal_entries(lines[0]) if layout=="metric" and lines else []):
        pass
    elif layout=="table" and key not in CREATIVE:
        table_heading(page,key,label,rect)
        parts.append(html_table(page,theme,key,'data-anim="none"' if groups else anim,groups))
    elif alt and layout=="cover":
        label(title,128,329,1664,min(109,int(2980/_safe_units(title))),bold=True,tag="h1",align=align,group="title-0")
        rect(824 if centered else 128,693,272,7,"mark",group="rule")
        if lines:
            label(lines[0],128,756,1664,36,"ink_muted",align=align,group="credit")
    elif layout=="cover" and page.get("lead_photo"):
        image=plan["pages"][page["lead_photo"]]["image"]
        ratio=image["ratio"]
        width=min(975,round(796*ratio))
        height=round(width/ratio)
        picture(image,1792-width,548-height//2,width,height,"title-1")
        w=1580-width
        one_line=units(title)<=9
        size=min(115,int(w*(.915 if one_line else 1.72)/_safe_units(title)))
        y=410 if lines else 450
        if not one_line:
            y-=92
        label(title,128,y,w,size,bold=True,tag="h1",group="title-0")
        rule_y=y+round(size*(1.4 if one_line else 2.7))+44
        rect(128,rule_y,139,7,"mark",group="rule")
        if lines:
            label(lines[0],128,rule_y+60,w,min(37,int(w*1.7/_safe_units(lines[0]))),"ink_muted",group="credit")
    elif layout=="cover":
        cover(page,key,align,label,rect)
    elif layout=="photo" and len(page.get("pictures",[]))>1:
        photos=page["pictures"]
        slot=1664//len(photos)
        label(title,128,155,1664,min(70,int(1550/_safe_units(title))),bold=True,tag="h2",group="heading")
        for i,image in enumerate(photos):
            width=min(slot-24,int(490*image["ratio"]))
            height=round(width/image["ratio"])
            picture(image,128+i*slot+(slot-width)//2,540-height//2,width,height,"visual")
        if lines:
            label(" ".join(lines),128,812,1664,32,group="part-0")
    elif layout=="photo" and plan.get("template") and personal.photo_layout(page,key,picture,label,rect):
        pass
    elif layout=="photo":
        image=page["image"]
        ratio=image["ratio"]
        limit=page.get("figure_width",880)
        reverse=bool(page.get("reverse")) != alt
        gap=84
        x=128 if reverse else 128+limit+gap
        w=1664-limit-gap
        width=min(limit,round(784*ratio))
        height=round(width/ratio)
        left=(1792-limit if reverse else 128)+(limit-width)//2
        picture(image,left,548-height//2,width,height,"visual")
        title_size=min(91 if not lines else 75,int(w*1.76/max(1,units(title))))
        if units(title)*title_size>w*.94 and units(title)<=10:
            title_size=min(title_size,int(w*.94/_safe_units(title)))
        def block_height(t,z,bold=False):
            return math.ceil(sum(max(1,math.ceil(units(r)*z/(w*.98))) for r in line_parts(t,z,w,bold))*z*1.34)
        body_size=42 if w>600 else 37
        while True:
            title_h=block_height(title,title_size,True)
            heights=[block_height(t,body_size,i==0 and len(lines)>1) for i,t in enumerate(lines)]
            total_h=title_h+sum(heights)+max(0,len(lines)-1)*30+(104 if lines else 62)
            if total_h<=742 or body_size<=29:
                break
            body_size-=1
        y=548-total_h//2
        label(title,x,y,w,title_size,bold=True,tag="h2",group="heading")
        rect(x,y+title_h+39,128 if not lines else 90,6,"mark",group="heading")
        y+=title_h+104
        for i,line in enumerate(lines):
            emph=i==0 and len(lines)>1
            label(line,x,y,w,body_size,"ink" if not i else "ink_muted",emph,group=f"part-{i}")
            y+=heights[i]+30
    elif layout == "overview":
        label(title,128,170,1664,min(76,int(1550/_safe_units(title))),bold=True,tag="h2",group="heading")
        step=1664//len(lines)
        for i,(caption,value) in enumerate(lines):
            x=128+step*i
            group=f"part-{i}"
            label(value,x,493 if alt else 370,step-30,min(186,int((step-50)/_safe_units(value))),
                  "accent" if i==0 else "ink",True,group=group)
            rect(x,458 if alt else 653,step-40,4,"mark" if i==0 else "rule",group=group)
            label(caption,x,333 if alt else 695,step-30,min(45,int((step-45)/_safe_units(caption))),"ink_muted",group=group)
    elif alt and layout=="prose":
        label(title,128,267,556,min(77,int(1960/_safe_units(title))),bold=True,tag="h2",group="heading")
        rect(736,224,4,594,"mark",group="heading")
        runs=page["runs"]
        z=min(47, int(5000/max(1,sum(map(units,runs)))))
        y=246
        for i,line in enumerate(runs):
            bold=i==page["peak"]
            label(line,828,y,964,z,"accent" if bold else "ink",bold,group=f"part-{i}")
            y+=math.ceil(sum(max(1,math.ceil(units(t)*z/940)) for t in line_parts(line,z,964,bold))*z*1.34)+33
    elif layout=="prose" and page.get("headline"):
        pre,value,post=page["headline"]
        label(title,128,165,1664,min(74,int(1550/_safe_units(title))),bold=True,tag="h2",group="heading")
        rect(128,309,1664,3,"rule",group="heading")
        label(pre,128,417,730,min(43,int(690/_safe_units(pre))),"ink_muted",group="part-0")
        label(value,128,510,746,min(138,int(707/_safe_units(value))),"accent",True,group="part-0")
        label(post.lstrip("，,。") or post,128,733,739,min(44,int(697/_safe_units(post))),bold=True,group="part-0")
        rest="".join(page["runs"][1:])
        rect(919,406,3,437,"rule",group="part-1")
        clauses=re.split(r"(?<=[，。；])",rest)
        clauses=[c for c in clauses if c]
        if len(clauses)>=4 and units(clauses[-2]+clauses[-1])<=21:
            clauses[-2:]=["".join(clauses[-2:])]
        if len(clauses)<=5 and max(map(units,clauses))<=21:
            for j,clause in enumerate(clauses):
                label(clause,1000,430+j*89,790,min(42,int(752/_safe_units(clause))),
                      "ink_muted" if j>=3 else "ink",group="part-1")
        else:
            label(rest,1000,425,790,min(46,int(3550/max(1,units(rest)))),group="part-1")
    elif layout == "prose":
        label(title,128,162,1664,min(74,int(1550/_safe_units(title))),bold=True,tag="h2",group="heading")
        rect(128,303,110,6,"mark",group="heading")
        runs=page["runs"]
        peak=page["peak"]
        size=48 if not page.get("ending") else 53
        while True:
            sizes=[size+(6 if i==peak else 0) for i in range(len(runs))]
            heights=[]
            for i,(t,z) in enumerate(zip(runs,sizes)):
                parts_for_text=line_parts(t,z,1630,i==peak and units(t)<76)
                rows=sum(max(1,math.ceil(units(part)*z/1615)) for part in parts_for_text)
                heights.append(rows*z*1.35+24)
            if sum(heights)<(522 if note else 588) or size<=32:
                break
            size-=1
        y=353+round(max(0,505-sum(heights))*(.4 if page.get("ending") else .12))
        for i,line in enumerate(runs):
            if i==peak and units(line)>28 and len(runs)>1:
                rect(96,y+8,6,round(heights[i]-38),"mark",group=f"part-{i}")
            label(line,128,y,1630,sizes[i],"accent" if i==peak and len(runs)>1 and units(line)<=28 else "ink",
                  i==peak and units(line)<76,group=f"part-{i}")
            y+=round(heights[i])
    elif layout in CHARTS:
        draw_chart(page,key,theme,label,rect,decorations,cues)
    elif alt and layout=="process":
        label(title,128,156,1664,min(72,int(1540/_safe_units(title))),bold=True,tag="h2")
        if note:
            label(note,128,272,1664,min(35,int(1570/_safe_units(note))),"ink_muted")
        for i,item in enumerate(lines):
            name,detail=re.split(r"[：:]\s*",item,maxsplit=1)
            y=390+i*175
            group=f"step-{i}"
            rect(128,y-21,1664,3,group=group)
            label(f"0{i+1}",128,y,142,65,"accent",True,group=group)
            label(name,328,y+9,450,min(50,int(432/_safe_units(name))),bold=True,group=group)
            label(detail,810,y+9,980,38,group=group)
    elif layout == "process":
        label(title,128,155,1664,min(74,int(1550/_safe_units(title))),bold=True,align=align,tag="h2")
        if note:
            label(note,128,281,1664,min(36,int(1560/_safe_units(note))),"ink_muted",align=align)
        for i,item in enumerate(lines):
            name,detail=re.split(r"[：:]",item,maxsplit=1)
            x=128+i*570
            group=f"step-{i}"
            label(f"0{i+1}",x,396,242,114 if swiss else 94,"accent",True,group=group)
            if i<2:
                label("→",x+275,412,222,77,"ink_muted",align="right",group=f"arrow-{i}")
            rect(x,568,503,4,"mark",group=group)
            label(name,x,605,508,min(53,int(490/_safe_units(name))),bold=True,group=group)
            label(detail,x,716,507,37,group=group)
    elif layout == "timeline":
        closing(page,("swiss" if key=="consult" else "consult") if alt else key,align,label,rect)
    elif alt and layout in ("columns","rows","ledger","bars") and lines:
        label(title,128,175,1664,min(73,int(1540/_safe_units(title))),bold=True,tag="h2")
        if note and layout in ("ledger","bars"):
            label(note,128,283,1664,min(34,int(1580/_safe_units(note))),"ink_muted")
        step=510//len(lines)
        for i,line in enumerate(lines):
            y=372+step*i
            group = f"line-{i}" if key in CREATIVE else f"part-{i}"
            rect(128,y-15,1664,2,group=group)
            rect(128,y+25,15,15,"mark",group=group)
            size=row_size(line,1535,step-20,51,i==0)
            label(line,211,y,1535,size,"ink" if i else "accent",i==0,group=group)
    elif key == "consult" and note and layout in ("bars", "ledger") and len(lines) <= 3:
        label(title, 128, 172, 1664, min(76, int(1580/_safe_units(title))), bold=True, tag="h2")
        rect(128, 328, 1664, 3, "ink")
        rect(128, 378, 526, 496, "tint")
        label(note, 167, 435, 451, 41, bold=True)
        fields = [re.split(r"[：:]\s*", s, maxsplit=1) for s in lines]
        if layout == "bars":
            def _bar_num(v):
                m = re.match(r"\+?((?:\d+(?:,\d{3})*|\d+)(?:\.\d+)?)", v.strip())
                if not m:
                    raise ValueError("条形图条目缺少数值")
                return float(m[1].replace(",", ""))
            values = [_bar_num(v) for _, v in fields]
        for i, (name, text) in enumerate(fields):
            y = 377+i*(532//len(lines))
            if layout == "bars":
                label(name, 742, y, 504, min(43,int(488/_safe_units(name))), bold=True)
                label(text, 1260, y-6, 532, 50, "accent", True, "right")
                bar = round(1050*values[i]/(max(values) or 1))
                if bar:
                    rect(742, y+94, bar, 26, "accent")
                if bar < 1050:
                    rect(742+bar, y+94, 1050-bar, 26, "tint")
            else:
                label(name, 742, y, 1050, 42, "accent", True)
                label(text, 742, y+65, 1050, 34)
    elif layout in ("bars", "ledger", "table"):
        label(title, 128, 157, 1664, min(78, int(1560 / _safe_units(title))), bold=True, align=align, tag="h2")
        if note:
            label(note, 128, 284, 1664, min(37, int(1580/_safe_units(note))), "ink_muted", align=align)
        if layout == "table":
            parts.append(html_table(page, theme, key, 'data-anim="none"' if groups else anim, groups))
        else:
            fields = [re.split(r"[：:]\s*", s, maxsplit=1) for s in lines]
            step = 542 // len(fields)
            if layout == "bars":
                def _bar_num(v):
                    m = re.match(r"\+?((?:\d+(?:,\d{3})*|\d+)(?:\.\d+)?)", v.strip())
                    if not m:
                        raise ValueError("条形图条目缺少数值")
                    return float(m[1].replace(",", ""))
                values = [_bar_num(v) for _, v in fields]
                peak = max(values) or 1
                for i, (name, value) in enumerate(fields):
                    y = 390+i*step
                    if dark:
                        w = 1650//len(fields)
                        x = 135+i*w
                        h = round(265*values[i]/peak)
                        label(value, x, 655-h, w, min(61,int(w*.92/_safe_units(value))), "accent", True, "center")
                        if h:
                            rect(x+w//4, 748-h, w//2, h, "accent" if i==0 else "ink_muted")
                        label(name, x, 805, w, min(44,int(w*.9/_safe_units(name))), bold=True, align="center")
                    else:
                        y += step//2-40
                        label(name, 128, y, 336, min(48,int(322/_safe_units(name))), bold=True)
                        bar = round(846*values[i]/peak)
                        if bar:
                            rect(490, y+9, bar, 49 if swiss else 37, "accent")
                        if bar < 846:
                            rect(490+bar, y+9, 846-bar, 49 if swiss else 37, "tint")
                        label(value, 1354, y-8, 438, min(61,int(422/_safe_units(value))), "accent", True, "right")
            elif len(fields) <= 3 and (dark or len(fields)==2):
                w = 1664 // len(fields)
                for i, (name, text) in enumerate(fields):
                    x = 128+w*i
                    rect(x, 418, w-56, 5, "mark")
                    label(f"0{i+1}", x, 451, w-58, 40, "ink_muted")
                    label(name, x, 532, w-58, min(64,int((w-68)/_safe_units(name))), "accent", True)
                    label(text, x, 674, w-62, 40 if len(fields)==3 else 48)
            else:
                for i, (name, text) in enumerate(fields):
                    y = 392+i*step
                    rect(128, y, 1664, 2)
                    label(f"0{i+1}", 128, y+26, 125, 56 if swiss else 39, "accent", True)
                    label(name, 278, y+30, 414, min(48,int(405/_safe_units(name))), bold=True)
                    label(text, 716, y+29, 1076, 37 if step>140 else 33)
    elif alt and layout=="paired":
        for i,caption in enumerate((title,page["second"])):
            x=128+i*870
            rect(x,275,782,5,"mark")
            label(caption,x,324,782,min(65,int(1300/_safe_units(caption))),"accent",True,tag="h2")
            label(lines[i],x,591,782,46)
    elif layout == "paired":
        for i, caption in enumerate((title, page["second"])):
            y = 214+i*370
            rect(128, y, 1664, 3, "mark" if i==0 else "rule")
            label(caption, 128, y+54, 765, 68, "accent", True, tag="h2")
            label(lines[i], 946, y+58, 840, 47)
    elif layout == "metric":
        goals = goal_entries(lines[0]) if lines else []
        metric(page,("swiss" if key=="consult" else "consult") if alt else key,align,label,rect,goals)
    elif alt and layout in ("focus","split"):
        label(title,128,219,1664,min(84,int(2800/_safe_units(title))),bold=True,tag="h2",align=align)
        rect(128,528,1664,4,"mark")
        if lines:
            label(lines[0],128,613,1664,51,"accent",align=align)
    elif layout == "split":
        label(title, 124, 302, 790, 84, "accent", True, tag="h2")
        if lines:
            label(lines[0], 1030, 407, 750, 48)
    elif layout == "focus" and key == "consult":
        label(title, 124, 190, 1672, min(76, int(2990 / _safe_units(title))), bold=True, tag="h2")
        if lines:
            label(lines[0], 124, 487, 1550, 66, "accent")
    elif layout == "focus":
        size = min(104 if centered else 94, int(3020 / _safe_units(title)))
        label(title, 124, 343 if centered else 285, 1672, size, bold=True, align=align, tag="h2")
        if lines:
            label(lines[0], 124, 662 if centered else 612, 1672, 52, "accent", align=align)
    else:
        label(title, 124, 177, 1672, min(76, int(2900 / _safe_units(title))), bold=True, align=align, tag="h2")
        if layout == "columns":
            step = 1672 // len(lines)
            for i, line in enumerate(lines):
                x = 124 + i * step
                label(f"{i+1:02}", x, 430, step-44, 108 if swiss else 74, "accent", True, align)
                label(line, x, 627, step-44, 48, bold=True, align=align)
        else:
            step = 450 if len(lines)==1 else min(177, 580 // len(lines))
            for i, line in enumerate(lines):
                y = 410 + step*i
                group = f"line-{i}" if key in CREATIVE else f"part-{i}"
                bold = i==page.get("emphasis")
                size = row_size(line,1518,step-12,50,bold)
                label(f"{i+1:02}", 124, y, 120, 42, "accent", True, group=group)
                label(line, 278, y, 1518, size, bold=bold, group=group)
    if note and not relations.active(page) and layout not in ("bars","ledger","table","timeline","process", *CHARTS):
        label(note, 128, 893, 1664, min(33, int(1580/_safe_units(note))), "ink_muted")
    svg_anim = 'data-anim="none"' if cues or groups else anim
    parts.insert(1 if skyline else 0, f'<svg {svg_anim} role="img" aria-labelledby="q{number}t q{number}d" width="1920" height="1080" viewBox="0 0 1920 1080" '
                 'style="position:absolute;left:0;top:0;pointer-events:none">'
                 f'<title id="q{number}t">版面与数据标记</title><desc id="q{number}d">阅读进度及内容分隔，数值详见正文。</desc>'+"".join(decorations)+'</svg>')
    plate=business.plate(key) if jacket else (dict(bg_image=f"media/otto-styles/{key}/hero.png",bg_alt=editorial.PLATES[key].alt) if full_bleed else {})
    if full_bleed and plan.get("template"):
        plate.setdefault("bg",theme["bg"])
        plate.setdefault("polarity",theme.get("polarity","light"))
    if stage:
        plate.update(bg="#0D0E12",polarity="dark")
    if layout=="table" or page.get("evidence_kind")=="table":
        parts=[s.replace("<table ",'<table data-data-bound="true" ',1) for s in parts]
    return dict(**plate,slide_number=number,page_id=page.get("page_id"),project_id=plan.get("project_id"), notes=page.get("source",""), include_header=False, html="\n".join(parts),
                transition=transition,transition_dur=ms or None)


def foreground_title(data):
    # The compiler emits the title placeholder first. Keep it above panel fills,
    # without changing its ID (animation target) or stripping extension namespaces.
    title = re.search(rb'<p:sp>(?:(?!</p:sp>).)*?<p:ph type="title"[^>]*/>.*?</p:sp>',data,re.S)
    if not title:
        return data
    content = data[:title.start()] + data[title.end():]
    return content.replace(b"</p:spTree>",title.group()+b"</p:spTree>",1)


def add_playback(data, xml, spec, animated, index):
    """Check the final OOXML against the per-slide HTML settings before publishing."""
    data = data.replace(b"</p:sld>", xml.encode()+b"</p:sld>")
    root = ET.fromstring(data)
    transitions = root.findall("p:transition", NS)
    if len(root.findall("p:timing", NS)) != int(animated):
        raise ValueError(f"第 {index+1} 页的页内动效与设置不一致。")
    duration = "{http://schemas.microsoft.com/office/powerpoint/2010/main}dur"
    if (len(transitions) != int(spec["transition"]!="none") or
            transitions and (transitions[0].find("p:"+spec["transition"], NS) is None or
                             transitions[0].get(duration) != str(spec["transition_dur"]))):
        raise ValueError(f"第 {index+1} 页的转场与 HTML 不一致。")
    return data


def finish_pptx(path, key, duration, pages, theme, anchors, slides):
    from _pptx_ooxml import group_components

    base_key = key
    with TemporaryDirectory(dir=path.parent) as folder:
        tmp = Path(folder) / path.name
        with ZipFile(path) as src, ZipFile(tmp, "w", ZIP_DEFLATED) as dst:
            for name in src.namelist():
                data = src.read(name)
                if re.fullmatch(r"ppt/slides/slide\d+\.xml", name):
                    index = int(re.search(r"slide(\d+)", name)[1])-1
                    page = pages[index]
                    key = page.get("template_theme",base_key)
                    if page["layout"] == "table" or page.get("evidence_kind")=="table":
                        data = native_table(data, page, theme, key)
                    if key not in CREATIVE:
                        data=foreground_title(data)
                    if theme["brand"].get("font"):
                        face = theme["brand"]["font"].encode()
                        data = re.sub(rb'<a:(ea|latin) typeface="[^"]*"', lambda m:
                                      b'<a:'+m[1]+b' typeface="'+face+b'"', data)
                    # Use the same resolved transition as HTML, even with static elements.
                    data = re.sub(rb"<p:transition\b[^>]*>.*?</p:transition>", b"", data, flags=re.S)
                    spec = slides[index]
                    xml = transition_xml(spec["transition"], spec["transition_dur"] or 0)
                    # Group logical shapes BEFORE generating <p:timing> so every spTgt/bldP
                    # references a top-level spTree element (shape or grpSp), never a grouped child.
                    data = group_components(data, page)
                    if not duration:
                        dst.writestr(name, add_playback(data, xml, spec, False, index))
                        continue
                    root = ET.fromstring(data)
                    def _top_id(s):
                        cn = s.find("p:nvGrpSpPr/p:cNvPr", NS) if s.tag == "{"+NS["p"]+"}grpSp" else s.find(".//p:cNvPr", NS)
                        return cn.get("id") if cn is not None else None
                    targets = [tid for s in root.find("p:cSld/p:spTree", NS)
                               if (tid := _top_id(s)) is not None and (
                                   s.find(".//a:t", NS) is not None
                                   or s.find(".//{http://schemas.openxmlformats.org/drawingml/2006/chart}chart") is not None
                                   or (page["layout"] in ("photo","photo_compare") and s.tag=="{"+NS["p"]+"}pic")
                                   or (page["layout"] == "bars" and s.tag in ("{"+NS["p"]+"}sp", "{"+NS["p"]+"}grpSp")))]
                    if not targets and page["layout"]=="fragment":
                        dst.writestr(name,add_playback(data,xml,spec,False,index))
                        continue
                    if not targets:
                        raise ValueError("未找到可编辑文字 " + name)
                    groups = reading_cues(page,key,duration)
                    speed, entrance = cadence(key,page["layout"],duration)
                    builds = {}
                    parts = page_cues(page,key,duration)
                    if parts:
                        speed, entrance = 245, "fade"
                        for frame in root.findall(".//p:graphicFrame", NS):
                            if frame.find(".//{http://schemas.openxmlformats.org/drawingml/2006/chart}chart") is None:
                                continue
                            target = frame.find(".//p:cNvPr", NS).get("id")
                            targets.remove(target)
                            kind = "series" if page["layout"]=="trend" else "category"
                            builds[target] = (kind, parts)
                    if groups:
                        speed, entrance = 245, "fade"
                    timed = office_cues(root,groups,anchors[index],targets,speed,entrance)
                    xml += _timing(timed, chart_builds=builds)
                    data = add_playback(data, xml, spec, True, index)
                dst.writestr(name, data)
        tmp.replace(path)


def verify_native_content(path, pages, *, require_native=False):
    """Check the final package after all XML rewrites, including motion-free exports."""
    with ZipFile(path) as package:
        from _review import verify_charts
        checked=verify_charts(package,pages,require_native=require_native)
        if package.testzip():
            raise ValueError("PPTX 文件校验失败，请检查可用磁盘空间。")
        for i,page in enumerate(pages,1):
            if page["layout"]=="photo_compare" and len(page.get("pictures",[]))==2:
                root=ET.fromstring(package.read(f"ppt/slides/slide{i}.xml"))
                boxes=root.findall(".//p:pic/p:spPr/a:xfrm/a:ext",NS)
                if len(boxes)<2 or any(abs(int(box.get("cx"))/int(box.get("cy"))/picture["ratio"]-1)>.005
                                       for box,picture in zip(boxes[-2:],page["pictures"])):
                    raise ValueError(f"第 {i} 页对照图片缺失或变形超过 0.5%。")
            if page.get("evidence_kind")!="table" and page["layout"] not in ("table","photo","prose","overview","focus","rows","columns","paired","split","cover"):
                continue
            root = ET.fromstring(package.read(f"ppt/slides/slide{i}.xml"))
            def plain(node):
                return "".join(t.text or "" for t in node.iter("{"+NS["a"]+"}t"))
            if page["layout"]=="table" or page.get("evidence_kind")=="table":
                cells = [[plain(c) for c in row.findall("a:tc",NS)]
                         for row in root.findall(".//a:tbl/a:tr",NS)]
                if cells != page["lines"]:
                    raise ValueError(f"第 {i} 页原生表格与输入不一致，请检查特殊字符。")
            else:
                if (page["layout"]=="photo" or page.get("lead_photo")) and not root.findall(".//p:pic",NS):
                    raise ValueError(f"第 {i} 页缺少嵌入图片。")
                text = "".join(plain(root).split())
                lines=page.get("runs",page["lines"])
                if page["layout"]=="overview":
                    lines=[word for pair in lines for word in pair]
                if page.get("source"):
                    notes=ET.fromstring(package.read(f"ppt/notesSlides/notesSlide{i}.xml"))
                    if "".join(page["source"].split()) not in "".join(plain(notes).split()):
                        raise ValueError(f"第 {i} 页原文备注不完整。")
                if page.get("headline"):
                    pre,value,post=page["headline"]
                    lines=[pre,value,post.lstrip("，,。"),*lines[1:]]
                lines=list(lines)+[page.get("note",""),page.get("second","")]
                if page["layout"]!="cover":
                    lines.append(page["title"])
                if any("".join(line.split()) not in text for line in lines):
                    raise ValueError(f"第 {i} 页文字未完整导出。")


    return checked


_NEW_SESSION = object()


@contextmanager
def _stage(name, hint):
    try:
        yield
    except (OSError, ImportError):
        raise
    except Exception as exc:
        detail = str(exc) if isinstance(exc, ValueError) else ""
        raise ValueError(f"{name}失败。{detail} {hint}") from exc


def build(folder, key, plan, brand=None, *, template=None, media=None, browser=_NEW_SESSION,
          preview_only=False, records=None, progress=None, semantic_doc=None):
    if preview_only:
        browser=None
    if browser is _NEW_SESSION:
        with quick_browser() as session:
            return build(folder, key, plan, brand, template=template, media=media, browser=session,
                         records=records,progress=progress,semantic_doc=semantic_doc)
    from _review import fit_photos
    if (template or media) and (folder.is_symlink() or (folder.exists() and any(folder.iterdir()))):
        raise ValueError("模板导出需要独立空目录，避免覆盖输入或混入历史素材")
    fit_photos(plan["pages"],units)
    pages = plan["pages"]
    def datasets():
        return [(i,p["layout"],p["lines"]) for i,p in enumerate(pages)
                if p["layout"] in ("table",*CHARTS) or p.get("evidence_kind") in ("table","chart")]
    source_data=deepcopy(datasets())
    preset=plan.get("size_preset","standard")
    for p in pages:
        p["editable"]=plan.get("delivery_mode","editable")=="editable"
    theme = design(key, plan["motion"])
    theme["independent_transitions"] = True
    if template:
        use_template_logo=brand is None and template.get("logo_png")
        brand=personal.presentation(template,plan,brand)
        if brand:
            plan["brand"]={k:v for k,v in brand.items() if k!="logo"}
        if template.get("background") or template.get("cover",key)!=key or template.get("closing",key)!=key:
            theme.pop("visual_style",None)
        body_palette(theme,template)
        if template.get("chart")=="finance" or template.get("metric")=="finance" or key=="finance":
            theme["gold"]="#F1CC91" if theme.get("polarity")!="dark" else "#704200"
        if use_template_logo:
            (folder/"media").mkdir(parents=True,exist_ok=True)
            logo=folder/"media/brand.png"
            logo.write_bytes(personal.logo_bytes(template["logo_png"]))
            brand["logo"]=str(logo)
    for filename,source in (media or {}).items():
        (folder/"media").mkdir(parents=True,exist_ok=True)
        target=folder/"media"/filename
        if source.resolve()!=target.resolve():
            shutil.copyfile(source,target)
    apply_brand(theme, brand or {})
    if brand and "logo" in brand:
        (folder/"media").mkdir(parents=True, exist_ok=True)
        if Path(brand["logo"]).resolve()!=(folder/"media/brand.png").resolve():
            shutil.copyfile(brand["logo"], folder/"media/brand.png")
    html, pptx = folder/"index.html", folder/"slides.pptx"
    for attempt in range(3):
        anchors = [{} for _ in pages]
        slides = []
        for i, page in enumerate(pages, 1):
            if progress:
                progress(f"{key} · 排版 {i}/{len(pages)}")
            with _stage(f"{key} 第 {i} 页「{page['title'][:40]}」排版", "请检查该页正文长度和配图。"):
                slides.append(slide(page, i, len(pages), plan, key, theme, anchors[i-1]))
        if preset=="light":
            for spec in slides:
                spec["html"]=spec["html"].replace("data-light-trail=","data-static-trail=")
        deck_shell.compose_deck_file(slides, html, theme=theme, title=pages[0]["title"], lang="zh-CN")
        conservation=None
        if semantic_doc is not None:
            from _content_conservation import verify
            conservation=verify(semantic_doc,html.read_text("utf-8-sig"))
        lint=lint_deck_file(html,offline=True,strict_svg=True)
        if lint["errors"]:
            raise ValueError(f"HTML 校验失败，请检查页面资源和标记。{lint['errors'][:3]}")
        frames = []
        if preview_only:
            break
        errors = check_layout(html,len(pages),browser,frames,progress)
        if not errors:
            break
        if attempt==2:
            bad = dict.fromkeys(e[0] for e in errors)
            where = "、".join(f"第 {n} 页「{pages[n-1]['title'][:32]}」" for n in list(bad)[:5])
            raise ValueError(f"{key} 布局检查失败，{where} 仍有溢出或重叠。请缩短标题、拆分正文或改用精简密度。")
        for num in {e[0] for e in errors}:
            page=pages[num-1]
            if page.get("locked"):
                raise ValueError(f"第 {num} 页「{page['title']}」已锁定且内容溢出，请解锁或缩短内容。")
            if page.get("alternate"):
                page["alternate"]=False
                page.setdefault("fixes",[]).append("所选版式无法容纳内容，已恢复默认版式")
                continue
            page["compact"]=.91 if not attempt else .82
            page.pop("headline",None)
            page.pop("lead_photo",None)
            page.pop("insight",None)
            page.setdefault("fixes",[]).append("实测发现溢出或重叠，已调整字号并重新排版")
    if records is not None:
        from _project_render import capture
        records.extend(capture(key,pages,slides,frames))
    if preview_only:
        return dict(theme=key,mode="html-estimate",content_conservation=conservation,native_charts=0,verified_values=0,warnings=lint["warnings"])
    if progress:
        progress(f"{key} · 编译 PPTX")
    measured = (browser[0], frames) if frames else None
    with _stage(f"{key} PPTX 编译", "请运行 doctor.py --smoke 检查导出环境。"):
        options={"no_browser":True} if plan.get("no_browser") else {}
        result = compile_html_to_pptx(html, pptx, text_grouping="auto", size_preset=preset, do_audit=False,
                                      measured=measured, probe_browser=browser is not None, **options)
        if not result["ok"]:
            raise ValueError(result["audit"])
    with _stage(f"{key} 图表与动效写入", "请检查图表数据和动效设置。"):
        chart_count = 0 if plan.get("chart_warning") else native_charts(pptx, pages, key, theme)
        finish_pptx(pptx, key, MOTIONS[plan["motion"]], pages, theme, anchors, slides)
    if source_data!=datasets():
        raise ValueError("排版过程中表格或图表数据发生变化，已停止交付")
    expected_charts = sum(_series.chart_view(p)["layout"] in CHARTS for p in pages)
    if chart_count and chart_count != expected_charts:
        raise ValueError(f"计划生成 {expected_charts} 张原生图表，实际只有 {chart_count} 张。")
    with _stage(f"{key} PPTX 交付核验", "请核对原稿数据与图片后重试。"):
        checked=verify_native_content(pptx,pages,require_native=bool(chart_count))
        audit = audit_compiled_pptx(pptx, expected_slides=len(pages), expected_w_emu=1920*EMU_PER_PX,
                                    expected_h_emu=1080*EMU_PER_PX)
        if not audit["ok"]:
            raise ValueError(audit)
    warnings = lint["warnings"] + result["warnings"] + plan.get("request_warnings", [])
    if not chart_count and expected_charts:
        warnings.append(plan.get("chart_warning") or "缺少 python-pptx，图表保留为可编辑图形和文字")
    if not measured:
        warnings.append("未执行浏览器页面重叠检查，请运行 doctor.py --smoke")
    size=pptx.stat().st_size
    warnings=[w for w in warnings if not w.startswith("PPTX 为 ")]
    if size>10_000_000:
        warnings.append(f"PPTX 为 {size/1e6:.2f} MB，转发时建议使用 light 静态底图预设。")
    return dict(theme=key,mode=result["mode"],text_grouping="auto",size_preset=preset,pptx_bytes=size,
                native_charts=chart_count,verified_values=checked,warnings=warnings,content_conservation=conservation)


def check_layout(html, count, browser, frames, progress=None):
    """Collect export geometry and overlap errors from the same settled frame."""
    if browser is None:
        return []
    _, goto, evaluate = browser
    errors = []
    url = html.resolve().as_uri()
    for i in range(1, count+1):
        if progress:
            progress(f"浏览器校准 {i}/{count}")
        try:
            goto(url, i, reload=i == 1)
            result = evaluate("""(() => {
              const page=document.querySelector('.slide.is-active');
              const frame=page.getBoundingClientRect(), boxes=[], errors=[], geometry=[];
              for(const el of page.querySelectorAll('p,h1,h2,table,img:not(.creative-art)')){
                const r=el.getBoundingClientRect();
                const css=getComputedStyle(el),tag=el.localName;
                const scale=page.offsetWidth/frame.width;
                const isText=!['img','table'].includes(tag);
                const lineHeight=parseFloat(css.lineHeight)||parseFloat(css.fontSize)*1.32;
                if(tag==='img' && !el.naturalWidth)errors.push("图片加载失败");
                geometry.push({tag,x:(r.left-frame.left)*scale,y:(r.top-frame.top)*scale,
                  w:r.width*scale,h:r.height*scale,font:isText?css.fontFamily.split(',')[0].replace(/['"]/g,''):'',
                  size:isText?parseFloat(css.fontSize):null,lines:isText?Math.max(1,Math.round(r.height*scale/lineHeight)):0});
                if(r.left<frame.left-1 || r.right>frame.right+1 || r.top<frame.top-1 ||
                   r.bottom>frame.bottom+1 || el.scrollWidth>el.clientWidth+2 ||
                   boxes.some(b=>r.left<b.right && b.left<r.right && r.top<b.bottom && b.top<r.bottom))
                    errors.push(el.textContent.slice(0,32));
                boxes.push(r);
              }
              const dom=(%s)(%d, 'auto');
              if(dom)dom.geometry=geometry;
              return {errors, dom};
            })()""" % (EXTRACT_JS, i))
            if not isinstance(result["dom"], dict):
                raise ValueError("页面未就绪")
            frames.append(result["dom"])
            errors.extend([i, text] for text in result["errors"])
        except Exception as exc:
            raise ValueError(f"第 {i} 页浏览器量测失败，请检查图片和字体，运行 doctor.py --smoke 后重试。") from exc
    return errors


def comparison(out, plan, *, embed_previews=False, preview_only=False):
    if plan["themes"] in (list(_theme_layout.DIRECTIONS),list(editorial.PLATES),list(business.THEMES)):
        data=dict(themes=[[k,NAMES[k]] for k in plan["themes"]],
                  pages=[p["title"] for p in plan["pages"]],
                  preview=None)
        if embed_previews:
            import base64
            data["preview"]=[["data:image/png;base64,"+base64.b64encode(
                (out/k/"wps"/f"{i}.png").read_bytes()).decode("ascii")
                for i in range(1,len(plan["pages"])+1)] for k in plan["themes"]]
        template=(ASSETS/"stage/report-gallery.html").read_text("utf8")
        if preview_only:
            template=re.sub(r'<a href="[^"]+/slides\.pptx".*?</a>',"",template)
        if plan["themes"]==list(editorial.PLATES):
            template=template.replace("06 商务　 +　 09 视觉","09 视觉主题")
        elif plan["themes"]==list(business.THEMES):
            template=template.replace("06 商务　 +　 09 视觉","06 商务主题")
        payload=json.dumps(data,ensure_ascii=False).replace("<",r"\u003c")
        (out/"compare.html").write_text(template.replace("/*data*/{}",payload),"utf8")
        return
    items = []
    for i, key in enumerate(plan["themes"]):
        name = escape(NAMES[key])
        reason = {"swiss": "大字号与左对齐，突出关键数字", "consult": "左侧结论，右侧核对渠道和行动",
                  "deep-aurora": "深色舞台与居中构图，适合现场演讲",
                  "linen": "暖色纸面与宋体，适合慢读", "keynote": "留白聚焦单一卖点"}.get(key, plan["scene"])
        reason = CREATIVE.get(key,{}).get("description",reason)
        download="" if preview_only else f'<a href="{key}/slides.pptx" download>可编辑 PPTX ↓</a>'
        items.append(f'<article><small>{["首选","备选一","备选二","备选三"][i]}</small><h2>{name}</h2>'
                     f'<p>{reason}</p><img hidden data-wps="{key}" alt="{name} 的 PPTX 预览"><iframe title="{name}" src="{key}/index.html?embed" tabindex="-1"></iframe>'
                     f'<footer><button class="zoom">放大</button><a href="{key}/index.html" target="_blank">演示 ↗</a>'
                     f'{download}</footer></article>')
    options = "".join(f'<option value="{i}">{i:02}　{escape(p["title"])}</option>'
                      for i, p in enumerate(plan["pages"], 1))
    template = (ASSETS/"stage/quick-compare.html").read_text("utf8")
    if len(items)==4:
        template = template.replace("1 / 2 / 3 放大", "1 / 2 / 3 / 4 放大")
    jump_names = {"cover":"封面", "metric":"核心数字", "trend":"折线图", "comparison":"柱状图", "bridge":"瀑布图",
                   "table":"表格", "photo":"图文", "process":"流程图", "timeline":"时间轴",
                   "diverging":"发散图", "thesis_evidence":"结论与证据", "before_after":"前后对照",
                   "photo_compare":"双图对照", "tradeoff":"方案取舍", "causality":"因果链"}
    if plan["pages"][-1]["layout"] == "timeline":
        jump_names["timeline"] = "收尾时间轴"
    jumps = "".join(f'<button data-jump="{i}" data-kind="{page["layout"]}">{i:02}　{jump_names[page["layout"]]}</button>'
                    for i, page in enumerate(plan["pages"],1) if page["layout"] in jump_names)
    template = template.replace("<!--jumps-->", jumps)
    template = template.replace("<!--title-->", escape(plan["pages"][0]["title"]))
    images = {}
    if embed_previews:
        import base64
        for key in plan["themes"]:
            images[key] = ["data:image/png;base64," + base64.b64encode(
                (out/key/"wps"/f"{n}.png").read_bytes()).decode("ascii")
                for n in range(1, len(plan["pages"])+1)]
    template = template.replace("/*preview-data*/{}", json.dumps(images))
    (out/"compare.html").write_text(template.replace("<!--pages-->", options).replace(
        "<!--cards-->", "".join(items)), encoding="utf8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json",action="store_true",help="输出项目交付清单和实际文案策略")
    parser.add_argument("--no-browser",action="store_true",help="静态导出，跳过浏览器校准")
    parser.add_argument("--demo", action="store_true", help="用内置书店数据生成三页样稿")
    parser.add_argument("--install-charts", action="store_true", help="若需要原生图表，在当前 Python 中安装缺少的 python-pptx")
    parser.add_argument("--brief", default="")
    parser.add_argument("--content", type=Path)
    parser.add_argument("--project",type=Path)
    parser.add_argument("--preview-only",action="store_true")
    parser.add_argument("--size-preset",choices=("light","standard","creative"))
    parser.add_argument("--out-dir", type=Path, default=Path("quick-deck"))
    for name, choices in [("scene", SCENES), ("style", STYLES_BY_NAME), ("density", DENSITIES)]:
        parser.add_argument("--"+name, default="自动", choices=["自动", *choices])
    parser.add_argument("--motion", choices=["自动", *MOTIONS], default="自动", help="页内动效，设为无时仍可保留转场")
    parser.add_argument("--transition", choices=["自动", *TRANSITIONS], default="自动", help="页面转场，与 --motion 页内动效独立")
    parser.add_argument("--theme")
    parser.add_argument("--template",help="我的模板名称或 .json 文件")
    parser.add_argument("--compare", action="store_true")
    parser.add_argument("--compare-business",action="store_true",help="单独对比六套商务主题")
    parser.add_argument("--compare-visual", action="store_true", help="单独对比九套视觉主题")
    parser.add_argument("--compare-all", action="store_true", help="用同一份材料对比六套商务和九套视觉主题")
    parser.add_argument("--auto-charts", action=argparse.BooleanOptionalAction, default=True,
                        help="默认自动制图，--no-auto-charts 保留表格明细")
    parser.add_argument("--full-text", action="store_true", help="正文保留全部原句")
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("--brand", type=Path)
    parser.add_argument("--remember", action="store_true")
    parser.add_argument("--forget", action="store_true")
    parser.add_argument("--fresh", action="store_true")
    args = parser.parse_args(argv)
    if args.demo:
        if args.content or args.brief or args.project or args.template or args.remember or args.forget:
            parser.error("--demo 只使用内置示例数据，不与自有材料、模板或偏好写入混用")
        args.content, args.brief, args.fresh = DEMO, DEMO_BRIEF, True
        args.theme = args.theme or "consult"
    skill = installation()
    if not skill["ready"]:
        parser.error("请使用 Python 3.10+，并确认已安装完整 Skill。缺失文件：" + "、".join(skill["missing"]))
    if args.project:
        if args.content or args.brief or args.template or args.brand or args.theme or args.plan_only or args.remember or args.forget:
            parser.error("--project 从 deck.json 读取内容和设计，请直接修改项目")
        from _project_render import run as render_project
        result=render_project(args.project,args.out_dir,preview=args.preview_only,compare=args.compare,
                              size_preset=args.size_preset,no_browser=args.no_browser)
        if args.json:
            print(json.dumps(result,ensure_ascii=False,indent=2))
            return
        print(result["viewer"])
        for warning in result["warnings"]:
            print(warning)
        return
    if args.template and (args.theme or args.style!="自动" or args.compare or args.compare_business or
                          args.compare_visual or args.compare_all or args.remember or args.forget):
        parser.error("--template 与选主题、比较及记忆开关不能同时使用，请用 templates.py preview 查看方案")
    template=personal.load(args.template) if args.template else None
    if args.fresh and args.remember:
        parser.error("--fresh 仅用于本次生成，与 --remember 互斥")
    if args.forget and args.plan_only:
        parser.error("--plan-only 不会修改偏好")
    if args.forget:
        profile_path().unlink(missing_ok=True)
        if not args.content and not args.brief:
            return
    defaults = {} if args.fresh or template else read_defaults()
    if template:
        args.theme=template["theme"]
        defaults={k:template[k] for k in ("motion","transition","density") if k in template}
    local = (args.content.parent if args.content else Path.cwd())/".otto-brand.json"
    brand_path = args.brand
    if not args.fresh and not brand_path and not template:
        if local.is_file():
            brand_path = local
        elif defaults.get("brand"):
            brand_path = Path(defaults["brand"])
    brand = load_brand(brand_path) if brand_path else (None if template else {})
    content = args.content.read_text("utf-8-sig") if args.content else ""
    if not (args.brief.strip() or content.strip()):
        parser.error("请提供 --brief 或 --content")
    plan = route(args.brief, content, scene=args.scene, style=args.style, density=args.density,
                 motion=args.motion, transition=args.transition, theme=args.theme, compare=args.compare, defaults=defaults)
    if args.compare_all or args.compare_visual or args.compare_business:
        args.compare=True
        plan["themes"]=list(business.THEMES if args.compare_business else editorial.PLATES if args.compare_visual else _theme_layout.DIRECTIONS)
        if plan["style"]=="创意":
            plan["style"]="自动"
    plan["copy_policy"]="strict" if args.full_text else "condense"
    plan["full_text"] = args.full_text
    plan["auto_charts"]=args.auto_charts
    images,media=personal.images(content,args.content.parent) if args.content else ({},{})
    plan["pages"], plan["scaffold"] = paginate(args.brief, content, plan,images)
    if template and args.plan_only:
        brand=personal.presentation(template,plan,brand)
    if brand:
        plan["brand"] = {k: v for k, v in brand.items() if k != "logo"}
    if args.plan_only:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
        return
    from _deck_project import from_plan, portable
    from _project_render import run as render_project
    doc=from_plan(plan,media,brand=brand,template=template)
    if args.size_preset:
        doc["intent"]["size_preset"]=args.size_preset
    # Render the serialized project, including its portable media bindings. Only
    # the complete, verified delivery is published by staged_output.
    args.out_dir.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=args.out_dir.parent,prefix=".otto-source-") as temp:
        root=Path(temp)
        portable(doc,plan,root,media,brand)
        result=render_project(root/"deck.json",args.out_dir,preview=args.preview_only,compare=args.compare,
                              themes=plan["themes"],build=build,require_browser=False,
                              no_browser=args.no_browser,install_charts=args.install_charts)
    out=Path(result["out_dir"])
    if args.remember:
        # Parse only the preference part of the request, never the document text.
        requested = preference_text(args.brief)
        named = any(n in requested or k in requested.lower() for k,n in NAMES.items())
        set_style = args.style != "自动" or any(k in requested for k in STYLES_BY_NAME)
        if set_style or args.theme or named:
            defaults.pop("theme", None)
            defaults.pop("style", None)
        if args.density != "自动" or re.search("精简|简短|少字|详细|标准密度", requested):
            defaults["density"] = plan["density"]
        playback = playback_request(requested)
        if args.motion != "自动" or "motion" in playback:
            # Preserve the transition from legacy profiles when only entrances change.
            defaults.setdefault("transition", plan["transition"])
            defaults["motion"] = plan["motion"]
        if args.transition != "自动" or "transition" in playback:
            defaults["transition"] = plan["transition"]
        if args.theme or named:
            defaults["theme"] = plan["themes"][0]
        elif set_style and plan["style"] != "自动":
            defaults["style"] = plan["style"]
        if args.brand:
            defaults["brand"] = str(args.brand.resolve())
        remember(defaults)
    if args.json:
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return
    print(out / ("compare.html" if args.compare else "index.html"))
    if plan["scaffold"]:
        print("提纲草稿，正文待补充")
    for warning in result["warnings"]:
        print(warning)
    if args.demo:
        if not args.compare:
            print(out / "slides.pptx")
        print(f"已检查 {len(plan['pages'])} 页 · 原生表格 {sum(p['layout']=='table' for p in plan['pages'])} 张"
              f" · 已核对图表数据 {result['checks'][0]['verified_values']} 个")


if __name__ == "__main__":
    import _runtime_utils as ru
    ru.configure_utf8_stdio()
    try:
        main()
    except (ValueError, OSError, ImportError, RuntimeError) as exc:
        raise SystemExit(f"生成失败。{exc}") from None
