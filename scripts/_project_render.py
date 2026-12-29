"""Shared preview, calibration and publication for the two CLIs."""
from contextlib import nullcontext
from copy import deepcopy
from html.parser import HTMLParser
import json
from pathlib import Path
import re

import _deck_project as project
from _project_store import atomic_json
from _build_info import build_info
from _output_run import staged_output
from _quick_charts import CHARTS


class Geometry(HTMLParser):
    """Read authored px positions and explicit line breaks without a browser."""
    def __init__(self):
        super().__init__()
        self.boxes=[]
        self.current=None

    def handle_starttag(self,tag,attrs):
        if tag=="br" and self.current:
            self.current["lines"]+=1
        if tag not in ("p","h1","h2","img","table"):
            return
        attrs=dict(attrs)
        if "creative-art" in attrs.get("class","").split():
            return
        css=dict(re.findall(r"([\w-]+)\s*:\s*([^;]+)",attrs.get("style","")))
        def px(k):
            value=css.get(k,"")
            return float(value[:-2]) if re.fullmatch(r"-?\d+(\.\d+)?px",value) else None
        self.current=dict(tag=tag,x=px("left"),y=px("top"),w=px("width"),h=px("height"),
                          font=css.get("font-family","").split(",")[0].strip("'\""),size=px("font-size"),
                          lines=1 if tag not in ("img","table") else 0)
        self.boxes.append(self.current)

    def handle_endtag(self,tag):
        if self.current and self.current["tag"]==tag:
            self.current=None


def capture(key, pages, slides, frames):
    result=[]
    for i,(p,slide) in enumerate(zip(pages,slides,strict=True)):
        parser=Geometry()
        parser.feed(slide["html"])
        boxes=frames[i].get("geometry") if frames else None
        boxes=boxes or parser.boxes
        result.append(dict(id=p.get("page_id",str(i+1)),headline=p["title"],layout=p["layout"],
                           alternate=bool(p.get("alternate")),locked=bool(p.get("locked")),
                           compact=p.get("compact",1),content_digest=p.get("content_digest"),
                           fonts=sorted({b["font"] for b in boxes if b.get("font")}),
                           line_counts=[b["lines"] for b in boxes if b.get("lines")],
                           geometry=boxes,images=sum(b["tag"]=="img" for b in boxes)))
    return result


def compare_layout(before,after,tolerance=2):
    """Use page identity rather than ordinal. Missing primary images are blocking."""
    result=[]
    if not before:
        return result
    if not isinstance(before, dict) or not isinstance(before.get("themes"), dict):
        raise ValueError("预览快照格式无效，请重新预览")
    if before.get("project_id")!=after["project_id"]:
        raise ValueError("预览属于其他项目，请重新预览")
    for key,pages in after["themes"].items():
        previous=before["themes"].get(key)
        if previous is None:
            result.append(dict(theme=key,type="theme_changed",message="主题未预览"))
            previous=next(iter(before["themes"].values()),[])
        old={p["id"]:p for p in previous}
        for i,p in enumerate(pages,1):
            prior=old.pop(p["id"],None)
            def warn(kind,msg):
                result.append(dict(theme=key,page_id=p["id"],page=i,type=kind,message=f"第 {i} 页「{p['headline']}」{msg}"))
            if not prior:
                warn("added","为新增页")
                continue
            refs=prior.get("image_refs",[])
            if refs and p["layout"]!="photo_compare" and (not p.get("image_refs") or not p["images"] or
                         refs[0] not in p["image_refs"] and set(p["image_refs"]) < set(refs)):
                raise ValueError(f"第 {i} 页「{p['headline']}」主图缺失，已停止交付")
            if prior["content_digest"]!=p["content_digest"]:
                warn("content_changed","内容或引用资产有变化，请重新核对")
            if prior["layout"]!=p["layout"] or prior["alternate"]!=p["alternate"]:
                warn("layout_changed","版式发生变化")
            if prior["line_counts"]!=p["line_counts"]:
                warn("reflow","发生重折行，请检查文字")
            a,b=prior["geometry"],p["geometry"]
            if len(a)!=len(b) or any(abs(x[k]-y[k])>tolerance for x,y in zip(a,b)
                                      for k in ("x","y","w","h","size") if x.get(k) is not None and y.get(k) is not None):
                warn("geometry_changed","位置或尺寸变化超过容差")
        for pid,p in old.items():
            result.append(dict(theme=key,page_id=pid,type="removed",message=f"原页「{p['headline']}」已移除"))
    return result


def snapshot(path):
    return json.loads(path.read_text("utf-8-sig")) if path and path.is_file() else None


