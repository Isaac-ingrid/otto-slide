"""Comparable numeric series shared by automatic selection, HTML, OOXML and review."""
from decimal import Decimal
import re

MISSING = {"", "—", "–", "-", "…", "N/A", "NA", "null"}
NUMBER = re.compile(r"[+\-−]?(?:0|[1-9]\d*|[1-9]\d{0,2}(?:,\d{3})+)(?:\.\d+)?[%％]?")
DELTA = re.compile(r"同比|环比|变化|增幅|增速|增长率|差异|偏差|差值|变动|涨跌|delta|change|variance",re.I)
ID = re.compile(r"编号|电话|编码|日期|号码|邮编|身份证|序号|代码|\b(?:id|code|sku)\b",re.I)
CHARTS = ("trend","comparison","bridge","diverging")


def value(raw):
    s=str(raw).strip()
    if s in MISSING:
        return None
    if not NUMBER.fullmatch(s):
        raise ValueError("需要有符号数值、百分比或缺失标记")
    return Decimal(s.replace(",","").replace("−","-").rstrip("%％"))


def percent(values):
    flags={str(v).strip().endswith(("%","％")) for v in values if str(v).strip() not in MISSING}
    if len(flags)>1:
        raise ValueError("百分比和普通数值不能混用同一刻度")
    return True in flags


def has_delta(rows):
    return len(rows[0])==4 and bool(DELTA.search(rows[0][-1]))


def comparable(names):
    if len(set(names))!=len(names) or any(not n.strip() or ID.search(n) for n in names):
        return False
    if len(names)==1:
        return True
    if len({bool(DELTA.search(n) or re.search(r'比上|较上|增加|减少|增量|净增', n)) for n in names})>1:
        return False
    def unit(s):
        m=re.search(r"[(（]([^()（）]+)[)）]$|(?<![a-zA-Z])(ms|kg|s|kWh|MB|GB|USD|CNY|%)$",s)
        return (m[1] or m[2]) if m else ""
    if len({unit(s) for s in names})!=1:
        return False
    def measure(s):
        return re.sub(r"20\d\d|[Qq][1-4]|年|计划|预计|目标|上期|本期|实际|完成|同期|去年|上年|预算|今年|本年|[\s（）()]","",s)
    if len({measure(n) for n in names})==1:
        return True
    metrics=[re.search(r"(金额|数量|时长|延迟|收入|营收|成本|利润|人数|单价|销量|比率|率|速度|得分|预算|总额|数|量|额)",s) for s in names]
    if any(metrics):
        return len({m[1] if m else "" for m in metrics})==1
    return bool(unit(names[0])) or all(re.fullmatch(r"(?:[A-Za-z]\d*|P\d+|[甲乙丙]|系列.{1,3})",s,re.I) for s in names)


def reference(chart):
    for key in ("target","baseline","target_line","baseline_line"):
        if chart.get(key) is not None:
            spec=chart[key]
            label="目标" if key.startswith("target") else "基准"
            if isinstance(spec,dict):
                label=spec.get("label",label)
                spec=spec.get("value")
            if not isinstance(label,str) or not label.strip() or value(spec) is None:
                raise ValueError("参考线需要名称和数值")
            return label,str(spec)


def validate(rows,mode,chart=None):
    chart=chart or {}
    if mode=="bridge":
        return
    delta=mode=="comparison" and has_delta(rows)
    ncols=len(rows[0])-1-int(delta)
    maximum={"trend":12,"comparison":8,"diverging":8}[mode]
    if not ((3 if mode=="trend" else 2)<=len(rows)-1<=maximum and 1<=ncols<={"trend":3,"comparison":2,"diverging":1}[mode]):
        raise ValueError("数据规模超出图表容量，请拆分系列或保留明细表")
    labels=[r[0] for r in rows[1:]]
    if len(set(labels))!=len(labels) or any(not label.strip() for label in labels+rows[0][1:]):
        raise ValueError("检查重复或空白分类和系列名")
    columns=[list(col) for col in zip(*rows[1:])][1:]
    percent([x for c in columns[:ncols] for x in c])
    for col in columns:
        percent(col)
        numeric=[value(x) for x in col]
        if mode!="trend" and None in numeric or sum(v is not None for v in numeric)<2:
            raise ValueError("可用数值不足，缺失点仅适用于折线图")
        if any(v is not None and len(v.as_tuple().digits)>15 for v in numeric):
            raise ValueError("数值超过 Excel 的 15 位有效数字，请保留文本明细")
    ref=reference(chart)
    if ref and (mode!="trend" or ref[1].strip().endswith(("%","％")) != percent(columns[0])):
        raise ValueError("参考线须为与趋势图同口径的数值")
    if "highlight" in chart or "series" in chart:
        highlight(rows,chart)


