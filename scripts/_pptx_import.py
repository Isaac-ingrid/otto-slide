"""Turn bounded Office extraction results into an editable project, without Office or Pillow."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile
from xml.etree.ElementTree import ParseError

import _deck_project as dp
from extract_pptx_lite import extract_pptx_package

CACHE_NOTICE = "仅恢复分类与数值缓存，未恢复原 Excel 工作簿与公式"


def _images(package, records, tmp, assets):
    for record in records:
        sha = record["content_sha256"]
        if record["ext"] not in ("jpg", "png") or record["bytes"] > 20_000_000:
            continue
        path = tmp / sha
        path.write_bytes(package.read(record["part"]))
        if dp.sha(path) != sha:
            raise ValueError("导入期间源图片发生变化")
        try:
            info = dp.personal.probe_image(path)
        except (ValueError, OSError, SyntaxError):
            continue
        name = "media/pptx-import/" + sha + info["ext"]
        assets["images"]["img-"+sha] = dict(path=name, sha256=sha)


def _table_parts(rows, kind, pid, assets, review):
    """Keep every record, including wide table bands. Never invent chart formulas."""
    width = max(map(len, rows), default=0)
    if len(rows)<2 or width<2 or any(len(row)!=width for row in rows):
        raise ValueError("表格行列不规则")
    parts = list(dp.brief.table_pages(rows, dp.brief.DENSITIES["标准"]))
    if len(parts)>1:
        review.append("长表已拆为多页，横向拆分时重复首列")
    for group, limits, columns in parts:
        ref = f"data-{pid}-{len(assets['datasets'])+1}"
        assets["datasets"][ref] = dict(rows=group, source_kind=kind)
        yield dict(layout="table", dataset_ref=ref, hints=dict(limits=limits, columns=columns))


def _convert(slide, assets, filename, master):
    n = slide["slide_number"]
    pid = f"p-{n:04}"
    manifest = slide["conservation_manifest"]
    manifest["page_id"] = pid
    review, lost = manifest["needs_review"], manifest["not_recovered"]
    title = slide["title"] or f"原稿第 {n} 页"
    if not slide["title"]:
        review.append("原页无标题，使用原页码定位")
    if master:
        lost.append("slide_master")
    if slide["has_transition"]:
        lost.append("slide_transition")
    if slide["chart_tables"]:
        review.append(CACHE_NOTICE)
        lost.append("original_workbook_and_formulas")
    items = list(slide["texts"])
    notes = [slide["notes"]] if slide["notes"] else []
    blocks = []
    for key,kind in (("tables","pptx_table"),("chart_tables","pptx_chart_cache")):
        for rows in slide[key]:
            try:
                blocks.extend(_table_parts(rows,kind,pid,assets,review))
            except ValueError:
                notes.extend(" | ".join(row) for row in rows)
                review.append("无法直接排版的表格已逐行转入备注")
                manifest["converted"]["table_to_notes"] = True
    images = list(slide["images"])
    if slide["bg_image"]:
        images.append(slide["bg_image"])
        review.append("原背景图按独立图片处理，请复核构图")
    refs = []
    for image in images:
        ref = "img-"+image["content_sha256"]
        if ref not in assets["images"]:
            lost.append("unsupported_or_invalid_image:"+image["ext"])
        elif ref not in refs:
            refs.append(ref)
        else:
            review.append("同页重复图片只保留一份")
    manifest["preserved"].pop("images",None)
    if refs:
        manifest["preserved"]["images"] = len(refs)
    for i in range(0,len(refs),2):
        pair = refs[i:i+2]
        if len(pair)==1:
            blocks.append(dict(layout="photo",image_ref=pair[0]))
        else:
            blocks.append(dict(layout="photo_compare",image_refs=pair,captions=["图一","图二"]))
            review.append("双图按提取顺序并列，请确认图注与对应关系")
    if not blocks:
        blocks.append(dict(layout="rows" if len(items)>1 else "focus"))
    first = blocks[0]
    if first["layout"]=="table" and items:
        text = "　".join(items)
        if dp.brief.units(text)<=42:
            first["note"] = text
            review.append("表格页正文转为页内注解")
        else:
            notes.extend(items)
            review.append("表格页长正文转入演讲备注")
    elif items:
        cap = {"photo":3, "photo_compare":1}.get(first["layout"],4)
        if first["layout"]=="photo_compare" and len(items)==2:
            first["captions"] = items
        else:
            first["items"] = items[:cap]
            if len(items)>cap:
                notes.extend(items[cap:])
                review.append("超出版式容量的正文已按顺序转入演讲备注")
    first["notes"] = "\n".join(notes)
    if len(blocks)>1:
        review.append("原页包含多个内容区，已拆为连续页面")
    for i,block in enumerate(blocks):
        block.update(id=pid if i==0 else f"{pid}-{i+1}",headline=title,
                     source_refs=[f"{filename}#slide-{n}"])
    manifest["page_ids"] = [b["id"] for b in blocks]
    return blocks


def import_project(path, out):
    if path.resolve()==out.resolve():
        raise ValueError("项目不能覆盖原始 PPTX")
    out.parent.mkdir(parents=True,exist_ok=True)
    assets = dict(images={}, datasets={})
    with TemporaryDirectory(dir=out.parent) as tmp:
        try:
            extracted = extract_pptx_package(path)
            with ZipFile(path) as package:
                master = any(n.startswith("ppt/slideMasters/") for n in package.namelist())
                _images(package,extracted["unique_images"],Path(tmp),assets)
        except (BadZipFile, ParseError, KeyError) as exc:
            raise ValueError("无法读取 PPTX 结构，请检查源文件") from exc
        pages = []
        warnings = list(extracted["warnings"])
        for slide in extracted["slides"]:
            pages.extend(_convert(slide,assets,path.name,master))
            manifest = slide["conservation_manifest"]
            if manifest["not_recovered"]:
                warnings.append(f"原稿第 {slide['slide_number']} 页未恢复 " + "、".join(manifest["not_recovered"]))
            if slide["chart_tables"]:
                warnings.append(f"原稿第 {slide['slide_number']} 页{CACHE_NOTICE}")
        if not pages:
            raise ValueError("未提取到有效幻灯片")
        doc = dp.validate(dict(schema_version=dp.VERSION,project_id="import-"+dp.sha(path)[:20],
            title=pages[0]["headline"],intent=dict(copy_policy="strict",table_strategy="detail"),
            theme=dict(key="consult"),assets=assets,pages=pages,request_warnings=warnings,
            source_import=dict(kind="pptx",filename=path.name,slide_count=extracted["slide_count"],
                               conservation_manifest=extracted["conservation_manifest"])))
        for asset in assets["images"].values():
            target = dp.local_file(out.parent,asset["path"])
            target.parent.mkdir(exist_ok=True,parents=True)
            if not target.exists():
                with target.open("xb") as stream:
                    stream.write((Path(tmp)/asset["sha256"]).read_bytes())
            if dp.sha(target)!=asset["sha256"]:
                raise ValueError("项目中的同名图片内容冲突")
        dp.to_plan(doc,out.parent)
        dp.atomic_json(out,doc)
        return doc
