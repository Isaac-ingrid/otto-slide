"""Pure page edits shared across project workflows. No file resolution here."""
from copy import deepcopy
import re
import secrets

import _deck_project as dp
from _quick_charts import chart_kind
from _series import CHARTS, highlight

ACTIONS=("tighten","split","enrich","merge","replace-image","chart-to-table","table-to-chart",
         "emphasize-metric","lock","unlock","lock-others")
TEXT=("focus","rows","columns","split","prose","ledger")
NUMBER=re.compile(r"[+−-]?\d+(?:,\d{3})*(?:\.\d+)?(?:\s*(?:[%％]|[a-zA-Z]+|万元|亿元|分钟|毫秒|秒|天|元))?")


def diff_projects(old,new):
    a,b=map(dp.validate,(old,new))
    before={p["id"]:(i,p) for i,p in enumerate(a["pages"])}
    after={p["id"]:(i,p) for i,p in enumerate(b["pages"])}
    changeset={}
    for key,previous,current in (("theme",a["theme"],b["theme"]),("title",a["title"],b["title"]),
                                 ("page_count",len(before),len(after))):
        if previous!=current:
            changeset[key]=dict(before=previous,after=current)
    old_data,new_data=a["assets"]["datasets"],b["assets"]["datasets"]
    datasets=sorted(k for k in old_data.keys() | new_data.keys() if old_data.get(k)!=new_data.get(k))
    if datasets:
        changeset["datasets"]=datasets
    previous_photo,current_photo=dp.borrowed_photo(a),dp.borrowed_photo(b)
    if previous_photo!=current_photo:
        changeset["lead_photo"]=dict(before=previous_photo,after=current_photo)
    pages=[]
    derived=[]
    for pid in dict.fromkeys([*before,*after]):
        i,p=before.get(pid,(None,{}))
        j,q=after.get(pid,(None,{}))
        changes=[]
        if not p or not q:
            changes.append("added" if q else "removed")
        else:
            if p["content_digest"]!=q["content_digest"]:
                changes.append("content")
            if any(p.get(k)!=q.get(k) for k in (*dp.DESIGN,"hints") if k!="locked"):
                changes.append("layout")
            if p["locked"]!=q["locked"]:
                changes.append("locked" if q["locked"] else "unlocked")
            if i!=j:
                changes.append("moved")
        dependencies=[reason for key,reason in (("theme","theme"),("title","footer_title"),("page_count","page_numbers"))
                      if key in changeset]
        if "lead_photo" in changeset and (i==0 or j==0):
            dependencies.append("lead_photo")
        for ref in sorted(set(datasets).intersection((p.get("dataset_ref"),q.get("dataset_ref")))):
            dependencies.append("dataset:"+ref)
        if dependencies:
            derived.append(dict(page_id=pid,render_dependencies=dependencies))
        pages.append(dict(page_id=pid,render_dependencies=dependencies,before=p.get("headline"),after=q.get("headline"),
                          changes=changes,unchanged=not changes,locked_preserved=bool(p.get("locked") and q.get("locked"))))
    return dict(pages=pages,deck_changes=changeset,derived_affected_pages=derived,
                changed=sum(bool(r["changes"]) for r in pages),unchanged=sum(r["unchanged"] for r in pages))


difference = diff_projects


def fields(p):
    """Stable leaf names tolerate reordering. Duplicate text uses occurrence identity."""
    layout=p.get("layout_override") or p["layout"]
    bound=bool(p.get("dataset_ref")) or layout in ("overview","bars")
    result={}
    if not bound or (layout in (*CHARTS,"bars") and not NUMBER.search(p["headline"])):
        result["headline"]=("headline",None,p["headline"])
    if not bound:
        for key in ("note","second","body"):
            if isinstance(p.get(key),str) and p[key]:
                result[key]=(key,None,p[key])
        for key in ("items","body","captions","steps","milestones","chain"):
            values=p.get(key)
            if isinstance(values,list):
                for i,v in enumerate(values):
                    if isinstance(v,str) and v:
                        token=key+"."+dp.digest(v)[:16]
                        n=1
                        while token in result:
                            n+=1
                            token=key+"."+dp.digest(v)[:16]+"-"+str(n)
                        result[token]=(key,i,v)
    return result