def detect(rows,periods,*,automatic=False):
    if not 4<=len(rows)<=13 or not 2<=len(rows[0])<=4 or periods is False:
        return
    if any(len(r)!=len(rows[0]) or len(r[0])>12 or re.search("小计|总计|合计",r[0]) for r in rows[1:]):
        return
    headers=rows[0][1:]
    delta=has_delta(rows)
    if not comparable(headers[:-1] if delta else headers):
        return
    if not periods and ID.search(rows[0][0]):
        return
    if len(headers)==1 and not (periods or DELTA.search(headers[0]) or re.search(
            "量|金额|人|次数|率|度|指数|占比|额|件|元|成本|数|营收|成绩|时长|收入|得分|支出|费用|预算|利润|价格|家|单价|台|户|延迟|耗时|[(（]",headers[0])):
        return
    mode="trend" if periods and not delta else "diverging" if len(headers)==1 and DELTA.search(headers[0]) else "comparison"
    try:
        validate(rows,mode)
        # A trailing unreported count and negative physical counts require confirmation.
        if not automatic and len(headers)==1 and re.search("量|人数|件数",headers[0]):
            if rows[-1][1] in MISSING or any((value(r[1]) or 0)<0 for r in rows[1:]):
                return
        if any(len(str(x))>14 for r in rows for x in r):
            return
        return mode
    except ValueError:
        return


def highlight(rows,chart):
    """Zero-based indices. A change point is the largest absolute adjacent change."""
    spec=chart.get("highlight","latest")
    j=chart.get("series",0)
    if isinstance(spec,dict):
        j=spec.get("series",j)
        spec=spec.get("index",spec.get("label",spec.get("kind","latest")))
    names=rows[0][1:]
    if isinstance(j,str) and j in names:
        j=names.index(j)
    if type(j) is not int or not 0<=j<len(names):
        raise ValueError("高亮系列不存在")
    points=[(i,value(r[j+1])) for i,r in enumerate(rows[1:])]
    defined=[(i,v) for i,v in points if v is not None]
    if not defined:
        raise ValueError("高亮系列没有数值")
    if spec=="peak":
        i=max(defined,key=lambda pair:pair[1])[0]
    elif spec=="low":
        i=min(defined,key=lambda pair:pair[1])[0]
    elif spec=="latest":
        i=defined[-1][0]
    elif spec=="change_point":
        jumps=[(abs(v-points[k-1][1]),k) for k,v in defined if k and points[k-1][1] is not None]
        if not jumps:
            raise ValueError("变化点需要相邻有效数值")
        i=max(jumps)[1]
    else:
        labels=[r[0] for r in rows[1:]]
        i=labels.index(spec) if spec in labels else spec
    if type(i) is not int or not 0<=i<len(points) or points[i][1] is None:
        raise ValueError("高亮点不存在或缺数")
    return j,i


def chart_view(page):
    if page.get("layout")=="thesis_evidence" and page.get("evidence_kind")=="chart":
        return dict(page,layout=page["chart"]["kind"],inset=True)
    return page


def extended(page):
    mode=page["layout"]
    if mode not in ("comparison","trend","diverging"):
        return False
    rows=page["lines"]
    opts=page.get("chart",{})
    if mode=="diverging" or page.get("inset") or len(rows)>7 or len(rows[0])==4 or opts.get("highlight") is not None or reference(opts):
        return True
    if any((s := str(x).strip()) in MISSING or s.startswith(("+","-","−")) or s.endswith("％") or len(s)>8 for row in rows[1:] for x in row[1:]):
        return True
    if not any(value(x) for row in rows[1:] for x in row[1:]):
        return True
    if mode=="trend" and len(rows[0])==3:
        return any(value(r[1])==value(r[2]) for r in rows[1:]) or len({value(r[1])>value(r[2]) for r in rows[1:]})>1
    return False


