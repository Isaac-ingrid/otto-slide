"""PowerPoint motion for the three sample books, on the original editable shapes."""
from copy import deepcopy
from _transitions import sample_transition_xml, edition_lead
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZipFile
import re

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
}
# Preset and subtype make the effects recognizable in the PowerPoint animation pane.
FILTERS = {
    "fade": (10, 0), "box(out)": (4, 32), "wheel(1)": (21, 1),
    "wipe(right)": (22, 2), "wipe(left)": (22, 8), "wipe(down)": (22, 4),
    "wipe(up)": (22, 1), "circle(out)": (6, 32),
}


def _photo_layer(slide, tree, canvas, next_id):
    """Move a background blip to the back of the shape stack without duplicating its media."""
    bg = slide.find("p:cSld/p:bg", NS)
    if bg is None:
        return
    fill = bg.find("p:bgPr/a:blipFill", NS)
    if fill is None:
        return
    w, h = canvas
    pic = ET.fromstring(f'''<p:pic xmlns:p="{NS['p']}" xmlns:a="{NS['a']}">
      <p:nvPicPr><p:cNvPr id="{next_id}" name="全幅照片 · 可替换"/>
      <p:cNvPicPr><a:picLocks noChangeAspect="1"/></p:cNvPicPr><p:nvPr/></p:nvPicPr>
      <p:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{w}" cy="{h}"/></a:xfrm>
      <a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>''')
    csld = slide.find("p:cSld", NS)
    pic.find(".//p:cNvPr", NS).set("descr", csld.get("name", ""))
    fill.tag = "{%s}blipFill" % NS["p"]
    pic.insert(1, fill)
    csld.remove(bg)
    tree.insert(2, pic)


def _separate_lines(tree, next_id):
    """Split compound SVG polylines; retain their stroke and rebase each bounding box."""
    for shape in list(tree):
        path = shape.find(".//a:custGeom/a:pathLst/a:path", NS)
        if path is None or len(path.findall("a:moveTo", NS)) < 2:
            continue
        if any(cmd.tag.split("}")[-1] not in ("moveTo", "lnTo") for cmd in path):
            continue
        groups = []
        for cmd in path:
            if cmd.tag.endswith("}moveTo"):
                groups.append([])
            groups[-1].append(cmd)
        idx = list(tree).index(shape)
        for j, commands in enumerate(groups):
            part = deepcopy(shape)
            props = part.find(".//p:cNvPr", NS)
            if j:
                props.set("id", str(next_id))
                next_id += 1
            props.set("name", f"引线 {j+1:02}")
            line = part.find(".//a:path", NS)
            line[:] = deepcopy(commands)
            points = line.findall(".//a:pt", NS)
            off = part.find(".//a:off", NS)
            ext = part.find(".//a:ext", NS)
            for axis, dim in (("x", "w"), ("y", "h")):
                values = [int(pt.get(axis)) for pt in points]
                lo, span = min(values), max(1, max(values) - min(values))
                ratio = int(ext.get("c"+axis)) / int(line.get(dim))
                off.set(axis, str(int(off.get(axis)) + round(lo * ratio)))
                ext.set("c"+axis, str(max(1, round(span * ratio))))
                line.set(dim, str(span))
                for pt, value in zip(points, values):
                    pt.set(axis, str(value - lo))
            tree.insert(idx + j, part)
        tree.remove(shape)


