"""Portable Studio releases, opt-in version checks and local-only upgrade staging."""
from pathlib import Path
import hashlib
import json
import re
from tempfile import TemporaryDirectory
import time
from zlib import error as ZlibError
from zipfile import ZipFile, BadZipFile, ZIP_DEFLATED
from _pptx_parts import safe_zip_read

VERSION="0.7.0"
PRODUCT="OttoSlide"
BINARIES=("OttoSlide.exe","NOTICE.txt","使用说明.txt")
GUIDE="""Otto Slide  ·  Windows 64 位开源版
请先解压整个文件夹，双击 OttoSlide.exe。工作台会在默认浏览器打开，建议 Chrome 或 Edge。
第一次使用可点「试用样稿」。也可拖入 PPTX、deck.json、DOCX、XLSX、PDF、JPG、PNG、WebP、TXT、CSV、TSV 或 Markdown。
每批最多 20 个文件，合计 23 MB。默认直接生成。追加前请检查编辑区，另做一份可点「新建」。
预览区可以浏览每一页、切换设计，点「换个版式」预览另一种构图。满意后点「另存新版」，已有导出不变。
对外分享请优先发送「对外分享 share.zip」（已剥离演讲者备注与草稿元数据）；单独导出的 slides.pptx 与完整工程 project.zip 保留演讲者备注与源材料。
内容仅在本机处理。OCR 和自动提炼需要复核，尤其注意日期、金额和结论。公式请在 Excel 中重算并保存后导入。
项目存放在当前用户目录的 Otto Slide 下。在「历史」中恢复草稿或旧项目，退出前可下载 JSON 备份。
升级时可在「版本与反馈」选择可信来源的新版本 ZIP，确认来源后点「解压新版」或自行解压，不覆盖历史项目。也可直接解压升级。
程序没有 Windows 代码签名。更新包内的文件摘要仅用于发现损坏，不能验证发布者身份。
诊断和反馈由用户主动导出，未自动发送。请通过获取本软件的渠道联系发布者。
"""


def version_key(text):
    m=re.fullmatch(r"(\d{1,4})\.(\d{1,4})\.(\d{1,4})(?:-beta\.(\d{1,4}))?",text)
    if not m:
        raise ValueError("版本号格式错误。")
    return tuple(int(i) for i in m.groups()[:3])+(int(m[4]) if m[4] else 10000,)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def release_files(output):
    (output/"使用说明.txt").write_text(GUIDE,encoding="utf-8-sig")
    meta=dict(product=PRODUCT,version=VERSION,files={n:digest((output/n).read_bytes()) for n in BINARIES})
    (output/"release.json").write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding="utf8")
    return (*BINARIES,"release.json")


def package(output,target):
    files=release_files(output)
    with ZipFile(target,"w",ZIP_DEFLATED) as z:
        for n in files:
            z.write(output/n,"OttoSlide/"+n)


def inspect_update(raw, *, stage_root=None):
    from io import BytesIO
    try:
        with ZipFile(BytesIO(raw)) as z:
            names=z.namelist()
            if sorted(names)!=sorted('OttoSlide/'+n for n in (*BINARIES,'release.json')):
                raise ValueError("更新包结构异常。")
            total_state=[0]
            def read(n,limit):
                name="OttoSlide/"+n
                return safe_zip_read(z,name,part_limit=limit,total_state=total_state,total_limit=130_000_000)
            release_raw=read("release.json",8192)
            meta=json.loads(release_raw)
            if meta["product"]!=PRODUCT:
                raise ValueError("请选择 Otto Slide 的发布包。")
            version=meta["version"]
            newer=version_key(version)>version_key(VERSION)
            contents={}
            for n in BINARIES:
                contents[n]=read(n,120_000_000 if n.endswith(".exe") else 2_000_000)
                if digest(contents[n])!=meta["files"][n]:
                    raise ValueError("更新文件校验失败，请重新获取完整 ZIP。")
            result=dict(version=version,newer=newer,identical=version==VERSION)
            if stage_root is not None:
                if not newer:
                    raise ValueError("仅可解压高于当前版本的更新包。")
                target=stage_root/"versions"/version
                if not target.resolve().is_relative_to(stage_root.resolve()) or target.exists():
                    raise ValueError("新版目录已存在或不可用，请检查本机 versions 文件夹。")
                target.parent.mkdir(parents=True,exist_ok=True)
                with TemporaryDirectory(dir=target.parent,ignore_cleanup_errors=True) as tmp:
                    folder=Path(tmp)/PRODUCT
                    folder.mkdir()
                    for name,data in contents.items():
                        (folder/name).write_bytes(data)
                    (folder/"release.json").write_bytes(release_raw)
                    for attempt in range(6):
                        try:
                            folder.rename(target)
                            break
                        except PermissionError:
                            if attempt==5:
                                raise
                            time.sleep(.15*(attempt+1))
                result["folder"]=str(target)
            return result
    except (BadZipFile,KeyError,UnicodeError,TypeError,json.JSONDecodeError,RuntimeError,ZlibError,EOFError) as exc:
        raise ValueError("无法校验此文件，请使用含 release.json 的 Otto Slide 发布 ZIP。") from exc