def chart_info(page):
    rows=page["lines"]
    chart=page.get("chart",{})
    j,i=highlight(rows,chart)
    name=rows[0][j+1]
    label=rows[i+1][0]
    raw=rows[i+1][j+1]
    flag=chart.get("highlight","latest")
    if isinstance(flag,dict):
        flag=flag.get("kind","标注")
    name_of={"peak":"最高值","low":"最低值","latest":"最近有效值","change_point":"相邻变化最大"}
    text=name_of.get(flag,"标注") if isinstance(flag,str) else "标注"
    return dict(series=name,category=label,value=raw,label=text,change="",caption=f"{name} · {text}　{label}　{raw}")


def delta_caption(rows):
    values=[r[-1] for r in rows[1:]]
    low,high=min(values,key=value),max(values,key=value)
    return rows[0][-1]+"　"+(f"{low} 至 {high}" if value(low)!=value(high) else low)


def palette(theme,count):
    # Keep the brand colour, then choose visibly distinct series for both renderers.
    dark=theme.get("polarity")=="dark"
    candidates=(["#EBB557","#CFA7FF","#65D6BC","#8AC7FF"] if dark else
                ["#9A520A","#6742B2","#05766B","#165AAE"])
    chosen=[theme["accent"]]
    def separation(color):
        rgb=bytes.fromhex(color[1:])
        return min(sum((a-b)**2 for a,b in zip(rgb,bytes.fromhex(c[1:]))) for c in chosen)
    while len(chosen)<count:
        chosen.append(max(candidates,key=separation))
    return chosen


def plot(page,theme):
    rows=page["lines"]
    mode=page["layout"]
    count=len(rows[0])-1-int(mode=="comparison" and has_delta(rows))
    names=rows[0][1:count+1]
    labels=[r[0] for r in rows[1:]]
    values=[[value(r[k+1]) for r in rows[1:]] for k in range(count)]
    ref=reference(page.get("chart",{}))
    if ref:
        names=names+[ref[0]]
        values.append([value(ref[1])]*len(labels))
    nums=[float(x) for col in values for x in col if x is not None]
    low,high=min(nums),max(nums)
    colors=palette(theme,count)+([theme["ink_muted"]] if ref else [])
    if mode!="trend":
        low,high=min(0,low),max(0,high)
    span=high-low or max(abs(high)*.2,1)
    # A nonnegative column chart starts at zero. A padded negative tail would
    # leave an extra zero annotation outside the native chart replacement box.
    low=0 if mode=="comparison" and low==0 else low-span*.24
    high+=span*.24
    bounds=(128,414,1000,404) if page.get("inset") else (128,407,1664,506)
    if has_delta(rows) and mode=="comparison":
        bounds=(*bounds[:3],bounds[3]-76)
    return labels,values,names,colors,low,high,bounds


def above(values,j,i):
    """Compute label side from this category, not the initial series ordering."""
    order=sorted((col[i],k) for k,col in enumerate(values) if col[i] is not None)
    return len(order)==1 or order[-1][1]==j


def label_top(cy,side,start,end,occupied,marks):
    """Prefer the local side, penalizing point, reference-line and axis collisions."""
    def cost(top):
        clearance=min(abs(top+16-m) for m in marks)
        return (max(0,28-clearance)*14 + abs(top+16-cy)
                + (16 if (top+16-cy)*side<0 else 0))
    possible=(t for t in range(start,end-32,3) if all(abs(t-p)>=35 for p in occupied))
    return min(possible,key=cost)


def warning(theme):
    return "#FF9892" if theme.get("polarity")=="dark" else "#B63132"



