"""Local extractive editing. Keep original spans and their order, never synthesize facts."""
from collections import Counter
import re

FACT = re.compile(
    r"\d|[零〇一二三四五六七八九十百千万亿两半]{1,16}(?:"
    r"(?:楼|层|号|岁|折|年|月|周|日|天|点|时|分钟|小时|个|次|家|人|件|项|元|成|倍|份|公里|吨|例|名|种|批|页|组|轮|套|台|季度|万|亿|分之))"
    r"|[%％¥￥$]|每[天周月年季]|明[天早晚年]|本[周月季年]|下[周月季年]|昨日|今天|今晚|月底|年底|季度末|周[一二三四五六日天]|星期[一二三四五六日天]|第[零〇一二三四五六七八九十百千万亿两]+")
DECISION = re.compile(r"结论|决定|批准|否决|建议|要求|通过|拒绝|分别为|负责人|确认|同意|准许|驳回|撤回|撤销|禁止|核准|达成|批准|实验组|对照组|显著|局限|假设|证据|注意|警告|故障|原因|措施|影响|约束|改为|保留|承接|拒收|生效|失效|签署|负责人|须|严禁|计划|目标|关键|核心|优先|负责|截止|截至|到期|之前|务必|必须|需要|应当|承诺|下一步|执行|跟进|验收|交付|复核|上线|完成|负责人|待办|延期|暂停|风险|异常|问题|失败|损失|缺口|超出|下降|增长|提高|降低|取消|预计|估计|预测|同比|环比|数据|样本|口径")
QUALIFIER = re.compile(r"不|未|无(?!需)|仅|只限|除外|除非|若|如果|条件|前提|例外|仍|但|然而|而非|严禁|禁止|不得|避免|可能|尚|限制|依赖|否则|遇到|需经|以.{1,60}为准|[「」“”]|[：:]")
DEPENDENT = re.compile(r"^(?:这|此|该|其|它|他们|为此|因此|所以|其中|上述|前述|但|然而|同时|否则|由此|相应|基于|相比|以上|另有)")
HEADING = re.compile(r"^(?:第[一二三四五六七八九十\d]+[章节部分]|[一二三四五六七八九十]+[、.．]|[（(][一二三四五六七八九十]+[）)]|背景|现状|主要问题|结论|工作进展|风险与对策|后续安排|下一步计划|行动项|会议决议|项目进展|研究方法|研究结果|研究结论|注意事项|实施步骤|复盘与展望)")


def plain_outline(content):
    """Recognize stand-alone document titles and Chinese section markers conservatively."""
    lines = content.splitlines()
    if any(s.strip().startswith(("## ","# ")) for s in lines):
        return content
    used = [i for i,s in enumerate(lines) if s.strip()]
    if len(used)<2:
        return content
    first = used[0]
    for i in used[:-1]:
        line = lines[i].strip()
        if line.startswith("![") or len(line)>36 or re.search(r"[。，：:；！|【\t]",line):
            continue
        if i==first and re.search(r"(?:报告|总结|方案|纪要|手册|计划|记录|简报|复盘|培训|课程|笔记|作品集)$",line):
            lines[i]="# "+line
        elif HEADING.match(line) and (len(line)<=16 or re.match(r"^[一二三四五六七八九十]+、",line)):
            lines[i] = "## "+line
        elif i==first and not line.startswith(("#","-","*")) and (
            re.search(r"报告|总结|计划|方案|纪要|通报|手册|记录|复盘|介绍|指南|分析|周报|月报|课程|简报|调研|笔记|说明|作品集",line)
            or used[1]>first+1 or (len(line)<=22 and len(lines[used[1]])>=50)):
            lines[i] = "# "+line
    return "\n".join(lines)


def importance(text):
    return 5*bool(DECISION.search(text))+4*bool(FACT.search(text))+3*bool(QUALIFIER.search(text))


def sentences(text):
    return [s for s in re.split(r"(?<=[。！？])(?=[^”’」』）])|(?<=[。！？][”’」』])",text) if s]


