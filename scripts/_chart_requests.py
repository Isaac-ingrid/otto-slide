"""Conservative chart instructions for the quick outline workflow."""
import re

LABELS = {"trend": "折线图", "comparison": "柱状图", "bridge": "瀑布图", "table": "表格"}
_KIND = re.compile(r"折线(?:图)?|柱(?:形|状)图|瀑布图|原生表格|表格|明细表")
_NUMBER = r"(?:\d{1,3}|[一二两三四五六七八九十]{1,3})"
_PAGE = re.compile(r"第\s*(" + _NUMBER + r")\s*页")
_COUNT = re.compile(r"(?:共|做|生成|输出|制作|控制在|做一份|做成|要|需要|^)\s*(" + _NUMBER + r")\s*页(?![以之]内|左右|至|到)")


def _integer(text):
    if text.isdigit():
        return int(text)
    digits = "一二三四五六七八九"
    def unit(s):
        return digits.find(s.replace("两", "二")) + 1 if s else 0
    tens, sep, ones = text.partition("十")
    return (unit(tens) or 1) * 10 + unit(ones) if sep else unit(tens)


_NEGATIVE = re.compile(r"(?:不(?:要|用|做|需要|画)|避免|取消|去掉|别)(?:用|做|画|生成|使用)?\s*$")


def _kinds(text, *, exclude=False):
    for m in _KIND.finditer(text):
        if bool(_NEGATIVE.search(text[:m.start()])) != exclude:
            continue
        yield {"折": "trend", "柱": "comparison", "瀑": "bridge"}.get(m[0][0], "table")


class ChartRequests:
    def __init__(self, brief):
        count = _COUNT.search(brief)
        self.total = _integer(count[1]) if count else None
        self.pages = {}
        parts = _PAGE.split(brief)
        self.general = list(dict.fromkeys(_kinds(parts[0])))
        self.excluded = {0: set(_kinds(parts[0], exclude=True))}
        for number, block in zip(parts[1::2], parts[2::2]):
            # Instructions for a specific slide take precedence over a deck-wide hint.
            self.excluded[_integer(number)] = set(_kinds(block, exclude=True))
            kind = next(_kinds(block), None)
            if kind:
                self.pages[_integer(number)] = kind

    def for_table(self, number, heading, rows):
        """Do not reinterpret every numeric table when only one chart is requested."""
        from _quick_charts import simple_chart
        if number in self.pages:
            return self.pages[number]
        blocked = self.excluded[0] | self.excluded.get(number, set())
        if self.general == ["table"]:
            return "table"
        named = next(_kinds(heading), None)
        if named and named not in blocked:
            return named
        candidate = simple_chart(rows, prefer_line="trend" in self.general)
        if candidate in blocked or ("bridge" in blocked and "增量" in rows[0][-1]):
            return "table"
        if not self.general and candidate == "trend" and len(rows[0]) == 2:
            return candidate
        for kind in self.general:
            if kind == candidate or (kind == "comparison" and candidate == "trend" and "table" not in self.general):
                return kind
        return "table" if "table" in self.general else None

    def warnings(self, pages):
        layouts = [p["layout"] for p in pages]
        if self.total and len(pages) != self.total:
            yield f"要求 {self.total} 页，实际 {len(pages)} 页。已保留原始数据，请核对分页。"
        for i, kind in self.pages.items():
            if not 1 <= i <= len(layouts) or layouts[i-1] != kind:
                yield f"第 {i} 页未生成要求的{LABELS[kind]}，请检查页码、时间顺序、单位和缺失值。"
        for kind in self.general:
            if kind not in layouts and kind not in self.pages.values():
                yield f"未生成要求的{LABELS[kind]}，请检查数据格式和单位。"
