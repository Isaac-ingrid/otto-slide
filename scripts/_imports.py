"""Offline intake for the local Studio. Never open Office or follow external links."""
import base64
import csv
import datetime as dt
import io
import os
from pathlib import Path
import posixpath
import re
import secrets
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile, BadZipFile
from _pptx_parts import safe_zip_check, safe_zip_read


def package(raw):
    archive = ZipFile(io.BytesIO(raw))
    try:
        safe_zip_check(archive, max_entries=5000, max_total_bytes=100_000_000)
    except Exception:
        archive.close()
        raise
    return archive


def _zread(archive, name, total_state, limit=30_000_000):
    return safe_zip_read(archive, name, part_limit=limit, total_state=total_state, total_limit=100_000_000)


def table(rows):
    buf=io.StringIO()
    csv.writer(buf,delimiter="\t",lineterminator="\n").writerows(rows)
    return buf.getvalue().rstrip("\n")


def clean(text):
    return re.sub(r"[\t\r\n]+"," ",text).strip()


def docx(raw, add, warn, progress=None):
    from defusedxml.ElementTree import fromstring
    total_state=[0]
    with package(raw) as archive:
        names=set(archive.namelist())
        if "word/document.xml" not in names:
            raise ValueError("Word 文档缺少正文内容。")
        body=fromstring(_zread(archive,"word/document.xml",total_state)).find("{*}body")
        if body is None:
            raise ValueError("Word 文档缺少正文结构。")
        links={}
        if "word/_rels/document.xml.rels" in names:
            for r in fromstring(_zread(archive,"word/_rels/document.xml.rels",total_state)).findall(".//{*}Relationship"):
                target=r.get("Target") or ""
                if r.get("TargetMode")!="External" and r.get("Type","").endswith("/image") and target:
                    resolved=(posixpath.normpath(target.lstrip("/")) if target.startswith("/")
                              else posixpath.normpath(posixpath.join("word",target)))
                    links[r.get("Id")]=resolved
        def text(el):
            return clean("".join(n.text or "" for n in el.findall(".//{*}t")))
        def attr(el,name):
            return next((v for k,v in el.attrib.items() if k.endswith("}"+name)),"")
        def pic(el):
            for blip in el.findall(".//{*}blip"):
                link=links.get(attr(blip,"embed"))
                if link and link in names:
                    yield from add(_zread(archive,link,total_state),False,optional=True)
                else:
                    warn("有外链或不可读取的图片，未访问外部地址。")
        lines=[]
        for idx,el in enumerate(body):
            if progress and idx%40==0:
                progress("解析 Word 内容")
            if el.tag.endswith("}p"):
                s=text(el)
                style=el.find("./{*}pPr/{*}pStyle")
                kind=attr(style,"val").lower() if style is not None else ""
                if s and (kind in ("title","标题") or re.fullmatch(r"(?:heading|标题)\s*\d+",kind)
                          or el.find("./{*}pPr/{*}outlineLvl") is not None):
                    lines.append("## "+s)
                    s=""
                lines.extend(pic(el))
                if s:
                    lines.append(s)
            elif el.tag.endswith("}tbl"):
                rows=[]
                for tr in el.findall("{*}tr"):
                    row=[]
                    for tc in tr.findall("{*}tc"):
                        span=tc.find("./{*}tcPr/{*}gridSpan")
                        try:
                            count=int(attr(span,"val")) if span is not None else 1
                        except ValueError:
                            count=1
                        if not 1<=count<=24:
                            raise ValueError("表格超过 24 列。")
                        row.extend([text(tc)]+[""]*(count-1))
                    if len(row)>24:
                        raise ValueError("表格超过 24 列。")
                    rows.append(row)
                if rows:
                    width=max(map(len,rows))
                    if width>24:
                        raise ValueError("表格超过 24 列。")
                    lines.append(table([r+[""]*(width-len(r)) for r in rows]))
                lines.extend(pic(el))
        if body.find(".//{*}chart") is not None:
            warn("Word 内嵌图表未导入，请一并拖入原始表格。")
        return lines


