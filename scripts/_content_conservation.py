"""Reconcile semantic copy with each published HTML section, independently of proof metadata."""
from html.parser import HTMLParser
import re

FIELDS = ("headline", "second", "items", "body", "note", "notes", "explanation", "action",
          "source", "scope", "conditions", "evidence", "before", "after", "delta", "steps",
          "milestones", "chain", "options", "dimensions", "captions")


def leaves(value, path):
    if isinstance(value, dict):
        for key, child in value.items():
            if key not in ("kind", "type", "recommended"):
                yield from leaves(child, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for i, child in enumerate(value):
            yield from leaves(child, f"{path}[{i}]")
    elif value is not None and str(value).strip():
        yield path, str(value)


class Sections(HTMLParser):
    """Read text nodes only. Exclude speaker notes, SVG metadata and invisible markup."""
    def __init__(self):
        super().__init__()
        self.slides = []
        self.current = None
        self.hidden = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "section" and "data-slide" in attrs:
            self.current = ([], attrs.get("data-notes", ""))
            self.slides.append(self.current)
        if self.current is None or tag in ("br", "img", "hr", "wbr"):
            return
        style = attrs.get("style") or ""
        if (self.hidden or tag in ("style", "script", "title", "desc", "template") or "hidden" in attrs
                or "data-project-chrome" in attrs
                or re.search(r"(?:display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0(?:;|$))", style, re.I)):
            self.hidden.append(tag)

    def handle_endtag(self, tag):
        if self.hidden and self.hidden[-1] == tag:
            self.hidden.pop()
        if tag == "section":
            self.current = None
            self.hidden.clear()

    def handle_data(self, data):
        if self.current is not None and not self.hidden:
            self.current[0].append(data)


def compact(value):
    return "".join(value.split()).replace("−", "-")


def present(value, visible, layout):
    target = compact(value)
    if target in visible:
        return True
    # These layouts place label/value pairs in separate blocks, sometimes value first.
    if layout in ("ledger", "bars", "process", "timeline", "causality", "metric", "prose", "cover"):
        chunks = re.split(r"[：:，,。；、]|\s+|(?=暨)", value)
        parts = [compact(v) for v in chunks if v.strip()]
        return bool(parts) and all(v in visible for v in parts)
    return False


def verify(doc, html):
    parser = Sections()
    parser.feed(html)
    parser.close()
    result = dict(ok=True, pages=[], unrendered=[])
    for i, page in enumerate(doc["pages"]):
        text, notes = parser.slides[i] if i < len(parser.slides) else ([], "")
        visible = compact("".join(text))
        layout = page.get("layout_override") or page["layout"]
        fields = {}
        for key in FIELDS:
            for path, value in leaves(page.get(key), key):
                status = "unrendered"
                if key == "notes":
                    if compact(value) in compact(notes):
                        status = "notes"
                elif present(value, visible, layout):
                    status = "appendix" if page.get("role") == "appendix" else "rendered"
                fields[path] = status
        if page.get("condensed_source"):
            from _project_store import digest
            retained = digest(notes.strip()) == page["condensed_source"]
            fields["original_text"] = ("condensed" if retained and doc["intent"]["copy_policy"] == "condense"
                                       else "rendered" if retained and compact(notes) in visible else "unrendered")
        for field, status in fields.items():
            if status == "unrendered":
                result["unrendered"].append(dict(page_id=page["id"], field=field))
        result["pages"].append(dict(page_id=page["id"], fields=fields))
    if result["unrendered"]:
        from _deck_project import ProjectError
        first = result["unrendered"][0]
        detail = "、".join(f"page_id={r['page_id']} {r['field']}" for r in result["unrendered"])
        result["ok"] = False
        error = ProjectError(first["field"], "unrendered，以下字段未呈现，已停止交付：" + detail, first["page_id"])
        error.content_conservation = result
        raise error
    if len(parser.slides) != len(doc["pages"]):
        raise ValueError("HTML 页数与语义项目不一致")
    return result