def proofread(doc,patch):
    d=dp.validate(doc)
    if isinstance(patch,dict):
        if "project_id" in patch and patch["project_id"]!=d["project_id"]:
            raise dp.ProjectError("project_id","补丁来自另一份项目")
        patch=patch.get("changes")
    if not isinstance(patch,list) or not patch:
        raise dp.ProjectError("changes","没有可回写的校对修改")
    pages={p["id"]:p for p in d["pages"]}
    mappings={pid:fields(p) for pid,p in pages.items()}
    seen=set()
    for edit in patch:
        if not isinstance(edit,dict) or not all(isinstance(edit.get(k),str) for k in ("page_id","field","before","after")):
            raise dp.ProjectError("changes","需要 page_id、field、before 和 after 文本")
        pid,key=edit["page_id"],edit["field"]
        page=pages.get(pid)
        if not page or page["locked"]:
            raise dp.ProjectError(key,"页面不存在或已锁定",pid)
        if key not in mappings[pid]:
            raise dp.ProjectError(key,"数据绑定或非正文区域，请修改数据源",pid)
        name,index,old=mappings[pid][key]
        if (pid,key) in seen or old!=edit["before"]:
            raise dp.ProjectError(key,"校对冲突，原文已变更或字段重复，请刷新预览",pid)
        seen.add((pid,key))
        new=edit["after"].strip()
        if not new or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]",new):
            raise dp.ProjectError(key,"校对内容为空或含非法字符",pid)
        if name=="headline" and bool(page.get("dataset_ref")) and NUMBER.search(new):
            raise dp.ProjectError(key,"图表页标题禁止直接改写或新增数字，请修改数据源",pid)
        if index is None:
            if name=="headline" and page is d["pages"][0] and d["title"]==old:
                d["title"]=new
            page[name]=new
        else:
            page[name][index]=new
    dp.protect_cover(doc,d)
    return dp.validate(d)