def verification_layers(report, measured, preview, baseline):
    """Record actual geometry measurements separately from screenshots and Office replay."""
    layers=deepcopy(report.get("verification_layers",{}))
    status="passed" if measured else "degraded_static_only"
    layers["preview"]=dict(status=status,mode="calibrated" if measured else "static",
                           baseline_compared=bool(baseline) and not preview)
    html=layers.setdefault("html_stage",dict(structural_html="passed",browser_screenshots="skipped"))
    html.update(status=status,mode="browser-dom" if measured else "static-only",
                layout_measurement="passed" if measured else "skipped")
    for layer in ("pptx_structure","office_render"):
        layers.setdefault(layer,dict(status="skipped",reason="preview_only" if preview else "not_run"))
    return layers


def render(out,plan,doc,media,*,preview=False,compare=False,brand=None,template=None,
           previous=None,progress=None,build=None,require_browser=True,no_browser=False):
    import quick_start as quick
    from _review import fit_photos
    build=build or quick.build
    from _project_edits import fields
    plan["project_id"]=doc["project_id"]
    plan["deck_title"]=doc["title"]
    plan["copy_policy"]=doc["intent"]["copy_policy"]
    plan["request_warnings"]=list(doc.get("request_warnings",[]))
    plan["no_browser"]=no_browser
    plan["delivery_mode"]=doc["intent"].get("delivery_mode","editable")
    plan["size_preset"]=doc["intent"].get("size_preset","standard")
    for page,p in zip(plan["pages"],doc["pages"],strict=True):
        page["proof_fields"]={key:leaf[2] for key,leaf in fields(p).items()}
    fit_photos(plan["pages"],project.brief.units)
    def notify(stage):
        if progress:
            progress(stage)
    notify("快速预览" if preview else "静态导出" if no_browser else "启动浏览器")
    plan["checks"]=[]
    resolved=dict(schema_version=project.VERSION,project_id=doc["project_id"],
                  stage="fast_preview" if preview else "calibrated_preview",
                  environment=dict(canvas=[1920,1080],mode="html-estimate",measured=False),
                  themes={},diff=[],tolerance_px=2)
    with (nullcontext() if preview or no_browser else quick.quick_browser()) as browser:
        if not (preview or no_browser) and not browser and require_browser:
            raise ValueError("无法完成浏览器校准，请运行 doctor.py --smoke，或使用 preview")
        for j,key in enumerate(plan["themes"],1):
            notify(f"排版 {j}/{len(plan['themes'])} · {key}")
            dest=out/key if compare else out
            work=deepcopy(plan) if compare else plan
            records=[]
            options=dict(template=template,media=media,browser=browser,preview_only=preview,
                         records=records,progress=progress,semantic_doc=doc)
            check=build(dest,key,work,brand,**options)
            report={}
            if not preview and records:
                notify("校验 PPTX 数据与文字")
                from verify_deck import verify_deliverables
                report=verify_deliverables(dest/"index.html",pptx_path=dest/"slides.pptx",skip_render=True)
                if not report["verification_ok"]:
                    raise ValueError(f"{key} HTML/PPTX 对账未通过。{report['issues'][:3]}")
                check["text_parity"]=report["pptx_text_parity"]
                resolved["environment"].update(mode=check["mode"],measured=check["mode"].startswith("dom-"))
            measured=check.get("mode","").startswith("dom-")
            check["verification_layers"]=verification_layers(report,measured,preview,previous)
            check["warnings"]=list(dict.fromkeys([*plan["request_warnings"],*check["warnings"],
                                                 *report.get("warnings",[])]))
            for i,(rec,p) in enumerate(zip(records,doc["pages"]),1):
                rec["image_refs"]=project.image_ids(p)
                if rec["layout"]=="photo_compare" and len(rec["image_refs"])!=2:
                    check["warnings"].append(f"第 {i} 页双图素材不足，已回退为文字对照")
                if rec["image_refs"] and rec["images"]<len(rec["image_refs"]):
                    raise ValueError(f"第 {i} 页「{rec['headline']}」缺图，已停止交付")
                chart=p.get("chart",{})
                required=(chart.get("require_native") or chart.get("native_required") or chart.get("native") is True
                          or doc["intent"].get("require_native_charts"))
                if not preview and required and (rec["layout"] in CHARTS or chart) and not check["native_charts"]:
                    raise ValueError(f"第 {i} 页要求原生图表，请安装 python-pptx 和 xlsxwriter 后再导出")
                if not compare and p["alternate"]!=rec["alternate"]:
                    p["alternate"]=rec["alternate"]
                    plan["pages"][i-1]["alternate"]=rec["alternate"]
            resolved["themes"][key]=records
            plan["checks"].append(check)
    if compare:
        quick.comparison(out,plan,preview_only=preview)
    if not preview:
        resolved["diff"]=compare_layout(previous,resolved)
        resolved["stage"]="delivered"
        for check in plan["checks"]:
            check["warnings"].extend(d["message"] for d in resolved["diff"] if d["theme"]==check.get("theme"))
    resolved["stage_history"]=(["fast_preview"] if preview else
        (["calibrated_preview"] if resolved["environment"]["measured"] else [])+["delivered"])
    resolved["verification_layers"]=plan["checks"][0]["verification_layers"]
    resolved["content_conservation"]=plan["checks"][0].get("content_conservation")
    checklist=[]
    for i,p in enumerate(doc["pages"],1):
        if p.get("summary_review"):
            ev=p["evidence"]
            message=f"第 {i} 页「{p['headline']}」标题含旧计数，请复核。当前为 {ev['records']} 条明细、{ev['fields']} 个字段。"
            checklist.append(dict(page_id=p["id"],page=i,message=message))
            for check in plan["checks"]:
                check["warnings"].append(message)
    if any(check.get("native_charts") for check in plan["checks"]):
        for i,p in enumerate(doc["pages"],1):
            if (p.get("layout_override") or p["layout"]) in CHARTS or p.get("chart"):
                checklist.append(dict(page_id=p["id"],page=i,message=f"第 {i} 页「{p['headline']}」修改图表数据后，请同步复核标题、静态解读、极值与目标线、同比徽章及备注。"))
    resolved.update(edit_sync_checklist=checklist,size_preset=plan["size_preset"])
    if not preview:
        (out/"审稿记录.txt").write_text("\n".join([*(r["message"] for r in checklist),
            *(w for c in plan["checks"] for w in c["warnings"])]) or "未发现需要同步的原生图表解读。","utf-8-sig")
    notify("保存项目")
    project.portable(doc,plan,out,media,brand)
    resolved["pages"]=resolved["themes"][plan["themes"][0]]
    atomic_json(out/"resolved-layout.json",resolved)
    atomic_json(out/"plan.json",plan)
    return resolved


