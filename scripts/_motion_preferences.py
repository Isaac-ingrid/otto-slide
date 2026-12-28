"""Resolve Chinese playback preferences separately from the slide content."""
import re

MOTIONS = {"无": 0, "轻量": 300, "标准": 460, "增强": 680}
TRANSITIONS = (*MOTIONS, "淡入淡出", "推入")
EFFECT = r"(?:动效|动画|动态效果)"
FLIP = r"(?:页面切换|切换页面|翻页|切页|换页|页间切换|幻灯片切换)"
SWITCH = rf"(?:{FLIP}(?:时|的)?(?:转场|动画|动效|效果)?|(?:页面|幻灯片|页间|页面间)?(?:转场|切换效果|切换动画|过渡动画|过渡效果)(?:动画|动效|效果)?)"
INSIDE = rf"(?:(?:页内|页面内|本页)的?(?:元素|内容)?(?:入场|出场|进场)?{EFFECT}?|(?:元素|组件|内容|文字和图形|入场|出场|进场)的?{EFFECT})"
OFF = r"别加|别用|别做|别|不要再加|不要再|不要|不需要|不用|不加|不做|不带|不想要|不开|关闭|取消|去掉|禁用|关掉|去除|移除|关了|无"
SOFT = r"(?:不要|不用|避免|不需要)(?:太多|过多|太强|复杂|太花哨|增强|强烈)的?|轻量|轻微|克制|简约一点|轻一点|轻点|简洁|收敛|弱一点|柔和|简单一点|减弱"
KEEP = r"保留|照旧|不变|沿用|维持|保持|继续用"
STYLE = r"淡入淡出|淡出淡入|淡化|渐变切换|淡入|推入|推进|平推|滑入"
ACTION = rf"(?:{SOFT}|{KEEP}|{OFF}|{STYLE}|标准|增强|强烈|强|开启|打开|恢复|启用|静态|关|开)"
SUBJECT = rf"(?:{SWITCH}|{INSIDE}|{EFFECT})"
# Consume a scoped instruction as a whole, so its 动画 suffix isn't a global request.
REQUEST = re.compile(
    rf"(?P<only>只(?:要|用|想要|做|留)?)?"
    rf"(?:(?P<before>{ACTION})(?:再|加|使用|做|有|任何|所有|全部|一切|的|原有的|原来的|原本的|一下)*(?P<subject>{SUBJECT})"
    rf"|(?P<first>{SUBJECT})(?:都|全部|就|还是|也|请|要|用|改成|换成|设置为|设为|选|调成|为|更|稍微|直接|给我|先)*(?P<after>{ACTION}))"
)


def split_brief(brief):
    """Keep setting labels such as 转场：关闭, stop at the start of the material."""
    brief = re.sub(rf"({SUBJECT})\s*[：:]\s*(?={ACTION})",r"\1",brief)
    return re.split(r"[：:]", brief, maxsplit=1)


def preference_text(brief):
    return split_brief(brief)[0]


def playback_request(text):
    """Return only requested settings. Specific instructions win over a global default."""
    both = {}
    scoped = {}
    for part in re.split(r"[，,。；;！!、\n]|但是|不过|同时", text):
        part = re.sub(r"[\s「」“”：:]", "", part)
        part = re.sub(rf"{FLIP}时?({OFF})(?:任何)?(?:动画|动效|效果)",r"\1转场",part)
        part = re.sub(r"(?:页内|页面内)(?:的)?(?:内容|元素|文字)?(?:都)?(?:别动|不动|不要动)$","关闭页内动画",part)
        part = re.sub(r"(?:过渡|切换)用(淡入淡出|推入)",r"转场用\1",part)
        if not part:
            continue
        if re.search(r"(?:全静态|静态版|完全静态|全部静态|纯静态|全都不动|全部不动|全程静态|整套静态|做成静态|全篇静态|[pP][pP][tT]静态|静态[pP][pP][tT])",part) or part=="静态":
            both.update(motion="无",transition="无")
        if re.search(r"硬切|直接切页|直接翻页|直接切换|不做过渡",part):
            scoped["transition"]="无"
        pair = rf"(?:转场(?:和|与|及)(?:页内)?{EFFECT}|(?:页内)?{EFFECT}(?:和|与|及)转场)"
        if re.search(rf"(?:{OFF})(?:所有)?{pair}|{pair}(?:都|全部|全)?(?:{OFF})",part):
            scoped.update(motion="无",transition="无")
            continue
        matches = list(REQUEST.finditer(part))
        for m in matches:
            action = m["before"] or m["after"]
            subject = m["subject"] or m["first"]
            key = "transition" if re.fullmatch(SWITCH,subject) else "motion"
            generic = re.fullmatch(EFFECT,subject)
            if m["only"] and not re.fullmatch(OFF,action) and action not in ("关","静态"):
                scoped["motion" if key=="transition" else "transition"]="无"
            if re.fullmatch(KEEP,action):
                # Retain the existing level if enabled, otherwise restore the normal level.
                value = "保留"
            elif re.fullmatch(SOFT,action):
                value = "轻量"
            elif re.fullmatch(OFF,action) or action in ("关","静态"):
                value = "无"
                if generic and not m["only"]:
                    both.update(motion=value,transition=value)
                    continue
            elif key=="transition" and re.fullmatch(STYLE,action):
                value = "推入" if action in ("推入","推进","平推","滑入") else "淡入淡出"
            elif action in ("增强","强","强烈"):
                value = "增强"
            else:
                value = "标准"
            scoped[key]=value
        if not matches:
            if re.search(r"只(?:要|用|留)?(?:转场|翻页效果)$",part):
                scoped.update(transition="保留",motion="无")
            elif re.search(r"只(?:要|用|留)?(?:页内)?(?:动效|动画)$",part):
                scoped.update(motion="保留",transition="无")
            elif re.search("轻量|克制|轻微",part):
                scoped["motion"]="轻量"
            elif "增强" in part:
                scoped["motion"]="增强"
    return {**both,**scoped}


def playback_settings(text, defaults, fallback="轻量", *, motion="自动", transition="自动"):
    """Existing templates without a transition used the same level for both channels."""
    requested = playback_request(text)
    old = defaults.get("motion",fallback)
    result = {}
    for key, explicit, previous in (("motion",motion,old),
                                    ("transition",transition,defaults.get("transition",old))):
        value = explicit if explicit!="自动" else requested.get(key,previous)
        if value=="保留":
            value = previous if previous!="无" else "标准"
        result[key] = value
    return result
