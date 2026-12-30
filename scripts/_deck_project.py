"""Versioned authoring data. This layer never launches a browser or imports Office packages."""
from copy import deepcopy
from pathlib import Path
from html.parser import HTMLParser
import hashlib
import json
import math
import re
import secrets
import shutil

import _brief as brief
import _series
import _personal as personal
import _relations as relations
from _quick_charts import CHARTS
from _quick_profile import validate_brand
from _project_store import atomic_json, digest, identify, LockedConflict

VERSION = "1.0"
LAYOUTS = {"cover","focus","rows","columns","split","paired","metric","ledger","bars",
           "timeline","process","table","photo","overview","prose","fragment",*CHARTS,*relations.KINDS}
DESIGN = ("layout","alternate","layout_override","locked","metric_focus")
IDENT = re.compile(r"[\w][\w.-]{0,95}")
SEMANTIC = ("headline","role","note","items","body","notes","source_refs","image_ref","image_refs",
            "dataset_ref","chart","html_fragment","second",*relations.FIELDS)
DEFAULT_INTENT = dict(audience="",duration_min=None,target_pages=None,delivery_mode="editable",copy_policy="strict")


class ProjectError(ValueError):
    def __init__(self, field, message, page_id=None):
        self.field, self.page_id = field, page_id
        super().__init__(f"{field}" + (f"（page_id={page_id}）" if page_id else "") + " · " + message)


class StaticFragment(HTMLParser):
    """Constrain imported fragments to static markup, including inline SVG."""
    _ALLOWED = frozenset((
        "div span p h1 h2 h3 h4 h5 h6 strong b i em u ul ol li br small sup sub "
        "figure figcaption table thead tbody tr th td svg g path rect circle ellipse "
        "line polyline polygon text tspan defs lineargradient radialgradient stop clippath "
        "title desc"
    ).split())
    _VOID = frozenset({"br"})
    _BLOCKED_ATTRS = frozenset({
        "src", "href", "srcdoc", "action", "background", "poster", "data",
        "srcset", "imagesrcset", "formaction", "ping", "usemap", "longdesc",
    })
    _BAD_VAL = re.compile(r"(?i)javascript:|@import|url\s*\((?!#)|(?:-webkit-)?image-set\s*\(|expression\s*\(|behavior\s*:|\\|/\*")

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self._stack = []

    def _check_tag(self, tag, attrs):
        tag = tag.lower()
        if tag not in self._ALLOWED:
            raise ValueError("仅支持静态 HTML 和内联 SVG，禁止脚本、外链及嵌套文档")
        if tag in ("title", "desc") and "svg" not in self._stack:
            raise ValueError("仅支持在 SVG 内使用 title/desc")
        for name, value in attrs:
            low = name.lower()
            if (low.startswith("on") or low.split(":")[-1] in self._BLOCKED_ATTRS
                    or self._BAD_VAL.search(value or "")):
                raise ValueError("分片包含不支持的动态属性或外部资源")
        return tag

    def handle_starttag(self, tag, attrs):
        tag = self._check_tag(tag, attrs)
        if tag not in self._VOID:
            self._stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self._check_tag(tag, attrs)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag not in self._ALLOWED or tag not in self._stack:
            raise ValueError("分片包含未闭合或越界的结束标签")
        while self._stack:
            popped = self._stack.pop()
            if popped == tag:
                break

    def handle_data(self, data):
        # Python HTMLParser treats <title> as RCDATA whereas browsers treat <svg><title>
        # as an HTML integration point; forbid any raw '<' inside title/desc.
        if self._stack and self._stack[-1] in ("title", "desc") and "<" in data:
            raise ValueError("SVG title/desc 禁止包含标签或原始 HTML")

    def handle_decl(self, decl):
        raise ValueError("分片禁止文档声明")

    def handle_pi(self, data):
        raise ValueError("分片禁止处理指令")


def image_ids(p):
    return ([p["image_ref"]] if p.get("image_ref") else []) + p.get("image_refs", [])


def content_digest(page, assets):
    refs = {k:assets["images"][k].get("sha256") or assets["images"][k]["path"] for k in image_ids(page)}
    data = assets["datasets"].get(page.get("dataset_ref"))
    return digest([{k:page[k] for k in SEMANTIC if k in page}, refs, data])


def kind(p):
    relation=p.get("layout") or p.get("role")
    if relation in (*relations.KINDS,"timeline","process"):
        return relation
    if p.get("html_fragment"):
        return "fragment"
    chart = p.get("chart") or {}
    name = chart.get("kind",chart.get("type"))
    if name:
        return {"line":"trend","bar":"comparison","column":"comparison","waterfall":"bridge","delta":"diverging"}.get(name,name)
    if image_ids(p):
        return "photo"
    if p.get("dataset_ref"):
        return "table"
    if p.get("role") in LAYOUTS:
        return p["role"]
    return "rows" if len(page_lines(p))>1 else "focus"


