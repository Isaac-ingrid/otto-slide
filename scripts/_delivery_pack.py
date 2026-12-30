"""Allowlisted project and customer deliveries for otto-slide exports."""
from html.parser import HTMLParser
from io import BytesIO
import json
from pathlib import Path, PurePosixPath
import posixpath
import re
from tempfile import TemporaryDirectory
from urllib.parse import unquote, urlsplit
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED

import _deck_project as dp
from _pptx_parts import BoundedOpcReader

MEDIA = {".png",".jpg",".jpeg",".gif",".webp",".svg",".woff",".woff2"}
PROJECT = ("deck.json","plan.json","resolved-layout.json","审稿记录.txt")
PRIVATE = re.compile(r"data-(?:notes|field-[\w-]+|project-id|page-id|proof-[\w-]+)|contenteditable", re.I)
ATTR = re.compile(r"""\s+([^\s=/>]+)(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+))?""")
CSS_URL = re.compile(r"""url\(\s*["']?([^"')]+?)["']?\s*\)""",re.I)
VOID = set("area base br col embed hr img input link meta param source track wbr".split())


def _public_script(code):
    # Keep playback, navigation and progress. The shipped editor also installs
    # keyboard handlers, so removing its toolbar alone would break initialization.
    code = re.sub(r"function collectEditableNodes\(.*?(?=function fitPresenterThumbs\()",
                  "function toggleEditMode(){return false}\n      ",code,flags=re.S)
    code = re.sub(r"(?m)^ *const (?:editOpenBtn|proof\w+|EDITABLE_SEL|presNotesEl|notesBtn) = .*\n"
                  r"|^ *if \((?:editOpenBtn|proof\w+|presNotesEl|notesBtn)\) .*\n"
                  r"|^ *stage.addEventListener\('input'.*updateProofCount.*\n"
                  r"|^ *const rawNotes = .*\n","",code)
    code = re.sub(r"function syncNotesHud\(\).*?(?=function getStageCoords\()",
                  "function syncNotesHud(){} function toggleNotes(){}\n      ",code,flags=re.S)
    # Avoid dangling references in deckApi after removing the editor functions.
    code = re.sub(r"(?m)^ *(?:toggleNotes,|toggleEditMode, proofreadPatch,|isEditMode:|editCount:|exportEditedHtml:).*\n","",code)
    return (code
            .replace("if (editMode) syncActiveSlideEditables();","")
            .replace(", .deck-proofbar",""))


class PublicHTML(HTMLParser):
    """Preserve original SVG spelling, script source and character references."""
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.parts, self.hidden, self.media = [], [], set()
        self.context = None
        self.removed = False
        self.help = False

    def _resource(self, url):
        parsed = urlsplit(url.strip())
        if parsed.scheme=="data" or not parsed.path:
            return
        path = unquote(parsed.path).removeprefix("./")
        if (parsed.scheme or parsed.netloc or not path.startswith("media/") or
                any(p in ("",".","..") for p in path.split("/")) or "\\" in path or ":" in path
                or PurePosixPath(path).suffix.lower() not in MEDIA):
            raise ValueError("分享包仅支持 media/ 内的离线图片和字体")
        self.media.add(path)

    def handle_starttag(self,tag,attrs):
        values=dict(attrs)
        ident=values.get("id") or ""
        classes=(values.get("class") or "").split()
        if (self.hidden or (tag=="aside" and "notes" in classes)
                or ident in ("deck-notes-btn","deck-notes-hud","deck-edit-btn","presenter-notes")
                or ident.startswith("deck-proof") or "deck-proofbar" in classes):
            self.removed=True
            if tag not in VOID:
                self.hidden.append(tag)
            return
        if ident=="deck-help":
            self.help=True
        if tag in ("style","script"):
            self.context=tag
        for key,value in attrs:
            if value and (key in ("src","poster","xlink:href") or key=="href" and tag in ("link","image","use")):
                self._resource(value)
            if key=="style":
                for url in CSS_URL.findall(value or ""):
                    self._resource(url)
        raw=self.get_starttag_text()
        if any(PRIVATE.fullmatch(k) for k,_ in attrs):
            self.removed=True
            raw=ATTR.sub(lambda m:"" if PRIVATE.fullmatch(m[1]) else m[0],raw)
        self.parts.append(raw)

    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if tag not in VOID and self.hidden and self.hidden[-1]==tag:
            self.hidden.pop()

    def handle_endtag(self,tag):
        if self.hidden:
            if self.hidden[-1]==tag:
                self.hidden.pop()
            return
        if tag=="dialog":
            self.help=False
        if tag==self.context:
            self.context=None
        self.parts.append(f"</{tag}>")

    def handle_data(self,data):
        if self.hidden:
            return
        if self.context=="script":
            data=_public_script(data)
        elif self.context=="style":
            data=re.sub(r"(?m)^ *(?:body\.[\w-]+ )?\.deck-proofbar,.*$","",data)
            data=re.sub(r"(?m)^ *(?:[.#]deck-proof[\w.-]+|body\.edit-mode)[^{]*\{[^}]*\}","",data)
            for url in CSS_URL.findall(re.sub(r"/\*.*?\*/","",data,flags=re.S)):
                self._resource(url)
        elif self.help:
            data=data.replace("S 备注　","").replace("E 校对　","")
        self.parts.append(data)

    def handle_decl(self,decl):
        self.parts.append("<!"+decl+">")

    def handle_charref(self,name):
        if not self.hidden:
            self.parts.append("&#"+name+";")

    def handle_entityref(self,name):
        if not self.hidden:
            self.parts.append("&"+name+";")


