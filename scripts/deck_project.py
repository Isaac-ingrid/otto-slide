"""Validate, author, preview and export an otto-slide 1.0 project."""
import argparse
import json
from pathlib import Path
import sys

import _deck_project as project
import _runtime_utils as ru


def main(argv=None):
    ru.configure_utf8_stdio()
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="command",required=True)
    for name in ("validate","from-markdown","from-pptx","pack","patch","preview","export","action","diff","apply-proofread"):
        sub=commands.add_parser(name)
        sub.add_argument("file",type=Path)
        sub.add_argument("--json",action="store_true")
        if name in ("from-markdown","from-pptx"):
            sub.add_argument("--out",type=Path,required=True)
        if name=="from-markdown":
            sub.add_argument("--existing",type=Path)
            sub.add_argument("--brief",default="")
            sub.add_argument("--copy-policy",choices=("strict","condense","editorial"),default="strict")
        if name=="diff":
            sub.add_argument("new",type=Path)
        if name=="apply-proofread":
            sub.add_argument("--patch",type=Path,required=True)
        if name=="action":
            from _project_edits import ACTIONS
            sub.add_argument("operation",nargs="?",choices=ACTIONS)
            sub.add_argument("--action",choices=ACTIONS)
            sub.add_argument("--page",required=True)
            sub.add_argument("--image",type=Path)
            sub.add_argument("--ref")
            sub.add_argument("--metric")
            sub.add_argument("--kind")
            sub.add_argument("--at",type=int)
        if name=="patch":
            sub.add_argument("--page",required=True)
            sub.add_argument("--patch-file",type=Path,required=True)
        if name in ("preview","export"):
            sub.add_argument("--out-dir",type=Path,required=True)
            sub.add_argument("--compare",action="store_true")
        if name=="pack":
            sub.add_argument("--from-dir",type=Path,required=True)
            sub.add_argument("--out-dir",type=Path)
        if name=="export":
            sub.add_argument("--pack",action="store_true",help="同时生成客户分享包和内部工程包")
            sub.add_argument("--no-browser",action="store_true",help="仅做静态检查，跳过浏览器校准")
            sub.add_argument("--size-preset",choices=["light","standard","creative"])
            sub.add_argument("--baseline",type=Path,help="指定预览的 resolved-layout.json")
    args=parser.parse_args(argv)
    try:
        if args.command=="pack":
            from _delivery_pack import pack,pack_outputs
            folder=(args.out_dir or args.from_dir).resolve()
            audit=pack(args.file,args.from_dir,folder)
            result=dict(ok=True,privacy_audit=audit,outputs=pack_outputs(folder,audit))
        elif args.command=="diff":
            result=dict(ok=True,**project.diff_projects(project.load(args.file),project.load(args.new)))
        elif args.command in ("action","apply-proofread"):
            old=project.load(args.file)
            if args.command=="action":
                op=args.action or args.operation
                options={k:getattr(args,k) for k in ("ref","metric","kind","at") if getattr(args,k) is not None}
                if op=="replace-image":
                    project.can_replace_image(old,args.page,options.get("ref"))
                    options["asset"]=project.replacement_asset(args.file.parent,args.image)
                doc=project.edit_project(old,op,args.page,**options)
            else:
                doc=project.apply_proofread(old,json.loads(args.patch.read_text("utf-8-sig")))
            result=dict(ok=True,path=str(args.file),diff=project.commit_edit(args.file,old,doc))
        elif args.command=="patch":
            patch=json.loads(args.patch_file.read_text("utf-8-sig"))
            page=project.patch_page(args.file,args.page,patch)
            result=dict(ok=True,page_id=page["id"],content_digest=page["content_digest"])
        elif args.command in ("preview","export"):
            from _project_render import run
            result=run(args.file,args.out_dir,preview=args.command=="preview",compare=args.compare,
                       baseline=getattr(args,"baseline",None),no_browser=getattr(args,"no_browser",False),
                       size_preset=getattr(args,"size_preset",None),pack=getattr(args,"pack",False))
        else:
            if args.command=="validate":
                doc=project.load(args.file)
                project.to_plan(doc,args.file.parent)
            elif args.command=="from-pptx":
                doc=project.from_pptx(args.file,args.out)
            else:
                doc=project.from_markdown(args.file,args.out,args.brief,args.existing,args.copy_policy)
            result=dict(ok=True,project_id=doc["project_id"],copy_policy=doc["intent"]["copy_policy"],
                        request_warnings=doc.get("request_warnings",[]),pages=len(doc["pages"]),
                        path=str(getattr(args,"out",args.file)))
            if args.command=="from-pptx":
                result.update(conservation_manifest=doc["source_import"]["conservation_manifest"],
                              warnings=doc["request_warnings"])
    except (ValueError,OSError,RuntimeError,ImportError) as err:
        result=dict(ok=False,error=str(err),field=getattr(err,"field",None),page_id=getattr(err,"page_id",None))
        if hasattr(err,"content_conservation"):
            result["content_conservation"]=err.content_conservation
        if hasattr(err,"locked_conflicts"):
            result["locked_conflicts"]=err.locked_conflicts
    if args.json:
        print(json.dumps(result,ensure_ascii=False,indent=2))
    elif not result["ok"]:
        print(result["error"],file=sys.stderr)
    else:
        print(result.get("viewer") or result.get("path") or result.get("page_id") or json.dumps(result,ensure_ascii=False))
        for warning in result.get("warnings",[]):
            print(warning)
    return 0 if result["ok"] else 1


if __name__=="__main__":
    raise SystemExit(main())