def validate(deck, *, rehash=None):
    """Validate references and executable layout requirements, then return a normalized copy."""
    d=deepcopy(deck)
    if not isinstance(d,dict):
        raise ProjectError("$","项目必须是 JSON 对象")
    if d.get("schema_version")!=VERSION:
        raise ProjectError("schema_version","需要 1.0")
    for key in ("project_id","title"):
        if not isinstance(d.get(key),str) or not d[key].strip() or (key=="project_id" and not IDENT.fullmatch(d[key])):
            raise ProjectError(key,"需要有效的非空文本")
    for key in ("intent","theme","assets"):
        if not isinstance(d.get(key),dict):
            raise ProjectError(key,"需要对象")
    warnings=d.get("request_warnings",[])
    if not isinstance(warnings,list) or not all(isinstance(w,str) for w in warnings):
        raise ProjectError("request_warnings","需要告警文本数组")
    intent=d["intent"]={**DEFAULT_INTENT,**d["intent"]}
    for k,choices in (("delivery_mode",("presentation","editable")),("copy_policy",("strict","condense","editorial"))):
        if intent[k] not in choices:
            raise ProjectError("intent."+k,"允许值为 "+" / ".join(choices))
    if not isinstance(intent["audience"],str):
        raise ProjectError("intent.audience","需要文本")
    for k in ("duration_min","target_pages"):
        if intent[k] is not None and (type(intent[k]) is not int or intent[k]<1):
            raise ProjectError("intent."+k,"需要正整数或 null")
    if intent.get("table_strategy","auto") not in ("auto","summary","summary_appendix","detail"):
        raise ProjectError("intent.table_strategy","请选择 auto、summary_appendix 或 detail")
    if intent.get("size_preset","standard") not in ("light","standard","creative"):
        raise ProjectError("intent.size_preset","请选择 light、standard 或 creative")
    if type(intent.get("summary_appendix",False)) is not bool:
        raise ProjectError("intent.summary_appendix","需要布尔值")
    theme=d["theme"]
    if not isinstance(theme.get("protected_terms",[]),list) or not all(isinstance(v,str) and v for v in theme.get("protected_terms",[])):
        raise ProjectError("theme.protected_terms","需要非空术语数组")
    if not isinstance(d.get("scene","工作汇报"),str) or d.get("scene","工作汇报") not in brief.SCENES:
        raise ProjectError("scene","请使用支持的演示场景")
    theme.setdefault("key",theme.get("name","consult"))
    for k,allowed in (("key",brief.NAMES),("motion",brief.MOTIONS),("transition",brief.TRANSITIONS),("density",brief.DENSITIES)):
        if k in theme and (not isinstance(theme[k],str) or theme[k] not in allowed):
            raise ProjectError("theme."+k,"无法识别该设置")
    try:
        validate_brand(theme.get("brand",{}))
        if "logo" in theme.get("brand",{}):
            raise ValueError("项目中的标志请使用 logo_ref")
        if theme.get("template") is not None:
            personal.validate(theme["template"])
    except (TypeError,ValueError) as e:
        raise ProjectError("theme",str(e)) from e
    assets=d["assets"]
    for group in ("images","datasets"):
        pool=assets.setdefault(group,{})
        if not isinstance(pool,dict):
            raise ProjectError("assets."+group,"需要以 ref ID 为键的对象")
        for key,asset in pool.items():
            path=f"assets.{group}.{key}"
            if not IDENT.fullmatch(key) or not isinstance(asset,dict):
                raise ProjectError(path,"无效资产标识或描述")
            if group=="images":
                name=asset.get("path")
                if (not isinstance(name,str) or not name or re.search(r"[:\\\x00]|^/|(?:^|/)\.\.(?:/|$)",name)
                        or Path(name).suffix.lower() not in (".jpg",".jpeg",".png")):
                    raise ProjectError(path+".path","需要项目目录内的相对 PNG/JPEG 路径")
                if "sha256" in asset and not re.fullmatch("[a-f0-9]{64}",str(asset["sha256"])):
                    raise ProjectError(path+".sha256","需要完整 SHA-256")
            else:
                rows=asset.get("rows")
                if not isinstance(rows,list) or len(rows)<2 or not isinstance(rows[0],list) or len(rows[0])<2:
                    raise ProjectError(path+".rows","请提供表头和数据行")
                if len(rows[0])>24:
                    raise ProjectError(path+".rows","数据集超过 24 列，请拆分")
                for j,row in enumerate(rows):
                    if (not isinstance(row,list) or len(row)!=len(rows[0])
                            or any((type(x) not in (str,int,float) and x is not None)
                                   or (isinstance(x,float) and not math.isfinite(x)) for x in row)):
                        raise ProjectError(f"{path}.rows[{j}]","列数或单元格类型错误")
                    if None in row:
                        rows[j]=["—" if x is None else x for x in row]
    if "logo_ref" in theme and (not isinstance(theme["logo_ref"],str) or theme["logo_ref"] not in assets["images"]):
        raise ProjectError("theme.logo_ref","标志图片不存在")
    if not isinstance(d.get("pages"),list) or not d["pages"]:
        raise ProjectError("pages","至少需要一页")
    seen=set()
    incomplete_pairs=set()
    for i,p in enumerate(d["pages"]):
        pid=p.get("id") if isinstance(p,dict) else None
        def fail(field,message):
            raise ProjectError(f"pages[{i}].{field}",message,pid)
        if not isinstance(pid,str) or not IDENT.fullmatch(pid) or pid in seen:
            fail("id","缺少稳定 ID、格式错误或 ID 重复")
        seen.add(pid)
        if "hints" in p:
            hints=p["hints"]
            if not isinstance(hints,dict):
                fail("hints","需要版式提示对象")
            for name in ("peak","creative_spread","emphasis"):
                if name in hints and (type(hints[name]) is not int or hints[name]<0):
                    fail("hints."+name,"需要非负整数")
            if hints.get("limits") is not None and (not isinstance(hints["limits"],list)
                    or any(type(x) is not int or x<=0 for x in hints["limits"])):
                fail("hints.limits","需要正整数宽度数组")
        if not isinstance(p.get("items",[]),list):
            fail("items","需要数组")
        if not isinstance(p.get("layout",""),str) or not isinstance(p.get("role",""),str) or not isinstance(p.get("layout_override") or "",str):
            fail("layout","需要版式名称")
        relations.normalize(p,fail)
        for k in ("headline","role","note","notes","second","html_fragment","image_ref","dataset_ref"):
            if k in p and not isinstance(p[k],str):
                fail(k,"需要文本")
        if not p.get("headline","").strip():
            fail("headline","标题不能为空")
        for k in ("image_refs","source_refs","protected_terms"):
            if k in p and (not isinstance(p[k],list) or any(not isinstance(x,str) for x in p[k])):
                fail(k,"需要字符串数组")
        if (p.get("layout_override") or p.get("layout") or p.get("role"))=="photo_compare":
            if len(image_ids(p))>2:
                fail("image_refs","双图对照最多绑定两张图片")
            if len(image_ids(p))!=2 or any(ref not in assets["images"] for ref in image_ids(p)):
                incomplete_pairs.update(image_ids(p))
                p.pop("image_ref",None)
                p.pop("image_refs",None)
        for ref in image_ids(p):
            if ref not in assets["images"]:
                fail("image_ref" if ref==p.get("image_ref") else "image_refs","图片引用不存在 "+ref)
        if "dataset_ref" in p and p["dataset_ref"] not in assets["datasets"]:
            fail("dataset_ref","数据集引用不存在")
        if "chart" in p and not isinstance(p["chart"],dict):
            fail("chart","需要对象")
        chart=p.get("chart",{})
        if not isinstance(chart.get("kind",chart.get("type","")),str):
            fail("chart.kind","需要图表类型")
        for k in ("require_native","native_required","native","automatic"):
            if k in chart and type(chart[k]) is not bool:
                fail("chart."+k,"需要布尔值")
        if not isinstance(p.get("body",""),(str,list)):
            fail("body","需要字符串或字符串数组")
        if p.get("layout")=="delta":
            p["layout"]="diverging"
        base=p.setdefault("layout",kind(p))
        override=p.setdefault("layout_override",None)
        for name,val in (("layout",base),("layout_override",override)):
            if name=="layout_override" and val is None:
                continue
            if not isinstance(val,str) or val not in LAYOUTS:
                fail(name,"不支持的版式")
        layout=override or base
        p.setdefault("role",base)
        for k in ("alternate","locked"):
            if type(p.setdefault(k,False)) is not bool:
                fail(k,"需要布尔值")
        if p.get("metric_focus") is not None and (
                layout not in ("focus","rows","columns","split","prose","ledger")
                or not isinstance(p["metric_focus"],str) or not re.search(r"\d",p["metric_focus"])
                or not any(p["metric_focus"] in s for s in [p["headline"],*page_lines(p)] if isinstance(s,str))):
            fail("metric_focus","突出指标仅适用于文字页且必须来自本页原文")
        if "table_slice" in p and layout!="table":
            fail("table_slice","仅表格附录可使用明细切片")
        if layout in (*CHARTS,"table") and not p.get("dataset_ref"):
            fail("dataset_ref","当前版式需要数据集")
        if layout not in (*CHARTS,"table","thesis_evidence") and p.get("dataset_ref"):
            fail("layout","当前版式无法呈现数据集")
        mode=layout
        if layout=="thesis_evidence" and p["evidence"]["kind"]=="chart":
            mode=kind({"chart":chart})
            if mode not in ("trend","comparison","diverging"):
                fail("chart.kind","请指定趋势、比较或发散图")
            chart["kind"]=mode
        if chart and (mode not in CHARTS or (chart.get("kind") or chart.get("type")) and mode!=kind({"chart":chart})):
            fail("chart.kind","图表类型和版式不一致")
        if mode in CHARTS:
            rows=assets["datasets"][p["dataset_ref"]]["rows"]
            cells=[list(map(str,row)) for row in rows]
            if layout=="bridge":
                try:
                    labels=[r[0] for r in cells[1:]]
                    raw_col=[r[1] for r in cells[1:]]
                    if (len(rows[0])!=2 or not 3<=len(rows)<=13
                            or len(set(labels))!=len(labels)
                            or any(not s.strip() for s in labels+cells[0][1:])):
                        raise ValueError("检查瀑布图规模、空白或重复分类")
                    _series.percent(raw_col)
                    numbers=[_series.value(v) for v in raw_col]
                    if (any(x is None or x<=0 or len(x.as_tuple().digits)>15 for x in numbers)
                            or sum(numbers[:-1])!=numbers[-1]):
                        raise ValueError("检查末行合计")
                except ValueError:
                    fail("dataset_ref","瀑布图需要一列同口径正增量和正确的末行合计")
            else:
                try:
                    _series.validate(cells,mode,chart)
                except ValueError as exc:
                    fail("chart.highlight" if "高亮" in str(exc) else "dataset_ref",str(exc))
        if layout=="photo" and not image_ids(p):
            fail("image_ref","图文页缺少主图")
        if len(image_ids(p))!=len(set(image_ids(p))):
            fail("image_refs","同一张图片不能在同页重复绑定")
        if image_ids(p) and layout not in ("photo","photo_compare") and not (layout=="thesis_evidence" and p["evidence"]["kind"]=="photo" and len(image_ids(p))==1):
            fail("layout","当前版式不支持配图")
        if layout=="fragment" or p.get("html_fragment"):
            if not p.get("html_fragment") or layout!="fragment":
                fail("html_fragment","自定义分片需要 fragment 版式和非空内容")
            try:
                parser=StaticFragment()
                parser.feed(p["html_fragment"])
                parser.close()
            except ValueError as e:
                fail("html_fragment",str(e))
        lines=page_lines(p)
        if "body" in p and "items" in p:
            fail("body","请使用 items 或 body 中的一种")
        if layout=="overview":
            if not lines or any(not isinstance(r,(list,tuple)) or len(r)!=2 or not all(isinstance(s,str) for s in r) for r in lines):
                fail("items","概览需要成对指标")
        elif any(not isinstance(line,str) or not line.strip() for line in lines):
            fail("items","每条要点必须是非空文本")
        if layout in ("rows","columns","prose") and not lines:
            fail("items","该版式需要正文")
        if layout in ("focus","split","metric","cover") and len(lines)>1:
            fail("items","单段版式只能放一条正文，多条请使用 rows")
        if layout=="prose" and len(lines)>3:
            fail("items","长文页最多三个段落，请分为多页或使用 rows")
        if layout=="photo" and len(lines)>3:
            fail("items","图文页最多三条说明")
        if layout=="metric" and len(p["headline"].split())<2:
            fail("headline","指标页请用空格分隔标题和末尾数字")
        if layout in (*CHARTS,"table","fragment") and lines:
            fail("items","此版式仅接受数据集或分片，请将补充说明放入 note 或 notes")
        if layout=="bars" and (not lines or any(not re.fullmatch(r"[^：:]+[：:]\s*\+?(?:\d+(?:,\d{3})*|\d+)(?:\.\d+)?.*",s) for s in lines)):
            fail("items","条形图需要带数值的条目")
        ordered_rel=bool(p.get("ordered")) and layout in ("timeline","process","causality")
        if not ordered_rel and (layout in ("timeline","paired") and len(lines)!=2 or layout=="process" and len(lines)!=3):
            fail("items","条目数量不符合版式要求")
        if layout=="paired" and not p.get("second"):
            fail("second","缺少第二个标题")
        if not ordered_rel and layout in ("ledger","bars","timeline","process") and (not lines or not all(re.match(r".+?[：:].+",s) for s in lines)):
            fail("items","需要名称与内容配对")
        if rehash is None or rehash==pid:
            p["content_digest"]=content_digest(p,assets)
    if incomplete_pairs:
        required={ref for p in d["pages"] for ref in image_ids(p)}
        for ref in incomplete_pairs-required-{theme.get("logo_ref")}:
            assets["images"].pop(ref,None)
    if rehash is not False:
        expand_tables(d)
    return d


