"""Reading order shared by HTML elements and editable slide objects."""
import _relations as relations
from _chart_motion import Cue
from _theme_direction import DIRECTIONS
from _edition_timing import NS
from _transitions import transition_xml
from _pptx_parts import EMU_PER_PX
from _creative import CREATIVE, choreography, LIGHT, PRESS, SUN, METAL

READING = ("prose","photo","overview","table", "process", "timeline", "cover", "metric")


def reading_cues(page, key, duration):
    layout = page["layout"]
    if not duration:
        return {}
    if relations.active(page):
        names=["heading","visual","table",*(f"part-{i}" for i in range(6))]
        return {name:Cue(i*130,285,"fade") for i,name in enumerate(names)}
    design = DIRECTIONS.get(key)
    if design and layout in ("ledger","rows","columns","focus","split"):
        rate = design.tempo * min(1.18,(duration/300)**.25)
        groups = {"heading":Cue(0,245,"fade")}
        for i in range(max(3,len(page["lines"]))):
            groups[f"part-{i}"]=Cue(round((195+i*design.stagger)*rate),round(350*rate),design.entrance)
        return art_cues(groups,design,rate)
    if layout not in READING:
        return choreography(key,page,duration,{}) if key in CREATIVE else {}
    rate = {"swiss": .90, "consult": 1, "deep-aurora": 1.08}.get(key, 1)
    if design:
        rate=design.tempo
    rate *= min(1.18, (duration/300)**.25)

    def cue(start, length, effect="fade"):
        return Cue(round(start*rate), round(length*rate), effect)

    groups = {}
    if layout == "cover":
        groups["rule"] = cue(45, 480, "wipe(down)" if key=="consult" else "wipe(right)")
        groups["title-0"] = cue(115, 455, "wipe(right)" if key=="swiss" else "fade")
        groups["title-1"] = cue(335, 455, "wipe(right)" if key=="swiss" else "fade")
        groups["credit"] = cue(710, 320)
    elif layout == "metric":
        groups["caption"] = cue(60, 310)
        groups["metric"] = cue(245, 460, "wipe(up)" if key=="swiss" else "fade")
        groups["rule"] = cue(480, 365, "wipe(right)")
        groups["detail"] = cue(645, 315)
        for i in range(3):
            groups[f"goal-{i}"] = cue(640+i*135, 295)
    elif layout in ("prose","photo","overview"):
        groups["heading"] = cue(45,300)
        groups["visual"] = cue(70,435)
        for i in range(5):
            groups[f"part-{i}"] = cue(230+i*(135 if layout=="overview" else 105),330)
    elif layout == "table":
        if page.get("continuation"):
            rate *= .72
        # Reveal one intact row at a time. Give totals a short pause.
        for index, row in enumerate(page["lines"]):
            total = index == len(page["lines"])-1 and row[0] in ("合计", "总计")
            groups[f"row-{index}"] = cue(145+index*(110+design.stagger//3 if design else 175)+(95 if total else 0), 250 if total else 205)
        start = groups["row-0"].start
        end = max(c.end for c in groups.values())
        groups["table"] = Cue(start, end-start, "wipe(down)")
    elif layout == "process":
        for i in range(len(page["lines"])):
            start = 170+i*405
            groups[f"step-{i}"] = cue(start, 280)
            if i+1 < len(page["lines"]):
                groups[f"arrow-{i}"] = cue(start+245, 160, "wipe(right)")
    else:
        groups["closing"] = cue(45, 340)
        groups["event-0"] = cue(285, 310)
        groups["path"] = cue(545, 430, "wipe(down)" if key=="consult" else "wipe(right)")
        groups["event-1"] = cue(975, 300)
        groups["summary"] = cue(1225, 345)
    if design:
        if layout in ("cover","metric"):
            art_cues(groups,design,rate)
            if layout=="cover":
                # On the photographic plates, let the headline settle before the supporting line.
                openings={"swiss":("wipe(right)",330),"consult":("wipe(up)",450),
                          "linen":("daybreak",735),"keynote":("fade",780),
                          "blue":("daybreak",540),"finance":("wipe(right)",545),
                          "ice-fog":("daybreak",670),"mint-glass":("fade",480),
                          "deep-aurora":("fade",780),"titanium":("wipe(right)",450),
                          "amber":("daybreak",720),"cobalt":("wipe(up)",390),
                          "orchid":("daybreak",620),"rose":("fade",690),"aurora-silk":("wipe(right)",590)}
                fx,length=openings.get(key,(design.entrance,415))
                groups["title-0"]=cue(95,length,fx)
                groups["title-1"]=cue(145+design.stagger,470,"fade" if key in openings else fx)
                if key in openings:
                    groups["credit"]=cue(740,380)
            else:
                groups["metric"]=cue(210,485,design.entrance)
        elif layout=="process":
            for i in range(len(page["lines"])):
                start=155+i*(design.stagger+135)
                groups[f"step-{i}"]=cue(start,335,design.entrance)
                if i+1<len(page["lines"]):
                    groups[f"arrow-{i}"]=cue(start+215,160,"wipe(right)")
        elif layout=="timeline":
            groups["path"]=cue(545,430,"wipe(down)" if design.closing=="list" else "wipe(right)")
            for i in range(2):
                groups[f"event-{i}"]=cue(285+i*690,325,design.entrance)
        elif layout=="photo":
            groups["visual"]=cue(65,510,design.entrance)
    return choreography(key,page,duration,groups) if key in CREATIVE else groups


def art_cues(groups,design,rate):
    effect={"orbit":"box(out)","silk":"wipe(right)","sun":"fade","alloy":"wipe(up)",
            "arch":"wipe(down)","beam":"wipe(up)","stage":"fade","glass":"wipe(up)"}
    for i in range(3):
        groups[f"art-{i}"]=Cue(round((75+i*design.stagger*.72)*rate),round(585*rate),
                               effect.get(design.opening,design.entrance))
    return groups


def attributes(groups, name):
    if not groups:
        return 'data-anim="none"'
    cue = groups[name]
    kind = {"wipe(right)":"wipe", "wipe(up)":"reveal-up", "wipe(down)":"reveal-down",
            "box(out)":"scale-in", "paper-row":"paper-row", "daybreak":"daybreak"}.get(cue.effect,"fade")
    return (f'data-anim="{kind}" data-reading-group="{name}" data-anim-order="1" '
            f'data-anim-delay="{cue.start}" data-anim-dur="{cue.duration}"')


def office_cues(root, groups, anchors, default_targets, default_duration, default_effect):
    """Match emitted text, grouped and SVG shapes by origin; no dependence on Office shape order."""
    assigned = {}
    if groups:
        for shape in root.find("p:cSld/p:spTree", NS):
            is_grp = shape.tag.endswith("}grpSp")
            identity = shape.find("p:nvGrpSpPr/p:cNvPr", NS) if is_grp else shape.find(".//p:cNvPr", NS)
            if identity is None:
                continue
            group = None
            if shape.find(".//a:tbl", NS) is not None:
                group = "table"
            elif anchors:
                if is_grp:
                    matched = []
                    for origin in shape.findall(".//p:spPr/a:xfrm/a:off", NS):
                        point = tuple(round(float(origin.get(axis))/EMU_PER_PX) for axis in ("x","y"))
                        if point in anchors:
                            matched.append(groups[anchors[point]])
                    if matched:
                        assigned[identity.get("id")] = min(matched, key=lambda c: c.start)
                        continue
                else:
                    origin = shape.find("p:spPr/a:xfrm/a:off", NS)
                    if origin is not None:
                        point = tuple(round(float(origin.get(axis))/EMU_PER_PX) for axis in ("x","y"))
                        group = anchors.get(point)
            if group:
                assigned[identity.get("id")] = groups[group]
    result = [(0, default_duration, target, default_effect)
              for target in default_targets if target not in assigned]
    result.extend((cue.start, cue.duration, target, cue.effect) for target, cue in assigned.items())
    return result


def page_transition(page, key, duration, last=False, *, override=None, entrances=False):
    if not duration:
        return "none", 0
    chapter = page["layout"] in ("cover", "metric")
    base = {"swiss": 270, "consult": 335, "deep-aurora": 425,
            LIGHT:430, PRESS:245, SUN:555, METAL:345}.get(key, 320)
    if key in DIRECTIONS:
        base=DIRECTIONS[key].transition
    speed = min(1.22, (duration/300)**.2)
    ms = round((base + (160 if last else 90 if chapter else 0))*speed)
    if page.get("continuation") and not last:
        ms = round(ms*.73)
    kind = "push" if key=="swiss" and page["layout"]=="metric" and not last else "fade"
    if key in ("cobalt","titanium","blue") and chapter and not last:
        kind="push"
    if key==PRESS and not last or key==METAL and chapter and not last:
        kind = "push"
    kind = {"淡入淡出":"fade", "推入":"push"}.get(override,kind)
    if entrances:
        # Office starts the timing tree after the transition. Keep that lead-in short
        # without flattening the different rhythms of sections and continuations.
        if kind=="push":
            ms = max(235, min(320, round(185 + ms*.18)))
        else:
            ms = max(150, min(210, round(110 + ms*.14)))
    return kind, ms
