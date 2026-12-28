"""Recognize small comparable data tables and draw matching browser and Office charts."""
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from _quick_profile import mix
from _theme_direction import DIRECTIONS
from _chart_motion import Cue, point_cue, segment_cue

CHARTS = ("trend", "comparison", "bridge")


def period_order(labels):
    """Return True for chronological categories, False for conflicting order, None for names."""
    groups=[]
    for label in labels:
        label=re.sub(r"\s+","",label)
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


def simple_chart(rows, *, prefer_line=False):
    """Chart only short, dense matrices with comparable positive values."""
    if not 4<=len(rows)<=7 or len(rows[0]) not in (2,3):
        return
    if len(rows[0][0])>12 or any(len(r)!=len(rows[0]) or not r[0] or len(r[0])>10 or re.search("小计|合计|总计",r[0]) for r in rows[1:]):
        return
    if len(set(r[0] for r in rows[1:]))!=len(rows)-1:
        return
    if any(not s or len(s)>8 or re.search("编号|电话|编码|日期|号码|邮编|身份证|序号",s) for s in rows[0][1:]):
        return
    nums=[v for r in rows[1:] for v in r[1:]]
    if len(rows[0])==2 and not re.search("客流|访问|量|金额|人|次数|率|满意度|完成度|活跃度|覆盖度|指数|占比|额|销量|件|元|成本|总数|数量|营收|成绩|数|时长|销量|占比|收入|得分|支出|费用|预算|利润|价格|家|单价|台|户",rows[0][1]):
        return
    if not all(re.fullmatch(r"(?:0|[1-9]\d{0,5}|[1-9]\d{0,2},\d{3})(?:\.\d{1,2})?%?",v) for v in nums):
        return
    if len({v.endswith("%") for v in nums})>1 or not any(number(v)>0 for v in nums):
        return
    if len(rows[0])==3:
        units=[re.findall(r"[（(]([^）)]+)[）)]",h) for h in rows[0][1:]]
        if units[0]!=units[1] or not (re.search("计划|目标|去年|上期|上年|预算|同期|预计|20\\d{2}",rows[0][1]) or
            re.search("20\\d{2}|预计|实际|完成",rows[0][2])):
            return
    periods=period_order([r[0] for r in rows[1:]])
    if periods is None and re.match(r"^(?:季度|月份|日期|时间|年度)",rows[0][0]):
        return
    if periods is False or (not periods and any(len(r[0])>6 for r in rows[1:])):
        return
    if len(rows[0])==3:
        def dimension(s):
            return re.sub(r"20\d\d|年|计划|预计|目标|上期|上|本期|实际|完成|同期|去年|预算|今年|本年|[\s（）()]", "",s)
        if dimension(rows[0][1])!=dimension(rows[0][2]) or rows[0][1]==rows[0][2]:
            return
    if not periods and len(rows[0])==2 and re.search("编号|电话|邮编|编码",rows[0][0]):
        return
    if periods and (prefer_line or len(rows[0])==2 or all(number(r[2])>number(r[1]) for r in rows[1:]) or
                    all(number(r[2])<number(r[1]) for r in rows[1:])):
        return "trend"
    if len(rows)<=5 and max(len(v) for v in nums)<=6:
        return "comparison"


def number(v):
    clean=v.replace(",","").rstrip("%")
    return float(clean) if "." in clean else int(clean)


def chart_caption(rows):
    best=max(rows[1:],key=lambda r:number(r[-1]))
    return f"{rows[0][-1]}，{best[0]}最高，为 {best[-1]}。"