def optional_images(doc):
    optional,required=set(),{doc["theme"].get("logo_ref")}
    for p in doc["pages"]:
        layout=p.get("layout_override") or p["layout"]
        (optional if layout=="photo_compare" else required).update(image_ids(p))
    return optional-required


def expand_tables(doc):
    """A single source dataset backs its overview and every deterministic detail slice."""
    assets=doc["assets"]
    extra=[]
    groups={}
    ids={p["id"] for p in doc["pages"]}
    emitted={p["dataset_ref"] for p in doc["pages"] if "table_slice" in p and p.get("dataset_ref")}
    for p in doc["pages"]:
        layout=p.get("layout_override") or p["layout"]
        ref=p.get("dataset_ref")
        if not ref:
            continue
        rows=[list(map(str,r)) for r in assets["datasets"][ref]["rows"]]
        if layout=="thesis_evidence":
            kind=p["evidence"]["kind"]
            if kind=="summary":
                new_rec,new_fld=len(rows)-1,len(rows[0])
                old_rec=p["evidence"].get("records")
                old_fld=p["evidence"].get("fields")
                # Recognize only the exact legacy generated suffix.
                suffix=f"共 {old_rec} 条明细"
                if "auto_summary" not in p and p["headline"].endswith(suffix):
                    p["auto_summary"]=p["headline"][:-len(suffix)]
                if old_rec!=new_rec or old_fld!=new_fld:
                    base=p.get("auto_summary")
                    if isinstance(base,str) and p["headline"]==base+suffix:
                        p["headline"]=relations.summary(base,rows)["title"]
                    else:
                        stale=[n for n,m in ((old_rec,new_rec),(old_fld,new_fld)) if n is not None and n!=m
                               and re.search(rf"(?<!\d){re.escape(str(n))}(?!\d)",p["headline"])]
                        if stale:
                            p["summary_review"]=stale
                    p["evidence"].update(records=new_rec,fields=new_fld)
                    p["content_digest"]=content_digest(p,assets)
                if "summary_review" in p and not any(re.search(rf"(?<!\d){re.escape(str(n))}(?!\d)",p["headline"])
                                                       for n in p["summary_review"]):
                    del p["summary_review"]
                groups.setdefault(ref,[])
            if kind=="table" and (len(rows)>6 or sum(max(4,max(map(brief.units,c)))*24+48 for c in zip(*rows))>990):
                raise ProjectError("dataset_ref","证据表过密，请精简字段或使用摘要与附录",p["id"])
            continue
        if layout!="table":
            continue
        if "table_slice" in p:
            spec=p["table_slice"]
            if (not isinstance(spec,dict) or type(spec.get("cap")) is not int or spec["cap"] not in brief.DENSITIES.values()
                    or type(spec.get("index")) is not int or p["role"]!="appendix"):
                raise ProjectError("table_slice","请检查附录索引和每页行数",p["id"])
            groups.setdefault(ref,[]).append(spec)
            continue
        if p["role"]=="appendix" or p["locked"] or "previous_chart" in p:
            continue
        cap=brief.DENSITIES[doc["theme"].get("density","标准")]
        parts=list(brief.table_pages(rows,cap))
        if not relations.compact_table(rows,parts,doc["intent"]):
            continue
        title=p["headline"]
        info=relations.summary(title,rows)
        p.update(layout="thesis_evidence",role="thesis_evidence",layout_override=None,headline=info["title"],
                 auto_summary=title,evidence=info["evidence"],explanation=info["explanation"],action=info["action"])
        p["content_digest"]=content_digest(p,assets)
        if ref not in emitted:
            emitted.add(ref)
            for i in range(len(parts)):
                pid=p["id"][:76]+f"-appendix-{i+1}"
                if pid in ids:
                    raise ProjectError("id","附录 ID 重复",pid)
                ids.add(pid)
                item=dict(id=pid,layout="table",role="appendix",dataset_ref=ref,table_slice=dict(index=i,cap=cap),
                          headline=f"{title}（{i+1}/{len(parts)}）",locked=False,alternate=False,layout_override=None)
                item["content_digest"]=content_digest(item,assets)
                extra.append(item)
    for ref,specs in groups.items():
        rows=[list(map(str,r)) for r in assets["datasets"][ref]["rows"]]
        expected=sum(1 for _ in brief.table_pages(rows,specs[0]["cap"])) if specs else 0
        if not specs or len({s["cap"] for s in specs})!=1 or [s["index"] for s in specs]!=list(range(expected)):
            raise ProjectError("table_slice","附录不完整、重复或顺序有误，请重新分页 "+ref)
    doc["pages"].extend(extra)
    if groups or extra:
        refs={p["dataset_ref"] for p in doc["pages"] if p.get("dataset_ref")}
        doc["source_tables"]=dict(tables=len(refs),cells=sum(len(r) for ref in refs for r in assets["datasets"][ref]["rows"]))


