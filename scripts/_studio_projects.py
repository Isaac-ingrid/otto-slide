"""Local Studio project recovery and draft indexing built on _project_store."""
from datetime import datetime
import json
from pathlib import Path
import re

from _project_store import atomic_json, digest, identify

PROJECT = re.compile(r"\d{8}-\d{6}-[a-f0-9]{6}")
DRAFT = re.compile(r"draft-[a-f0-9]{16}")


def project_file(root, key):
    if DRAFT.fullmatch(key):
        file = root / ".drafts" / (key + ".json")
    elif PROJECT.fullmatch(key):
        file = root / key / "project.json"
    else:
        raise ValueError("项目编号无效。")
    if not file.resolve().is_relative_to(root.resolve()):
        raise ValueError("项目路径无效。")
    return file


def read_project(root, key):
    file = project_file(root, key)
    if not file.is_file() or file.stat().st_size > 35000000:
        raise ValueError("找不到项目或项目过大，请检查原始文件。")
    data = json.loads(file.read_text("utf8"))
    if isinstance(data, dict) and "schema_version" in data:
        from _deck_project import validate
        doc = validate(data)
        return dict(content=doc["title"], deck=doc, variants={p["id"]: True for p in doc["pages"] if p["alternate"]})
    if not isinstance(data, dict) or not isinstance(data.get("content"), str):
        raise ValueError("项目格式异常，请尝试其他版本。")
    return data


def recent(root):
    if not root.is_dir():
        return []
    keys = [p.name for p in root.iterdir() if PROJECT.fullmatch(p.name)]
    keys.extend(p.stem for p in (root / ".drafts").glob("draft-*.json") if DRAFT.fullmatch(p.stem))
    items = []
    for key in keys:
        try:
            f = project_file(root, key)
            if not f.is_file():
                continue
            stamp = f.stat().st_mtime
            with f.open("rb") as stream:
                first = stream.read(4096).decode("utf8", errors="ignore")
            match = re.search(r'"content"\s*:\s*"([^"\\]{1,90})', first)
            title = match[1].lstrip("# ").strip() if match else ""
            if not title:
                data = read_project(root, key)
                title = (data["content"].strip() or data.get("brief", "")).split("\n")[0].lstrip("# ")
            is_draft = key.startswith("draft-")
            if is_draft:
                kind = "draft"
            else:
                proj_dir = f.parent
                has_pptx = (proj_dir / "slides.pptx").is_file() or any(
                    (sub / "slides.pptx").is_file() for sub in proj_dir.iterdir() if sub.is_dir()
                )
                kind = "export" if has_pptx else "preview"
            items.append(dict(id=key, title=title[:48] or "未命名项目", draft=is_draft, kind=kind,
                              time=datetime.fromtimestamp(stamp).strftime("%Y/%m/%d %H:%M"), stamp=stamp))
        except (ValueError, OSError):
            continue
    return sorted(items, key=lambda item: item["stamp"], reverse=True)


def page_state(page):
    """Small matching record for drafts. No document text beyond the title."""
    return {k: page[k] for k in ("page_id", "title", "layout", "alternate", "locked", "layout_override",
                                 "match_digest", "content_digest") if k in page}