def run(path,out,*,preview=False,compare=False,baseline=None,size_preset=None,no_browser=False,
        require_browser=True,build=None,themes=None,install_charts=False,pack=False):
    doc=project.load(path)
    if size_preset:
        doc["intent"]["size_preset"]=size_preset
    plan,media=project.to_plan(doc,path.parent,compare)
    if themes:
        plan["themes"]=themes
    if not preview and any(p["layout"] in CHARTS or p.get("evidence_kind")=="chart" for p in plan["pages"]):
        from _first_run import prepare_charts
        issue=prepare_charts(install_charts)
        if issue:
            plan["chart_warning"]=issue+" 本次保留可编辑的图形和文字，无内嵌工作簿。"
    cache=path.with_suffix(".preview.json")
    previous=None
    if not preview:
        if baseline and not baseline.is_file():
            raise ValueError("未找到指定预览快照")
        previous=snapshot(baseline or cache)
        if previous is None:
            nearby=snapshot(path.parent/"resolved-layout.json")
            if nearby and nearby.get("stage")=="fast_preview":
                previous=nearby
    with staged_output(out) as batch:
        result=render(batch.stage,plan,doc,media,preview=preview,compare=compare,
                      brand=plan.get("brand") or (None if doc["theme"].get("template") else {}),
                      template=doc["theme"].get("template"),previous=previous,build=build,
                      require_browser=require_browser,no_browser=no_browser)
        if pack:
            from _delivery_pack import pack as build_packages,pack_outputs
            audit=build_packages(path,batch.stage)
    warnings=list(dict.fromkeys(w for check in plan["checks"] for w in check["warnings"]))
    if preview:
        try:
            atomic_json(cache,result)
        except OSError:
            warnings.append("原项目目录不可写，导出时请用 --baseline 指向预览的 resolved-layout.json")
    root=batch.path
    viewer=str(root/("compare.html" if compare else "index.html"))
    outputs=dict(html=viewer,deck=str(root/"deck.json"),plan=str(root/"plan.json"),
                 resolved_layout=str(root/"resolved-layout.json"))
    if compare:
        outputs["themes"]={key:dict(html=str(root/key/"index.html")) for key in plan["themes"]}
    if not preview:
        outputs["review"]=str(root/"审稿记录.txt")
        if compare:
            for key in plan["themes"]:
                outputs["themes"][key]["pptx"]=str(root/key/"slides.pptx")
        else:
            outputs["pptx"]=str(root/"slides.pptx")
    if pack:
        outputs.update(pack_outputs(root,audit))
        if compare:
            for key in plan["themes"]:
                outputs["themes"][key]["share_zip"]=outputs["share_zips"][key]
    return dict(ok=True,privacy_audit=audit if pack else None,stage=result["stage"],out_dir=str(root),pages=len(doc["pages"]),viewer=viewer,
                build=build_info(),outputs=outputs,copy_policy=plan["copy_policy"],
                delivery_mode=plan["delivery_mode"],size_preset=plan["size_preset"],
                native_charts=sum(c.get("native_charts",0) for c in plan["checks"]),
                verified_values=sum(c.get("verified_values",0) for c in plan["checks"]),
                verification_layers=result["verification_layers"],request_warnings=plan["request_warnings"],
                checks=plan["checks"],diff=result["diff"],warnings=warnings,
                content_conservation=result["content_conservation"],edit_sync_checklist=result["edit_sync_checklist"])