def page_lines(p):
    value=p.get("items",p.get("body",[]))
    return value if isinstance(value,list) else [value] if value else []


def load(path):
    path=Path(path)
    doc=validate(json.loads(path.read_text("utf-8-sig")))
    bind_digests(doc,path.parent)
    return doc


def bind_digests(doc,root):
    """Pin file bytes even when an authored project only specified relative paths."""
    optional=optional_images(doc)
    for ref in optional:
        asset=doc["assets"]["images"][ref]
        if not local_file(root,asset["path"]).is_file():
            del doc["assets"]["images"][ref]
            for p in doc["pages"]:
                if ref in image_ids(p):
                    p.pop("image_refs",None)
                    p.pop("image_ref",None)
                    p["content_digest"]=content_digest(p,doc["assets"])
    used={ref for p in doc["pages"] for ref in image_ids(p)}
    for ref in optional-used:
        doc["assets"]["images"].pop(ref,None)
    for ref,asset in doc["assets"]["images"].items():
        if "sha256" not in asset:
            path=local_file(root,asset["path"])
            if not path.is_file() or path.stat().st_size>20_000_000:
                raise ProjectError("assets.images."+ref+".path","图片不存在或超过 20 MB")
            asset["sha256"]=sha(path)
    for p in doc["pages"]:
        if image_ids(p):
            p["content_digest"]=content_digest(p,doc["assets"])


