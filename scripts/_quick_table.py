"""One table geometry and palette for the browser and editable PowerPoint."""
from html import escape
import re
from xml.etree import ElementTree as ET

from _brief import units
from _edition_timing import NS
from _quick_profile import mix
from _reading_motion import attributes
from _theme_direction import DIRECTIONS
from _quick_feature import size_for
from _pptx_ooxml import EMU_PER_PX, px_sz_hundredths


def table_bounds(page,key):
    """Reserve a commentary column only when the cells fit without smaller body type."""
    if page.get("evidence_kind")=="table":
        return 128,337,990,"evidence"
    top = 380 if page.get("note") else 320
    if key not in DIRECTIONS or page.get("alternate") or page.get("limits") or page.get("compact"):
        return 128,top,1664,"full"
    rows=page["lines"]
    kind=DIRECTIONS[key].table
    required=sum(max(4,max(map(units,col)))*32+48 for col in zip(*rows))
    if kind in ("left","right") and len(rows)<=6 and required<=1156 and units(page["title"])<=22 and units(page.get("note",""))<=39:
        width={"swiss":1156,"linen":1112,"rose":1140,"amber":1100,"ice-fog":1124}.get(key,1132)
        if required<=width:
            return (1792-width if kind=="left" else 128),max(197,542-len(rows)*68),width,kind
    inset={"center":92,"inset":60,"strip":0,"banner":0}.get(kind,0)
    if required>1664-inset*2 or len(rows)>6:
        return 128,top,1664,"full"
    return 128+inset,top+(19 if inset else 0),1664-inset*2,kind if kind not in ("left","right") else "full"


def table_heading(page,key,label,rect):
    x,top,w,kind=table_bounds(page,key)
    title=page["title"]
    note=page.get("note","")
    if kind in ("left","right"):
        start=128 if kind=="left" else x+w+68
        room=1664-w-68
        if key in ("consult","amber"):
            rect(start,top,room,680,"tint")
            start+=31
            room-=62
        rect(start,top+59,room if key in ("swiss","ice-fog") else 130,7,"mark")
        clauses = re.split(r"(?<=[，。！？])",title)
        title_size=size_for(title,room*2.35,61)
        if units(title)<=12:
            title_size=min(title_size,int(room*1.72/units(title)))
        if len(clauses)==2 and all(clauses) and max(map(units,clauses))<=9:
            title_size=min(title_size,int(.92*room/max(map(units,clauses))))
        label(title,start,top+108,room,title_size,bold=True,tag="h2")
        if note:
            label(note,start,top+390,room,size_for(note,room*4.12,35),"ink_muted")
    else:
        center=kind=="center"
        align="center" if center else "left"
        dx=39 if kind=="banner" else 0
        if dx:
            rect(x,164,9,92,"mark")
        label(title,x+dx,157,w-dx,size_for(title,(w-dx)*.94,72 if center else 77),bold=True,align=align,tag="h2")
        if note:
            label(note,x+dx,278,w-dx,size_for(note,(w-dx)*.94,36),"ink_muted",align=align)
        if kind in ("inset","strip"):
            rect(x,top-15,w,4,"mark")


