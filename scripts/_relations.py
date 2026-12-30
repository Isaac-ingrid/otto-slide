"""Data-driven interior layouts, independent of an industry or theme."""
import re
from _series import chart_view, draw

KINDS={"before_after","photo_compare","tradeoff","causality","thesis_evidence"}
FIELDS=("before","after","delta","captions","options","recommended","dimensions","steps","milestones",
        "chain","orientation","evidence","explanation","action","source","scope","conditions",
        "protected_terms","ordered","table_slice")
ORDINAL=r"(?:\d{1,2}[.、)）]|阶段[一二三四五六七八九十\d]+|第[一二三四五六七八九十\d]+步)"
DATE=r"(?:\d{4}\s*年\s*)?(?:\d{1,2}\s*月(?:\s*\d{1,2}\s*[日号])?|第?[一二三四1-4]季度|Q[1-4])|\d{4}-\d{1,2}(?:-\d{1,2})?"


def ordered(body):
    """Only infer ordering from the author's explicit markers."""
    if not body:
        return
    parts=[s.strip() for s in re.split(r"\s+/\s+",body[0])] if len(body)==1 else body
    if len(body)==1 and "→" in body[0]:
        nodes=[s.strip() for s in body[0].split("→")]
        if len(nodes) in (3,4) and all(nodes) and re.match("原因[：:]",nodes[0]):
            return "causality",nodes
    if len(parts)<2:
        return
    if all(re.match(rf"^{ORDINAL}\s*[^0-9.]",s) for s in parts):
        return "process",parts
    if all(re.match(rf"^(?:{DATE})(?:\s*[：:]\s*|\s+)\S",s,re.I) for s in parts):
        if len(parts)==2 and all(re.match(r"^\d+\s*月\s*\d+\s*日[：:]",s) for s in parts):
            return  # existing two-deadline closing composition
        return "timeline",parts
    if len(parts) in (3,4) and all(re.match(r"^(原因|机制|变化|影响|行动)[：:]",s) for s in parts):
        return "causality",parts


def is_process(heading,items):
    # A measured transition accompanied by recurring, ordered actions.
    return (len(items)==3 and re.search(r"(?:从|由)\s*\d+(?:\.\d+)?\s*[^\d，。]{0,10}(?:到|至)\s*\d+",heading)
            and all(re.match(r"^(?:每|隔|第|先|再|后|按)",s) for s in items))


def compact_table(rows,parts,intent):
    strategy=intent.get("table_strategy","auto")
    if strategy=="detail":
        return False
    if strategy in ("summary","summary_appendix") or intent.get("summary_appendix"):
        return True
    budgets=[v for v in (intent.get("target_pages"),intent.get("duration_min")) if type(v) is int and v>0]
    return (len(rows)>12 and len(parts)>=4) or (len(parts)>1 and any(len(parts)+1>v for v in budgets))


def summary(title,rows,note=""):
    return dict(layout="thesis_evidence",auto_summary=title,title=f"{title}共 {len(rows)-1} 条明细",lines=[],
                evidence=dict(kind="summary",records=len(rows)-1,fields=len(rows[0])),
                evidence_kind="summary",explanation="、".join(rows[0][:4])+(" 等字段" if len(rows[0])>4 else ""),
                action="完整记录见附录",note=note)


def active(p):
    return p["layout"] in KINDS or (p["layout"] in ("timeline","process") and p.get("ordered",False))


def text(value):
    if isinstance(value,list):
        return "　·　".join(map(text,value))
    if isinstance(value,dict):
        return "　".join(f"{k} {text(v)}" for k,v in value.items())
    return str(value) if value is not None else ""


def steps(p):
    layout=p.get("layout_override") or p["layout"]
    key={"process":"steps","timeline":"milestones","causality":"chain"}[layout]
    result=[]
    for i,item in enumerate(p.get(key,p.get("items",p.get("lines",[])))):
        if isinstance(item,dict):
            head=item.get("date") or item.get("stage") or item.get("label") or item.get("title")
            detail=[item.get("title") if item.get("title")!=head else "",item.get("description") or item.get("detail") or item.get("text"),
                    "负责人 "+str(item["owner"]) if item.get("owner") else "",
                    "截止 "+str(item["deadline"]) if item.get("deadline") else ""]
            result.append((text(head or i+1),"　".join(s for s in map(text,detail) if s)))
        else:
            raw=str(item).strip()
            pair=re.split(r"[：:]",raw,maxsplit=1)
            marker=re.match(rf"^({ORDINAL})\s*(.+)",raw)
            dated=re.match(rf"^({DATE})\s+(.+)",raw,re.I) if layout=="timeline" else None
            if len(pair)==2:
                result.append(tuple(pair))
            elif dated:
                result.append(dated.groups())
            elif marker:
                result.append(marker.groups())
            else:
                result.append((f"{i+1:02}",raw))
    return result


