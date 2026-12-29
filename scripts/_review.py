"""Content and layout checks for preview and command-line export."""
from decimal import Decimal
from io import BytesIO
from pathlib import PurePosixPath
import posixpath
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from _editorial import sentences, importance
import _series

# Independent of the extractive ranking. Explicit duties and restrictions can be
# significant even when they contain neither digits nor a high scoring keyword.
CRITICAL = re.compile(
    r"\d|[零〇一二三四五六七八九十百千万亿两半]+(?:笔|套|批|箱|场|席|票|克|公里|亩|名|间|栋|条|元|万|年|月|日|时|点|楼|成|折|天|周|份|次|家|例|项|人)|"
    r"牵头|主责|经办|联络人|负责人|负责|签字|签收|接手|转交|移交|复审|报送|报备|主办|主讲|轮值|验收|通知|"
    r"限于|除外|无需|仅供|上限|下限|最多|至少|至多|封顶|预估|尚未|保密|严禁|撤销|拒绝|搁置|搁浅|"
    r"以.{1,32}为准|截止|截至|期限|逾期|到期|届时|待定|待批|前提|例外|否则|务必|必须|禁止|不得|"
    r"下周|明日|次日|周[一二三四五六日天]|月底|年底|节前|节后|[A-Z]{2,}[-_]\w+")


def compact(text):
    return "".join(text.split())


def omitted(source, visible):
    """Preserve repeated facts separately and keep their complete sentences."""
    remaining=compact(visible)
    missing=[]
    for line in source.splitlines():
        for span in sentences(line):
            if not (importance(span) or CRITICAL.search(span)):
                continue
            target=compact(span)
            at=remaining.find(target)
            if at<0:
                missing.append(span)
            else:
                remaining=remaining[at+len(target):]
    return missing


def metric_parts(runs,units):
    if len(runs)<2 or sum(map(units,runs))>112:
        return
    match=re.fullmatch(r"(.{2,18}?)([+−-]?\d[\d,]*(?:\.\d+)?\s*(?:万元|亿元|元|万件|件|人|家|吨|天|%|％))(.{1,22})",runs[0])
    if match and units(match[2])<=10 and not re.search(r"不超过|至少|约|低于|高于|区间|至$",match[1]):
        return list(match.groups())


def chart_insight(rows):
    vals=[_series.value(r[-1]) for r in rows[1:]]
    peak=max(vals)
    indices=[i for i,v in enumerate(vals) if v==peak]
    row=rows[indices[0]+1]
    is_pct=str(row[-1]).strip().endswith(("%","％"))
    value=f"{peak:,}"+("%" if is_pct else "")
    category=row[0] if len(indices)==1 else f"{len(indices)} 项并列"
    if len(indices)==len(vals):
        category="各项相同"
    change=""
    if len(indices)==1 and len(row)==3:
        base=_series.value(row[1])
        delta=peak-base
        delta_unit=" 个百分点" if is_pct else ""
        change=f"较{rows[0][1]} {delta:+,}{delta_unit}" if delta else f"与{rows[0][1]}持平"
    return dict(series=rows[0][-1],category=category,value=value,change=change,
                label="最高值" if len(indices)<len(vals) else "各项数值",
                caption=f"{rows[0][-1]}，{category}，数值均为 {value}。" if len(indices)>1 else
                        f"{rows[0][-1]}，{category}最高，为 {value}。")


def lead_photo(pages,units):
    cover=pages[0]
    photos=[i for i,p in enumerate(pages) if p["layout"]=="photo"]
    if (not cover.get("alternate") and cover.get("layout")=="cover" and len(pages)>1 and photos and photos[0]==1 and len(photos)>=2
            and units(cover["title"])<=14 and all(isinstance(s,str) and units(s)<23 for s in cover["lines"])):
        return photos[-1] if all(not pages[i]["lines"] for i in photos) else photos[0]


