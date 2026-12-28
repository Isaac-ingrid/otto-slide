"""Native automatic builds for the eight visual-style specimens.

The compiler emits surfaces first, then the heading, SVG paint order and body
text. Bind the chart steps to that order, never to shape IDs or the theme's
physical left/right order. Fail on unexpected structures instead of mistiming data.
"""
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from _edition_timing import NS, _timing
from _transitions import sample_transition_xml

# Cover motif, chart reveal, component duration, step spacing.
PROFILES = {
    "ice-fog":     ("wipe(up)", "wipe(left)", 490, 390),
    "mint-glass":  ("box(out)", "wipe(down)", 610, 450),
    "deep-aurora": ("wheel(1)", "box(out)", 560, 440),
    "titanium":    ("wipe(left)", "wipe(left)", 350, 325),
    "amber":       ("wheel(1)", "wipe(down)", 385, 345),
    "cobalt":      ("box(out)", "box(out)", 380, 310),
    "orchid":      ("wheel(1)", "circle(out)", 690, 490),
    "rose":        ("wipe(right)", "fade", 660, 520),
    "aurora-silk": ("wipe(up)", "wipe(up)", 720, 510),
}


def metadata(shape):
    return shape.find(".//p:cNvPr", NS)


def label(shape):
    return "".join(t.text or "" for t in shape.findall(".//a:t", NS))


def _group(tree, parts, title, new_id):
    """Identity child coordinates keep all text, connectors and paths editable."""
    if not parts:
        raise ValueError(f"Missing shapes for {title}")
    if len(parts) == 1:
        metadata(parts[0]).set("name", title)
        return int(metadata(parts[0]).get("id"))
    geom = ET.Element("{%s}xfrm" % NS["a"])
    bounds = {}
    extent = {}
    for axis in "xy":
        start = [int(s.find(".//a:off", NS).get(axis)) for s in parts]
        ends = [v + int(s.find(".//a:ext", NS).get("c" + axis)) for v, s in zip(start, parts)]
        bounds[axis] = str(min(start))
        extent["c"+axis] = str(max(1, max(ends)-min(start)))
    for tag, attrs in (("off", bounds), ("ext", extent), ("chOff", bounds), ("chExt", extent)):
        ET.SubElement(geom, "{%s}%s" % (NS["a"], tag), attrs)
    group = ET.fromstring(f'<p:grpSp xmlns:p="{NS["p"]}"><p:nvGrpSpPr>'
                          f'<p:cNvPr id="{new_id}" name="{title}"/><p:cNvGrpSpPr/><p:nvPr/>'
                          '</p:nvGrpSpPr><p:grpSpPr/></p:grpSp>')
    group.find("p:grpSpPr", NS).append(geom)
    tree.insert(list(tree).index(parts[0]), group)
    for part in parts:
        tree.remove(part)
        group.append(part)
    return new_id


