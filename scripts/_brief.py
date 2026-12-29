"""Deterministic routing and pagination for Chinese presentation outlines."""
import csv
import json
from pathlib import Path
from _asset_root import ASSETS
import re
from _project_store import digest
from itertools import groupby
import unicodedata

from _annual_styles import STYLES
from _motion_preferences import MOTIONS, TRANSITIONS, playback_settings, preference_text, split_brief
import _relations as relations
from _source_tables import is_row,parse_rows,verify_source_tables
from _editorial import cadence_plan, extract, overview, plain_outline

CATALOG = json.loads((ASSETS / "visual-styles/catalog.json").read_text("utf8"))
CREATIVE = json.loads((ASSETS / "themes/creative/catalog.json").read_text("utf8"))
NAMES = {s[0]: s[1] for s in STYLES}
NAMES.update({k: v["title"] for k, v in CREATIVE.items()})
NAMES.update({k: v["title"] for k, v in CATALOG.items()})
NAMES.update({"ice-fog": "冰雾", "titanium": "石墨钛金", "deep-aurora": "深空极光"})

# Specific occasions take priority over incidental mentions of the subject.
SCENES = {
    "年终述职": ("年终|述职|年度工作|年度总结|年末|年报", "swiss", "年度成果 关键复盘 下一年计划"),
    "产品发布": ("发布会|产品发布|新品|产品介绍|产品演示|产品路演", "keynote", "用户需求 产品亮点 使用体验"),
    "学术研究": ("学术|研究报告|论文|答辩|课题|科研", "ice-fog", "研究问题 方法与证据 结论与局限"),
    "技术分享": ("技术分享|技术交流|架构|开发者|技术培训|技术讲解", "titanium", "问题背景 方案设计 验证结果"),
    "工作汇报": ("工作汇报|经营|周报|月报|季报|项目汇报|工作总结|复盘", "consult", "工作进展 关键问题 下一步计划"),
    "图文展示": ("摄影|作品集|图文|旅行|人文|影像|相册", "linen", "主题缘起 作品展示 创作手记"),
}
STYLES_BY_NAME = {"极简": "swiss", "商务": "consult", "炫酷": "deep-aurora", "文艺": "linen"}
STYLES_BY_NAME["创意"] = "light-trails"
DENSITIES = {"精简": 3, "标准": 4, "详细": 5}


def route(brief, content="", *, scene="自动", style="自动", density="自动",
          motion="自动", transition="自动", theme=None, compare=False, defaults=None):
    defaults = defaults or {}
    if scene == "自动":
        scene = next((k for text in (brief, content[:160]) for k, v in SCENES.items()
                      if re.search(v[0], text)), "工作汇报")
    infer_theme = style == "自动"
    brief = preference_text(brief)
    if style == "自动":
        style = next((k for k in STYLES_BY_NAME if k in brief and "不要"+k not in brief
                      and (k!="创意" or re.search("创意风|创意主题|创意组|创意提案",brief))), "自动")
    if density == "自动":
        density = "精简" if re.search("精简|简短|少字", brief) else "详细" if "详细" in brief else "标准" if "标准密度" in brief else defaults.get("density", "标准")
    fallback = "标准" if scene in ("产品发布", "技术分享") else "轻量"
    playback = playback_settings(brief, defaults, "增强" if style=="炫酷" else fallback,
                                 motion=motion, transition=transition)
    if theme:
        theme = {v: k for k, v in NAMES.items()}.get(theme, theme)
        if theme not in NAMES:
            raise ValueError("未知主题 " + theme)
    elif infer_theme:
        theme = next((k for k, n in NAMES.items() if (n in brief and "不要"+n not in brief) or k in brief.lower()), None)
    if not theme and style in ("创意", "自动"):
        cues = {"avant-collage":"先锋拼贴|荧光绿|潮流拼贴|创意提案",
                "sunset-story":"落日剪影|落日插画|夕阳城市",
                "liquid-chrome":"银铬|银色金属|金属票根",
                "light-trails":"幻彩光轨|霓虹流光|霓虹光束"}
        theme = next((k for k,v in cues.items() if re.search(v,brief)
                      and not re.search(f"(?:不要|不用|避免)(?:{v})",brief)), None)
    if not theme and style == "自动":
        theme = defaults.get("theme")
        style = defaults.get("style", "自动")
    if style=="创意" and not theme:
        theme = {"产品发布":"liquid-chrome","图文展示":"sunset-story"}.get(scene,"light-trails")
    primary = theme or STYLES_BY_NAME.get(style, SCENES[scene][1])
    creative = "linen" if scene in ("图文展示", "学术研究") else "deep-aurora"
    choices = list(dict.fromkeys([primary, "swiss" if primary == "consult" else "consult",
                                  creative, "keynote", "linen"]))
    if primary in CREATIVE:
        return dict(scene=scene, style="创意", density=density, **playback, auto_charts=True,
                    themes=[primary]+[k for k in CREATIVE if k!=primary] if compare else [primary])
    return dict(scene=scene, style=style, density=density, **playback,
                themes=choices[:3 if compare else 1])