def extract(lines, limit, units, split_line, full):
    """Each visible passage owns its preceding/following omitted text in presenter notes."""
    pieces = []
    for line in lines:
        if pieces:
            pieces[-1][1] += "\n"
            if not pieces[-1][0].endswith(("。","！","？","；")):
                pieces[-1][0] += "　"
        spans = sentences(line)
        scores = [importance(t) for t in spans]
        keep = set(range(len(spans)))
        if not full and units(line)>min(78,limit*.73) and len(spans)>=3:
            keep = {i for i,score in enumerate(scores) if score}
            keep.update((0,len(spans)-1))
            # Retain context when a sentence relies on its predecessor.
            for i in reversed(range(1,len(spans))):
                if i in keep and (DEPENDENT.match(spans[i].lstrip()) or spans[i-1].endswith(("：","？"))):
                    keep.add(i-1)
            for i in range(len(spans)-1):
                if re.match(r"^(若|如有|如果|除非|只要|当.+时|仅当|一旦)",spans[i].lstrip()):
                    keep.add(i+1)
            if not any(scores):
                # With no reliable signal, keep all information.
                keep = set(range(len(spans)))
        for i,span in enumerate(spans):
            if i not in keep:
                pieces[-1][1] += span
                continue
            for part in split_line(span,limit,prose=True):
                pieces.append([part.replace("\n",""),part])
    # Balance consecutive pages without crossing source boundaries or reordering facts.
    n=len(pieces)
    widths=[units(pair[0]) for pair in pieces]
    cost=[0]*(n+1)
    end=[0]*n
    for start in reversed(range(n)):
        width=0
        best=float("inf")
        for i in range(start,n):
            width+=widths[i]
            if width>limit+.01 and i>start:
                break
            score=cost[i+1]+1+((limit-width)/limit)**2
            if score<best:
                best,end[start]=score,i+1
        cost[start]=best
    start=0
    while start<n:
        pair=pieces[start:end[start]]
        visible=[p[0] for p in pair]
        source="".join(p[1] for p in pair).strip()
        peak=max(range(len(visible)),key=lambda i:importance(visible[i]))
        # Keep the strongest whole sentence distinct, with supporting copy in reading order.
        runs=["".join(visible[:peak]),visible[peak],"".join(visible[peak+1:])]
        if re.findall(r"\d+",source)!=re.findall(r"\d+","".join(runs)):
            # Never hide or combine numeric facts when joining passages.
            yield source,[source],0
        else:
            yield source,[s for s in runs if s.strip()],int(bool(runs[0].strip()))
        start=end[start]


def overview(rows):
    """Only count mutually exclusive labels. Do not total amounts, rates or subtotal rows."""
    if len(rows)<7 or any(not r[0] or re.search("总计|合计|小计",r[0]) for r in rows):
        return
    for j,name in enumerate(rows[0]):
        if name not in ("状态","进度状态","处理状态","当前状态","审核状态","优先级","风险等级","项目状态","处理结果"):
            continue
        counts=Counter(r[j] for r in rows[1:])
        if 2<=len(counts)<=4 and all(re.fullmatch(r"[\u4e00-\u9fffA-Za-z]{1,8}",v) for v in counts):
            return [("记录总数",str(len(rows)-1))]+[(k,str(v)) for k,v in counts.most_common()]


def cadence_plan(pages):
    for i,page in enumerate(pages):
        layout=page["layout"]
        if layout=="photo":
            page["reverse"]=i>0 and pages[i-1]["layout"]=="photo" and not pages[i-1].get("reverse")
        if layout=="table" and i and pages[i-1]["layout"]=="table":
            page["continuation"]=page["lines"][0]==pages[i-1]["lines"][0]
        if layout=="rows" and page["lines"]:
            scores=[importance(t) for t in page["lines"]]
            if max(scores)>min(scores):
                page["emphasis"]=scores.index(max(scores))
        if layout=="prose" and i==len(pages)-1:
            page["ending"]=True