def chart_kind(rows):
    if not 4 <= len(rows) <= 6:
        return None
    first = rows[0][0]
    if not re.fullmatch(r"(季度|月份|渠道|区域|产品)（(万元|件|家|元|人)）", first):
        return None
    if not all(re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)", c) for r in rows[1:] for c in r[1:]):
        return None
    vals = [[int(c.replace(",", "")) for c in r[1:]] for r in rows[1:]]
    if len(rows[0]) == 2 and rows[-1][0] == "合计" and "增量" in rows[0][1]:
        if sum(v[0] for v in vals[:-1]) != vals[-1][0]:
            raise ValueError("增量合计与各项之和不一致")
        return "bridge" if all(v[0] for v in vals) else None
    if len(rows[0]) != 3 or rows[-1][0] in ("合计", "总计"):
        return None
    if first.startswith(("季度", "月份")):
        return "trend" if period_order([r[0] for r in rows[1:]]) and all(v[1] > v[0] for v in vals) else None
    return "comparison" if len(vals) <= 4 and max(max(v) for v in vals)<100000 else None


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
    rows = page["lines"]
    mode = page["layout"]
    labels = [r[0] for r in rows[1:]]
    values = [[number(c) for c in col] for col in list(zip(*rows[1:]))[1:]]
    names = rows[0][1:]
    if mode == "bridge":
        vals = values[0]
        values = [[sum(vals[:i]) for i in range(len(vals)-1)]+[0], vals]
        names = ["累计起点", names[0]]
    colors = [mix(theme["ink_muted"], theme["bg"], .22), theme["accent"]]
    import math
    step = 10**max(0, math.floor(math.log10(max(map(max,values)) or 1))-1)
    low = int(min(map(min, values))*.85//step)*step if mode == "trend" else 0
    high = max(map(max, values))*1.17
    if mode=="trend" and len(values)>1:
        # Leave room for the lower data label, even on charts starting near zero.
        minimum = min(map(min, values))
        low = min(low, minimum - (high-minimum)*.27)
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
        peak=max(page["lines"][1:],key=lambda row:number(row[-1]))
        category=info["category"] if info else peak[0]
        value=info["value"] if info else peak[-1]
        subject=category+"  /  "+names[-1]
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
            label(note,1346,500,404,min(41,int(2580/units(note))),bold=True)
    else:
        if page.get("alternate") and page.get("insight",{}).get("change"):
            note+="　"+page["insight"]["change"]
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
        return round(base-(v-low)/(high-low)*(h-95))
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
            display = page["lines"][i+1][j+1] if mode!="bridge" and page.get("automatic") else f"{v:,}"
            label(display,cx-tw//2,ty,tw,min(38,int((tw-6)/units(display))),
                  "accent" if j else "ink_muted",bool(j),"center",motion=motion)
        for i,((x1,y1),(x2,y2)) in enumerate(zip(points,points[1:])):
            trace=segment_cue(cues[j],i,len(labels)).attrs("trace",f"year-{j}-line-{i}") if cues else ""
            decorations.append(f'<line {trace} x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{colors[j]}" stroke-width="7"/>')


def native_charts(path, pages, key, theme):
    """Only replace chart plot primitives. Surrounding copy and tables stay editable."""
    if not any(p["layout"] in CHARTS for p in pages):
        return 0
    try:
        from pptx import Presentation
        from pptx.chart.data import CategoryChartData
        from pptx.dml.color import RGBColor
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
        decimals=max((len(v.rstrip("%").partition(".")[2]) for r in page["lines"][1:] for v in r[1:]),default=0)
        from decimal import Decimal
        percent=page["lines"][1][1].endswith("%")
        fmt="#,##0"+("."+"0"*decimals if decimals else "")+("%" if percent else "")
        if percent:
            low,high=low/100,high/100
        for name, vals in zip(names,values):
            data.add_series(name,[Decimal(str(v))/(100 if percent else 1) for v in vals],fmt)
        kind={"trend":XL_CHART_TYPE.LINE_MARKERS,"comparison":XL_CHART_TYPE.COLUMN_CLUSTERED,
              "bridge":XL_CHART_TYPE.COLUMN_STACKED}[mode]
        frame=slide.shapes.add_chart(kind,*(v*EMU_PER_PX for v in bounds),data)
        frame.name=page["title"]
        chart=frame.chart
        chart.has_legend=False
        chart.has_title=False
        chart.font.name=theme["brand"].get("font","Microsoft YaHei")
        chart.font.color.rgb=rgb(theme["ink_muted"])
        chart.font.size=Pt(16)
        axis=chart.value_axis
        axis.maximum_scale=high
        axis.minimum_scale=low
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
                series.marker.size=10
                series.marker.format.fill.solid()
                series.marker.format.fill.fore_color.rgb=color
                series.marker.format.line.color.rgb=color
            else:
                series.format.line.fill.background()
            series.has_data_labels=True
            dl=series.data_labels
            dl.show_value=True
            dl.number_format=fmt
            if mode=="trend":
                above = len(values)==1 or (values[j][0],j) > (values[1-j][0],1-j)
                dl.position = XL_LABEL_POSITION.ABOVE if above else XL_LABEL_POSITION.BELOW
            else:
                dl.position = XL_LABEL_POSITION.CENTER if mode=="bridge" else XL_LABEL_POSITION.OUTSIDE_END
            if mode=="trend" and len(values)==2:
                # The higher series can change from one month to the next.
                for i, value in enumerate(values[j]):
                    above = (value,j) > (values[1-j][i],1-j)
                    pos = XL_LABEL_POSITION.ABOVE if above else XL_LABEL_POSITION.BELOW
                    if pos != dl.position:
                        series.points[i].data_label.position = pos
            dl.font.size=Pt(15 if mode=="comparison" else 17)
            dl.font.bold=bool(j)
            dl.font.color.rgb=rgb(theme["bg"] if mode=="bridge" else theme["accent"] if j else theme["ink_muted"])
        if mode=="bridge":
            # Keep waterfall start positions and totals in sync when source cells are edited.
            import io
            import xlsxwriter
            buf=io.BytesIO()
            with xlsxwriter.Workbook(buf,{"in_memory":True,"strings_to_formulas":False,"strings_to_urls":False}) as book:
                ws=book.add_worksheet("Sheet1")
                ws.set_column("A:C",20)
                ws.write_row(0,0,["渠道", *names])
                entry=book.add_format({"num_format":"#,##0","font_color":"#145AB1"})
                for idx, cat_name in enumerate(labels,1):
                    ws.write_string(idx,0,cat_name)
                    if idx==len(labels):
                        ws.write_number(idx,1,0)
                        ws.write_formula(idx,2,f"=SUM(C2:C{idx})",None,values[1][-1])
                    else:
                        if idx==1:
                            ws.write_number(idx,1,0)
                        else:
                            ws.write_formula(idx,1,f"=SUM(C2:C{idx})",None,values[0][idx-1])
                        ws.write_number(idx,2,values[1][idx-1],entry)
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