def plan(tree, page, theme):
    motif, reveal, duration, gap = PROFILES[theme]
    shapes = list(tree)[2:]
    next_id = max(int(metadata(s).get("id")) for s in shapes) + 1
    names = [metadata(s).get("name", "") for s in shapes]
    surfaces = [s for s, n in zip(shapes, names) if n.startswith("Surface ")]
    svg = [s for s, n in zip(shapes, names) if n.startswith("SVG ")]
    text = [s for s, n in zip(shapes, names) if not n.startswith(("Surface ", "SVG "))]
    mast = next(i for i, s in enumerate(text) if label(s).startswith("SYSTEMS BRIEF"))
    body = text[mast+1:-1]  # exclude running title and folio
    expected = (0, None, 19, 0, 38, 6, 36, 31, 2)[page]
    if expected is not None and len(svg) != expected:
        raise ValueError(f"{theme} page {page}: unexpected SVG primitive count {len(svg)}")
    cues = []
    used = set()

    def add(title, parts, beat, effect="fade", length=None):
        nonlocal next_id
        if used.intersection(parts):
            raise ValueError(f"Duplicate motion for {title}")
        used.update(parts)
        target = _group(tree, parts, title, next_id)
        next_id += 1
        cues.append((round(beat * gap), length or duration, target, effect))

    def note(parts):
        add("导语", parts, .32)

    add("标题", text[:mast], 0)
    if page == 1:
        add("主视觉", svg, .12, motif, 1450 if motif == "wheel(1)" else 990)
        note(body[:-3])
        add("首屏指标", surfaces[4:5] + body[-3:], 1.2)
    elif page == 2:
        note(body[:-9])
        for j, (start, end) in enumerate(((0, 4), (6, 13), (15, 19))):
            t = .8 + j * 1.45
            if j:
                add(f"连接 {j}", svg[start-2:start], t-.48, "wipe(left)", 285)
            add(f"节点图标 {j+1}", svg[start:end], t, reveal)
            add(f"节点 {j+1}", surfaces[4+j*2:6+j*2] + body[-9:][j*3:j*3+3], t)
    elif page == 3:
        for j in range(3):
            add(f"证据 {j+1}", surfaces[4+5*j:9+5*j] + body[6*j:6*j+6], .62 + j*.85)
    elif page == 4:
        note(body)
        reverse = theme in {"rose", "titanium", "cobalt"}
        add("投影参考线", svg[:2], .45)
        for j in range(3):
            start = 2 + 13*j
            layer = svg[start:start+10]
            t = .8 + 1.24*j
            if j:
                add(f"层间连接 {j}", svg[start-3:start], t-.45, "wipe(up)", 315)
            add(f"层板 {j+1}", layer[:5], t, reveal)
            add(f"引线 {j+1}", layer[6:8], t+.16, "wipe(right)" if reverse else "wipe(left)", 360)
            add(f"层级与说明 {j+1}", layer[5:6] + layer[8:], t+.16)
    elif page == 5:
        note(body[:1])
        add("原流程", surfaces[4:5] + body[1:10], .7)
        add("分隔线", svg, 1.38, "wipe(up)", 530)
        add("改进流程", surfaces[5:8] + body[10:], 2.04)
    elif page == 6:
        note(body)
        # A right-hand dial concludes the pipeline; a left-hand dial introduces it.
        dial = 4.0 if theme in {"rose", "ice-fog", "aurora-silk", "cobalt"} else .52
        add("通过率刻度", svg[:3], dial, "wheel(1)" if theme != "rose" else "fade", 1050)
        add("仪表读数与说明", svg[3:6], dial+.13)
        # Signal paths stay separate from the text. Never wipe across a sentence.
        start_beat = .62 if dial > 1 else 1.18
        for j in range(3):
            start = 6 + 7*j
            t = start_beat + 1.44*j
            if j:
                add(f"信号线 {j}", svg[start-3:start], t-.48, "wipe(left)", 310)
            add(f"检查底板 {j+1}", svg[start:start+1], t, reveal)
            add(f"检查 {j+1}", svg[start+1:start+4], t)
            callout = svg[24+4*j:28+4*j]
            add(f"批注线 {j+1}", callout[:1], t+.23, "wipe(up)", 240)
            add(f"因果批注 {j+1}", callout[1:], t+.54)
    elif page == 7:
        note(body[:-2])
        add("图表标题", body[-2:], .47)
        add("横轴与周期", svg[:4] + svg[15:16], .62)
        waterfall_first = theme in {"ice-fog", "amber", "mint-glass", "rose"}
        trend, bars = (1.72, .74) if waterfall_first else (.8, 1.95)
        if theme in {"deep-aurora", "orchid"}:
            trend = bars = .94
        add("手工覆写曲线", svg[4:6], trend, "wipe(left)", 530)
        add("原冲突率", svg[6:7], trend+.38)
        add("改进曲线", svg[7:8], trend+.6, "wipe(left)", 780)
        add("拐点与解释", svg[8:13], trend+1.26)
        add("冲突率终值", svg[13:15], trend+1.95)
        for j in range(4):
            start = 16 + 4*j
            t = bars + .88*j
            if j:
                add(f"耗时连接 {j}", svg[start-1:start], t-.28, "wipe(left)", 190)
            add(f"耗时柱 {j+1}", svg[start+1:start+2], t,
                "fade" if theme == "rose" else
                "box(out)" if theme == "cobalt" else
                "wipe(up)" if j in (1, 2) else "wipe(down)")
            add(f"耗时数值与标签 {j+1}", svg[start:start+1]+svg[start+2:start+3], t)
    elif page == 8:
        # The QR and its quiet zone remain fixed throughout.
        note(body[:1])
        add("核验环境", body[1:3], .72)
        for j, (a,b) in enumerate(((3,5),(5,8),(8,11))):
            add(f"命令与结果 {j+1}", body[a:b], 1.1 + j*.79)
        add("交付说明", surfaces[8:9] + body[11:], 1.24)
    return cues


def animate_study(path: Path, theme: str):
    """Process only the compiler output for these eight bundled specimen slides."""
    for prefix, uri in NS.items():
        ET.register_namespace(prefix, uri)
    with TemporaryDirectory(dir=path.parent) as temp:
        result = Path(temp) / path.name
        with ZipFile(path) as source, ZipFile(result, "w") as dest:
            for item in source.infolist():
                data = source.read(item)
                match = re.fullmatch(r"ppt/slides/slide([1-8])\.xml", item.filename)
                if match:
                    root = ET.fromstring(data)
                    tree = root.find("p:cSld/p:spTree", NS)
                    cues = plan(tree, int(match[1]), theme)
                    for child in list(root):
                        if child.tag.split("}")[-1] in ("transition", "timing", "AlternateContent"):
                            root.remove(child)
                    effects = ET.fromstring(f'<root xmlns:p="{NS["p"]}">'
                                            f'{sample_transition_xml("study/"+theme, int(match[1]))}'
                                            f'{_timing(cues)}</root>')
                    root.extend(effects)
                    data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
                dest.writestr(item, data)
        result.replace(path)


def synchronized_copy(source: Path, dest: Path):
    """Retain the same editable components but give every build one common fade."""
    with ZipFile(source) as original, ZipFile(dest, "w") as output:
        for item in original.infolist():
            data = original.read(item)
            if re.fullmatch(r"ppt/slides/slide[1-8]\.xml", item.filename):
                root = ET.fromstring(data)
                timing = root.find("p:timing", NS)
                targets = dict.fromkeys(n.get("spid") for n in timing.findall(".//p:spTgt", NS))
                cues = [(0, 520, int(target), "fade") for target in targets]
                root.remove(timing)
                root.append(ET.fromstring(f'<root xmlns:p="{NS["p"]}">{_timing(cues)}</root>')[0])
                data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
            output.writestr(item, data)