def borrowed_photo(doc):
    from _review import lead_photo
    pages=doc["pages"]
    index=lead_photo([dict(layout=p.get("layout_override") or p.get("layout") or kind(p), title=p["headline"],
                           alternate=p.get("alternate"),lines=page_lines(p)) for p in pages],brief.units)
    if index is not None:
        owner=pages[index]
        ref=image_ids(owner)[0]
        asset=doc["assets"]["images"][ref]
        return dict(page_id=owner["id"],image_ref=ref,identity=asset.get("sha256") or asset["path"])


def protect_cover(old,new):
    cover=old["pages"][0]
    if (cover.get("locked") and (cover.get("layout_override") or cover.get("layout") or cover.get("role"))=="cover"
            and new["pages"][0].get("locked")
            and borrowed_photo(old)!=borrowed_photo(new)):
        raise LockedConflict([dict(page_id=cover["id"],title=cover["headline"],fields=["lead_photo"])])


def can_replace_image(doc, page_id, ref=None):
    page=next((p for p in doc["pages"] if p["id"]==page_id),None)
    if page is None:
        raise ProjectError("action","找不到页面",page_id)
    if page["locked"]:
        raise ProjectError("action","请先解锁当前页",page_id)
    refs=image_ids(page)
    target=ref or next(iter(refs),None)
    if target not in refs:
        raise ProjectError("action","请提供页面已有图片引用与替换图",page_id)
    if doc["pages"][0].get("locked"):
        lead=borrowed_photo(doc)
        if lead and (lead["page_id"],lead["image_ref"])==(page_id,target):
            cover=doc["pages"][0]
            raise LockedConflict([dict(page_id=cover["id"],title=cover["headline"],fields=["lead_photo"])])
    return target


