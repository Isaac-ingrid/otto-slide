"""Recognize small comparable data tables and draw matching browser and Office charts."""
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from _quick_profile import mix
from _theme_direction import DIRECTIONS
from _chart_motion import Cue, point_cue, segment_cue

import _series as series_model
from _series import CHARTS


def period_order(labels):
    """Return True for chronological categories, False for conflicting order, None for names."""
    groups=[]
    for label in labels:
        label=re.sub(r"\s+","",label)
        label=re.sub(r"^(20\d\d)[./-](\d{1,2})$",r"\1年\2月",label)
        label=re.sub(r"^(20\d\d)[./-]([Qq][1-4])$",r"\1\2",label)
        for i,month_name in enumerate(("一","二","三","四","五","六","七","八","九","十","十一","十二"),1):
            if re.fullmatch(r"(?:20\d\d年?)?"+month_name+"月",label):
                label=label[:-len(month_name)-1]+str(i)+"月"
                break
        part=re.fullmatch(r"(?:(20\d\d)年?)?(?:Q([1-4])|([一二三四1-4])季度|(\d{1,2})月)?",label,re.I)
        if not part or not label:
            return None
        year,q,quarter,month=part.groups()
        section=q or quarter or month or "0"
        value=int(section.translate(str.maketrans("一二三四","1234")))
        if month and not 1<=value<=12:
            return False
        groups.append(("month" if month else "quarter" if q or quarter else "year",int(year or 0),value))
    return len({(unit,bool(year)) for unit,year,_ in groups})==1 and all(a<b for a,b in zip(groups,groups[1:]))


def simple_chart(rows, *, automatic=False, prefer_line=False):
    if not rows or not rows[0] or any(not r for r in rows):
        return
    labels=[r[0] for r in rows[1:]]
    if re.fullmatch(r"月份?|month",rows[0][0],re.I) and all(re.fullmatch(r"\d{1,2}",s) for s in labels):
        labels=[s+"月" for s in labels]
    return series_model.detect(rows,period_order(labels),automatic=automatic)


def number(v):
    clean=v.replace(",","").replace("−","-").rstrip("%％")
    return float(clean) if "." in clean else int(clean)


def chart_caption(rows):
    if series_model.has_delta(rows):
        return series_model.delta_caption(rows)
    if any(r[-1] in series_model.MISSING for r in rows[1:]):
        return "缺失值保留为空，折线不跨越缺口。"
    if period_order([r[0] for r in rows[1:]]):
        return series_model.chart_info({"lines":rows})["caption"]
    best=max(rows[1:],key=lambda r:number(r[-1]))
    return f"{rows[0][-1]}，{best[0]}最高，为 {best[-1]}。"