def units(text):
    return sum(1 if unicodedata.east_asian_width(c) in "WF" else .61 for c in text)


DATE = r"(?:(?:\d{4}\s*年\s*)?\d{1,2}\s*月\s*\d{1,2}\s*[日号]|\d{4}[-/.]\d{1,2}[-/.]\d{1,2})"
NUMBER = r"[+−-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:\s*(?:个百分点|万元|亿元|小时|分钟|毫秒|秒|个月|[a-zA-Zμ]+|[%％元年月日天家人次万亿件份]))?"
ATOM = re.compile(rf"(?:{DATE})(?:前|起|止)?|(?:{NUMBER})|[A-Za-z][A-Za-z0-9_./:+-]*")
ACTION = re.compile(rf"，(?=\s*(?:{DATE})(?:前|起|止|由|完成|提交|召开|启动|发布|确认|复核))")


def split_line(line, limit, *, prose=False):
    while units(line[:limit*2+2]) > limit:
        end = max(1, next(i for i in range(1, len(line)+1) if units(line[:i]) > limit)-1)
        cut = max((i+1 for i, c in enumerate(line[:end]) if c in "。！？；，、 "), default=0)
        if prose:
            stop = max((i+1 for i,c in enumerate(line[:end]) if c in "。！？；"),default=0)
            if stop >= end*.61:
                cut = stop
        if cut < end * .55:
            cut = end
        # Avoid separating a figure from its sign, unit or date components.
        atoms=list(ATOM.finditer(line[:end+48]))
        while 1<cut<len(line):
            protected=next((m for m in atoms if m.start()<cut<m.end()),None)
            if protected and protected.start()>0:
                cut=protected.start()
            elif protected and protected.end()<=end+12:
                cut=protected.end()
                break
            elif line[cut] in "。！？；，、：）】》”" or line[cut-1] in "（【《“":
                # If punctuation belongs to the first token, keep that token intact.
                if protected or any(m.start()==0 and m.end()==cut for m in atoms):
                    break
                cut-=1
            else:
                break
        yield line[:cut]
        line = line[cut:]
    if line:
        yield line


def blocks(sections,images=()):
    """Separate tables from prose while keeping a short lead with its table."""
    for heading, body in sections:
        pending = []
        for table, items in groupby(body,is_row):
            items = list(items)
            if not table:
                pending = items
                continue
            if len(pending) > 1 or pending and (pending[0] in images or units(pending[0]) > 55 or pending[0].startswith("【插图 ")):
                yield heading, pending
                pending = []
            yield heading, pending + items
            pending = []
        if pending or not body:
            yield heading, pending