def normalize(p,fail):
    """Normalize only the five relation families; legacy compositions remain readable."""
    layout=p.get("layout_override") or p.get("layout") or p.get("role")
    if layout in ("timeline","process","causality"):
        if not p.get("layout"):
            p["layout"]=layout
        if any(isinstance(v,dict) for v in p.get("items",[])):
            key={"process":"steps","timeline":"milestones","causality":"chain"}[layout]
            if key in p:
                fail("items","已提供有序节点，补充正文请使用文本")
            p[key]=p.pop("items")
        legacy=(layout!="causality" and len(p.get("items",[]))==(3 if layout=="process" else 2)
                and all(isinstance(s,str) and re.match(r".+?[：:].+",s) for s in p["items"]))
        if not legacy or any(k in p for k in ("orientation","steps","milestones","chain")) or p.get("ordered"):
            p["ordered"]=True
            for k in ("steps","milestones","chain"):
                if k in p and not isinstance(p[k],list):
                    fail(k,"需要有序条目数组")
            entries=steps(p)
            if any(not (head+body).strip() or (head.isdigit() and not body.strip()) for head,body in entries):
                fail("items","步骤内容不能为空")
            if not (3<=len(entries)<=4 if layout=="causality" else 2<=len(entries)<=6):
                fail("items","流程或时间轴支持 2–6 项，因果链支持 3–4 项")
            if p.get("orientation","horizontal") not in ("horizontal","vertical"):
                fail("orientation","请选择 horizontal 或 vertical")
    if layout=="thesis_evidence":
        evidence=p.get("evidence",{})
        if not isinstance(evidence,dict):
            fail("evidence","需要证据对象")
        for k in ("dataset_ref","chart","image_ref"):
            if k in evidence:
                p.setdefault(k,evidence.pop(k))
        k=evidence.get("kind",evidence.get("type"))
        if k in ("trend","comparison","diverging"):
            p.setdefault("chart",{"kind":k})
            k="chart"
        k=k or ("photo" if p.get("image_ref") else "chart" if p.get("chart") else "table" if p.get("dataset_ref") else "metric")
        if k not in ("chart","table","metric","photo","summary"):
            fail("evidence.kind","需要图表、精简表、指标或图片")
        p["evidence"]=dict(evidence,kind=k)
        if k=="metric" and (evidence.get("value") is None or not str(evidence.get("value")).strip()) and not (p.get("items") or p.get("body")):
            fail("evidence.value","请提供指标或证据，不自动推断结论")
        if k in ("metric","photo") and p.get("dataset_ref"):
            fail("dataset_ref","指标或照片页不能隐藏数据集，请选择图表或精简表")
        if k=="photo" and not p.get("image_ref"):
            fail("image_ref","证据图片缺失")
        if k in ("chart","table","summary") and not p.get("dataset_ref"):
            fail("dataset_ref","需要证据数据集")
    if layout=="before_after" and (not p.get("before") or not p.get("after")) and len(p.get("items",[]))!=2:
        fail("before","请提供现状与改造后的完整对照")
    if layout=="tradeoff":
        opts=p.get("options")
        if not isinstance(opts,list) or not 2<=len(opts)<=3 or any(not isinstance(o,dict) or not (o.get("name") or o.get("title")) for o in opts):
            fail("options","需要两到三个具名方案")
        for i,opt in enumerate(opts):
            if not isinstance(opt.get("name") or opt.get("title"),str):
                fail(f"options[{i}].name","方案名必须是文本")
            dims=opt.get("dimensions",opt.get("scores"))
            if isinstance(dims,list) and (not isinstance(p.get("dimensions"),list) or len(dims)!=len(p["dimensions"])):
                fail(f"options[{i}].dimensions","方案取值和维度数量不一致")
        if "dimensions" in p and (not isinstance(p["dimensions"],list) or not all(isinstance(d,str) and d for d in p["dimensions"])):
            fail("dimensions","需要维度名称数组")
    if layout=="photo_compare":
        raw_lines=p.get("items",p.get("body",[]))
        line_list=raw_lines if isinstance(raw_lines,list) else ([raw_lines] if raw_lines else [])
        if not p.get("captions") and len(line_list) not in (0,2):
            fail("items","请提供两条图注")
    if layout=="photo_compare" and (not isinstance(p.get("captions",[]),list) or len(p.get("captions",[])) not in (0,2)):
        fail("captions","请提供两条独立图注")