def patch_page(path, page_id, changes):
    path=Path(path)
    if isinstance(changes,dict) and "action" in changes:
        original=load(path)
        options=dict(changes)
        name=options.pop("action")
        if name=="replace-image" and "image" in options:
            img=options.pop("image")
            if not isinstance(img,str) or not img.strip():
                raise ProjectError("image","请提供项目目录内的相对图片路径",page_id)
            can_replace_image(original,page_id,options.get("ref"))
            src=local_file(path.parent,img)
            options["asset"]=replacement_asset(path.parent,src)
        updated=edit_project(original,name,page_id,**options)
        commit_edit(path,original,updated)
        return next(p for p in updated["pages"] if p["id"]==page_id)
    if not isinstance(changes,dict):
        raise ProjectError("patch","需要对象",page_id)
    raw=json.loads(path.read_text("utf-8-sig"))
    before=validate(raw,rehash=False)
    for i,page in enumerate(before["pages"]):
        if page["id"]!=page_id:
            continue
        if page["locked"] and changes.get("locked") is not False:
            raise ProjectError(f"pages[{i}].locked","请先解锁",page_id)
        for key in changes:
            if key not in (*SEMANTIC,*DESIGN):
                raise ProjectError(f"pages[{i}].{key}","不能修改此字段",page_id)
        target=raw["pages"][i]
        for key,value in changes.items():
            if value is None and key!="layout_override":
                target.pop(key,None)
            else:
                target[key]=value
        if "body" in changes and "items" not in changes:
            target.pop("items",None)
        if "items" in changes and "body" not in changes:
            target.pop("body",None)
        updated_doc=validate(raw,rehash=page_id)
        if any(k in changes for k in ("image_ref","image_refs")):
            bind_digests(updated_doc,path.parent)
        protect_cover(before,updated_doc)
        atomic_json(path,updated_doc)
        return next(p for p in updated_doc["pages"] if p["id"]==page_id)
    raise ProjectError("page","找不到目标页面",page_id)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def from_plan(plan, media=None, *, previous=None, brand=None, template=None, project_id=None):
    """Adapt deterministic Markdown intake once. Compilers consume structured pages."""
    media=media or {}
    pages=plan["pages"]
    if not all(p.get("page_id") for p in pages):
        identify(pages,{},history(previous) if previous else [],defer_lock_check=True)
    theme=dict(key=plan["themes"][0],motion=plan["motion"],transition=plan["transition"],
               density=plan["density"],brand={k:v for k,v in (brand or {}).items() if k!="logo"})
    if template:
        theme["template"]=personal.unbranded(template) if brand is not None else template
    assets=dict(images={},datasets={})
    if brand and brand.get("logo"):
        assets["images"]["logo"]=dict(path="media/brand.png",sha256=sha(Path(brand["logo"])))
        theme["logo_ref"]="logo"
    doc=dict(schema_version=VERSION,project_id=project_id or "deck-"+secrets.token_hex(10),
             title=pages[0]["title"],intent=dict(DEFAULT_INTENT),
             request_warnings=list(plan.get("request_warnings",[])),
             theme=theme,assets=assets,pages=[],scene=plan["scene"],scaffold=plan.get("scaffold",False))
    if plan.get("full_text") is False:
        doc["intent"]["copy_policy"]="condense"
    doc["intent"].update(plan.get("intent",{}))
    if "source_tables" in plan:
        doc["source_tables"]=plan["source_tables"]
    if previous:
        doc.update(project_id=previous["project_id"],intent=deepcopy(previous["intent"]),theme=previous["theme"])
        if previous["theme"].get("logo_ref"):
            ref=previous["theme"]["logo_ref"]
            assets["images"][ref]=previous["assets"]["images"][ref]
    if "copy_policy" in plan:
        doc["intent"]["copy_policy"]=plan["copy_policy"]
    old_pages={p["id"]:p for p in previous["pages"]} if previous else {}
    datasets={}
    for p in pages:
        pid=p["page_id"]
        layout=p["layout"]
        old=old_pages.get(pid,{})
        item=dict(id=pid,role=old.get("role",layout) if old.get("layout")==layout else layout,
                  headline=p["title"],note=p.get("original_note",p.get("note","")),
                  notes=p.get("source",old.get("notes","")),source_refs=old.get("source_refs",[]),
                  **{k:p.get(k) for k in DESIGN})
        if old:
            # Extracted prose is not a new speaker note. Keep author notes alongside it.
            old_notes=old.get("notes","")
            if p.get("runs") and old_notes:
                prior_source=old.get("source_note_digest")
                prior_auto=(digest(old_notes)==prior_source or
                            "".join(old_notes.split())=="".join("".join(page_lines(old)).split()))
                if not prior_auto:
                    item["notes"]=old_notes
            for key in ("protected_terms","locked","layout_override","source_refs"):
                if key in old:
                    item[key]=deepcopy(old[key])
        if p.get("runs") and p.get("source"):
            item["source_note_digest"]=digest(p["source"])
        if p.get("runs") and "".join(p.get("source","").split())!="".join("".join(p["runs"]).split()):
            if p["source"] not in item["notes"]:
                item["notes"]=item["notes"]+"\n"+p["source"]
            item["condensed_source"]=digest(item["notes"].strip())
        if "role" in p:
            item["role"]=p["role"]
        item.update({k:p[k] for k in relations.FIELDS if k in p and k!="source"})
        if "auto_summary" in p:
            item["auto_summary"]=p["auto_summary"]
        if "summary_ref" in p:
            if "summary_rows" in p:
                ref=datasets[p["summary_ref"]]=old.get("dataset_ref","data-"+pid)
                assets["datasets"][ref]=dict(rows=p["summary_rows"])
            item["dataset_ref"]=datasets[p["summary_ref"]]
        elif layout in ("table",*CHARTS):
            ref=old.get("dataset_ref","data-"+pid)
            if ref in assets["datasets"] and assets["datasets"][ref]["rows"]!=p["lines"]:
                ref="data-"+pid
            assets["datasets"][ref]=dict(rows=p["lines"])
            item["dataset_ref"]=ref
            if layout in CHARTS:
                item["chart"]=dict(old.get("chart",{}) if old.get("layout")==layout else {},kind=layout,automatic=bool(p.get("automatic")))
        else:
            item["items"]=p.get("runs",p["lines"])
        if layout=="photo":
            if "image_marker" in p:
                item["image_marker"]=p["image_marker"]
            name=p["image"]["file"]
            ref=old.get("image_ref","image-"+pid)
            assets["images"][ref]=dict(path="media/"+name,sha256=sha(media[name]))
            item["image_ref"]=ref
        if "second" in p:
            item["second"]=p["second"]
        hints={k:p[k] for k in ("peak","limits","columns","continuation","emphasis","creative_spread","reverse","ending") if k in p}
        if hints:
            item["hints"]=hints
        if any("结构变化" in message for message in p.get("fixes",[])):
            item["review"]=["内容结构变化，请复核版式"]
        item["content_digest"]=p["content_digest"]=content_digest(item,assets)
        doc["pages"].append(item)
    if previous:
        check_reimport(previous,doc)
    return validate(doc)