def draw(page,theme,label,rect,decorations):
    from _brief import units
    labels,values,names,colors,lo,hi,(x,y,w,h)=plot(page,theme)
    rows=page["lines"]
    opts=page.get("chart",{})
    mode=page["layout"]
    inset=page.get("inset")
    target=reference(opts)
    count=len(values)-int(bool(target))
    selected=highlight(rows,opts) if mode=="trend" or opts.get("highlight") is not None else None
    theme["warning"]=warning(theme)
    def text(s,left,top,width,cap,color="ink",bold=False,align="center"):
        if s:
            label(s,round(left),round(top),int(width),min(cap,int(width*.94/max(1,units(s)))),color,bold,align)
    if not inset:
        text(page["title"],x,152,w,66,"ink",True,"left")
        text(page.get("note",""),x,254,w,32,"ink_muted",False,"left")
    if mode=="diverging":
        cat_w=210 if inset else 235
        val_w=135 if inset else 150
        bar_left=x+cat_w+val_w+24
        span=max(160,w-(cat_w+2*val_w+48))
        text(names[0],x,y-60,cat_w,32,"ink_muted",True,"left")
        origin=bar_left+round(span*(-lo)/(hi-lo))
        rect(origin,y+5,3,h-10,"ink_muted")
        text("0",origin-28,y-53,56,24)
        for i,(cat,v) in enumerate(zip(labels,values[0])):
            mid=y+round((i+.5)*h/len(labels))
            tip=bar_left+round(span*(float(v)-lo)/(hi-lo))
            color="warning" if v<0 else "accent"
            text(cat,x,mid-20,cat_w,28,"ink",True,"left")
            if tip!=origin:
                rect(min(tip,origin),mid-13,abs(tip-origin),26,color)
            text(rows[i+1][1].strip(),tip-val_w-12 if v<0 else tip+12,mid-20,val_w,34 if selected==(0,i) else 28,color,True,"right" if v<0 else "left")
        return
    step=w/len(labels)
    tags=[f"series{k}" for k in range(len(values))]
    for j,name in enumerate(names):
        theme[tags[j]]=colors[j]
        gap=w/(len(names)+1)
        left=x+round(gap*(j+1))
        rect(left,y-45,20,10,tags[j])
        title=name if j<count else f"{name} {target[1]}"
        text(title,left+30,y-60,gap-38,26,tags[j],True,"left")
    text(rows[0][0],x,y-60,w/(len(names)+1)-18,26,"ink_muted",True,"left")
    bottom=y+h-59
    def py(v):
        return round(bottom-(bottom-y)*(float(v)-lo)/(hi-lo))
    base=py(0) if lo<=0<=hi else bottom
    rect(x,base,w,2,"ink_muted" if base!=bottom else "rule")
    if base!=bottom:
        text("0",x-48,base-15,42,22,"ink_muted")
    if target:
        decorations.append(f'<line x1="{x}" x2="{x+w}" y1="{py(values[-1][0])}" y2="{py(values[-1][0])}" stroke="{colors[-1]}" stroke-width="3" stroke-dasharray="10 8"/>')
    for i,category in enumerate(labels):
        cx=round(x+step*(i+.5))
        text(category,cx-step*.48,bottom+13,step*.96,26,"ink_muted",True)
        if mode=="comparison" and has_delta(rows):
            raw=rows[i+1][-1]
            color="warning" if value(raw)<0 else "accent"
            bw=min(300,round(step*.88))
            rect(cx-bw//2,y+h+6,bw,54,"tint")
            text(rows[0][-1]+" "+raw,cx-bw//2+4,y+h+15,bw-8,30 if selected==(2,i) else 25,color,True)
        if mode=="trend":
            # Place the upper and lower values first, then find a free lane for the third.
            order=sorted((col[i],k) for k,col in enumerate(values[:count]) if col[i] is not None)
            occupied=[]
            marks=[py(v) for v,_ in order]+[base]
            if target:
                marks.append(py(values[-1][0]))
            if len(order)==3:
                order[1],order[2]=order[2],order[1]
            for v,j in order:
                side=-1 if above(values[:count],j,i) else 1
                occupied.append(label_top(py(v),side,y,bottom,occupied,marks))
            # Preserve the local vertical ranking, even when a lane was moved past zero.
            for (v,j),top in zip(sorted(order),sorted(occupied,reverse=True)):
                cy=py(v)
                if i and values[j][i-1] is not None:
                    prev=py(values[j][i-1])
                    start=round(x+step*(i-.5))
                    decorations.append(f'<line x1="{start}" y1="{prev}" x2="{cx}" y2="{cy}" stroke="{colors[j]}" stroke-width="5"/>')
                strong=(j,i)==selected
                radius=12 if strong else 7
                decorations.append(f'<circle cx="{cx}" cy="{cy}" r="{radius}" fill="{colors[j]}"/>')
                text(rows[i+1][j+1],cx-step*.47,top,step*.94,24,tags[j],strong)
        else:
            bw=int(step*.68/count)
            for j,col in enumerate(values):
                v=col[i]
                cy=py(v)
                mid=cx+round((j-(count-1)/2)*(bw+8))
                if cy!=base:
                    rect(mid-bw//2,min(cy,base),bw,abs(base-cy),tags[j])
                text(rows[i+1][j+1],mid-bw/2,cy-45 if v>=0 else cy+9,bw,32 if selected==(j,i) else 26,tags[j],True)