def _camera(shape, factor):
    # CSS starts enlarged and settles at 100%. Native emphasis is relative to
    # the editing rectangle. Add centered overscan, then shrink to the original bounds.
    off = shape.find(".//a:off", NS)
    ext = shape.find(".//a:ext", NS)
    for axis in ("x", "y"):
        size = int(ext.get("c"+axis))
        expanded = round(size * factor)
        off.set(axis, str(int(off.get(axis)) - (expanded-size)//2))
        ext.set("c"+axis, str(expanded))
    return round(100000 / factor)


def _cues(tree, book, number):
    lead = edition_lead(book,number)
    for delay,duration,target,effect in _book_cues(tree,book,number):
        yield max(0,delay-lead),duration,target,effect


def _book_cues(tree, book, number):
    """Each cue carries delay, duration, target ID and filter or scale in 1/1000 percent."""
    for shape in tree:
        props = shape.find(".//{*}cNvPr")
        pos = shape.find(".//{*}off")
        if props is None or pos is None:
            continue
        x, y = (int(pos.get(k)) / 6350 for k in ("x", "y"))
        if y >= 960:
            continue
        target = int(props.get("id"))
        name = props.get("name", "")
        picture = shape.tag.endswith("}pic")
        size = max((int(r.get("sz", 0)) for r in shape.findall(".//{*}rPr")), default=0)
        title = size >= 3000 or name.startswith("Title ")
        effect = "fade"
        if name.startswith("全幅照片"):
            if book == "coast":
                yield 0, 4800, target, _camera(shape, 1.055)
            elif book == "dial":
                yield 0, 1700, target, _camera(shape, 1.10)
            continue
        if book == "clay":
            delay, duration = (80, 560) if picture else (145 if title else 300, 440)
            if name.startswith("SVG "):
                delay = 160 + int(x // 430) * 105 + (170 if size else 0)
                if name.startswith(("SVG path", "SVG line")):
                    effect, duration = "wipe(right)", 540
        elif book == "dial":
            delay, duration = (140 if title else 310, 410)
            if picture:
                # Leave room for the copy during the aperture reveal.
                delay, duration, effect = 150, 840, "box(out)"
                yield delay, duration, target, _camera(shape, 1.065)
            elif name.startswith("引线"):
                order = int(name.split()[-1])
                if number == 3:
                    delay, duration = 720 + (order - 1) * 90, 490
                    # Wipe names denote the starting edge, so reveal out from the dial.
                    effect = "wipe(right)" if order == 1 else "wipe(left)"
                else:
                    delay, duration = 240, 500
                    effect = "wipe(right)" if order == 1 else "wipe(down)"
            elif number == 3 and name.startswith("SVG "):
                width = int(shape.find(".//a:ext", NS).get("cx")) / 6350
                if name.startswith("SVG rect"):
                    delay, duration, effect = 200, 720, "wipe(right)"
                elif name.startswith("SVG ellipse") and width > 200:
                    delay, duration, effect = (275 if width > 340 else 350), 720, "wheel(1)"
                elif size:
                    delay, duration = 1170 + round((y-420)*.56), 270
                else:
                    delay, duration = 665, 270
            elif number == 6 and name.startswith("SVG "):
                delay, duration = 370 + round(y / 3), 280
            elif number == 7 and y > 360:
                delay = 415 + (int((y - 360) // 150) * 125 if x > 900 else 0)
            elif number in (1, 2, 4):
                delay = 370 if title else 650 + max(0, int((y - 400) / 150)) * 110
        else:
            delay, duration = (760 if title else 1420, 1080 if title else 930)
            if picture:
                delay, duration = (750 if number == 6 and x > 900 else 80, 1150)
                yield delay, 3850, target, _camera(shape, 1.032)
            elif number == 6 and x > 900:
                delay += 310
        if y < 130 and name.startswith("TextBox"):
            delay = {"clay": 40, "dial": 140, "coast": 490}[book]
        yield delay, duration, target, effect


def _landing(effect, uid, duration, ref):
    """Local motion in fractions of the slide. Keep the authored resting point."""
    paths = {
        "drop-left": (-.054, -.102, .003, .007, -10),
        "drop-right": (.054, -.102, -.003, .007, 10),
        "paper-row": (-.022, -.025, .002, .003, 0),
        "daybreak": (0, .021, 0, 0, 0),
    }
    if effect not in paths:
        return ""
    x, y, dx, dy, angle = paths[effect]
    path = f"M {x} {y} L {dx} {dy} L 0 0 E"
    move = (f'<p:animMotion origin="layout" path="{path}" pathEditMode="relative">'
            f'<p:cBhvr additive="base"><p:cTn id="{uid+3}" dur="{duration}" decel="72000" fill="hold"/>'
            f'{ref}<p:attrNameLst><p:attrName>ppt_x</p:attrName><p:attrName>ppt_y</p:attrName>'
            '</p:attrNameLst></p:cBhvr></p:animMotion>')
    if angle:
        move += (f'<p:animRot from="{angle*60000}" to="0"><p:cBhvr additive="base">'
                 f'<p:cTn id="{uid+4}" dur="{duration}" decel="80000" fill="hold"/>{ref}'
                 '<p:attrNameLst><p:attrName>r</p:attrName></p:attrNameLst></p:cBhvr></p:animRot>')
    return move


def _timing(cues, *, chart_builds=None):
    # A single main sequence begins with the slide, without advancing on clicks.
    nodes, builds = [], []
    chart_builds = chart_builds or {}
    for shape, (kind, parts) in chart_builds.items():
        builds.append(f'<p:bldGraphic spid="{shape}" grpId="0"><p:bldSub>'
                      f'<a:bldChart bld="{kind}" animBg="0"/></p:bldSub></p:bldGraphic>')
        cues = [*cues, *((cue.start, cue.duration, (shape, kind, idx), cue.effect)
                         for idx, cue in enumerate(parts))]
    for i, (delay, duration, target, effect) in enumerate(sorted(cues, key=lambda c: (c[0], isinstance(c[3], int)))):
        uid = 5 + i * 5
        ref = f'<p:tgtEl><p:spTgt spid="{target}"/></p:tgtEl>'
        if isinstance(target, tuple):
            shape, kind, index = target
            ref = (f'<p:tgtEl><p:spTgt spid="{shape}"><p:graphicEl>'
                   f'<a:chart bldStep="{kind}" {kind}Idx="{index}"/>'
                   '</p:graphicEl></p:spTgt></p:tgtEl>')
        if isinstance(effect, int):
            nodes.append(
                f'<p:par><p:cTn id="{uid}" presetID="6" presetClass="emph" presetSubtype="0" '
                f'fill="hold" nodeType="withEffect"><p:stCondLst><p:cond delay="{delay}"/></p:stCondLst>'
                f'<p:childTnLst><p:animScale><p:cBhvr><p:cTn id="{uid+1}" dur="{duration}" decel="65000" '
                f'fill="hold"/>{ref}</p:cBhvr><p:by x="{effect}" y="{effect}"/></p:animScale>'
                '</p:childTnLst></p:cTn></p:par>'
            )
            continue
        landing = _landing(effect, uid, duration, ref)
        fade_duration = duration
        if landing:
            fade_duration = round(duration*(.92 if effect=="daybreak" else .34))
            effect = "fade"
        preset, subtype = FILTERS[effect]
        nodes.append(
            f'<p:par><p:cTn id="{uid}" presetID="{preset}" presetClass="entr" presetSubtype="{subtype}" '
            f'fill="hold" grpId="0" nodeType="withEffect"><p:stCondLst><p:cond delay="{delay}"/>'
            f'</p:stCondLst><p:childTnLst><p:set><p:cBhvr><p:cTn id="{uid+1}" dur="{duration}" fill="hold">'
            f'<p:stCondLst><p:cond delay="0"/></p:stCondLst></p:cTn>{ref}<p:attrNameLst>'
            '<p:attrName>style.visibility</p:attrName></p:attrNameLst></p:cBhvr>'
            f'<p:to><p:strVal val="visible"/></p:to></p:set><p:animEffect transition="in" filter="{effect}">'
            f'<p:cBhvr><p:cTn id="{uid+2}" dur="{fade_duration}"/>{ref}</p:cBhvr></p:animEffect>{landing}'
            '</p:childTnLst></p:cTn></p:par>'
        )
        if not isinstance(target, tuple):
            builds.append(f'<p:bldP spid="{target}" grpId="0"/>')
    return (
        '<p:timing><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot">'
        '<p:childTnLst><p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq">'
        '<p:childTnLst><p:par><p:cTn id="3" fill="hold"><p:stCondLst><p:cond delay="indefinite"/>'
        '<p:cond evt="onBegin" delay="0"><p:tn val="2"/></p:cond></p:stCondLst><p:childTnLst>'
        '<p:par><p:cTn id="4" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst><p:childTnLst>'
        + "".join(nodes) + '</p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn></p:par></p:childTnLst></p:cTn>'
        '<p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst>'
        '<p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst>'
        '</p:seq></p:childTnLst></p:cTn></p:par></p:tnLst><p:bldLst>' + "".join(builds) + '</p:bldLst></p:timing>'
    )


def animate_edition(path: Path, book: str) -> None:
    """Apply only to freshly compiled editions. Preserve all original media and shapes."""
    with TemporaryDirectory(dir=path.parent) as tmp:
        result = Path(tmp) / path.name
        with ZipFile(path) as original, ZipFile(result, "w") as output:
            for prefix, uri in NS.items():
                ET.register_namespace(prefix, uri)
            dims = ET.fromstring(original.read("ppt/presentation.xml")).find("p:sldSz", NS)
            canvas = tuple(int(dims.get(k)) for k in ("cx", "cy"))
            for item in original.infolist():
                data = original.read(item)
                match = re.fullmatch(r"ppt/slides/slide(\d+)\.xml", item.filename)
                if match:
                    number = int(match[1])
                    transition = sample_transition_xml(book, number)
                    slide = ET.fromstring(data)
                    tree = slide.find("p:cSld/p:spTree", NS)
                    next_id = 1 + max(int(n.get("id")) for n in tree.findall(".//p:cNvPr", NS))
                    _photo_layer(slide, tree, canvas, next_id)
                    if book == "dial" and number in (3, 6):
                        _separate_lines(tree, next_id + 1)
                    timing = _timing(_cues(tree, book, number))
                    for node in list(slide):
                        if node.tag.split("}")[-1] in ("timing", "transition", "AlternateContent"):
                            slide.remove(node)
                    motion = ET.fromstring(f'<root xmlns:p="{NS["p"]}">{transition}{timing}</root>')
                    slide.extend(motion)
                    data = ET.tostring(slide, encoding="utf-8", xml_declaration=True)
                output.writestr(item, data)
        result.replace(path)