def check_reimport(before, after):
    """Compare matched semantic content including the bytes behind reused IDs."""
    incoming={p["id"]:p for p in after["pages"]}
    conflicts=[]
    for p in before["pages"]:
        if not p["locked"]:
            continue
        q=incoming.get(p["id"])
        changed=[]
        if not q:
            changed=["deleted"]
        else:
            for key in (*SEMANTIC,"layout","layout_override","alternate"):
                if key in ("items","body"):
                    continue
                if p.get(key)!=q.get(key) and (p.get(key) or q.get(key)):
                    changed.append(key)
            if p.get("source_note_digest") and p["source_note_digest"]!=q.get("source_note_digest"):
                changed.append("source")
            if page_lines(p)!=page_lines(q):
                changed.append("items")
            if p.get("dataset_ref") and (before["assets"]["datasets"][p["dataset_ref"]]
                    !=after["assets"]["datasets"].get(q.get("dataset_ref"))):
                changed.append("dataset")
            if (p.get("image_marker") and p.get("image_marker")!=q.get("image_marker") or
                    any(before["assets"]["images"][ref].get("sha256") !=
                        after["assets"]["images"].get(ref,{}).get("sha256") for ref in image_ids(p))):
                changed.append("image")
        if changed:
            conflicts.append(dict(page_id=p["id"],title=p["headline"],fields=changed))
    if conflicts:
        raise LockedConflict(conflicts)
    protect_cover(before,after)


def history(deck):
    return [dict(page_id=p["id"],title=p["headline"],**{k:p[k] for k in DESIGN},
                 match_digest=digest([p["layout"],p["headline"],deck["assets"]["datasets"][p["dataset_ref"]]["rows"]
                                      if p.get("dataset_ref") else page_lines(p),p.get("note"),p.get("second")]))
            for p in deck["pages"]]


def from_pptx(path,out):
    from _pptx_import import import_project
    return import_project(Path(path),Path(out))


def from_markdown(path,out,request="",existing=None,copy_policy="strict"):
    if path.resolve()==out.resolve():
        raise ValueError("项目输出不能覆盖原始 Markdown")
    text=path.read_text("utf-8-sig")
    old=load(existing) if existing else None
    plan=brief.route(request,text,density=old["theme"].get("density","自动") if old else "自动",
                     theme=old["theme"]["key"] if old else None)
    plan.update(auto_charts=True,intent=old["intent"] if old else {},
                full_text=copy_policy!="condense",copy_policy=copy_policy)
    images,media=personal.images(text,path.parent)
    plan["pages"],plan["scaffold"]=brief.paginate(request,text,plan,images)
    doc=from_plan(plan,media,previous=old)
    for ref,image in doc["assets"]["images"].items():
        src=media.get(Path(image["path"]).name)
        if src is None:
            src=local_file(existing.parent,image["path"])
        image["path"]="media/"+sha(src)+src.suffix.lower()
        dest=local_file(out.parent,image["path"])
        dest.parent.mkdir(parents=True,exist_ok=True)
        if not dest.exists():
            with dest.open("xb") as stream:
                stream.write(src.read_bytes())
        if sha(dest)!=sha(src):
            raise ProjectError("assets.images."+ref,"目标图片内容冲突")
    atomic_json(out,doc)
    return doc


def local_file(root,name):
    path=(root/name).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("项目资产超出项目目录")
    return path



