"""Local, browser-based editor for the Otto Slide quick workflow."""
from datetime import datetime
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Timer, Event
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile
import base64
from io import BytesIO
import re
import json
import mimetypes
import os
import secrets
import shutil
import time
import webbrowser

from _asset_root import ASSETS
from _brief import DENSITIES, MOTIONS, TRANSITIONS, NAMES, route, paginate
from _quick_profile import load_brand, profile_path
from quick_start import build, comparison, slide, design, quick_browser
from _brief import units
from _review import fit_photos
from _quick_profile import apply_brand
import _deck_project as dp
import _personal as personal
from _project_edits import TEXT as TEXT_LAYOUTS, NUMBER as NUMBER_RE, fields as proofread_fields
from _series import CHARTS
from _template_styles import BASES as TEMPLATE_BASES
from _project_render import render, snapshot
from _studio_projects import page_state, atomic_json, recent, read_project, project_file, identify, DRAFT, PROJECT
from _studio_release import VERSION, inspect_update


LAYOUT_LABELS = {
    "cover": "封面",
    "focus": "核心结论",
    "rows": "要点",
    "columns": "多栏",
    "split": "双栏",
    "paired": "并列",
    "metric": "指标",
    "ledger": "清单",
    "bars": "条形图",
    "overview": "总览",
    "trend": "趋势图",
    "comparison": "柱状图",
    "bridge": "瀑布图",
    "diverging": "双向图",
    "table": "表格",
    "photo": "配图",
    "photo_compare": "双图对照",
    "process": "流程",
    "prose": "正文",
    "timeline": "路线图",
    "before_after": "前后对比",
    "thesis_evidence": "论点证据",
    "causality": "因果链",
    "tradeoff": "权衡",
    "fragment": "定制版式",
}

THEME_GROUPS = {
    "swiss": "商务",
    "consult": "商务",
    "keynote": "商务",
    "blue": "商务",
    "linen": "商务",
    "finance": "商务",
    "ice-fog": "视觉",
    "mint-glass": "视觉",
    "deep-aurora": "视觉",
    "titanium": "视觉",
    "amber": "视觉",
    "cobalt": "视觉",
    "orchid": "视觉",
    "rose": "视觉",
    "aurora-silk": "视觉",
    "light-trails": "创意",
    "avant-collage": "创意",
    "sunset-story": "创意",
    "liquid-chrome": "创意",
}


def save_json(path, data):
    atomic_json(path, data)


THUMB_KINDS = ("cover", "chart", "table", "hero", "hero-chart")

DISPLAY_NAMES_ZH = {
    "mint-glass": ("薄荷玻璃", "Mint Glass"),
    "amber": ("琥珀沙丘", "Amber Beacon"),
    "cobalt": ("建筑钴蓝", "Cobalt Field"),
    "orchid": ("柔雾兰紫", "Orchid Spectrum"),
    "rose": ("暖瓷玫瑰", "Rose Copper"),
    "aurora-silk": ("极光丝绸", "Aurora Silk"),
}


def theme_thumb_file(theme_key, kind):
    """Strict allowlist lookup for pre-rendered local Studio theme thumbnails."""
    if theme_key not in NAMES or kind not in THUMB_KINDS:
        return None
    root = (ASSETS / "stage" / "theme-thumbs").resolve()
    candidate = (root / f"{theme_key}-{kind}.webp").resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        return None
    return candidate


def theme_palettes():
    palettes = {}
    for key, label in NAMES.items():
        d = design(key, "无")
        is_dark = (d.get("polarity") == "dark") or bool(d.get("dark"))
        hero = (d.get("bg") if is_dark else d.get("accent")) or "#06569B"
        zh_name, en_name = DISPLAY_NAMES_ZH.get(key, (label, ""))
        palettes[key] = dict(
            key=key,
            name=zh_name,
            en_name=en_name,
            group=THEME_GROUPS.get(key, "视觉"),
            bg=d.get("bg", "#FFFFFF"),
            surface=d.get("surface", d.get("bg", "#FFFFFF")),
            ink=d.get("ink", "#102738"),
            accent=d.get("accent", "#06569B"),
            muted=d.get("ink_muted", d.get("muted", "#3F596B")),
            rule=d.get("rule", "#D6E3EC"),
            dark=is_dark,
            hero_hex=hero.upper(),
            template_base=key in TEMPLATE_BASES,
        )
    return palettes


def _template_summary(spec):
    return dict(
        name=spec["name"],
        theme=spec["theme"],
        theme_name=NAMES.get(spec["theme"], spec["theme"]),
        motion=spec["motion"],
        transition=spec.get("transition", "自动"),
        density=spec["density"],
        accent=spec.get("accent", ""),
        company=spec.get("company", ""),
        footer=spec.get("footer", ""),
        font=spec.get("font", ""),
        has_logo=bool(spec.get("logo_png")),
    )