def review_pages(pages,units):
    for page in pages:
        layout=page["layout"]
        fixes=page.setdefault("fixes",[])
        if layout=="rows" and len(page["lines"])>=4 and sum(map(units,page["lines"]))>116:
            page["compact"]=.94
            fixes.append("为多行正文增加行间留白")
        if layout=="prose":
            if omitted(page["source"],"".join(page["runs"])) and units(page["source"])<=165:
                page.update(runs=[page["source"]],peak=0)
                fixes.append("将遗漏的重点句恢复到正文")
            parts=metric_parts(page["runs"],units)
            if parts and not page.get("note"):
                page["headline"]=parts
                fixes.append("将首句指标放大，保留原有口径和限制条件")
        elif _series.extended(page) and not page.get("original_note") and page.get("automatic"):
            mode=page["layout"]
            if mode=="trend" or page.get("chart",{}).get("highlight") is not None:
                info=_series.chart_info(page)
                page.update(insight=info,note=info["caption"])
            elif mode=="diverging":
                page["note"]=page["lines"][0][1]+" · 以 0 为基准"
            elif _series.has_delta(page["lines"]):
                page["note"]=_series.delta_caption(page["lines"])
            else:
                page["note"]=page["lines"][0][0]
            fixes.append("按原始刻度绘制，保留正负方向和缺失点")
        elif page.get("automatic") and not page.get("original_note"):
            info=_series.chart_info(page) if layout=="trend" else chart_insight(page["lines"])
            page.update(insight=info,note=info["caption"])
            fixes.append("按时间顺序绘制折线，标出最近有效值" if layout=="trend" else "按类别并列比较，标出最高值")
        elif layout=="table" and len(page["lines"])<=4:
            fixes.append("增加短表行距，统一数值列对齐")
    cover=pages[0]
    index=lead_photo(pages,units)
    if index is not None:
        cover["lead_photo"]=index
        cover["fixes"].append("选用正文配图，按可用宽度调整封面标题")
    if cover["title"]=="数据对比" and not cover["lines"]:
        subjects=list(dict.fromkeys(p["title"] for p in pages[1:] if p.get("automatic")))
        if subjects and units("　/　".join(subjects))<=38:
            cover["lines"]=["　/　".join(subjects)]
            cover["fixes"].append("用实际工作表主题补充封面")


def fit_photos(pages,units):
    for p in pages:
        if p["layout"]!="photo" or "figure_width" in p:
            continue
        lines=p["lines"]
        ratio=p["image"]["ratio"]
        length=sum(map(units,lines))
        p["figure_width"]=min(1110,round(790*ratio)) if ratio>=.85 else 715
        if length>58:
            p["figure_width"]=min(790,p["figure_width"])
            p["fixes"].append("为较长说明加宽文字区，按原比例缩放图片")
        elif not lines:
            p["fixes"].append("放大主图并让标题与图片边缘对齐")
        else:
            p["fixes"].append("按图片比例和说明长度居中排列图文")
        p["figure_width"]=max(590,p["figure_width"])