def balanced(items, cap):
    count = max(1, (len(items)+cap-1)//cap)
    base, extra = divmod(len(items), count)
    start = 0
    for i in range(count):
        end = start + base + (i < extra)
        yield items[start:end]
        start = end


def table_pages(rows, cap):
    # Reserve the first column in each band so records stay identifiable.
    widths = [max(4, max(map(units,col))) for col in zip(*rows)]
    # Fill up to seven columns, then move trailing fields to an underfilled last band.
    limits_all = [min(18, int(v)+1) for v in widths]
    def fits(band):
        return len(band)<=7 and sum(limits_all[k] for k in band)<=50
    bands = [[0]]
    for j in range(1,len(widths)):
        if not fits(bands[-1]+[j]):
            bands.append([0])
        bands[-1].append(j)
    for index in range(len(bands)-1,0,-1):
        left,right = bands[index-1:index+1]
        while len(left)>len(right)+1 and fits(right+[left[-1]]):
            right.insert(1,left.pop())
    for band in bands:
        columns = [[row[j] for j in band] for row in rows]
        limits = [limits_all[j] for j in band]
        if any(units(c)>2*w-2 for c,w in zip(columns[0],limits)):
            raise ValueError("表头超过两行，请缩短列名「"+max(columns[0],key=units)[:16]+"…」")
        multi = any(units(c)>w for row in columns for c,w in zip(row,limits))
        records = []
        for row in columns[1:]:
            pieces = [list(split_line(c, 2*w-2)) or [""] for c,w in zip(row,limits)]
            for i in range(max(map(len,pieces))):
                records.append([part[i] if i<len(part) else (part[0] if j==0 and len(part)==1 else "")
                                for j,part in enumerate(pieces)])
        for chunk in balanced(records, min(cap,3) if multi else cap):
            yield [columns[0]]+chunk, limits if multi else None, band


def outline_lines(content):
    """Excel quotes multiline and tab-containing cells on the clipboard."""
    source = iter(content.splitlines())
    for raw in source:
        if "\t" not in raw:
            yield raw.strip()
            continue
        def record():
            yield raw+"\n"
            for continuation in source:
                yield continuation+"\n"
        try:
            cells = next(csv.reader(record(),delimiter="\t",strict=True))
        except csv.Error as exc:
            raise ValueError("表格单元格引号没有配对，请检查粘贴范围。") from exc
        clean = [re.sub(r"[\t\r\n]+"," ",c.strip()).replace("|","\\|") for c in cells]
        yield "|"+"|".join(clean)+"|"


def paginate(brief, content, plan, images=None):
    from _review import review_pages, omitted
    from _chart_requests import ChartRequests
    requests = ChartRequests(re.split(r"(?:原文|素材|原始数据|以下数据|材料)[：:]", brief, maxsplit=1)[0])
    images = images or {}
    if "![" in brief or any("![" in s and s.strip() not in images for s in content.splitlines()):
        raise ValueError("未绑定的 Markdown 配图。请用 --content 指定图片所在目录的大纲，并核对相对路径。")
    content = plain_outline(content)
    title, intro, sections = "", [], []
    for line in outline_lines(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]","",content)):
        if not line:
            continue
        if line in images:
            if sections and not sections[-1][1]:
                sections[-1][1].append(line)
            else:
                sections.append((sections[-1][0] if sections else title or "图文", [line]))
        elif line.startswith("# ") and not title and not sections:
            title = line[2:].strip()
        elif line.startswith("## "):
            sections.append((line[3:].strip(), []))
        else:
            (sections[-1][1] if sections else intro).append(line)
    if not title:
        named = re.search("《([^》]+)》", brief)
        title = named[1] if named else plan["scene"]
    if units(title)>60:
        title,*rest = split_line(title,52)
        intro = rest+intro
    if not content.strip():
        fact = split_brief(brief)
        if len(fact) == 2 and fact[1].strip():
            intro = [s.strip() for s in re.split(r"(?<=[。；])", fact[1]) if s.strip()]
    subtitle = intro.pop(0) if sections and intro and not intro[0].startswith(("|", "- ", "* ")) and units(intro[0]) <= 38 else ""
    if intro:
        sections.insert(0, ("要点", intro))
    scaffold = not sections
    if scaffold:
        sections = [(h, ["待补充 · " + h]) for h in SCENES[plan["scene"]][2].split()]
        subtitle = "内容提纲 · 待补充"
    pages = [dict(layout="cover", title=title, lines=[subtitle] if subtitle else [])]
    cap = DENSITIES[plan["density"]]
    for heading, body in blocks(sections,images):
        listed = any(re.match(r"^[-*]\s+", s) for s in body)
        if listed:
            body = [re.sub(r"^[-*]\s+", "", s) for s in body]
        if units(heading)>50:
            heading, *rest = split_line(heading, 44)
            if any(map(is_row,body)):
                for text in split_line("".join(rest),160):
                    pages.append(dict(layout="prose",title=heading,lines=[text],source=text,runs=[text],peak=0,note=""))
            else:
                body = body[:1]+rest+body[1:] if body and body[0] in images else rest+body
        if body and body[0] in images:
            marker, *body = body
            lines = [part for line in body for part in split_line(line, 40)]
            pages.append(dict(layout="photo",title=heading,lines=lines[:3],image=images[marker],image_marker=digest(marker)))
            body = lines[3:]
            if not body:
                continue
        note = ""
        if len(body) > 1 and units(body[0]) <= 55 and not relations.ordered(body):
            rest = body[1:]
            lead = not re.search(r"[：:|]", body[0])
            before_table = not body[0].startswith("|") and all(s.startswith("|") for s in rest)
            before_pairs = lead and len(rest)>=2 and all(re.match(r"^[^：:]{1,12}[：:]", s) for s in rest)
            if body[0].startswith("> ") or before_table or before_pairs:
                note, body = body[0].removeprefix("> "), rest
        sequence=relations.ordered(body)
        if sequence:
            mode,nodes=sequence
            for i,group in enumerate(balanced(nodes,6)):
                pages.append(dict(layout=mode,title=heading+("（续）" if i else ""),lines=group,note=note,ordered=True))
            continue
        table = bool(body) and all(s.startswith("|") and s.endswith("|") for s in body)
        if table:
            rows = parse_rows(body)
            if len(rows)<2:
                raise ValueError(f"「{heading}」表格需要表头和至少一行数据")
            if not rows or not 2 <= len(rows[0]) <= 24:
                raise ValueError(f"「{heading}」表格需要 2 至 24 列")
            for index,row in enumerate(rows,1):
                if len(row)!=len(rows[0]):
                    raise ValueError(f"「{heading}」表格第 {index} 行有 {len(row)} 列，表头有 {len(rows[0])} 列，请检查分隔符")
            from _quick_charts import chart_kind, simple_chart
            intent=plan.get("intent",{})
            explicit=intent.get("table_strategy") in ("summary","summary_appendix") or intent.get("summary_appendix")
            wanted=requests.for_table(len(pages)+1, heading, rows)
            automatic=plan.get("auto_charts",True) and not explicit and units(heading)<=30
            chart=chart_kind(rows) if (automatic or wanted) and wanted!="table" else None
            if wanted=="table":
                chart=None
            elif wanted and chart!=wanted:
                if wanted=="comparison" and chart=="trend":
                    chart="comparison"
                elif wanted=="trend":
                    kind=simple_chart(rows, automatic=True, prefer_line=True)
                    chart=kind if kind=="trend" else None
                else:
                    chart=None
            reason=[]
            if chart and chart!="bridge":
                pages.append(dict(layout=chart,title=heading,lines=rows,note=note,automatic=True,original_note=note))
                continue
            if automatic and not chart and 4<=len(rows)<=13 and 2<=len(rows[0])<=4 and any(re.search(r"\d",r[-1]) for r in rows[1:]):
                reason=["指标、顺序或标签不适合直接制图，保留明细表"]
            if not chart:
                parts = list(table_pages(rows,cap))
                compact=relations.compact_table(rows,parts,plan.get("intent",{}))
                if compact:
                    ref=f"table-{len(pages)}"
                    pages.append(dict(relations.summary(heading,rows,note),summary_rows=rows,summary_ref=ref))
                stats = overview(rows) if not compact and len(parts)>=3 else None
                if stats:
                    pages.append(dict(layout="overview",title=heading,lines=stats,note=note))
                for i,(group,limits,band) in enumerate(parts,1):
                    suffix = f"（{i}/{len(parts)}）" if len(parts)>1 else ""
                    pages.append(dict(layout="table",title=heading+suffix,lines=group,note=note,
                                      limits=limits,columns=band,fixes=reason.copy()))
                    if compact:
                        pages[-1].update(role="appendix",summary_ref=ref,table_slice=dict(index=i-1,cap=cap))
                continue
            groups = [rows]
        elif not listed and (any(units(line)>38 for line in body) or (
                len(body)>=4 and all(line.endswith(("。","？","！")) for line in body)
                and sum(map(units,body))>100)):
            if len(body)>1 and all(line.endswith(("。","？","！")) for line in body):
                # Keep the original line boundaries in the notes when pasting hard-wrapped prose.
                body=["\n".join(body)]
            limit = min(165,(cap+1)*30)
            passages = list(extract(body,limit,units,split_line,plan.get("full_text",False)))
            missing=omitted("\n".join(body),"".join("".join(runs) for _,runs,_ in passages))
            if missing:
                passages=list(extract(body,limit,units,split_line,True))
            for i,(source,runs,peak) in enumerate(passages):
                suffix = f"（{i+1}/{len(passages)}）" if len(passages)>1 else ""
                pages.append(dict(layout="prose",title=heading+suffix,lines=[source],
                                  runs=runs,peak=peak,note=note,source=source,
                                  fixes=(["恢复原段，避免提炼遗漏责任、期限或限制条件"] if missing else [])+
                                        (["按完整语句平衡长文分页"] if len(passages)>1 else [])))
            continue
        else:
            items=[part.strip() for s in body for part in (ACTION.split(s) if len(re.findall(DATE,s))>1 else [s])]
            # Physical line breaks belong to the renderer, never to the numbered list.
            lines = [item for item in items if item]
            longest = max(map(units, lines), default=0)
            row_cap = min(cap, 1 if longest > 100 else 2 if longest > 66 else 3 if longest > 38 else cap)
            groups = list(balanced(lines,row_cap))
        for i, group in enumerate(groups):
            layout = (chart or "table") if table else "rows"
            if not table and len(group) <= 1 and not (listed and group):
                layout = "focus"
                if re.fullmatch(r".{1,18}\s+[+−-]?[0-9.,]+%", heading):
                    layout = "metric"
                elif plan.get("style")=="创意" and re.fullmatch(r".{1,18}\s+[0-9.]+(?:倍|人次|小时|万元|家|天)",heading):
                    layout = "metric"
                elif pages[-1]["layout"] == "focus" and group and units(heading) <= 20:
                    layout = "split"
            elif not table and len(group) <= 3 and max(map(units, group)) <= 15:
                layout = "columns" if pages[-1]["layout"] != "columns" else "rows"
            if not table and 2 <= len(group) <= 4:
                pairs = [re.fullmatch(r"([^：:]{1,12})[：:]\s*([^：:]+)", line) for line in group]
                if all(pairs) and units(heading) <= 21 and max(map(units, group)) <= 38:
                    values = [re.fullmatch(r"[+]?((?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.\d+)?)\s*(万元|元|%|家|天|人|件|万)?", m[2]) for m in pairs]
                    if all(values) and len({m[2] for m in values}) == 1 and all(units(m[2]) <= 10 for m in pairs):
                        layout = "bars"
                    else:
                        layout = "ledger"
            if layout == "ledger" and relations.is_process(heading,group):
                layout = "process"
            if layout == "ledger" and len(group) == 2 and all(re.match(r"^\d+\s*月\s*\d+\s*日[：:]", item) for item in group):
                layout = "timeline"
            pages.append(dict(layout=layout, title=heading + ("（续）" if i else ""), lines=group, note=note))
    # Adjacent brief statements share a spread when both fit without shrinking.
    j = 1
    while j+1 < len(pages) and not scaffold:
        a, b = pages[j:j+2]
        if all(p["layout"] in ("focus", "split") and len(p["lines"]) == 1 and not p["note"]
               and units(p["title"]) <= 16 and units(p["lines"][0]) <= 25 for p in (a,b)):
            a.update(layout="paired", second=b["title"], lines=a["lines"]+b["lines"])
            pages.pop(j+1)
        j += 1
    plan["source_tables"]=verify_source_tables(sections,pages)
    pages.sort(key=lambda p:p.get("role")=="appendix")
    review_pages(pages,units)
    cadence_plan(pages)
    if plan.get("style") == "创意":
        spreads = (p for p in pages if p["layout"] in ("ledger","columns","rows","process"))
        for i, page in enumerate(spreads):
            page["creative_spread"] = i
    plan["request_warnings"] = list(requests.warnings(pages))
    return pages, scaffold