def action(doc,pid,name,**args):
    d=dp.validate(doc)
    pages=d["pages"]
    def fail(msg):
        raise dp.ProjectError("action",msg,pid)
    i=next((i for i,p in enumerate(pages) if p["id"]==pid),None)
    if i is None or name not in ACTIONS:
        fail("找不到页面或不支持此操作")
    p=pages[i]
    if name in ("lock","unlock","lock-others"):
        if name=="lock-others":
            for q in pages:
                q["locked"]=q is not p
        else:
            p["locked"]=name=="lock"
        return d
    if p["locked"]:
        fail("请先解锁当前页")
    layout=p.get("layout_override") or p["layout"]
    lines=dp.page_lines(p)
    def set_lines(q,items):
        q.pop("body",None)
        q.pop("hints",None)
        if q.get("metric_focus") and not any(q["metric_focus"] in s for s in [q["headline"],*items]):
            q.pop("metric_focus",None)
        q.update(layout="focus" if len(items)==1 else "rows",layout_override=None,items=items)
    if name in ("tighten","split","merge","enrich"):
        if layout not in TEXT or not lines:
            fail("请选择有正文的普通文字页")
        if name=="merge":
            if i+1>=len(pages):
                fail("没有下一页可合并")
            q=pages[i+1]
            if q["locked"] or (q.get("layout_override") or q["layout"]) not in TEXT or q.get("note"):
                fail("下一页已锁定或不是可合并的短文字页")
            merged=lines+[q["headline"],*dp.page_lines(q)]
            if len(merged)>5 or sum(map(dp.brief.units,merged))>135:
                fail("合并后过密，请保留分页")
            set_lines(p,merged)
            p["notes"]="\n".join(filter(None,(p.get("notes"),q.get("notes"))))
            p["source_refs"]=list(dict.fromkeys(p.get("source_refs",[])+q.get("source_refs",[])))
            if q.get("protected_terms"):
                p["protected_terms"]=list(dict.fromkeys(p.get("protected_terms",[])+q["protected_terms"]))
            if not p.get("metric_focus") and q.get("metric_focus"):
                p["metric_focus"]=q["metric_focus"]
            pages.pop(i+1)
        elif name=="enrich":
            if len(lines)>3:
                fail("请先精简至三条以内")
            set_lines(p,lines)
            p["layout"]="split" if len(lines)==1 else "columns"
            p["alternate"]=not p["alternate"] if p["layout"]==layout else False
        else:
            if len(lines)==1:
                lines=[s for s in re.split(r"(?<=[。！？；.!?])(?=\D|$)",lines[0]) if s.strip()]
            if len(lines)<2:
                fail("没有可独立分开的句子或要点")
            cut=args.get("at",(len(lines)+1)//2)
            if type(cut) is not int or not 0<cut<len(lines):
                fail("请在两个条目之间选择拆分位置")
            if name=="tighten":
                set_lines(p,lines[:cut])
                p["notes"]="\n".join(filter(None,[p.get("notes"),*lines[cut:]]))
            else:
                q=deepcopy(p)
                set_lines(p,lines[:cut])
                q.update(id="page-"+secrets.token_hex(8),headline=p["headline"]+"（续）",notes="")
                set_lines(q,lines[cut:])
                pages.insert(i+1,q)
    elif name=="replace-image":
        refs=dp.image_ids(p)
        old=args.get("ref") or next(iter(refs),None)
        asset=args.get("asset")
        if old not in refs or not isinstance(asset,dict):
            fail("请提供页面已有图片引用与替换图")
        # Copy on write: another page (possibly locked) can reference the same asset.
        new="image-"+secrets.token_hex(8)
        d["assets"]["images"][new]=asset
        if p.get("image_ref")==old:
            p["image_ref"]=new
        else:
            p["image_refs"][p["image_refs"].index(old)]=new
        if old!=d["theme"].get("logo_ref") and not any(old in dp.image_ids(q) for q in pages):
            del d["assets"]["images"][old]
    elif name in ("chart-to-table","table-to-chart"):
        if "table_slice" in p or "dataset_ref" not in p:
            fail("需要独立完整的数据集")
        if name=="chart-to-table":
            if layout not in CHARTS:
                fail("请选择图表页")
            p["previous_chart"]=p.pop("chart",{}) or {}
            p["previous_chart"]["kind"]=layout
            p.update(layout="table",layout_override=None)
        else:
            if layout!="table":
                fail("请选择完整明细表")
            rows=[list(map(str,r)) for r in d["assets"]["datasets"][p["dataset_ref"]]["rows"]]
            saved=p.pop("previous_chart",{})
            if not isinstance(saved,dict):
                fail("原图表配置无效")
            mode=args.get("kind") or saved.get("kind") or chart_kind(rows,automatic=True)
            if mode not in CHARTS:
                fail("未能确认可比口径，请明确指定图表类型并检查单位")
            cfg=dict(saved,kind=mode)
            if mode!="trend":
                for ref_key in ("target","baseline","target_line","baseline_line"):
                    cfg.pop(ref_key,None)
            if mode=="bridge":
                cfg.pop("highlight",None)
                cfg.pop("series",None)
            p.update(chart=cfg,layout=mode,layout_override=None)
            if p.get("role")=="appendix":
                p["role"]="body"
    elif name=="emphasize-metric":
        raw=str(args.get("metric") or "")
        if layout in CHARTS and layout!="bridge":
            rows=[list(map(str,r)) for r in d["assets"]["datasets"][p["dataset_ref"]]["rows"]]
            matches=[(j,i) for i,row in enumerate(rows[1:]) for j,v in enumerate(row[1:]) if v==raw]
            if raw and not matches:
                fail("数据集中找不到指定数值")
            j,k=matches[0] if matches else highlight(rows,{"highlight":"latest"})
            p.setdefault("chart",{})["highlight"]=dict(series=j,index=k)
        elif layout in TEXT:
            values=[m[0] for s in [p["headline"],*lines] for m in NUMBER.finditer(s)]
            if not values or raw and raw not in values:
                fail("找不到要突出的原文数字")
            p["metric_focus"]=raw or values[0]
            p["layout"]="rows" if lines else "focus"
            p["layout_override"]=None
        else:
            fail("请在文字或数据图表页选择指标")
    dp.protect_cover(doc,d)
    return dp.validate(d)