def to_plan(deck, root=None, compare=False):
    """Lower structured pages directly. Do not run the Markdown paginator here."""
    from _review import review_pages, fit_photos
    d=validate(deck)
    if root is not None:
        bind_digests(d,root)
    elif optional_images(d):
        for ref in optional_images(d):
            del d["assets"]["images"][ref]
        d=validate(d)
    t=d["theme"]
    plan=brief.route("",theme=t["key"],compare=compare,motion=t.get("motion","自动"),
                     transition=t.get("transition","自动"),density=t.get("density","标准"),
                     scene=d.get("scene","工作汇报"))
    plan.update(pages=[],project_id=d["project_id"],scaffold=bool(d.get("scaffold")),checks=[],
                full_text=d["intent"]["copy_policy"]!="condense",copy_policy=d["intent"]["copy_policy"],
                request_warnings=list(d.get("request_warnings",[])),brand=t.get("brand",{}))
    plan["protected_terms"]=t.get("protected_terms",[])
    if "source_tables" in d:
        plan["source_tables"]=d["source_tables"]
    slices={}
    detail_pages={}
    pictures,media={},{}
    for ref,image in d["assets"]["images"].items():
        if root is None:
            raise ProjectError("assets.images."+ref,"请同时提供项目引用的图片")
        path=local_file(root,image["path"])
        if not path.is_file():
            raise ProjectError("assets.images."+ref+".path","缺少图片，请恢复主图或重新绑定")
        if path.stat().st_size>20_000_000 or ("sha256" in image and image["sha256"]!=sha(path)):
            raise ProjectError("assets.images."+ref+".sha256","图片已改变或超过限制，请重新确认素材")
        if ref==t.get("logo_ref"):
            if not path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
                raise ProjectError("theme.logo_ref","需要 PNG 标志")
            plan["brand"]["logo"]=str(path)
            continue
        info=personal.probe_image(path,f"assets.images.{ref} 配图")
        name="figure-"+str(len(media)+1)+info["ext"]
        pictures[ref]=dict(file=name,ratio=info["ratio"])
        plan.setdefault("media_files",{})[ref]=name
        media[name]=path
    for p in d["pages"]:
        layout=p["layout_override"] or p["layout"]
        hints=p.get("hints",{})
        page=dict(title=p["headline"],page_id=p["id"],layout=layout,note=p.get("note",""),
                  content_digest=p["content_digest"],alternate=p["alternate"],locked=p["locked"],
                  layout_override=p["layout_override"],fixes=[],lines=page_lines(p))
        page.update({k:p[k] for k in (*relations.FIELDS,"role","source_refs") if k in p and k!="source"})
        extra=relations.supplement(p,layout,page["lines"])
        if extra:
            page["supplement"]=extra
        if layout=="thesis_evidence":
            page.update(evidence_kind=p["evidence"]["kind"],source_label=p.get("source",""))
            if "chart" in p:
                page["chart"]=p["chart"]
        if p.get("metric_focus"):
            page["metric_focus"]=p["metric_focus"]
        if p.get("review"):
            page["fixes"].append("内容结构变化，请复核版式")
        for k in ("peak","limits","columns","continuation","emphasis","creative_spread","reverse","ending"):
            if k in hints:
                page[k]=hints[k]
        if p.get("second"):
            page["second"]=p["second"]
        if layout=="prose":
            page["runs"]=page["lines"]
            # Speaker notes must never be used by the extractive review as visible copy.
            page["source"]="\n".join(page["lines"])
            page["peak"]=min(page.get("peak",0),len(page["runs"])-1)
        if layout=="fragment":
            page["html_fragment"]=p["html_fragment"]
        if image_ids(p):
            page["pictures"]=[pictures[k] for k in image_ids(p)]
            page["image"]=page["pictures"][0]
        if layout=="photo_compare" and len(image_ids(p))!=2:
            page["fixes"].append("双图素材不足，已回退为文字对照")
        if "dataset_ref" in p:
            rows=d["assets"]["datasets"][p["dataset_ref"]]["rows"]
            page["lines"]=[list(map(str,r)) for r in rows]
            if "table_slice" in p:
                spec=p["table_slice"]
                key=(p["dataset_ref"],spec["cap"])
                if key not in slices:
                    slices[key]=list(brief.table_pages(page["lines"],key[1]))
                page["lines"],page["limits"],page["columns"]=slices[key][spec["index"]]
                detail_pages.setdefault(key,[]).append(page)
            if page.get("evidence_kind")=="summary":
                page["lines"]=[]
            if layout in CHARTS:
                chart=page["chart"]=p.get("chart",{})
                if not page["note"] and (layout=="bridge" or chart.get("automatic") is False):
                    from _quick_charts import chart_caption
                    page["note"]=chart_caption(page["lines"])
                if chart.get("automatic",layout!="bridge"):
                    page.update(automatic=True,original_note=page["note"])
        plan["pages"].append(page)
    if detail_pages:
        from _source_tables import verify_rows
        for (ref,_),details in detail_pages.items():
            source=[list(map(str,r)) for r in d["assets"]["datasets"][ref]["rows"]]
            verify_rows([(ref,source)],details)
    review_pages(plan["pages"],brief.units)
    for page,p in zip(plan["pages"],d["pages"],strict=True):
        if p.get("notes"):
            page["source"]=p["notes"]
    fit_photos(plan["pages"],brief.units)
    return plan,media


def portable(deck,plan,out,media,brand=None):
    """Write a self-contained project tree with one copy per image ref."""
    d=deepcopy(deck)
    for ref,name in plan.get("media_files",{}).items():
        d["assets"]["images"][ref]["path"]="media/"+name
    for p,page in zip(d["pages"],plan["pages"],strict=True):
        refs=image_ids(p)
        if refs:
            pictures=page.get("pictures") or [page["image"]]
            for ref,photo in zip(refs,pictures,strict=True):
                name=photo["file"]
                d["assets"]["images"][ref].update(path="media/"+name,sha256=sha(media[name]))
        p["content_digest"]=page["content_digest"]=content_digest(p,d["assets"])
    if d["theme"].get("logo_ref"):
        ref=d["theme"]["logo_ref"]
        d["assets"]["images"][ref]["path"]="media/brand.png"
    for name,path in media.items():
        target=out/"media"/name
        target.parent.mkdir(exist_ok=True,parents=True)
        if path.resolve()!=target.resolve():
            shutil.copyfile(path,target)
    if brand and brand.get("logo"):
        target=out/"media/brand.png"
        target.parent.mkdir(exist_ok=True,parents=True)
        if Path(brand["logo"]).resolve()!=target.resolve():
            shutil.copyfile(brand["logo"],target)
    atomic_json(out/"deck.json",d)
    return d

def edit_project(doc,action,page_id,**options):
    from _project_edits import action as apply_action
    return apply_action(doc,page_id,action,**options)


def apply_proofread(doc,patch):
    from _project_edits import proofread
    return proofread(doc,patch)


def diff_projects(old,new):
    from _project_edits import difference
    return difference(old,new)


def commit_edit(path,original,updated):
    # Refuse stale snapshots and unresolved images before replacing the project.
    to_plan(updated,path.parent)
    if original!=load(path):
        raise ProjectError("project_id","保存期间项目已更新，请重新加载")
    protect_cover(original,updated)
    delta=diff_projects(original,updated)
    atomic_json(path,updated)
    return delta


def replacement_asset(root,source):
    if source is None or source.suffix.lower() not in (".jpg",".jpeg",".png") or not source.is_file():
        raise ValueError("请选择本地 PNG 或 JPEG")
    info=personal.probe_image(source,"替换图")
    checksum=sha(source)
    name="media/"+checksum+info["ext"]
    dest=local_file(root,name)
    dest.parent.mkdir(parents=True,exist_ok=True)
    if not dest.exists():
        with dest.open("xb") as f:
            f.write(source.read_bytes())
    if sha(dest)!=checksum:
        raise ValueError("替换图内容发生变化")
    return dict(path=name,sha256=checksum)