def load_named_template(name):
    """Strictly load a personal template by validated name inside templates dir. Never pass raw paths to _personal.load."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("模板名称不能为空。")
    path = personal.location(name)
    root = (profile_path().parent / "templates").resolve()
    resolved = path.resolve()
    if not resolved.is_relative_to(root):
        raise ValueError("模板路径无效。")
    if not resolved.is_file():
        raise ValueError(f"未找到个人模板「{name}」。")
    return personal.read_file(resolved)


def list_templates():
    folder = profile_path().parent / "templates"
    if not folder.is_dir():
        return []
    root = folder.resolve()
    items = []
    for path in sorted(folder.glob("*.json"), key=lambda p: p.name.lower()):
        try:
            resolved = path.resolve()
            if not resolved.is_relative_to(root) or not resolved.is_file():
                continue
            spec = personal.read_file(resolved)
            items.append(_template_summary(spec))
        except (ValueError, OSError):
            continue
    return items


def save_named_template(data):
    name = (data.get("name") or "").strip() if isinstance(data.get("name"), str) else ""
    target_path = personal.location(name)
    replace = bool(data.get("replace"))
    existing = None
    if replace and target_path.is_file():
        try:
            existing = load_named_template(name)
        except ValueError as exc:
            raise ValueError(f"已有同名模板「{name}」无法完整读取（可能含自定义配置或格式不兼容），为避免丢失徽标与高级设置，请改名另存为新模板。") from exc

    raw_theme = data.get("theme", "自动")
    resolved_theme = data.get("resolved_theme", "")
    theme = resolved_theme if raw_theme == "自动" and resolved_theme in TEMPLATE_BASES else raw_theme
    if (theme == "自动" or not theme) and existing and existing.get("theme") in TEMPLATE_BASES:
        theme = existing["theme"]
    if theme == "自动" or not theme:
        theme = "ice-fog"
    if theme not in TEMPLATE_BASES:
        raise ValueError("当前所选主题不支持保存为个人模板，请先切换为标准内置主题。")

    motion = data.get("motion", "轻量")
    if motion == "自动" or motion not in MOTIONS:
        motion = existing["motion"] if existing and existing.get("motion") in MOTIONS else "轻量"
    density = data.get("density", "标准")
    if density == "自动" or density not in DENSITIES:
        density = existing["density"] if existing and existing.get("density") in DENSITIES else "标准"

    # Merge over existing spec on replace to preserve logo_png, role overrides, and advanced fields
    spec = deepcopy(existing) if existing else {}
    spec.update(
        schema=personal.VERSION,
        name=name,
        theme=theme,
        motion=motion,
        density=density,
    )
    transition = data.get("transition", "自动")
    if isinstance(transition, str) and transition != "自动" and transition in TRANSITIONS:
        spec["transition"] = transition
    elif transition == "自动" and not existing:
        spec.pop("transition", None)

    brand = data.get("brand") if isinstance(data.get("brand"), dict) else {}
    clear_brand = set(data.get("clear_brand") or []) if isinstance(data.get("clear_brand"), list) else set()
    for src_key, dst_key in (("name", "company"), ("footer", "footer"), ("accent", "accent"), ("font", "font")):
        val = brand.get(src_key)
        if isinstance(val, str) and val.strip():
            spec[dst_key] = val.strip()
        elif src_key in clear_brand or dst_key in clear_brand:
            spec.pop(dst_key, None)
    personal.validate(spec)
    personal.write(spec, replace=replace)
    return _template_summary(spec)


def page_capabilities(page, next_page=None):
    """Derive exact per-page allowed actions from _project_edits rules."""
    locked = bool(page.get("locked"))
    layout = page.get("layout_override") or page.get("layout", "")
    lines = dp.page_lines(page)
    is_text = layout in TEXT_LAYOUTS
    has_lines = bool(lines)
    split_units = lines
    if len(lines) == 1:
        split_units = [s for s in re.split(r"(?<=[。！？；.!?])(?=\D|$)", lines[0]) if s.strip()]
    can_split_or_tighten = (not locked) and is_text and len(split_units) >= 2
    can_enrich = (not locked) and is_text and 1 <= len(lines) <= 3
    can_merge = False
    if (not locked) and is_text and has_lines and next_page is not None:
        next_layout = next_page.get("layout_override") or next_page.get("layout", "")
        if not next_page.get("locked") and next_layout in TEXT_LAYOUTS and not next_page.get("note"):
            merged = lines + [next_page.get("headline", ""), *dp.page_lines(next_page)]
            can_merge = len(merged) <= 5 and sum(map(units, merged)) <= 135
    refs = dp.image_ids(page)
    has_full_dataset = ("table_slice" not in page) and ("dataset_ref" in page)
    can_chart_to_table = (not locked) and has_full_dataset and (layout in CHARTS)
    can_table_to_chart = (not locked) and has_full_dataset and (layout == "table")
    has_number = any(NUMBER_RE.search(s) for s in [page.get("headline", ""), *lines])
    can_emphasize = (not locked) and (
        (layout in CHARTS and layout != "bridge" and "dataset_ref" in page)
        or (is_text and has_number)
    )
    can_proofread = (not locked) and bool(proofread_fields(page))
    return dict(
        alternate=not locked,
        tighten=can_split_or_tighten,
        split=can_split_or_tighten,
        merge=can_merge,
        enrich=can_enrich,
        replace_image=(not locked) and bool(refs),
        chart_to_table=can_chart_to_table,
        table_to_chart=can_table_to_chart,
        emphasize_metric=can_emphasize,
        proofread=can_proofread,
        lock=not locked,
        unlock=locked,
        lock_others=True,
    )


def user_error(action, exc):
    action = {"preview": "plan", "export": "generate"}.get(action, action)
    stage, hint = {
        "import": ("材料导入", "请检查文件格式、密码和导入组件，或先粘贴正文。"),
        "plan": ("大纲排版", "请检查标题、表格列数和配图标记。"),
        "generate": ("生成演示", "请检查页面内容，运行 doctor.py --smoke 核对导出环境。"),
        "restore": ("恢复草稿", "请检查草稿是否完整。"),
        "stage": ("准备更新", "请检查安装包及可用空间。"),
        "update": ("校验更新", "请重新选择正式安装包。"),
        "save-template": ("保存个人模板", "请检查模板名称、主题及品牌色格式（#RRGGBB）。"),
    }.get(action, ("项目操作", "请检查项目内容和保存位置。"))
    detail = ""
    if isinstance(exc, ImportError):
        module = (exc.name or "").split(".")[0]
        if module in ("PIL", "defusedxml", "openpyxl", "pypdfium2", "pptx", "xlsxwriter"):
            detail = f"缺少组件 {module}，请运行 doctor.py 核对依赖。"
    elif isinstance(exc, ValueError):
        # ValueErrors may wrap library exceptions or filenames. Only expose safe diagnostics.
        message = str(exc)
        if not re.search(r"(?i)traceback|file:|[a-z]:[\\/]|\\|(?:^|[\s'\"(])/(?:[A-Za-z0-9._-]+/)+|[\r\n]", message):
            detail = message[:400]
    return f"{stage}失败。{detail or hint}"


def illustrations(data, folder=None):
    images = {}
    for marker in data.get("content", "").splitlines():
        marker = marker.strip()
        if not re.fullmatch(r"【插图 [a-z0-9]{1,24}】", marker) or marker in images:
            continue
        source = data.get("images", {}).get(marker)
        if not source:
            raise ValueError(f"{marker} 缺少图片，请重新插入或打开含图草稿。")
        name = f"figure-{len(images)+1}.png"
        images[marker] = {"file": name}
        if folder is None:
            continue
        from PIL import Image, ImageOps
        try:
            raw = base64.b64decode(source.split(",", 1)[1], validate=True)
            with Image.open(BytesIO(raw), formats=["PNG", "JPEG", "WEBP"]) as original:
                if original.width * original.height > 32000000 or not .08 <= original.width / original.height <= 12:
                    raise ValueError
                picture = ImageOps.exif_transpose(original)
                picture.thumbnail((2048, 2048))
                images[marker]["ratio"] = picture.width / picture.height
                target = folder / "media" / name
                target.parent.mkdir(exist_ok=True, parents=True)
                picture.convert("RGBA" if "A" in picture.getbands() or "transparency" in picture.info else "RGB").save(target)
        except (OSError, IndexError, ValueError, Image.DecompressionBombError) as exc:
            raise ValueError(f"{marker} 无法读取，请使用 3200 万像素以内的常规 PNG、JPEG 或 WebP。") from exc
    return images


def shared(data):
    return data if "schema_version" in data else data.get("deck")


def _active_template(data):
    tname = data.get("template_name")
    if isinstance(tname, str) and tname.strip():
        return load_named_template(tname.strip())
    return None


def prepare(data, asset_root=None):
    if shared(data) is not None:
        doc = dp.validate(shared(data))
        use_compare = bool(data.get("compare")) and not doc["theme"].get("template")
        plan, _ = dp.to_plan(doc, asset_root, use_compare)
        return summarize(plan)

    text = data.get("content", "").strip(" \r\n")
    brief = data.get("brief", "").strip()
    if not text and not brief:
        raise ValueError("请先粘贴正文、打开大纲或填写演示需求。")
    if len(text) > 40000 or len(brief) > 512:
        raise ValueError("请将正文控制在四万字内，演示需求控制在 512 字内。")
    tmpl = _active_template(data)
    opts = {k: data.get(k, "自动") for k in ("motion", "transition", "density", "theme")}
    for field, choices in (("motion", MOTIONS), ("transition", TRANSITIONS), ("density", DENSITIES), ("theme", NAMES)):
        if opts[field] != "自动" and opts[field] not in choices:
            raise ValueError("无法识别所选设置。")
    if tmpl is not None:
        resolved_theme = tmpl["theme"]
        resolved_motion = tmpl["motion"] if opts["motion"] == "自动" else opts["motion"]
        resolved_transition = tmpl.get("transition", "自动") if opts["transition"] == "自动" else opts["transition"]
        resolved_density = tmpl["density"] if opts["density"] == "自动" else opts["density"]
        use_compare = False
    else:
        resolved_theme = None if opts["theme"] == "自动" else opts["theme"]
        resolved_motion = opts["motion"]
        resolved_transition = opts["transition"]
        resolved_density = opts["density"]
        use_compare = bool(data.get("compare"))
    plan = route(
        brief,
        text,
        theme=resolved_theme,
        motion=resolved_motion,
        transition=resolved_transition,
        density=resolved_density,
        compare=use_compare,
    )
    if tmpl is not None:
        plan["template_name"] = tmpl["name"]
        plan["template"] = personal.unbranded(tmpl)
    plan["auto_charts"] = bool(data.get("auto_charts", True))
    if isinstance(data.get("intent"), dict):
        plan["intent"] = data["intent"]
    plan["full_text"] = bool(data.get("full_text"))
    plan["pages"], plan["scaffold"] = paginate(brief, text, plan, illustrations(data))
    choices = data.get("variants", {})
    if not isinstance(choices, dict):
        raise ValueError("版式设置无效，请重新导入原文。")
    previous = data.get("identities", [])
    if not isinstance(previous, list) or not all(
        isinstance(p, dict)
        and isinstance(p.get("page_id"), str)
        and dp.IDENT.fullmatch(p["page_id"])
        and isinstance(p.get("layout"), str)
        for p in previous
    ):
        raise ValueError("旧项目页面标识无效，请重新导入。")
    identify(plan["pages"], choices, previous)
    return summarize(plan)


def summarize(plan):
    plan["version"] = VERSION
    plan["edits"] = [
        dict(number=i, title=p["title"], shown="".join(p["runs"]), original=p["source"])
        for i, p in enumerate(plan["pages"], 1)
        if "source" in p
        and "runs" in p
        and "".join(p["source"].split()) != "".join("".join(p["runs"]).split())
    ]
    plan["condensed"] = len(plan["edits"])
    if len(plan["pages"]) > 80:
        raise ValueError("本次超过 80 页，请分成多份演示。")
    return plan


def bind_project(data, directory, *, metadata_only=False):
    """Only resolve files explicitly selected by the user, never local paths from HTTP."""
    doc = dp.validate(shared(data))
    uploads = data.get("uploads", {})
    optional = dp.optional_images(doc)
    for ref, asset in doc["assets"]["images"].items():
        rel = asset["path"]
        filename = Path(rel).name
        blob = uploads.get(rel) if rel in uploads else uploads.get(filename)
        if blob is None:
            if ref in optional:
                continue
            raise ValueError(f"请同时选择项目配图「{filename}」。")
        if metadata_only and blob is True:
            continue
        if not isinstance(blob, str):
            raise ValueError(f"项目配图「{filename}」数据无效。")
        path = dp.local_file(directory, rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(base64.b64decode(blob, validate=True))
    if "deck" in data:
        theme = doc["theme"]
        if "template_name" in data:
            tname = (data.get("template_name") or "").strip() if isinstance(data.get("template_name"), str) else ""
            if tname:
                tmpl = load_named_template(tname)
                theme["key"] = tmpl["theme"]
                theme["template"] = personal.unbranded(tmpl)
                if data.get("motion", "自动") == "自动":
                    theme["motion"] = tmpl["motion"]
                if data.get("density", "自动") == "自动":
                    theme["density"] = tmpl["density"]
                if data.get("transition", "自动") == "自动" and tmpl.get("transition"):
                    theme["transition"] = tmpl["transition"]
            elif data.get("clear_template"):
                theme.pop("template", None)
        for key in ("motion", "transition", "density", "theme"):
            if key == "theme" and data.get("template_name"):
                continue
            if data.get(key) and data[key] != "自动":
                theme["key" if key == "theme" else key] = data[key]
        if "brand" in data and isinstance(data["brand"], dict):
            theme["brand"] = {k: v.strip() for k, v in data["brand"].items() if isinstance(v, str) and v.strip()}
        for p in doc["pages"]:
            if not p["locked"] and "variants" in data:
                p["alternate"] = data["variants"].get(p["id"]) is True
    doc = dp.validate(doc)
    if not metadata_only:
        dp.bind_digests(doc, directory)
    return doc


def package_outputs(work, folders, notify):
    """A positive allow-list for recipients. Never derive it by excluding a few internals."""
    files = [p for p in work.rglob("*") if p.is_file()]
    with ZipFile(work / "project.zip", "w", ZIP_DEFLATED) as package:
        for file in files:
            notify("打包工程")
            package.write(file, file.relative_to(work))
    from _delivery_pack import _share
    audits = {}
    for index, folder in enumerate(folders):
        notify("打包对外分享文件")
        key = folder.name if folder != work else ""
        audits[key] = _share(folder, folder / "share.zip")
        if index == 0 and folder != work:
            shutil.copyfile(folder / "share.zip", work / "share.zip")
    return audits


def import_preserve_pptx(files, progress=None):
    """Import a single legacy PPTX via v0.7.0 _pptx_import preserving per-slide mapping."""
    if not isinstance(files, list) or len(files) != 1:
        raise ValueError("保留原页映射模式仅支持单份 PPTX 文件。")
    item = files[0]
    if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not isinstance(item.get("data"), str):
        raise ValueError("PPTX 文件数据无效。")
    safe_name = Path(item["name"]).name
    if Path(safe_name).suffix.lower() != ".pptx":
        raise ValueError("保留原页映射模式仅支持 .pptx 文件。")
    raw = base64.b64decode(item["data"], validate=True)
    if not raw or len(raw) > 23_500_000:
        raise ValueError("PPTX 文件为空或超过 23 MB 上限。")
    if progress:
        progress("解析原 PPTX 结构")
    from _pptx_import import import_project
    with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        src = root / safe_name
        src.write_bytes(raw)
        out_deck = root / "deck.json"
        doc = import_project(src, out_deck)
        uploads = {}
        for asset in doc["assets"]["images"].values():
            f = dp.local_file(root, asset["path"])
            uploads[asset["path"]] = base64.b64encode(f.read_bytes()).decode("ascii")
        manifest = doc.get("source_import", {}).get("conservation_manifest", [])
        return dict(
            mode="preserve-pptx",
            deck=doc,
            uploads=uploads,
            content=doc["title"],
            images={},
            conservation_manifest=manifest,
            warnings=list(doc.get("request_warnings", [])),
            variants={p["id"]: True for p in doc["pages"] if p["alternate"]},
        )


def revise(data, root, endpoint):
    """Load a previously generated local project or a self-contained uploaded deck."""
    if endpoint == "diff":
        return dp.diff_projects(data["old"], data["new"])
    with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        directory = Path(tmp)
        if data.get("folder"):
            folder_id = str(data["folder"])
            if not PROJECT.fullmatch(folder_id):
                raise ValueError("项目编号无效。")
            directory = project_file(root, folder_id).parent
            original = dp.load(directory / "deck.json")
        else:
            original = bind_project(data, directory)
        old = deepcopy(original)
        for p in old["pages"]:
            if not p["locked"] and "variants" in data:
                p["alternate"] = data["variants"].get(p["id"]) is True
        uploads = {}
        for asset in old["assets"]["images"].values():
            file = dp.local_file(directory, asset["path"])
            uploads[asset["path"]] = base64.b64encode(file.read_bytes()).decode()
        if endpoint == "apply-proofread":
            new = dp.apply_proofread(old, data["patch"])
        else:
            opts = {k: data[k] for k in ("ref", "metric", "kind", "at") if k in data}
            if data.get("action") == "replace-image":
                f = data["image"]
                ext = Path(f["name"]).suffix.lower()
                if ext not in (".jpg", ".jpeg", ".png"):
                    raise ValueError("请选择 PNG 或 JPEG。")
                name = "replacement-" + secrets.token_hex(6) + ext
                source = Path(tmp) / name
                source.write_bytes(base64.b64decode(f["data"], validate=True))
                info = personal.probe_image(source, "替换图")
                rel_path = "media/" + Path(name).stem + info["ext"]
                uploads[rel_path] = f["data"]
                opts["asset"] = dict(path=rel_path, sha256=dp.sha(source))
            new = dp.edit_project(old, data["action"], data["page_id"], **opts)
        refs = {a["path"] for a in new["assets"]["images"].values()}
        filtered_uploads = {k: v for k, v in uploads.items() if k in refs}
        payload = dict(deck=new, uploads=filtered_uploads, diff=dp.diff_projects(original, new))
        if len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) > 30_000_000:
            raise ValueError("项目内嵌配图总体积超过 30 MB 上限，请先压缩图片后再替换。")
        return payload


def generate(data, root, *, preview=False, progress=None, previous=None):
    from _review import report
    notify = progress or (lambda stage: None)
    notify("导入与分页")
    root.mkdir(parents=True, exist_ok=True)
    name = datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3)
    folder = root / name
    template_name = (data.get("template_name") or "").strip() if isinstance(data.get("template_name"), str) else ""
    tmpl = load_named_template(template_name) if template_name else None
    is_shared = shared(data) is not None
    with TemporaryDirectory(dir=root, prefix=".working-", ignore_cleanup_errors=True) as temp:
        work = Path(temp) / "report"
        work.mkdir()
        inputs = Path(temp) / "inputs"
        inputs.mkdir()
        if is_shared:
            doc = bind_project(data, inputs)
            use_compare = bool(data.get("compare")) and not doc["theme"].get("template")
            plan, media = dp.to_plan(doc, inputs, use_compare)
            summarize(plan)
            brand = plan.get("brand") or (None if doc["theme"].get("template") else {})
            active_tmpl = tmpl if tmpl is not None and not brand else doc["theme"].get("template")
        else:
            plan = prepare(data)
            raw_brand = {
                k: v.strip()
                for k, v in data.get("brand", {}).items()
                if k in ("name", "accent", "footer", "font") and isinstance(v, str) and v.strip()
            }
            if raw_brand:
                save_json(inputs / "brand.json", raw_brand)
                brand = load_brand(inputs / "brand.json")
                plan["brand"] = brand
            else:
                brand = None if tmpl is not None else {}
            pictures = {v["file"]: v for v in illustrations(data, inputs).values()}
            media = {fname: inputs / "media" / fname for fname in pictures}
            for page in plan["pages"]:
                if page["layout"] == "photo":
                    page["image"] = pictures[page["image"]["file"]]
            doc = dp.from_plan(plan, media, brand=brand, template=tmpl, project_id=data.get("project_id"))
            active_tmpl = tmpl if (tmpl is not None and brand is None) else doc["theme"].get("template")
        if data.get("size_preset") in ("light", "standard", "creative"):
            doc["intent"]["size_preset"] = data["size_preset"]
        doc["intent"].setdefault("size_preset", "standard")
        multiple = len(plan["themes"]) > 1
        resolved = render(
            work,
            plan,
            doc,
            media,
            preview=preview,
            compare=multiple,
            brand=brand,
            template=active_tmpl,
            previous=previous,
            progress=progress,
            build=build,
        )
        identities = [page_state(p) for p in plan["pages"]]
        variants = {p["page_id"]: True for p in plan["pages"] if p["alternate"]}
        saved = dict(
            data,
            content=data.get("content", doc["title"]),
            project_id=doc["project_id"],
            identities=identities,
            variants=variants,
            template_name=template_name,
        )
        if is_shared:
            saved = dict(
                content=saved["content"],
                deck=doc,
                uploads=data.get("uploads", {}),
                variants=variants,
                compare=multiple,
                template_name=template_name,
            )
        saved["conservation_manifest"] = data.get("conservation_manifest", [])
        saved["size_preset"] = resolved["size_preset"]
        if saved["conservation_manifest"]:
            save_json(work / "conservation_manifest.json", saved["conservation_manifest"])
        saved.pop("preview_id", None)
        if data.get("original_outline"):
            saved["original_outline"] = data["original_outline"]
        if data.get("original_images"):
            saved["original_images"] = data["original_images"]
        save_json(work / "project.json", saved)
        saved_outline = data.get("original_outline") or saved["content"]
        (work / "outline.md").write_text(saved_outline, encoding="utf8")
        if brand:
            save_json(work / "brand.json", {k: v for k, v in brand.items() if k != "logo"})
        alternatives = {}
        tmpl_spec = active_tmpl
        alt_brand = {**(personal.brand_of(tmpl_spec) if tmpl_spec else {}), **(brand or {})}
        for key in plan["themes"]:
            notify(f"{key} · 生成备选版式")
            theme = design(key, plan["motion"])
            if tmpl_spec:
                from _template_styles import body_palette
                body_palette(theme, tmpl_spec)
            apply_brand(theme, alt_brand)
            alternatives[key] = []
            for i, page in enumerate(plan["pages"], 1):
                alt = dict(page, alternate=not page["alternate"])
                alternatives[key].append(slide(alt, i, len(plan["pages"]), plan, key, theme)["html"])
        if preview:
            plan["review"] = dict(
                summary="快速预览，尚未执行浏览器校准和 PPTX 核验。",
                actions=report(plan)["actions"],
            )
        else:
            plan["review"] = report(plan)
        plan["review"]["actions"].extend(item["message"] for item in resolved["edit_sync_checklist"])
        if saved["conservation_manifest"]:
            plan["review"]["actions"].append("请核对旧稿资产清单 conservation_manifest.json 中未恢复的内容与备注。")
        (work / "审稿记录.txt").write_text(
            "\n".join([plan["review"]["summary"], *plan["review"]["actions"], *[w for c in plan["checks"] for w in c["warnings"]]]),
            encoding="utf-8-sig",
        )
        save_json(work / "plan.json", plan)
        packaged = not preview and all(c.get("text_parity", {}).get("ok") for c in plan["checks"])
        audits = {}
        if packaged:
            audits = package_outputs(work, [work / key for key in plan["themes"]] if multiple else [work], notify)
        notify("发布")
        # Local indexers can briefly retain a just-written file handle on Windows.
        for attempt in range(6):
            try:
                work.rename(folder)
                break
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(.15 * (attempt + 1))

    checklist_ids = {item["page_id"] for item in resolved["edit_sync_checklist"] if item.get("page_id")}
    manifest_ids = {
        pid
        for item in saved["conservation_manifest"]
        if item.get("needs_review") or item.get("not_recovered")
        for pid in (item.get("page_ids") or ([item["page_id"]] if item.get("page_id") else []))
    }
    pages_payload = []
    doc_pages = doc["pages"]
    for idx, (p, source) in enumerate(zip(plan["pages"], doc_pages, strict=True)):
        nxt = doc_pages[idx + 1] if idx + 1 < len(doc_pages) else None
        lay = source.get("layout_override") or source.get("layout", p.get("layout", ""))
        pages_payload.append(
            dict(
                id=p["page_id"],
                title=p["title"],
                layout=lay,
                layout_label=LAYOUT_LABELS.get(lay, lay),
                locked=p.get("locked", False),
                alternate=p["alternate"],
                image_refs=dp.image_ids(source),
                source_refs=list(source.get("source_refs", [])),
                needs_review=(p["page_id"] in checklist_ids) or (p["page_id"] in manifest_ids) or bool(p.get("fixes")),
                capabilities=page_capabilities(source, nxt),
            )
        )
    deliveries = []
    for check in plan["checks"]:
        tkey = check["theme"]
        prefix = (tkey + "/") if multiple else ""
        audit = audits.get(tkey if multiple else "") if packaged else None
        deliveries.append(
            dict(
                theme=tkey,
                name=NAMES[tkey],
                html=prefix + "index.html",
                pptx=(prefix + "slides.pptx") if not preview else None,
                share_zip=(prefix + "share.zip") if packaged else None,
                privacy_audit=audit,
            )
        )
    top_audit = (audits if multiple else audits.get("")) if packaged else None
    return folder, dict(
        folder=folder.name,
        project_id=doc["project_id"],
        identities=identities,
        stage=resolved["stage"],
        template_name=template_name,
        shared_mode=is_shared,
        share_zip="share.zip" if packaged else None,
        project_zip="project.zip" if packaged else None,
        privacy_audit=top_audit,
        deliveries=deliveries,
        edit_sync_checklist=resolved["edit_sync_checklist"],
        diff=resolved["diff"],
        review=plan["review"],
        alternatives=alternatives,
        pages=pages_payload,
        viewer="compare.html" if multiple else "index.html",
        count=len(plan["pages"]),
        scaffold=plan["scaffold"],
        checks=plan["checks"],
        names=[NAMES[k] for k in plan["themes"]],
    )


def load_settings(path):
    try:
        data = json.loads(path.read_bytes())
        return data if isinstance(data, dict) else {}
    except (ValueError, OSError):
        return {}


class Studio(ThreadingHTTPServer):
    def __init__(self, root):
        super().__init__(("127.0.0.1", 0), Handler)
        self.root = root
        self.prefix = "/" + secrets.token_urlsafe(24) + "/"
        self.origin = f"http://127.0.0.1:{self.server_port}"
        self.url = self.origin + self.prefix
        self.files = {}
        self.files_lock = Lock()
        self.busy = Lock()
        self.cancelled = Event()
        self.job_lock = Lock()
        self.job = dict(job_id="", running=False, stage="就绪", cancelled=False)
        self.saving = Lock()
        self.staging = Lock()
        self.last = time.monotonic()
        self.timeout = 2
        self.stopping = False

    def progress(self, stage):
        with self.job_lock:
            if self.cancelled.is_set():
                raise ValueError("操作已取消，未发布新文件。")
            self.job.update(stage=stage)

    def run(self):
        while not self.stopping and (
            self.busy.locked() or self.saving.locked() or self.staging.locked() or time.monotonic() - self.last < 1800
        ):
            self.handle_request()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body, kind="application/json", status=200):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; font-src 'self' data:; connect-src 'self'; frame-src 'self'; object-src 'none'; form-action 'none'; frame-ancestors 'self'; base-uri 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def route(self):
        path = urlsplit(self.path).path
        if self.headers.get("Host") != self.server.origin[7:] or not path.startswith(self.server.prefix):
            return None
        self.server.last = time.monotonic()
        return path[len(self.server.prefix):]

    def do_GET(self):
        path = self.route()
        if path == "":
            return self.reply((ASSETS / "stage/studio.html").read_bytes(), "text/html; charset=utf-8")
        if path == "progress":
            with self.server.job_lock:
                return self.reply(dict(self.server.job))
        if path == "ping":
            return self.reply({})
        if path == "recent":
            with self.server.saving:
                return self.reply(recent(self.server.root))
        if path == "templates":
            return self.reply(dict(templates=list_templates()))
        if path == "options":
            prefs = self.server.root / "settings.json"
            return self.reply(
                dict(
                    version=VERSION,
                    autosave=load_settings(self.server.root / "studio.json").get("autosave", True),
                    themes=NAMES,
                    theme_palettes=theme_palettes(),
                    templates=list_templates(),
                    template_bases=list(TEMPLATE_BASES),
                    sample=(ASSETS / "annual/review.md").read_text("utf8"),
                    saved=load_settings(prefs),
                )
            )
        if path and path.startswith("thumb/"):
            parts = path.split("/")
            if len(parts) == 3:
                thumb = theme_thumb_file(parts[1], parts[2])
                if thumb is not None:
                    return self.reply(thumb.read_bytes(), "image/webp")
            return self.reply({}, status=404)
        with self.server.files_lock:
            file = self.server.files.get(path)
        if file is not None and file.is_file():
            return self.reply(file.read_bytes(), mimetypes.guess_type(file.name)[0] or "application/octet-stream")
        self.reply({}, status=404)

    def do_POST(self):
        path = self.route()
        if (
            path
            not in (
                "action",
                "apply-proofread",
                "diff",
                "generate",
                "preview",
                "export",
                "cancel",
                "plan",
                "exit",
                "reset",
                "import",
                "save",
                "restore",
                "forget-draft",
                "update",
                "stage",
                "preferences",
                "save-template",
            )
            or self.headers.get("Origin") != self.server.origin
        ):
            return self.reply({}, status=403)
        if path in ("update", "stage"):
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if self.headers.get_content_type() != "application/zip" or not 0 < length <= 200_000_000:
                    raise ValueError("请选择小于 200 MB 的正式 ZIP 安装包。")
                payload = self.rfile.read(length)
                with self.server.staging:
                    res = inspect_update(payload, stage_root=self.server.root if path == "stage" else None)
            except (BrokenPipeError, ConnectionResetError):
                return
            except (ValueError, OSError) as err:
                return self.reply(dict(error=user_error(path, err)), status=400)
            try:
                return self.reply(res)
            except (BrokenPipeError, ConnectionResetError):
                return
        if self.headers.get_content_type() != "application/json":
            return self.reply({}, status=415)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 32000000:
                raise ValueError("文件太大或正文为空。")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("请求格式无效。")
            if path in ("action", "apply-proofread", "diff"):
                return self.reply(revise(data, self.server.root, path))
            if path == "save-template":
                with self.server.saving:
                    saved_tmpl = save_named_template(data)
                    return self.reply(dict(template=saved_tmpl, templates=list_templates()))
            if path == "cancel":
                with self.server.job_lock:
                    job = self.server.job
                    requested_id = data.get("job_id")
                    if job["running"] and job["stage"] != "发布" and (
                        (requested_id and requested_id == job["job_id"])
                        or (not requested_id and not job["job_id"])
                    ):
                        self.server.cancelled.set()
                        job.update(cancelled=True, stage="正在取消")
                    return self.reply(dict(job))
            if path == "preferences":
                with self.server.saving:
                    save_json(self.server.root / "studio.json", dict(autosave=bool(data["autosave"])))
                return self.reply(dict(ok=True))
            if path in ("save", "restore", "forget-draft"):
                ident = data.get("id", "")
                with self.server.saving:
                    if path == "restore":
                        return self.reply(read_project(self.server.root, ident))
                    if not DRAFT.fullmatch(ident):
                        raise ValueError("草稿编号无效。")
                    dest = project_file(self.server.root, ident)
                    if path == "forget-draft":
                        dest.unlink(missing_ok=True)
                    else:
                        project = data["project"]
                        if not isinstance(project.get("content"), str):
                            raise ValueError("没有可保存的项目内容。")
                        save_json(dest, project)
                    return self.reply(dict(ok=True))
            if path == "plan":
                if shared(data) is not None:
                    uploads_raw = data.get("uploads", {})
                    meta_only = bool(uploads_raw) and all(v is True for v in uploads_raw.values())
                    if meta_only:
                        doc = bind_project(data, None, metadata_only=True)
                        use_compare = bool(data.get("compare")) and not doc["theme"].get("template")
                        plan = route(
                            "",
                            theme=doc["theme"]["key"],
                            compare=use_compare,
                            motion=doc["theme"].get("motion", "自动"),
                            transition=doc["theme"].get("transition", "自动"),
                            density=doc["theme"].get("density", "标准"),
                            scene=doc.get("scene", "工作汇报"),
                        )
                        plan.update(
                            pages=[
                                dict(
                                    page_id=p["id"],
                                    title=p["headline"],
                                    layout=p.get("layout_override") or p["layout"],
                                    lines=dp.page_lines(p),
                                    locked=bool(p.get("locked")),
                                )
                                for p in doc["pages"]
                            ],
                            scaffold=bool(doc.get("scaffold")),
                            condensed=0,
                            edits=[],
                        )
                    else:
                        with TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
                            doc = bind_project(data, Path(tmp))
                            plan = prepare(doc, Path(tmp))
                else:
                    plan = prepare(data)
                condensed_nums = {e["number"] for e in plan.get("edits", [])}
                plan_pages = [
                    dict(
                        id=p.get("page_id", f"p-{i}"),
                        title=p["title"],
                        layout=p["layout"],
                        layout_label=LAYOUT_LABELS.get(p["layout"], p["layout"]),
                        locked=bool(p.get("locked")),
                        condensed=i in condensed_nums,
                    )
                    for i, p in enumerate(plan["pages"], 1)
                ]
                return self.reply(
                    dict(
                        count=len(plan["pages"]),
                        condensed=plan["condensed"],
                        edits=plan["edits"],
                        theme=plan["themes"][0],
                        name=NAMES[plan["themes"][0]],
                        template_name=plan.get("template_name", ""),
                        pages=plan_pages,
                        scaffold=plan["scaffold"],
                        scene=plan["scene"],
                    )
                )
            if not self.server.busy.acquire(blocking=False):
                return self.reply(dict(error="上一份还在导出，请稍候。"), status=409)
            try:
                with self.server.job_lock:
                    self.server.cancelled.clear()
                    self.server.job = dict(job_id=secrets.token_hex(8), running=True, stage="导入", cancelled=False)
                if path == "import":
                    if data.get("mode") == "preserve-pptx":
                        result = import_preserve_pptx(data.get("files"), progress=self.server.progress)
                        return self.reply(result)
                    from _imports import import_files
                    result = import_files(data["files"], progress=self.server.progress)
                    self.server.progress("整理材料")
                    if len(result["content"]) > 40000:
                        raise ValueError("提取的正文超过 4 万字，请分批导入。")
                    return self.reply(result)
                prefs = self.server.root / "settings.json"
                if path == "exit":
                    self.server.stopping = True
                    return self.reply({})
                if path == "reset":
                    prefs.unlink(missing_ok=True)
                    return self.reply({})
                previous = None
                if data.get("preview_id") and path != "preview":
                    prev_id = str(data["preview_id"])
                    if not PROJECT.fullmatch(prev_id):
                        raise ValueError("预览编号无效。")
                    previous = snapshot(project_file(self.server.root, prev_id).parent / "resolved-layout.json")
                folder, result = generate(
                    data,
                    self.server.root,
                    preview=path == "preview",
                    progress=self.server.progress,
                    previous=previous,
                )
                if data.get("remember"):
                    saved = {k: data[k] for k in ("motion", "transition", "density", "theme", "template_name") if k in data}
                    saved["brand"] = {k: v for k, v in data.get("brand", {}).items() if k in ("name", "accent", "footer", "font")}
                    save_json(prefs, saved)
                with self.server.files_lock:
                    for file in folder.rglob("*"):
                        if file.is_file() and (
                            file.name in ("deck.json", "resolved-layout.json")
                            or file.suffix.lower() in {".html", ".png", ".pptx", ".zip", ".jpg", ".jpeg", ".svg", ".webp"}
                        ):
                            self.server.files[file.relative_to(self.server.root).as_posix()] = file
                result["base"] = folder.name + "/"
                self.reply(result)
            finally:
                self.server.last = time.monotonic()
                with self.server.job_lock:
                    self.server.job.update(running=False, stage="已取消" if self.server.cancelled.is_set() else "已结束")
                self.server.busy.release()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except PermissionError:
            self.reply(dict(error="文件正在被占用，或目录没有写入权限。关闭占用文件后重试，原稿仍在编辑区。", code="ACCESS"), status=400)
        except OSError as e:
            info = "磁盘空间不足，请释放空间后再导出。" if e.errno == 28 else "文件读写失败，请检查输出目录及可用空间。"
            self.reply(dict(error=info, code="DISK"), status=400)
        except Exception as e:
            self.reply(
                dict(
                    error=user_error(path, e),
                    code={"generate": "EXPORT", "plan": "LAYOUT", "import": "IMPORT", "restore": "RESTORE", "save-template": "TEMPLATE"}.get(path, "PROJECT"),
                ),
                status=400,
            )


def main():
    root = Path(os.environ.get("OTTO_STUDIO_OUTPUT", Path.home() / "Otto Slide"))
    with Studio(root) as server:
        if os.environ.get("OTTO_STUDIO_TEST_URL"):
            with open(os.environ["OTTO_STUDIO_TEST_URL"], "x", encoding="utf8") as target:
                target.write(server.url)
        else:
            print(server.url)
            Timer(.3, webbrowser.open, args=(server.url,)).start()
        server.run()


if __name__ == "__main__":
    import _runtime_utils as ru
    ru.configure_utf8_stdio()
    main()