def chart_kind(rows):
    """Recognise an explicit additive bridge, otherwise use the shared detector."""
    if (4<=len(rows)<=6 and len(rows[0])==2 and rows[-1][0]=="合计" and "增量" in rows[0][1]
            and all(len(r)==2 and re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)",r[1]) for r in rows[1:])):
        vals=[number(r[1]) for r in rows[1:]]
        if sum(vals[:-1])!=vals[-1]:
            raise ValueError("增量合计与各项之和不一致")
        return "bridge" if all(vals) else None
    return simple_chart(rows,automatic=True)


def chart_style(page,key):
    if key not in DIRECTIONS or page.get("alternate"):
        return None
    from _brief import units
    style=DIRECTIONS[key].chart
    if page.get("compact") or len(page["lines"])>6 or units(page.get("note",""))>44:
        return "wide"
    if page["layout"]=="comparison" and style in ("left","right"):
        return {"consult":"left","finance":"right","linen":"center","titanium":"right",
                "rose":"wide","orchid":"center","amber":"left"}.get(key,"split")
    if page["layout"]=="bridge" and style=="split":
        return "right"
    if page["layout"]=="comparison" and style=="center" and key!="keynote":
        return "right"
    return style


def chart_data(page, key, theme):
    if series_model.extended(page):
        return series_model.plot(page,theme)
    rows = page["lines"]
    mode = page["layout"]
    labels = [r[0] for r in rows[1:]]
    if mode == "bridge":
        from decimal import Decimal
        vals = [series_model.value(r[1]) for r in rows[1:]]
        values = [[sum(vals[:i], Decimal(0)) for i in range(len(vals)-1)]+[Decimal(0)], vals]
        names = ["累计起点", rows[0][1]]
        num_max = float(max(vals)) or 1.0
        num_min = 0.0
    else:
        values = [[number(c) for c in col] for col in list(zip(*rows[1:]))[1:]]
        names = rows[0][1:]
        num_max = float(max(map(max, values))) or 1.0
        num_min = float(min(map(min, values)))
    colors = [mix(theme["ink_muted"], theme["bg"], .22), theme["accent"]]
    import math
    step = 10**max(0, math.floor(math.log10(num_max))-1)
    low = int(num_min*.85//step)*step if mode == "trend" else 0
    high = num_max*1.17
    if mode=="trend" and len(values)>1:
        low = min(low, num_min - (high-num_min)*.27)
    if mode=="trend" and len(values)==1:
        colors[0]=theme["accent"]
        bottom,top=min(values[0]),max(values[0])
        margin=max((top-bottom)*.6,top*.025)
        low,high=max(0,bottom-margin),top+margin
    bounds = (128, 379, 1110, 525) if (key=="consult") != bool(page.get("alternate")) else (160, 422, 1600, 487)
    if page.get("insight") and len(values)==1 and not page.get("alternate"):
        bounds = {"avant-collage":(744,378,1024,516), "sunset-story":(128,353,1098,546),
                  "liquid-chrome":(690,350,1090,549), "light-trails":(147,400,1626,502)}.get(key,bounds)
    style=chart_style(page,key)
    if style:
        bounds={"left":(693,401,1099,488),"right":(128,398,1105,493),
                "center":(230,430,1460,467),"split":(128,395,1664,505),
                "wide":(147,426,1626,473)}[style]
    return labels, values, names, colors, low, high, bounds


def draw_chart(page, key, theme, label, rect, decorations, cues=()):
    if series_model.extended(page):
        return series_model.draw(page,theme,label,rect,decorations)
    from _brief import units
    labels, values, names, colors, low, high, (x,y,w,h) = chart_data(page, key, theme)
    mode = page["layout"]
    note = page.get("note","")
    align = "center" if key=="deep-aurora" else "left"
    from _brief import CREATIVE
    custom = key in CREATIVE and page.get("insight") and len(values)==1 and not page.get("alternate")
    style=chart_style(page,key)
    if style=="center":
        align="center"
    if custom and key=="light-trails":
        align = "center"
    tw=900 if style=="split" else 1664
    label(page["title"],128,151,tw,min(75,int(tw*.94/units(page["title"]))),bold=True,align=align,tag="h2")
    if style in ("left","right"):
        start=128 if style=="left" else 1302
        financial=key=="finance" and "gold" in theme
        if key in ("consult","mint-glass","finance","orchid"):
            rect(start,307,490,584,"ink" if financial else "tint")
            start+=34
        else:
            rect(start,315,453,5,"mark")
        info=page.get("insight")
        peak=page["lines"][-1] if mode=="trend" else max(page["lines"][1:],key=lambda row:number(row[-1]))
        category=info["category"] if info else peak[0]
        value=info["value"] if info else peak[-1]
        subject=category+"  /  "+(info["series"] if info else names[-1])
        label(subject,start,380,420,min(36,int(395/units(subject))),"bg" if financial else "ink_muted",True)
        label(value,start,455,420,min(120,int(401/units(value))),"gold" if financial else "accent",True)
        rect(start,636,415,3,"rule")
        detail=(info.get("change") or note) if info else note
        if detail:
            label(detail,start,675,424,min(35,int(1780/units(detail))),"bg" if financial else "ink")
    elif style=="split":
        rect(1070,151,4,106,"mark")
        if note:
            label(note,1117,151,675,min(36,int(1190/units(note))),"ink_muted")
    elif custom and key!="light-trails":
        peak = page["insight"]
        left = 1336 if key=="sunset-story" else 134
        if key=="avant-collage":
            rect(127,319,515,558,"ink",group="detail")
            left += 36
        elif key=="liquid-chrome":
            rect(128,331,440,12,"flare",group="rule")
        else:
            rect(1272,310,3,593,"mark",group="rule")
        color = "bg" if key=="avant-collage" else "accent"
        label(peak["category"],left,405,431,48,color,True,group="detail")
        label(peak["value"],left,490,431,min(170,int(405/units(peak["value"]))),color,True,group="detail")
        label(note,left,728,431,30,color,group="detail")
    elif custom:
        label(note,128,257,1664,34,"ink_muted",align="center",group="detail")
    elif (key=="consult") != bool(page.get("alternate")):
        rect(128,276,1664,3,"ink")
        rect(1300,340,492,554,"tint")
        info=page.get("insight")
        if info:
            label(info["series"],1346,402,404,36,"ink_muted")
            subject=info["category"]+("最高" if info["change"] else "")
            label(subject,1346,477,404,min(59,int(380/units(subject))),"ink",True)
            rect(1346,598,392,3,"accent")
            label(info["value"],1346,635,407,min(101,int(381/units(info["value"]))),"accent",True)
            detail=info["change"] or info["label"]
            label(detail,1346,796,400,min(32,int(385/units(detail))),"ink_muted")
        else:
            label("数据概览" if page.get("automatic") else "经营解读" if mode!="bridge" else "增量分配",1346,400,404,39,"accent",True)
            if note:
                label(note,1346,500,404,min(41,int(2580/units(note))),bold=True)
    else:
        if page.get("alternate") and page.get("insight",{}).get("change"):
            note=(note+"　" if note else "")+page["insight"]["change"]
        if note:
            label(note,128,266,1664,min(38,int(1580/units(note))),"ink_muted",align=align)
    axis_name=page["lines"][0][0]
    unit = re.search("（([^）]+)）",axis_name)
    if axis_name:
        label("单位　"+unit[1] if unit else axis_name,x,y-76,330,min(28,int(317/units(axis_name))),"ink_muted")
    theme["prior"] = colors[0]
    if mode != "bridge":
        for j, name in enumerate(names):
            pos=x+w-(290 if len(values)==1 else 574)+285*j
            rect(pos,y-67,24,24,"accent" if j or len(values)==1 else "prior")
            label(name,pos+41,y-78,230,min(30,int(225/units(name))),"ink" if j else "ink_muted",True)
    else:
        label(names[1],x+w-355,y-76,355,30,"accent",True,"right")
    base=y+h-69
    rect(x,base,w,3)
    step=w/len(labels)
    for i, name in enumerate(labels):
        label(name, round(x+i*step),base+18,int(step)-1,min(32,int(step*.94/max(1,units(name)))),"ink_muted",True,"center")
    def py(v):
        return round(base-(float(v)-low)/(high-low)*(h-95))
    for j, vals in enumerate(values):
        if mode=="bridge" and j==0:
            continue
        points=[]
        for i, v in enumerate(vals):
            cx=round(x+(i+.5)*step)
            color="accent" if j or len(values)==1 else "prior"
            motion=""
            if mode=="trend":
                group=f"year-{j}-point-{i}"
                if cues:
                    motion=point_cue(cues[j],i,len(labels)).attrs("dot",group)
                cy=py(v)
                points.append((cx,cy))
                decorations.append(f'<circle {motion} cx="{cx}" cy="{cy}" r="11" fill="{colors[j]}"/>')
                ty=cy-65 if len(values)==1 or (v,j)>(values[1-j][i],1-j) else cy+18
                tw=round(step*.88)
            elif mode=="comparison":
                bw=round(step*.27)
                if len(values)>1:
                    cx+=round((bw+14)*(j-.5))
                cy=py(v)
                if cues:
                    group=f"pair-{i}-{j}"
                    motion=cues[i].attrs("value",group,base-cy)
                if v:
                    rect(cx-bw//2,cy,bw,base-cy,color,cues[i].attrs("grow",group) if cues else "")
                ty=cy-53
                tw=bw+12
            else:
                bw=round(step*.56)
                offset=values[0][i]
                cy=py(v+offset)
                group=f"step-{i}"
                height=py(offset)-cy
                total=i==len(vals)-1
                if cues:
                    motion=cues[i].attrs("value",group,height)
                rect(cx-bw//2,cy,bw,height,"accent" if total else "ink_muted",
                     cues[i].attrs("total" if total else "grow",group) if cues else "")
                if i<len(vals)-2:
                    rect(cx+bw//2,cy,round(step)-bw,3,"ink_muted",
                         Cue(cues[i].end-65,120,"wipe(right)").attrs("link",group+"-link") if cues else "")
                tw=round(step*.88)
                ty=cy-55
            display = page["lines"][i+1][1 if mode=="bridge" else j+1].strip()
            label(display,cx-tw//2,ty,tw,min(38,int((tw-6)/units(display))),
                  "accent" if j else "ink_muted",bool(j),"center",motion=motion)
        for i,((x1,y1),(x2,y2)) in enumerate(zip(points,points[1:])):
            trace=segment_cue(cues[j],i,len(labels)).attrs("trace",f"year-{j}-line-{i}") if cues else ""
            decorations.append(f'<line {trace} x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{colors[j]}" stroke-width="7"/>')


def editable_trend_floor(values):
    """Pad the plotted range (including any reference) and round down in display units."""
    import math
    numbers=[float(v) for col in values for v in col if v is not None]
    bottom,top=min(numbers),max(numbers)
    if bottom<=0 or bottom/top<.45:
        return None
    span=max(top-bottom,top*.15)
    step=10**math.floor(math.log10(span/5))
    step*=5 if 5*step<=span/5 else 2 if 2*step<=span/5 else 1
    return math.floor((bottom-.24*span)/step)*step


def trend_label_side(values,plotted,j,i,span):
    """Keep outer labels apart at crossings and avoid placing them on a nearby guide."""
    v=float(values[j][i])
    peers=sorted((float(col[i]),k) for k,col in enumerate(values[:plotted]) if col[i] is not None)
    side="ABOVE" if peers[-1][1]==j else "BELOW"
    lateral="LEFT" if i==len(values[j])-1 else "RIGHT"
    if len(peers)==3 and peers[1][1]==j:
        return lateral
    if len(values)>plotted:
        delta=float(values[-1][i])-v
        direction=1 if side=="ABOVE" else -1
        if 0<direction*delta<span*.15 and not any(k!=j and abs(other-v)<span*.25 for other,k in peers):
            return "BELOW" if direction==1 else "ABOVE"
    return side


def native_charts(path, pages, key, theme):
    """Only replace chart plot primitives. Surrounding copy and tables stay editable."""
    pages=[series_model.chart_view(p) for p in pages]
    if not any(p["layout"] in CHARTS for p in pages):
        return 0
    try:
        import xlsxwriter
        from pptx import Presentation
        from pptx.chart.data import CategoryChartData
        from pptx.dml.color import RGBColor
        from pptx.dml.chtfmt import ChartFormat
        from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_TICK_LABEL_POSITION
        from pptx.util import Pt
    except ImportError:
        return 0
    from _pptx_ooxml import EMU_PER_PX
    prs = Presentation(str(path))
    count=0
    def rgb(c):
        return RGBColor.from_string(c.lstrip("#"))
    base_key = key
    for slide, page in zip(prs.slides,pages,strict=True):
        key = page.get("template_theme",base_key)
        mode=page["layout"]
        if mode not in CHARTS:
            continue
        labels, values, names, colors, low, high, bounds = chart_data(page,key,theme)
        x,y,w,h=bounds
        for shape in list(slide.shapes):
            cx=(shape.left+shape.width/2)/EMU_PER_PX
            cy=(shape.top+shape.height/2)/EMU_PER_PX
            if x-2<=cx<=x+w+2 and y-2<=cy<=y+h+2 and shape.width < 1850*EMU_PER_PX:
                el=shape._element
                el.getparent().remove(el)
        data=CategoryChartData()
        data.categories=labels
        from decimal import Decimal
        ref=series_model.reference(page.get("chart",{}))
        plotted=len(values)-int(bool(ref))
        raw=[str(v).strip() for row in page["lines"][1:] for v in row[1:plotted+1]]
        percent=series_model.percent(raw)
        if ref:
            raw.append(str(ref[1]).strip())
        decimals=max((len(v.rstrip("%％").partition(".")[2]) for v in raw),default=0)
        fmt="#,##0"+("."+"0"*decimals if decimals else "")+("%" if percent else "")
        if mode=="diverging" and any(v.startswith("+") for v in raw):
            fmt=f"+{fmt};-{fmt};{fmt.removeprefix('#,##')}"
        factor=100 if percent else 1
        if percent:
            low,high=low/100,high/100
        for name, vals in zip(names,values):
            data.add_series(name,[None if v is None else Decimal(str(v))/factor for v in vals],fmt)
        kind={"trend":XL_CHART_TYPE.LINE_MARKERS,"comparison":XL_CHART_TYPE.COLUMN_CLUSTERED,
              "diverging":XL_CHART_TYPE.BAR_CLUSTERED,"bridge":XL_CHART_TYPE.COLUMN_STACKED}[mode]
        frame=slide.shapes.add_chart(kind,*(int(round(v*EMU_PER_PX)) for v in bounds),data)
        frame.name=page["title"]
        chart=frame.chart
        chart.has_legend=False
        chart.has_title=False
        chart.font.name=theme["brand"].get("font","Microsoft YaHei")
        chart.font.color.rgb=rgb(theme["ink_muted"])
        chart.font.size=Pt(16)
        axis=chart.value_axis
        if not page.get("editable"):
            axis.maximum_scale=high
            axis.minimum_scale=low
        elif mode=="trend":
            floor=editable_trend_floor(values)
            if floor is not None:
                axis.minimum_scale=floor/factor
                # Leave the upper bound automatic for subsequent workbook edits.
        axis.has_major_gridlines=False
        axis.visible=False
        axis.tick_label_position=XL_TICK_LABEL_POSITION.NONE
        axis.format.line.fill.background()
        from pptx.enum.chart import XL_TICK_MARK
        axis.major_tick_mark=XL_TICK_MARK.NONE
        axis.minor_tick_mark=XL_TICK_MARK.NONE
        cat=chart.category_axis
        cat.major_tick_mark=XL_TICK_MARK.NONE
        cat.tick_label_position=XL_TICK_LABEL_POSITION.LOW
        cat.format.line.color.rgb=rgb(theme["rule"])
        cat.tick_labels.font.size=Pt(16)
        cat.tick_labels.font.color.rgb=rgb(theme["ink_muted"])
        if mode=="diverging":
            cat.reverse_order=True
            cat.format.line.color.rgb=rgb(theme["ink_muted"])
            cat.tick_label_position=XL_TICK_LABEL_POSITION.LOW
        if len(labels)>8 or page.get("inset"):
            cat.tick_labels.font.size=Pt(11)
        if mode!="trend":
            chart.plots[0].gap_width=85 if key in ("keynote","rose","linen") else 48 if key in ("titanium","swiss") else 60
        for j,series in enumerate(chart.series):
            if mode=="bridge" and not j:
                series.format.fill.background()
                series.format.line.fill.background()
                continue
            color=rgb(colors[j])
            series.format.fill.solid()
            series.format.fill.fore_color.rgb=color
            if mode=="trend":
                series.smooth=False
                series.format.line.color.rgb=color
                series.format.line.width=Pt(3)
                series.marker.size=7 if len(labels)>8 else 9
                series.marker.format.fill.solid()
                series.marker.format.fill.fore_color.rgb=color
                series.marker.format.line.color.rgb=color
            else:
                series.format.line.fill.background()
            if j>=plotted:
                from pptx.enum.dml import MSO_LINE_DASH_STYLE
                from pptx.enum.chart import XL_MARKER_STYLE
                series.format.line.dash_style=MSO_LINE_DASH_STYLE.DASH
                series.marker.style=XL_MARKER_STYLE.NONE
                continue
            series.has_data_labels=True
            dl=series.data_labels
            dl.show_value=True
            dl.number_format=fmt
            dl.position=(XL_LABEL_POSITION.ABOVE if mode=="trend" else
                         XL_LABEL_POSITION.CENTER if mode=="bridge" else XL_LABEL_POSITION.OUTSIDE_END)
            label_size=11 if len(labels)>8 or plotted>=3 or page.get("inset") else 15 if mode=="comparison" else 17
            if mode=="diverging":
                # WPS pushes long labels back over the same-colour bar near the plot edge.
                # Count the displayed sign, separators, common precision and percent suffix.
                digits=max(len(f"{int(abs(v)):,}") for v in values[j])
                width=digits+int(any(v.startswith(("+","-","−")) for v in raw))+int(percent)
                width+=decimals+1 if decimals else 0
                if width>5:
                    label_size=min(label_size,max(10,76//width))
            dl.font.size=Pt(label_size)
            dl.font.bold=bool(j)
            dl.font.color.rgb=rgb(theme["bg"] if mode=="bridge" else colors[j])
            if mode=="trend":
                focus=series_model.highlight(page["lines"],page.get("chart",{})) if series_model.extended(page) else None
                for i,v in enumerate(values[j]):
                    if v is None:
                        continue
                    point=series.points[i]
                    side=trend_label_side(values,plotted,j,i,(high-low)*factor)
                    point.data_label.position=getattr(XL_LABEL_POSITION,side)
                    # WPS can ignore series-level font defaults after a point override.
                    point.data_label.font.size=dl.font.size
                    point.data_label.font.color.rgb=color
                    # At a crossing the guide can occupy the only free lane. Mask
                    # its stroke with the native label's fill, keeping the value live.
                    if ref or plotted==3:
                        fill=ChartFormat(point.data_label._dLbl).fill
                        fill.solid()
                        fill.fore_color.rgb=rgb(theme["bg"])
                    if (j,i)==focus:
                        point.marker.size=11 if len(labels)>8 else 13
            elif mode=="diverging":
                for i,v in enumerate(values[0]):
                    if v<0:
                        point=series.points[i]
                        warning=rgb(series_model.warning(theme))
                        point.format.fill.solid()
                        point.format.fill.fore_color.rgb=warning
                        point.data_label.position=XL_LABEL_POSITION.OUTSIDE_END
                        point.data_label.font.size=dl.font.size
                        point.data_label.font.color.rgb=warning
        if mode=="comparison" and series_model.has_delta(page["lines"]):
            # Independent workbook column: it is not plotted on the monetary scale.
            import io
            buf=io.BytesIO()
            with xlsxwriter.Workbook(buf,{"in_memory":True,"strings_to_formulas":False,"strings_to_urls":False}) as book:
                ws=book.add_worksheet("Sheet1")
                ws.write_row(0,0,page["lines"][0])
                ws.set_column("A:D",20)
                for i,row in enumerate(page["lines"][1:],1):
                    ws.write_string(i,0,row[0])
                    for j,raw_cell in enumerate(row[1:],1):
                        raw_s=str(raw_cell).strip()
                        pct=raw_s.endswith(("%","％"))
                        precision=len(raw_s.rstrip("%％").partition(".")[2])
                        code="#,##0"+("."+"0"*precision if precision else "")+("%" if pct else "")
                        ws.write_number(i,j,series_model.value(raw_s)/(100 if pct else 1),book.add_format({"num_format":code}))
            chart.part.chart_workbook.update_from_xlsx_blob(buf.getvalue())
        if mode=="bridge":
            # Keep waterfall start positions and totals in sync when source cells are edited.
            import io
            buf=io.BytesIO()
            with xlsxwriter.Workbook(buf,{"in_memory":True,"strings_to_formulas":False,"strings_to_urls":False}) as book:
                ws=book.add_worksheet("Sheet1")
                ws.set_column("A:C",20)
                ws.write_row(0,0,["渠道", *names])
                entry=book.add_format({"num_format":fmt,"font_color":"#145AB1"})
                total_fmt=book.add_format({"num_format":fmt})
                for idx, cat_name in enumerate(labels,1):
                    ws.write_string(idx,0,cat_name)
                    if idx==len(labels):
                        ws.write_number(idx,1,0,total_fmt)
                        ws.write_formula(idx,2,f"=SUM(C2:C{idx})",total_fmt,Decimal(str(values[1][-1]))/factor)
                    else:
                        if idx==1:
                            ws.write_number(idx,1,0,total_fmt)
                        else:
                            ws.write_formula(idx,1,f"=SUM(C2:C{idx})",total_fmt,Decimal(str(values[0][idx-1]))/factor)
                        ws.write_number(idx,2,Decimal(str(values[1][idx-1]))/factor,entry)
                        point=chart.series[1].points[idx-1]
                        point.format.fill.solid()
                        point.format.fill.fore_color.rgb=rgb(theme["ink_muted"])
            chart.part.chart_workbook.update_from_xlsx_blob(buf.getvalue())
        count+=1
    with TemporaryDirectory(dir=path.parent) as folder:
        target=Path(folder)/"charts.pptx"
        prs.save(str(target))
        target.replace(path)
    return count