def cell_text(value,fmt):
    if isinstance(value,dt.datetime):
        return value.isoformat(" ") if value.time()!=dt.time() else value.date().isoformat()
    if value is None:
        return ""
    if isinstance(value,(int,float)) and not isinstance(value,bool):
        if "%" in fmt and not '"%"' in fmt:
            from decimal import Decimal
            return format((Decimal(str(value))*100).normalize(),"f")+"%"
        if re.fullmatch("0{2,}",fmt) and isinstance(value,int):
            return str(value).zfill(len(fmt))
        return str(value)
    return clean(str(value))


def excel(raw,add,warn,progress=None):
    from openpyxl import load_workbook
    from defusedxml.ElementTree import fromstring, iterparse
    total_state=[0]
    with package(raw) as archive:
        names=set(archive.namelist())
        visible_parts=[]
        if "xl/workbook.xml" in names and "xl/_rels/workbook.xml.rels" in names:
            rels={}
            for r in fromstring(_zread(archive,"xl/_rels/workbook.xml.rels",total_state)).findall(".//{*}Relationship"):
                target=r.get("Target") or ""
                if target:
                    rels[r.get("Id")]=(posixpath.normpath(target.lstrip("/")) if target.startswith("/")
                                       else posixpath.normpath(posixpath.join("xl",target)))
            wb_root=fromstring(_zread(archive,"xl/workbook.xml",total_state))
            for sh in wb_root.findall(".//{*}sheet"):
                if sh.get("state","visible")!="visible":
                    continue
                rid=next((v for k,v in sh.attrib.items() if k.endswith("}id")),"")
                part=rels.get(rid)
                if part and part in names:
                    visible_parts.append(part)
        else:
            visible_parts=[n for n in sorted(names) if re.fullmatch(r"xl/worksheets/sheet\d+\.xml",n)]
        for name in visible_parts:
            if progress:
                progress("校验表格公式")
            xml_bytes=_zread(archive,name,total_state)
            for _,el in iterparse(io.BytesIO(xml_bytes)):
                if el.tag.endswith("}c") and el.find("{*}f") is not None:
                    cached=el.find("{*}v")
                    # Empty-string formulas serialize as <c t="str"><f>...</f><v/></c> (cached.text is None).
                    if cached is None or (cached.text is None and el.get("t")!="str"):
                        raise ValueError(f"单元格 {el.get('r')} 缺少公式结果，请在 Excel 中重算并保存。")
                if el.tag.endswith("}row"):
                    el.clear()
    book=load_workbook(io.BytesIO(raw),read_only=True,data_only=True,keep_links=False)
    lines=[]
    try:
        for sheet in book.worksheets:
            if progress:
                progress(f"读取工作表 {sheet.title}")
            if sheet.sheet_state!="visible":
                warn("已跳过隐藏的工作表。")
                continue
            if (sheet.max_row or 0)>6000 or (sheet.max_column or 0)>500:
                raise ValueError(f"工作表「{sheet.title}」范围过大，请先移除空白格式或拆表。")
            group=[]
            label=sheet.title
            def flush():
                if not group:
                    if label!=sheet.title:
                        lines.append(label)
                    return
                left=min(next(i for i,v in enumerate(row) if v) for row in group)
                width=max(map(len,group))
                if width-left>24:
                    raise ValueError(f"工作表「{sheet.title}」超过 24 列，请拆分。")
                rows=[r[left:]+[""]*(width-len(r)) for r in group]
                lines.append("## "+label)
                if width-left==1:
                    lines.extend(r[0] for r in rows)
                else:
                    lines.append(table(rows))
                group.clear()
            for index,cells in enumerate(sheet.iter_rows()):
                if index>6000:
                    raise ValueError("工作表超过 6000 行。")
                row=[cell_text(c.value,c.number_format or "") for c in cells]
                while row and not row[-1]:
                    row.pop()
                if not row:
                    flush()
                    label=sheet.title
                elif not group and len(row)==1 and (sheet.max_column or 1)>1 and label==sheet.title:
                    label=row[0]
                else:
                    group.append(row)
            flush()
    finally:
        book.close()
    return lines