def public_html(raw):
    parser=PublicHTML()
    parser.feed(raw)
    parser.close()
    if parser.hidden:
        raise ValueError("分享 HTML 中存在未闭合的备注或工具栏")
    return "".join(parser.parts),parser.media,parser.removed


# Only parts emitted by the public compiler. Media and workbooks must also
# be reachable from the presentation's internal OPC relationship graph.
PART = re.compile(r"(?:docProps/(?:core|app)\.xml|ppt/(?:presentation|presProps|viewProps|tableStyles)\.xml"
                  r"|ppt/(?:slides/slide|slideMasters/slideMaster|slideLayouts/slideLayout|notesSlides/notesSlide"
                  r"|notesMasters/notesMaster|theme/theme|charts/chart)\d+\.xml"
                  r"|ppt/media/[\w.-]+\.(?:png|jpe?g|gif|webp|svg)|ppt/embeddings/[\w.-]+\.xlsx)",re.I)
CORE = b'<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"/>'


def _public_pptx(path):
    output=BytesIO()
    with ZipFile(path) as src, ZipFile(output,"w",ZIP_DEFLATED) as dst:
        opc=BoundedOpcReader(src)
        pending=[""]
        seen=set()
        while pending:
            name=pending.pop()
            if name in seen:
                continue
            seen.add(name)
            if name:
                if name=="docProps/core.xml":
                    blob=CORE
                elif name.startswith("ppt/notesSlides/"):
                    notes=opc.read_xml(name)
                    for t in notes.iter():
                        if t.tag.endswith("}t"):
                            t.text=None
                    blob=ET.tostring(notes,encoding="utf-8",xml_declaration=True)
                else:
                    blob=opc.read_bytes(name,part_limit=opc.max_media_part_bytes)
                dst.writestr(name,blob)
            folder,base=posixpath.split(name)
            rel=posixpath.join(folder,"_rels",base+".rels")
            if rel not in opc.names:
                continue
            raw,links=opc.read_xml_bytes_and_tree(rel)
            count=len(links)
            for r in list(links):
                target=posixpath.normpath(posixpath.join(folder,r.get("Target",""))).lstrip("/")
                if r.get("TargetMode")=="External" or not PART.fullmatch(target):
                    links.remove(r)
                else:
                    pending.append(target)
            dst.writestr(rel,raw if count==len(links) else ET.tostring(links,encoding="utf-8",xml_declaration=True))
        types=opc.read_xml("[Content_Types].xml")
        for item in list(types):
            if "PartName" in item.attrib and item.get("PartName").lstrip("/") not in seen:
                types.remove(item)
        dst.writestr("[Content_Types].xml",ET.tostring(types,encoding="utf-8",xml_declaration=True))
    return output.getvalue()


