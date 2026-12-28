"""Cross-check the original table stream before handing pages to either exporter."""
from itertools import groupby
import re


def is_row(line):
    return line.startswith("|") and line.endswith("|")


def parse_rows(lines):
    return [[cell.strip().replace(r"\|","|") for cell in re.split(r"(?<!\\)\|",line[1:-1])]
            for line in lines if not re.fullmatch(r"\|(?: *:?-{3,}:? *\|)+",line)]


def verify_source_tables(sections,pages):
    """Read the input independently of blocks(). Reassemble split rows and repeated index columns."""
    from _quick_charts import CHARTS
    data=iter(p for p in pages if p["layout"] in ("table",*CHARTS))
    page=next(data,None)
    tables=cells=0
    for title,body in sections:
        for table,lines in groupby(body,is_row):
            if not table:
                continue
            source=parse_rows(lines)
            error=f"「{title}」的原始表格与分页结果不一致，请核对表头、行列和数值。"
            if not source or page is None:
                raise ValueError(error)
            tables+=1
            cells+=sum(len(r) for r in source)
            if page["layout"] in CHARTS:
                if page["lines"]!=source:
                    raise ValueError(error)
                page=next(data,None)
                continue
            # Column zero is the row label and appears in every horizontal band.
            col=1
            while col<len(source[0]):
                if not page or page["layout"]!="table":
                    raise ValueError(error)
                band=page.get("columns",[])
                if (len(band)<2 or band!=[0,*range(col,col+len(band)-1)]
                        or band[-1]>=len(source[0])):
                    raise ValueError(error)
                header=[source[0][j] for j in band]
                row=1
                parts=[""]*len(band)
                while row<len(source):
                    if (not page or page.get("columns")!=band or len(page["lines"])<2
                            or page["lines"][0]!=header):
                        raise ValueError(error)
                    for fragment in page["lines"][1:]:
                        if row>=len(source) or len(fragment)!=len(band):
                            raise ValueError(error)
                        expected=[source[row][j] for j in band]
                        for i,value in enumerate(fragment):
                            if i==0 and parts[0]==expected[0] and value==parts[0]:
                                continue
                            parts[i]+=value
                            if not expected[i].startswith(parts[i]):
                                raise ValueError(error)
                        if parts==expected:
                            row+=1
                            parts=[""]*len(band)
                    page=next(data,None)
                col=band[-1]+1
    if page is not None:
        raise ValueError("分页后出现了原稿没有的表格或图表。")
    return dict(tables=tables,cells=cells)