def table_spec(page, theme, key):
    rows = page["lines"]
    bg, ink, accent = theme["bg"], theme["ink"], theme["accent"]
    cols = list(zip(*rows))
    measure = page.get("limits") or [max(4, max(map(units, col))) for col in cols]
    _,top,width,kind=table_bounds(page,key)
    size = max(14, min(30 if page.get("limits") else 40, int((width-48*len(cols))/max(1,sum(measure)))))
    weights = [v*size+48 for v in measure]
    widths = [max(24, round(w+(width-sum(weights))/len(cols))) for w in weights]
    widths[-1] += width-sum(widths)
    height = max(24, min(151 if len(rows)<=4 else 132, (932-top)//len(rows)))
    if kind in ("left","right"):
        height=min(162,680//len(rows))
    if page.get("alternate"):
        if not page.get("limits"):
            height=min(height,114)
            top+=(932-top-height*len(rows))//2
        key="swiss" if key=="consult" else "consult"
    if kind=="evidence":
        top,height=337,min(116,500//len(rows))
    styles = []
    for i, row in enumerate(rows):
        cells = []
        for j, value in enumerate(row):
            numeric = j and any(re.match(r"^[+−\d-]", s) for s in cols[j][1:])
            bold = not i or not j or row[0] in ("合计", "总计") or cols[j][0] in ("预计完成","首期拨付")
            fill = bg if i%2 else mix(bg, ink, .048)
            color = ink
            if not i:
                fill, color = (ink, bg) if key == "consult" else (theme["tint"], accent)
                if key in ("avant-collage", "liquid-chrome"):
                    fill, color = ink, bg
                elif key=="sunset-story":
                    fill, color = accent, bg
            elif key=="avant-collage":
                fill = theme["paper"] if j else bg
            elif row[0] in ("合计", "总计"):
                fill, color = theme["tint"], accent
            elif j and bold:
                color = accent
            if key in DIRECTIONS:
                if i==0:
                    if key in ("finance","blue"):
                        fill,color=ink,bg
                    elif key in ("titanium","cobalt","amber"):
                        fill,color=mix(bg,accent,.16),ink
                    elif key in ("linen","swiss","rose","keynote","aurora-silk"):
                        fill,color=bg,accent
                elif row[0] not in ("合计","总计"):
                    if key in ("linen","swiss","rose","keynote","aurora-silk"):
                        fill=bg
                    if key in ("mint-glass","orchid","cobalt","finance","ice-fog") and not j:
                        fill=theme["tint"]
                    if key in ("swiss","titanium") and j and bold:
                        fill,color=theme["tint"],ink
                    if key=="swiss":
                        color=ink
            if re.match(r"^[−-]\d", value):
                color = "#FFB899" if theme.get("polarity") == "dark" else "#A12A15"
                fill = mix(bg, color, .09)
                bold = True
            cells.append((fill, color, "r" if numeric else "l", bold, min(33,size) if not i else size))
        styles.append(cells)
    return top, widths, height, styles


def html_table(page, theme, key, anim, groups=None):
    top, widths, h, styles = table_spec(page, theme, key)
    x,_,width,_=table_bounds(page,key)
    font = theme["brand"].get("font", "SimSun" if key=="linen" else "Microsoft YaHei")
    html = [f'<table {anim} style="position:absolute;left:{x}px;top:{top}px;width:{width}px;'
            f'border-collapse:separate;border-spacing:0;table-layout:fixed;font-family:{font};font-variant-numeric:tabular-nums">']
    html.append("<colgroup>"+"".join(f'<col style="width:{w}px">' for w in widths)+"</colgroup>")
    for i, row in enumerate(page["lines"]):
        tag = "th" if not i else "td"
        row_attrs = attributes(groups, f"row-{i}") if groups else ""
        html.append(f"<tr {row_attrs}>")
        for text, (fill, fg, align, bold, size) in zip(row, styles[i]):
            html.append(f'<{tag} style="background:{fill};color:{fg};font-size:{size}px;'
                        f'font-weight:{700 if bold else 400};height:{h}px;padding:0 22px;'
                        f'overflow-wrap:anywhere;line-height:1.25;text-align:{"right" if align=="r" else "left"};'
                        f'border-bottom:2px solid {theme["rule"]}">{escape(text)}</{tag}>')
        html.append("</tr>")
    return "".join(html)+"</table>"


def native_table(data, page, theme, key):
    top, widths, h, styles = table_spec(page, theme, key)
    x,_,width,_=table_bounds(page,key)
    for prefix, uri in NS.items():
        ET.register_namespace(prefix, uri)
    a = "{"+NS["a"]+"}"
    root = ET.fromstring(data)
    frame = next(f for f in root.findall(".//p:graphicFrame", NS) if f.find(".//a:tbl", NS) is not None)
    frame.find("p:xfrm/a:off", NS).attrib.update(x=str(round(x*EMU_PER_PX)), y=str(round(top*EMU_PER_PX)))
    frame.find("p:xfrm/a:ext", NS).attrib.update(cx=str(round(width*EMU_PER_PX)), cy=str(round(len(styles)*h*EMU_PER_PX)))
    for grid, width in zip(frame.iter(a+"gridCol"), widths, strict=True):
        grid.set("w", str(round(width*EMU_PER_PX)))
    for row, spec in zip(frame.iter(a+"tr"), styles, strict=True):
        row.set("h", str(round(h*EMU_PER_PX)))
        for cell, (fill, fg, align, bold, size) in zip(row.iter(a+"tc"), spec, strict=True):
            for para in cell.iter(a+"p"):
                props = para.find(a+"pPr")
                if props is None:
                    props = ET.Element(a+"pPr")
                    para.insert(0, props)
                props.set("algn", align)
            for r in cell.iter(a+"rPr"):
                r.attrib.update(sz=str(px_sz_hundredths(size)), b=str(int(bold)))
                r.find(".//a:srgbClr", NS).set("val", fg[1:])
                r.find(a+"ea").set("typeface", theme["brand"].get("font", "SimSun" if key=="linen" else "Microsoft YaHei"))
            pr = cell.find(a+"tcPr")
            pr.attrib.update(marL=str(round(22*EMU_PER_PX)), marR=str(round(22*EMU_PER_PX)))
            for c in pr.iter(a+"srgbClr"):
                c.set("val", theme["rule"][1:])
            no_fill = pr.find(a+"noFill")
            if no_fill is not None:
                pr.remove(no_fill)
            ET.SubElement(ET.SubElement(pr, a+"solidFill"), a+"srgbClr", val=fill[1:])
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
