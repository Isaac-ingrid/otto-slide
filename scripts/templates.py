"""Create, preview, manage and exchange personal otto-slide designs."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
from zipfile import BadZipFile
from xml.etree.ElementTree import ParseError

from _asset_root import ASSETS
from _brief import NAMES, MOTIONS, TRANSITIONS, DENSITIES, route, paginate
import _personal as store
from _quick_profile import load_brand
from _output_run import staged_output
from _template_styles import describe, reference, theme_id


def configure(args):
    spec=dict(schema=store.VERSION,theme="consult",motion="轻量",density="标准")
    if args.base:
        spec.update(store.load(args.base))
    if args.reference:
        spec.update(reference(args.reference))
    if args.brand:
        store.attach_brand(spec,load_brand(args.brand))
    spec.setdefault("transition",spec["motion"])
    spec.update(describe(args.brief,spec))
    for key in ("theme",*store.ROLES):
        value=getattr(args,key)
        if value:
            if value=="auto" and key!="theme":
                spec.pop(key,None)
            else:
                spec[key]=theme_id(value)
    for key in ("motion","transition","density","accent","background","font","ink","photo"):
        if getattr(args,key):
            spec[key]=getattr(args,key)
    spec["name"]=args.name or spec.get("name","我的汇报")
    return store.validate(spec)


def candidates(spec):
    k=spec["theme"]
    order=[k]
    if spec.get("background"):
        from verify_contrast import contrast_ratio
        dark=contrast_ratio(spec["background"],"#FFFFFF")>4.5
    else:
        dark=k in ("deep-aurora","amber","titanium","cobalt","aurora-silk")
    if dark:
        order.extend(["titanium","deep-aurora","amber"])
    elif k in ("keynote","swiss","linen"):
        order.extend(["linen","consult","keynote"])
    else:
        order.extend(["keynote","linen","consult"])
    return [dict(spec,theme=t) for t in list(dict.fromkeys(order))[:3]]


def preview(spec,out,content):
    with staged_output(out) as run:
        plan = _preview(spec,run.stage,content)
    print(run.path/"compare.html")
    for i,check in enumerate(plan["checks"],1):
        print(i,NAMES[check["theme"]],*check["warnings"])
    return run.path


def _preview(spec,out,content):
    from quick_start import build,comparison,quick_browser
    designs=candidates(spec)
    if content:
        raw=content.read_text("utf-8-sig")
        images,media=store.images(raw,content.parent)
    else:
        raw=(ASSETS/"annual/review.md").read_text("utf8").split("## 门店和小程序")[0]
        raw+="\n## 门店陈列回到日常场景\n[陈列示意]\n新一季的餐具陈列以一张餐桌为中心。\n用同色系的碗碟和自然光呈现器物的质感。\n"
        images={"[陈列示意]":dict(file="bowls.png",ratio=2/3)}
        media={"bowls.png":ASSETS/"previews/bowls.png"}
    plan=route("",raw,motion=spec["motion"],transition=spec.get("transition",spec["motion"]),density=spec["density"],theme=spec["theme"])
    plan["auto_charts"]=True
    plan["pages"],plan["scaffold"]=paginate("",raw,plan,images)
    plan["themes"]=[s["theme"] for s in designs]
    plan["checks"]=[]
    with quick_browser() as browser:
        for i,variant in enumerate(designs,1):
            key=variant["theme"]
            check=build(out/key,key,deepcopy(plan),template=variant,media=media,browser=browser)
            plan["checks"].append(check)
            store.write(variant,out/f"{i}.json")
    comparison(out,plan)
    picker(out,designs,plan)
    (out/"plan.json").write_text(json.dumps(plan,ensure_ascii=False,indent=2),"utf8")
    return plan


def role_options(designs,pages):
    """Offer the layouts actually shown, merging duplicate directions."""
    present={store.ROLE.get(page["layout"]) for page in pages}
    options={}
    for role in ("cover","metric","chart","picture","table","process"):
        if role not in present:
            continue
        fields=("cover","closing") if role=="cover" else (role,)
        groups={}
        for i,spec in enumerate(designs):
            patch={field:store.role_theme(spec,field) for field in fields}
            ids=list(dict.fromkeys(patch.values()))
            option=groups.setdefault("|".join(ids),dict(patch=patch,labels=[],title=" / ".join(NAMES[k] for k in ids)))
            option["labels"].append(chr(65+i))
        options[role]=groups
    return options


def picker(out,designs,plan):
    import re
    target=out/"compare.html"
    body=target.read_text("utf8")
    controls=(ASSETS/"stage/template-picker.html").read_text("utf8")
    replacements={
        "/*roles*/{}": json.dumps(role_options(designs,plan["pages"]),ensure_ascii=False),
        "/*styles*/[]": json.dumps(designs,ensure_ascii=False).replace("<",r"\u003c"),
        "/*labels*/[]": json.dumps([NAMES[k] for k in plan["themes"]],ensure_ascii=False),
    }
    controls=re.sub(r"/\*(?:roles\*/\{\}|styles\*/\[\]|labels\*/\[\])", lambda m: replacements[m.group(0)], controls)
    body=body.replace("同稿对比","我的模板",2)
    body=body.rsplit("</script>",1)[0]+"</script>\n"+controls+"</body></html>"
    target.write_text(body,"utf8")


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    sub.add_parser("list",help="列出个人模板")
    for action in ("preview","save"):
        p=sub.add_parser(action)
        if action=="save":
            p.add_argument("name")
            p.add_argument("--replace",action="store_true")
        else:
            p.add_argument("--name")
            p.add_argument("--out-dir",type=Path,default=Path("template-preview"))
            p.add_argument("--content",type=Path,help="使用自己的大纲，省略时用四页示例")
        p.add_argument("--base",help="从已有模板名或 JSON 开始")
        p.add_argument("--reference",type=Path,help="PPTX、POTX 或参考图片")
        p.add_argument("--brand",type=Path)
        p.add_argument("--brief",default="")
        for key in ("theme",*store.ROLES,"background","accent","ink","font"):
            p.add_argument("--"+key)
        p.add_argument("--motion",choices=MOTIONS,help="页内动效")
        p.add_argument("--transition",choices=TRANSITIONS,help="页面转场")
        p.add_argument("--density",choices=DENSITIES)
        p.add_argument("--photo",choices=store.OPTIONS["photo"])
    p=sub.add_parser("import")
    p.add_argument("file",type=Path)
    p.add_argument("--name")
    p.add_argument("--replace",action="store_true")
    for action in ("show","export","rename","delete"):
        p=sub.add_parser(action)
        p.add_argument("name")
        if action=="export":
            p.add_argument("file",type=Path)
            p.add_argument("--anonymous",action="store_true")
        if action=="rename":
            p.add_argument("new_name")
    args=parser.parse_args(argv)
    op=args.command
    if op=="list":
        for path in sorted(store.location("x").parent.glob("*.json")):
            try:
                item=store.read_file(path)
                print(item["name"],NAMES[item["theme"]],"页内"+item["motion"],"转场"+item.get("transition",item["motion"]),item["density"])
            except (ValueError,OSError):
                print("无效模板",path.name,file=sys.stderr)
        return
    if op in ("save","preview"):
        spec=configure(args)
        if op=="preview":
            return preview(spec,args.out_dir,args.content)
        print(store.write(spec,replace=args.replace))
        return
    if op=="import":
        item=store.read_file(args.file)
        if args.name:
            item["name"]=args.name
        print(store.write(item,replace=args.replace))
        return
    path=store.location(args.name)
    item=store.load(args.name)
    if op=="show":
        if "logo_png" in item:
            item["logo_png"]="已内嵌"
        print(json.dumps(item,ensure_ascii=False,indent=2))
    if op=="delete":
        path.unlink()
    if op=="rename":
        item["name"]=args.new_name
        dest=store.location(args.new_name)
        same_fs_path=path.resolve()==dest.resolve()
        print(store.write(item,replace=same_fs_path))
        if not same_fs_path:
            path.unlink()
    if op=="export":
        if args.anonymous:
            item=store.unbranded(item)
            item["name"]="共享设计"
        print(store.write(item,args.file))


if __name__=="__main__":
    import _runtime_utils as ru
    ru.configure_utf8_stdio()
    try:
        main()
    except (OSError,ValueError,BadZipFile,ParseError) as error:
        sys.exit("模板操作失败 · "+str(error))