def audit_share_zip(share_zip_path):
    with ZipFile(share_zip_path) as z:
        names=set(z.namelist())
        if z.testzip() or len(names)!=len(z.namelist()) or not {"index.html","slides.pptx"}<=names:
            raise ValueError("分享包损坏或缺少成品")
        html=z.read("index.html").decode("utf-8-sig")
        _,media,removed=public_html(html)
        if removed or re.search(r"data-(?:notes|field-before|proof-[\w-]+)\s*=",html,re.I):
            raise ValueError("分享 HTML 仍含备注或校对数据")
        if names!={"index.html","slides.pptx",*media}:
            raise ValueError("分享包包含未引用的文件或缺失媒体")
        with ZipFile(BytesIO(z.read("slides.pptx"))) as pptx:
            opc=BoundedOpcReader(pptx)
            if pptx.testzip() or not {"ppt/presentation.xml","[Content_Types].xml","_rels/.rels"}<=opc.names:
                raise ValueError("分享 PPTX 不完整")
            for name in opc.names:
                if name.startswith("ppt/notesSlides/") and name.endswith(".xml"):
                    if any(t.text for t in opc.read_xml(name).findall(".//{*}t")):
                        raise ValueError("分享 PPTX 含演讲备注")
                if name=="docProps/core.xml" and len(opc.read_xml(name)):
                    raise ValueError("分享 PPTX 含内部文档属性")
                if not (PART.fullmatch(name) or name=="[Content_Types].xml" or name.endswith(".rels")):
                    raise ValueError("分享 PPTX 包含非交付部件 "+name)
    return dict(ok=True,media_count=len(media),notes_removed=True,proof_removed=True)


def _share(folder,target):
    html,media,_=public_html(dp.local_file(folder,"index.html").read_text("utf-8-sig"))
    with ZipFile(target,"w",ZIP_DEFLATED) as z:
        z.writestr("index.html",html.encode())
        z.writestr("slides.pptx",_public_pptx(dp.local_file(folder,"slides.pptx")))
        for name in sorted(media):
            z.write(dp.local_file(folder,name),name)
    return audit_share_zip(target)


def _project(path,folder,target,themes):
    with ZipFile(target,"w",ZIP_DEFLATED) as z:
        for name in PROJECT:
            src=dp.local_file(folder,name)
            if src.is_file():
                z.write(src,name)
        if themes:
            z.write(dp.local_file(folder,"compare.html"),"compare.html")
        for prefix in themes or [""]:
            for name in ("index.html","slides.pptx"):
                rel=(PurePosixPath(prefix)/name).as_posix()
                z.write(dp.local_file(folder,rel),rel)
        used=set()
        for root,prefix in [(folder,""),*((folder/key,key) for key in themes),(path.parent,"")]:
            for item in sorted((root/"media").rglob("*")):
                name=(PurePosixPath(prefix)/item.relative_to(root)).as_posix()
                if item.is_file() and item.suffix.lower() in MEDIA and name not in used:
                    z.write(dp.local_file(root,item.relative_to(root)),name)
                    used.add(name)


def pack(path,folder,out=None):
    path,folder=Path(path),Path(folder).resolve()
    dest=Path(out or folder).resolve()
    doc=dp.load(path)
    exported=dp.load(dp.local_file(folder,"deck.json"))
    if doc["project_id"]!=exported["project_id"] or [p["content_digest"] for p in doc["pages"]]!=[
            p["content_digest"] for p in exported["pages"]]:
        raise ValueError("指定项目与导出内容不一致，请重新导出")
    dp.to_plan(exported,folder)
    themes=[]
    if not (folder/"index.html").is_file():
        plan=json.loads(dp.local_file(folder,"plan.json").read_bytes())
        themes=plan["themes"]
        if not themes or not all(k in dp.brief.NAMES for k in themes):
            raise ValueError("比较主题无效")
    dest.mkdir(parents=True,exist_ok=True)
    audits={}
    with TemporaryDirectory(dir=dest) as tmp:
        stage=Path(tmp)
        try:
            for key in themes or [""]:
                target=stage/key/"share.zip"
                target.parent.mkdir(exist_ok=True)
                audits[key]=_share(dp.local_file(folder,key),target)
            _project(path,folder,stage/"project.zip",themes)
        except (BadZipFile,KeyError) as exc:
            raise ValueError("无法读取导出包或项目部件") from exc
        for item in stage.rglob("*.zip"):
            dest_file=dp.local_file(dest,item.relative_to(stage))
            dest_file.parent.mkdir(parents=True,exist_ok=True)
            item.replace(dest_file)
    if themes:
        return dict(ok=True,themes=audits)
    return audits[""]


def pack_outputs(root,audit):
    outputs=dict(project_zip=str(root/"project.zip"))
    if "themes" in audit:
        outputs["share_zips"]={key:str(root/key/"share.zip") for key in audit["themes"]}
    else:
        outputs["share_zip"]=str(root/"share.zip")
    return outputs