def verify_charts(pkg, pages, *, require_native=False):
    """Follow the actual relationships instead of assuming sequential part numbers."""
    def linked(part, node):
        path=PurePosixPath(part)
        rels=ET.fromstring(pkg.read(str(path.parent/"_rels"/(path.name+".rels"))))
        rid=node.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
        target=next(rel.get("Target") for rel in rels if rel.get("Id")==rid)
        return posixpath.normpath(posixpath.join(str(path.parent),target)).lstrip("/")
    count=0
    for i,page in enumerate(pages,1):
        page=_series.chart_view(page)
        if page["layout"] not in _series.CHARTS:
            continue
        part=f"ppt/slides/slide{i}.xml"
        # Animation targets also use a local name of "chart", without a relationship.
        ref=ET.fromstring(pkg.read(part)).find(".//{http://schemas.openxmlformats.org/drawingml/2006/chart}chart")
        if ref is None:
            if require_native:
                raise ValueError(f"第 {i} 页原生图表缺失。")
            continue
        from _quick_charts import chart_data
        chart=linked(part,ref)
        tree=ET.fromstring(pkg.read(chart))
        expected_type = "lineChart" if page["layout"] == "trend" else "barChart"
        element = tree.find(".//{*}" + expected_type)
        if element is None or (expected_type == "barChart" and
                (element.find("{*}grouping") is None or element.find("{*}grouping").get("val") !=
                 ("stacked" if page["layout"] == "bridge" else "clustered"))):
            raise ValueError(f"第 {i} 页图表类型不符合排版计划。")
        if tree.find(".//{*}externalData") is None:
            raise ValueError(f"第 {i} 页未找到图表工作簿。")
        labels,values,names,*_=chart_data(page,"consult",{"bg":"#FFFFFF","ink_muted":"#333333","accent":"#222222"})
        scale=100 if _series.percent([r[1] for r in page["lines"][1:]]) else 1
        series=tree.findall(".//{*}ser")
        error=f"第 {i} 页图表与原始数据不一致。"
        if len(series)!=len(names):
            raise ValueError(error)
        for ser,expected,name in zip(series,values,names):
            actual=[None]*len(expected)
            for point in ser.findall("./{*}val//{*}pt"):
                idx=int(point.get("idx","-1"))
                if not 0<=idx<len(actual) or actual[idx] is not None:
                    raise ValueError(error)
                actual[idx]=Decimal(point.findtext("{*}v"))*scale
            cats=[v.text for v in ser.findall("./{*}cat//{*}pt/{*}v")]
            if actual!=[None if x is None else Decimal(str(x)) for x in expected] or cats!=labels or ser.findtext("./{*}tx//{*}pt/{*}v")!=name:
                raise ValueError(error)
        workbook=linked(chart,tree.find(".//{*}externalData"))
        with ZipFile(BytesIO(pkg.read(workbook))) as book:
            shared=["".join(s.itertext()) for s in ET.fromstring(book.read("xl/sharedStrings.xml"))]
            sheet=ET.fromstring(book.read("xl/worksheets/sheet1.xml"))
            cells={}
            for cell in sheet.findall(".//{*}c"):
                raw=cell.findtext("{*}v")
                if raw is not None:
                    cells[cell.get("r")]=shared[int(raw)] if cell.get("t")=="s" else Decimal(raw)
            columns=[(name,[None if v is None else Decimal(str(v))/scale for v in vals]) for name,vals in zip(names,values)]
            if page["layout"]=="comparison" and _series.has_delta(page["lines"]):
                delta=[r[-1] for r in page["lines"][1:]]
                divisor=100 if _series.percent(delta) else 1
                columns.append((page["lines"][0][-1],[_series.value(x)/divisor for x in delta]))
            for j,(name,vals) in enumerate(columns):
                col=chr(66+j)
                if cells.get(col+"1")!=name:
                    raise ValueError(error)
                for row,(label,val) in enumerate(zip(labels,vals),2):
                    if cells.get(f"A{row}")!=label or cells.get(f"{col}{row}")!=val:
                        raise ValueError(error)
                    count+=int(val is not None)
    return count

def report(plan):
    actions=[]
    for i,p in enumerate(plan["pages"],1):
        for change in dict.fromkeys(p.get("fixes",[])):
            actions.append(f"第 {i} 页 · {change}")
    checked=min((c.get("verified_values",0) for c in plan["checks"]),default=0)
    tables=sum(p["layout"]=="table" or p.get("evidence_kind")=="table" for p in plan["pages"])
    result=[f"共 {len(plan['pages'])} 页，自动调整 {len(actions)} 项。"]
    if checked:
        result.append(f"已核对 {checked} 个图表数值及内嵌工作簿。")
    if tables and plan["checks"] and all(c["mode"]!="html-estimate" for c in plan["checks"]):
        result.append(f"已核对 {tables} 张原生表格的单元格。")
    if all(c["mode"] in ("dom-cdp","dom-playwright") for c in plan["checks"]):
        result.append("HTML 实测未发现文本、图片和表格越界或重叠。")
    return dict(summary="".join(result),actions=actions)
