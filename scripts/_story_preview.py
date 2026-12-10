"""Render the optional three-page story comparison; no browser needed to generate it."""
from __future__ import annotations

from html import escape
import json
import math
from pathlib import Path
from string import Template

from deck_shell import _build_font_faces

_ASSETS = Path(__file__).resolve().parents[1] / 'assets' / 'previews'
_TEXT_FIELDS = ('kicker', 'title', 'subtitle', 'metric', 'metric_label',
                'evidence_title', 'unit', 'source', 'conclusion', 'takeaway')
_DIRECTIONS = (
    ('Editorial / 编辑出版', '暖纸、衬线、细规则线', 'Warm paper, serif type, fine rules'),
    ('Research / 研究简报', '浅色精密网格、横向条形图', 'Light grid, horizontal bars'),
    ('Stage / 产品发布', '暗底、高对比数字、纵向柱图', 'Dark stage, bold numerals, vertical bars'),
)
DIRECTION_NAMES = tuple(direction[0] for direction in _DIRECTIONS)


def load_story(path: Path) -> dict:
    """Validate author-provided copy and a short zero-based comparison series."""
    try:
        story = json.loads(path.read_text(encoding='utf-8-sig'))
    except OSError as exc:
        raise ValueError(f'Cannot read story: {exc}') from exc
    if not isinstance(story, dict):
        raise ValueError('Story must be a JSON object')
    if story.get('lang', 'en') not in ('en', 'zh-CN'):
        raise ValueError('Story lang must be en or zh-CN')
    for key in _TEXT_FIELDS:
        _require_text(story, key)
    observations = story.get('observations')
    if not isinstance(observations, list) or not 2 <= len(observations) <= 4:
        raise ValueError('Story must include 2–4 observations')
    for row in observations:
        if not isinstance(row, dict):
            raise ValueError('Each observation must be an object')
        _require_text(row, 'label')
        _require_text(row, 'display')
        try:
            value = row.get('value')
            valid = type(value) in (int, float) and math.isfinite(value) and value >= 0
        except OverflowError:
            valid = False
        if not valid:
            raise ValueError('Observation value must be a finite nonnegative number')
    if not any(row['value'] > 0 for row in observations):
        raise ValueError('At least one observation value must be positive')
    highlight = story.get('highlight')
    if type(highlight) is not int or not 0 <= highlight < len(observations):
        raise ValueError('Story highlight must be a zero-based observation index')
    return story


def _require_text(obj: dict, key: str) -> None:
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'Story field {key!r} must be nonempty text')


def _render_direction(story: dict, option: dict, idx: int, labels: tuple[str, ...]) -> str:
    cover_label, evidence_label, end_label, zoom_label, highlight_label = labels
    title = escape(option['badge'])
    text = {k: escape(story[k]) for k in _TEXT_FIELDS}
    theme = option['theme']
    _, heading, body, num, _ = _build_font_faces(option['font_style'])
    custom = {k: theme[k] for k in ('bg', 'ink', 'ink_muted', 'accent', 'border')}
    custom.update(heading=heading, body=body, num=num)
    style = escape(';'.join(f'--{k}:{v}' for k, v in custom.items()))

    rows = []
    max_value = max(row['value'] for row in story['observations'])
    for order, row in enumerate(story['observations']):
        featured = order == story['highlight']
        marker = f'<span class="visually-hidden"> · {highlight_label}</span>' if featured else ''
        extent = 100 * (row['value'] / max_value)
        rows.append(f'''<li class="observation{' featured' if featured else ''}" style="--extent:{extent:.6f}%">
          <span class="period">{escape(row['label'])}{marker}</span>
          <span class="bar-slot" aria-hidden="true"><i></i></span>
          <strong class="reading">{escape(row['display'])}</strong>
        </li>''')

    def frame(role, number, label, content):
        name = escape(f'{zoom_label} · {title} · {label}')
        return f'''<figure class="specimen">
      <figcaption><span>{number}</span> {label}</figcaption>
      <div class="viewport">
        <article class="slide {role}" data-page="{role}">
          <div class="folio"><span>{text['kicker']}</span><span>{number} / 03</span></div>
          {content}
        </article>
        <button type="button" class="open" aria-label="{name}" aria-haspopup="dialog" data-label="{escape(label)}"><span aria-hidden="true">↗</span></button>
      </div>
    </figure>'''

    cover = frame('cover', '01', cover_label, f'''
      <div class="cover-copy"><h3>{text['title']}</h3><p>{text['subtitle']}</p></div>
      <div class="metric"><strong>{text['metric']}</strong><span>{text['metric_label']}</span></div>''')
    evidence = frame('evidence', '02', evidence_label, f'''
      <div class="evidence-heading"><h3>{text['evidence_title']}</h3><span>{text['unit']}</span></div>
      <ul class="observations" role="list">{''.join(rows)}</ul><p class="source">{text['source']}</p>''')
    end = frame('conclusion', '03', end_label, f'''
      <div class="takeaway"><h3>{text['conclusion']}</h3><p>{text['takeaway']}</p></div>''')
    caption = _DIRECTIONS[idx][1 if story.get('lang') == 'zh-CN' else 2]
    return f'''<section class="direction {('editorial', 'research', 'stage')[idx]}" data-opt="{option['id']}" style="{style}">
      <header class="direction-head"><span class="index">{chr(65 + idx)}</span><div><h2>{title}</h2><p>{caption}</p></div></header>
      {cover}{evidence}{end}
    </section>'''


def render_story(story: dict, options: list[dict]) -> str:
    zh = story.get('lang') == 'zh-CN'
    labels = ('封面', '核心证据', '结论', '放大', '重点') if zh else (
        'Cover', 'Evidence', 'Conclusion', 'Enlarge', 'Highlight')
    directions = ''.join(_render_direction(story, opt, i, labels)
                         for i, opt in enumerate(options))
    template = Template((_ASSETS / 'story-board.html').read_text(encoding='utf-8'))
    return template.substitute(
        lang='zh-CN' if zh else 'en', title=escape(story['title']), directions=directions,
        font_faces=_build_font_faces('sans')[0],
        heading='同题，三种讲法' if zh else 'One story, three visual directions',
        intro=('同一份内容，不同的阅读顺序与节奏。点击任一页放大比较。' if zh else
               'Compare layout, reading order, and rhythm with identical content. Select any slide to enlarge it.'),
        close='关闭预览' if zh else 'Close preview',
    )