_OCR = r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$m=([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {$_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation§1'})[0]
function Get-AsyncResult($operation,$type) {
 $task=$m.MakeGenericMethod($type).Invoke($null,@($operation))
 $task.GetAwaiter().GetResult()
}
$file=Get-AsyncResult ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:OTTO_IMAGE)) ([Windows.Storage.StorageFile])
$stream=Get-AsyncResult ($file.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType])
$decoder=Get-AsyncResult ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap=Get-AsyncResult ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
$result=Get-AsyncResult ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
foreach($line in $result.Lines){$line.Text}
""".replace("§",chr(96))


def ocr(pic):
    if os.name!="nt":
        return []
    with TemporaryDirectory() as temp:
        target=Path(temp)/"page.png"
        pic.convert("RGB").save(target)
        exe=Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
        try:
            result=subprocess.run([str(exe),"-NoProfile","-NonInteractive","-Command",_OCR],
                creationflags=subprocess.CREATE_NO_WINDOW,env=dict(os.environ,OTTO_IMAGE=str(target)),
                capture_output=True,timeout=20)
        except (OSError,subprocess.TimeoutExpired):
            return []
    if result.returncode:
        return []
    return [re.sub(r"(?<=[\u3400-\u9fff]) +| +(?=[\u3400-\u9fff，。；：])","",line.strip())
            for line in result.stdout.decode("utf8","replace").splitlines() if line.strip()]


def pdf_pages(raw,add,warn,progress=None):
    import pypdfium2 as pdf
    lines=[]
    try:
        doc=pdf.PdfDocument(raw)
    except pdf.PdfiumError as exc:
        raise ValueError("无法打开 PDF，请确认文件完整且没有密码。") from exc
    try:
        if len(doc)>60:
            raise ValueError("PDF 超过 60 页，请先拆分。")
        for number in range(len(doc)):
            if progress:
                progress(f"解析 PDF 第 {number+1}/{len(doc)} 页")
            page=doc[number]
            try:
                textpage=page.get_textpage()
                try:
                    text=textpage.get_text_bounded()
                finally:
                    textpage.close()
                lines.append(f"## 第 {number+1} 页")
                if not text.strip() or text.count("\ufffd")>len(text)*.05:
                    page_dim=max(page.get_size())
                    if page_dim<=0:
                        warn(f"PDF 第 {number+1} 页尺寸异常，已跳过。")
                        lines.pop()
                        continue
                    bitmap=page.render(scale=1800/page_dim)
                    try:
                        pil_img=bitmap.to_pil().copy()
                    finally:
                        bitmap.close()
                    scanned=add(pil_img,True)
                    if scanned and scanned[0].startswith("## "):
                        lines.pop()
                    lines.extend(scanned)
                else:
                    paragraphs=[]
                    for line in text.splitlines():
                        line=line.strip()
                        if not line:
                            continue
                        if paragraphs and len(paragraphs[-1])>23 and not paragraphs[-1].endswith(("。","！","？","：","；")):
                            paragraphs[-1]+=line
                        else:
                            paragraphs.append(line)
                    if paragraphs and len(paragraphs)>1 and len(paragraphs[0])<=32:
                        lines[-1]="## "+re.sub(r"\s+\d{1,3}\s*/\s*\d{1,3}$","",paragraphs.pop(0))
                    for obj in page.get_objects(filter=[pdf.raw.FPDF_PAGEOBJ_IMAGE]):
                        w,h=obj.get_px_size()
                        if w*h<50000:
                            continue
                        if w*h>32000000:
                            warn("PDF 中有大幅图像超过 3200 万像素，未导入。")
                            continue
                        bitmap=obj.get_bitmap()
                        try:
                            pil_img=bitmap.to_pil().copy()
                        finally:
                            bitmap.close()
                        lines.extend(add(pil_img,False,optional=True))
                    lines.extend(paragraphs)
            finally:
                page.close()
    finally:
        doc.close()
    return lines


def presentation(raw,name,add,warn,manifest,progress=None):
    from extract_pptx_lite import extract_pptx_package
    with package(raw):
        pass
    lines=[]
    with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        root=Path(tmp)
        src=root/"source.pptx"
        src.write_bytes(raw)
        deck=extract_pptx_package(src,out_dir=root/"media",max_total_bytes=100_000_000)
        for s in deck["slides"]:
            if progress:
                progress(f"解析 PPTX 第 {s['slide_number']}/{deck['slide_count']} 页")
            entry=dict(s["conservation_manifest"],file=name,notes=s["notes"])
            manifest.append(entry)
            lines.append("## "+(clean(s["title"]) or f"第 {s['slide_number']} 页"))
            lines.extend(clean(t) for t in s["texts"] if t.strip())
            for rows in (*s["tables"],*s["chart_tables"]):
                if len(rows)>1 and 2<=len(rows[0])<=24 and all(len(r)==len(rows[0]) for r in rows):
                    lines.extend(["## "+(clean(s["title"]) or "明细"),table(rows)])
                else:
                    lines.extend("　".join(r) for r in rows)
                    entry["needs_review"].append("特殊表格转成逐行文字")
            imported_imgs=0
            for image in s["images"]:
                if image["ext"].lower() not in ("png","jpg","jpeg","webp"):
                    entry["not_recovered"].append("unsupported_image")
                    continue
                added=add(Path(image["path"]).read_bytes(),False,optional=True)
                if added:
                    lines.extend(added)
                    imported_imgs+=1
                else:
                    entry["not_recovered"].append("skipped_extreme_or_corrupt_image")
            if s["images"]:
                entry["needs_review"].append("图片按工作台规则压缩排版，请保留原稿中的原图")
            if s["bg_image"]:
                entry["needs_review"].append("背景图仅在原稿保留")
            if "images" in entry["preserved"]:
                entry["converted"]["imported_images"]=imported_imgs
                del entry["preserved"]["images"]
            if s["notes"]:
                entry["needs_review"].append("备注保存在资产清单中，请按新页序复核")
    warn(f"{name} 共 {len(deck['slides'])} 页资产清单，请先复核旧稿资产。")
    return lines


def import_files(files,progress=None):
    manifest=[]
    if not 1<=len(files)<=20:
        raise ValueError("每次请拖入 1 至 20 个文件。")
    warnings=[]
    pictures={}
    content=[]
    size=0
    def warn(message):
        if message not in warnings:
            warnings.append(message)
    def add(source,scan,*,optional=False):
        from PIL import Image,ImageOps
        nonlocal size
        if len(pictures)>=48:
            if optional:
                warn("图片超过 48 张，后续内嵌图已跳过。")
                return []
            raise ValueError("图片超过 48 张，请分批导入。")
        try:
            pic=Image.open(io.BytesIO(source),formats=["JPEG","PNG","WEBP"]) if isinstance(source,bytes) else source
            if pic.width<=0 or pic.height<=0 or pic.width*pic.height>32000000 or not .08<=pic.width/pic.height<=12:
                raise ValueError("图片尺寸过大或比例过长。")
            pic=ImageOps.exif_transpose(pic)
        except (OSError,ValueError,Image.DecompressionBombError) as exc:
            if optional:
                warn("文档中有装饰性细长图、超大图或无法读取的内嵌图，已自动跳过。")
                return []
            raise ValueError("图片尺寸过大、比例过长或无法读取。") from exc
        pic.thumbnail((2000,2000))
        out=io.BytesIO()
        if "A" in pic.getbands() or "transparency" in pic.info:
            pic.convert("RGBA").save(out,"PNG")
            fmt="png"
        else:
            pic.convert("RGB").save(out,"JPEG",quality=94,subsampling=0)
            fmt="jpeg"
        marker="【插图 "+secrets.token_hex(5)+"】"
        url="data:image/"+fmt+";base64,"+base64.b64encode(out.getvalue()).decode()
        size+=len(url)
        if size>31000000:
            raise ValueError("导入的图片总量过大，请分批处理。")
        pictures[marker]=url
        if scan and progress:
            progress("本机 OCR 识别中")
        words=ocr(pic) if scan else []
        if words and sum(map(len,words))>=10:
            warn("含本机 OCR 识别文字，请对照原图复核数字和专有名词。")
            if max(pic.size)>1200:
                if progress:
                    progress("本机 OCR 复核中")
                alt=pic.copy()
                alt.thumbnail((1050,1050),Image.Resampling.BICUBIC)
                second=ocr(alt)
                if second and second!=words:
                    warn("两次 OCR 存在差异，请以原图为准。")
                    if len(second)==len(words) and all(len(b)>=len(a)*.85 for a,b in zip(words,second)):
                        words=second
            result=[marker]
            if len(words)>1 and len(words[0])<=24 and not re.search(r"[。！？]$",words[0]):
                result.insert(0,"## "+words.pop(0))
            for line in words:
                if result[-1]!=marker and len(result[-1])+len(line)<38 and result[-1].endswith(("。","！","？")):
                    result[-1]+=line
                else:
                    result.append(line)
            return result
        if scan:
            warn("未识别到足够文字的页面按原图排版。")
        return [marker]

    # In mixed batches put the narrative first, then its evidence, then standalone photographs.
    order={".pptx":0,".docx":0,".pdf":1,".xlsx":2,".csv":2,".tsv":2,".txt":0,".md":0}
    files=sorted(files,key=lambda f:order.get(Path(f["name"]).suffix.lower(),3))
    closing=[]
    for index,file in enumerate(files,1):
        if progress:
            progress(f"导入文件 {index}/{len(files)}")
        name=Path(file["name"]).name
        ext=Path(name).suffix.lower()
        title=clean(Path(name).stem) or "材料"
        try:
            raw=base64.b64decode(file["data"],validate=True)
            if ext==".pptx":
                lines=presentation(raw,name,add,warn,manifest,progress=progress)
            elif ext in (".docx",".xlsx",".pdf"):
                lines={".docx":docx,".xlsx":excel,".pdf":pdf_pages}[ext](raw,add,warn,progress=progress)
            elif ext in (".png",".jpeg",".jpg",".webp"):
                lines=add(raw,True)
                if not lines[0].startswith("## "):
                    lines.insert(0,"## "+title)
            elif ext in (".txt",".md",".csv",".tsv"):
                try:
                    text=raw.decode("utf-8-sig")
                except UnicodeDecodeError:
                    text=raw.decode("gb18030")
                lines=[table([[clean(c) for c in row] for row in csv.reader(io.StringIO(text))])] if ext==".csv" else text.splitlines()
            else:
                raise ValueError("请使用 PPTX、DOCX、XLSX、PDF、图片或纯文本。旧版 DOC/XLS 请先另存为新格式。")
        except ImportError as exc:
            package_name = (exc.name or "").split(".")[0]
            raise ValueError(f"{name} · 导入 {ext} 缺少组件 {package_name}，请运行 doctor.py 核对依赖或先粘贴正文。") from exc
        except (BadZipFile,KeyError,OSError,ValueError,RuntimeError) as exc:
            raise ValueError(f"{name} · {exc}") from exc
        if not any(line.strip() and not line.startswith("## ") for line in lines):
            raise ValueError(f"{name} 未读取到正文。")
        if len(files)==1 and ext in (".txt",".md"):
            content=lines
            continue
        if lines[0].startswith("# "):
            title=lines.pop(0)[2:]
        if ext==".docx" and lines and lines[0].startswith("## ") and len(lines)>1:
            title=lines.pop(0)[3:]
        if not lines:
            raise ValueError(f"{name} 未读取到正文。")
        if not content:
            if len(files)>1 and all(Path(f["name"]).suffix.lower() in (".jpg",".jpeg",".webp",".png") for f in files):
                title="影像选集"
            if len(files)>1 and all(Path(f["name"]).suffix.lower()==".xlsx" for f in files):
                title="数据对比"
            content.append("# "+title)
            if len(files)>1 and ext==".docx":
                last=max((i for i,line in enumerate(lines) if line.startswith("## ")),default=-1)
                if last>0 and re.match("## (下一|后续|行动|未来|结语|总结)",lines[last]):
                    closing,lines=lines[last:],lines[:last]
        elif not lines[0].startswith("## "):
            content.append("## "+title)
        if ext==".xlsx":
            lines=["## "+clean(Path(name).stem) if re.fullmatch("## Sheet[0-9]+",line,re.I) else line for line in lines]
        content.extend(lines)
    content.extend(closing)
    return dict(content="\n".join(content),images=pictures,warnings=warnings,conservation_manifest=manifest)