def draw_relation(page,theme,key,label,rect,picture,decorations,parts,anim):
    from _brief import units
    from _quick_table import html_table
    layout=page.get("layout_override") or page["layout"]
    alt=page.get("alternate")
    def write(s,x,y,w,size=40,color="ink",bold=False,lines=1,align="left",group="heading"):
        s=text(s).strip()
        if not s:
            return
        cap=int(w*.93*lines/max(1,units(s)))
        if cap<23:
            raise ValueError("该区域内容过密，请拆分条目或将明细移至附录。")
        label(s,x,y,w,min(cap,size),color,bold,align,group=group)
    write(page["title"],128,148,1664,68,bold=True)
    note=page.get("note","")
    extra=page.get("supplement",[])
    if extra and layout!="thesis_evidence":
        note=text([*extra,*([note] if note else [])])
    if layout in ("process","timeline","causality"):
        entries=steps(page)
        vertical=page.get("orientation","vertical" if max(units(a+b) for a,b in entries)>25 else "horizontal")=="vertical"
        vertical=vertical!=bool(alt)
        if len(entries)>4:
            vertical=True
        count=len(entries)
        def milestone(i,head,body,x,y,width,group):
            item=page.get("milestones",page.get("items",page.get("lines",[])))[i]
            meta=""
            if isinstance(item,dict):
                meta=" · ".join(label+" "+text(item[k]) for k,label in
                                (("owner","负责人"),("deadline","截止")) if item.get(k))
                title=text(item.get("title"))
                detail=text(item.get("description") or item.get("detail") or item.get("text"))
                body="　".join(filter(None,(title if title!=head else "",detail)))
            if vertical:
                size=min(36,560//count//3)
                write(body,x,y,width,size,"ink",True,1 if meta else 2,group=group)
                write(meta,x,y+round(size*1.46) if body else y,width,min(28,size-5),"ink_muted",group=group)
            else:
                write(body,x,y,width,39,"ink",True,2 if meta else 4,group=group)
                write(meta,x,y+123 if body else y,width,28,"ink_muted",False,2,group=group)
        if vertical:
            gap=560//count
            rect(168,324,3,(count-1)*gap,"rule",group="visual")
            for i,(head,body) in enumerate(entries):
                y=298+i*gap
                g=f"part-{i}"
                rect(157,y+16,25,25,"accent",group=g)
                write(head,225,y,394,41,"accent",True,group=g)
                if layout=="timeline":
                    milestone(i,head,body,655,y,1125,g)
                else:
                    write(body,655,y,1125,35,"ink",False,2,group=g)
        else:
            gap=1664//count
            for i,(head,body) in enumerate(entries):
                x=128+i*gap
                g=f"part-{i}"
                write(head,x,353,gap-54,52,"accent",True,2,group=g)
                rect(x,525,gap-52,5,"mark",group=g)
                if i<count-1 and layout!="timeline":
                    write("→",x+gap-54,493,50,38,"accent",True,group=g)
                if layout=="timeline":
                    rect(x,511,30,30,"accent",group=g)
                    milestone(i,head,body,x,585,gap-48,g)
                else:
                    write(body,x,585,gap-48,39,"ink",False,4,group=g)
    elif layout=="photo_compare" and len(page.get("pictures",[]))==2:
        photos=page["pictures"]
        height=min(475 if alt else 528,*(795/p["ratio"] for p in photos))
        captions=page.get("captions") or page.get("lines") or ["前","后"]
        for i,p in enumerate(photos):
            w=height*p["ratio"]
            left=128+858*i
            y=520-height/2
            picture(p,left+(804-w)/2,y,w,height,f"part-{i}")
            write(captions[i],left,810,804,32,"ink",True,2,"center",f"part-{i}")
    elif layout in ("before_after","photo_compare"):
        captions=page.get("captions") or page.get("lines") or ["未提供第一张图片","未提供第二张图片"]
        for i,k in enumerate(("before","after")):
            side=page.get(k,captions[i] if i<len(captions) else "")
            if not isinstance(side,dict):
                side={"items":side}
            left=128+856*i
            g=f"part-{i}"
            if bool(i)!=bool(alt):
                rect(left,292,808,488,"tint",group=g)
            rect(left,292,808,6,"accent" if i else "rule",group=g)
            write(side.get("title",side.get("label",("现状","改造后")[i])),left+35,338,735,39,"ink_muted",True,group=g)
            metric=side.get("metric",side.get("value"))
            write(metric,left+35,425,735,88,"accent" if i else "ink",True,group=g)
            write(side.get("items",side.get("body",side.get("description"))),left+35,582 if metric is not None else 461,
                  735,35,"ink",False,3 if metric is not None else 5,group=g)
        if page.get("delta") is not None:
            write("→  "+text(page["delta"]),128,805,1664,42,"accent",True,align="center")
    elif layout=="tradeoff":
        options=page["options"]
        gap=1680//len(options)
        for i,opt in enumerate(options):
            name=opt.get("name") or opt["title"]
            g=f"part-{i}"
            rec=page.get("recommended")
            chosen=bool(opt.get("recommended")) or (not isinstance(rec,bool) and rec in (name,i))
            left=128+gap*i
            if chosen:
                rect(left,290,gap-20,567,"tint",group=g)
            rect(left,290,gap-20,6,"accent" if chosen else "rule",group=g)
            write(name+(" · 推荐" if chosen else ""),left+27,330,gap-72,43,"accent" if chosen else "ink",True,group=g)
            dims=opt.get("dimensions",opt.get("scores",{}))
            if isinstance(dims,list) and isinstance(page.get("dimensions"),list):
                rows=[d+"："+text(v) for d,v in zip(page["dimensions"],dims,strict=True)]
            elif isinstance(dims,dict):
                rows=[str(d)+"："+text(v) for d,v in dims.items()]
            else:
                rows=[text(dims)] if dims else []
            # Reserve the same bottom area for pros and cons across all cards.
            stride=min(44, (400-135*sum(bool(opt.get(k)) for k in ("pros","cons")))//max(1,len(rows)))
            if stride<32:
                raise ValueError("方案维度过密，请拆分维度或将明细移至附录。")
            for j,row in enumerate(rows):
                write(row,left+27,428+j*stride,gap-77,min(29,int(stride/1.35)),"ink_muted",group=g)
            y=max(568,428+len(rows)*stride+8)
            for k,title in (("pros","优势"),("cons","代价")):
                if opt.get(k):
                    write(title+"　"+text(opt[k]),left+27,y,gap-77,30,"ink",False,3,group=g)
                    y+=135
    elif layout=="thesis_evidence":
        ev=page["evidence"]
        kind=ev["kind"]
        if kind=="chart":
            draw(chart_view(page),theme,label,rect,decorations)
        elif kind=="table":
            parts.append(html_table(page,theme,key,anim))
        elif kind=="photo":
            p=page["image"]
            h=min(496,980/p["ratio"])
            picture(p,628-h*p["ratio"]/2,550-h/2,h*p["ratio"],h,"visual")
        elif kind=="summary":
            for i,(field,name) in enumerate((("records","明细记录"),("fields","数据字段"))):
                x=128+i*492
                write(ev[field],x,362,465,144,"accent",True,group="visual")
                write(name,x,610,455,38,"ink_muted",group="visual")
        else:
            write(ev.get("label",""),128,332,960,39,"ink_muted",group="visual")
            write(ev["value"] if ev.get("value") is not None else page["lines"],128,447,960,115,"accent",True,2,group="visual")
        rect(1165,301,3,532,"rule",group="visual")
        for i,(name,title) in enumerate((("explanation","依据与说明"),("action","下一步行动"))):
            content=page.get(name)
            if name=="explanation" and extra:
                content=[*([content] if content else []),*extra]
            if not content:
                continue
            g=f"part-{i}"
            y=299+i*279
            write(title if kind!="summary" else ("字段示例","查阅明细")[i],1212,y,574,31,"accent",True,group=g)
            write(content,1212,y+66,574,34,"ink",True,4,group=g)
        note="　".join(text(s) for s in (note,page.get("source_label") or page.get("source_refs"),page.get("scope"),page.get("conditions")) if s)
    write(note,128,894,1664,28,"ink_muted")


def supplement(p, layout, lines):
    """Keep generic copy separate from table rows and ordered nodes."""
    key={"process":"steps","timeline":"milestones","causality":"chain","photo_compare":"captions",
         "before_after":"before","thesis_evidence":"evidence","tradeoff":"options"}.get(layout)
    if not lines or not key or not p.get(key):
        return []
    if layout=="thesis_evidence":
        ev=p["evidence"]
        if ev["kind"]=="metric" and ev.get("value") is None:
            return []
        existing=[p.get("explanation"),ev.get("value"),p.get("action")]
    elif layout=="before_after":
        existing=[p["before"],p.get("after")]
    else:
        existing=p[key]
    return [line for line in lines if line not in existing]

