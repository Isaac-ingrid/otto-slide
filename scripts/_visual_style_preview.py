#!/usr/bin/env python3
"""9-preset x 8-page 16:9 visual_style preview board generator."""
from __future__ import annotations

import html as html_lib
import json
from pathlib import Path
from typing import Any

import _icon_catalog as icat
from _pptx_steps import _collect_declared_ids, _rewrite_html_id_refs
from _qr_svg import expand_data_qrs
from _visual_styles import publish_style_assets, style_components
from _style_composition import compose_fragment
import deck_shell as ds

_VS_ROOT = Path(__file__).resolve().parents[1] / "assets" / "visual-styles"
_PAGES: tuple[tuple[str, str, str, str], ...] = (
    ("cover", "cover", "01 · 封面", "s01-signal-cover.html"),
    ("diagram", "diagram", "02 · 流程", "s02-icon-flow.html"),
    ("reading", "reading", "03 · 阅读", "s03-evidence-thesis.html"),
    ("stack", "diagram", "04 · 分层架构", "s04-spatial-stack.html"),
    ("compare", "reading", "05 · 前后对比", "s05-light-seam-compare.html"),
    ("checks", "diagram", "06 · 检索检查", "s06-pulse-telemetry.html"),
    ("data", "reading", "07 · 数据拆解", "s07-data-direct-callout.html"),
    ("closing", "reading", "08 · 核验交付", "s08-terminal-qr-closing.html"),
)
_ROLES = list(dict.fromkeys(role for _, role, _, _ in _PAGES))
_STYLE_NOTES: dict[str, str] = {
    "ice-fog": "冰雾 · 图层展开，流程靠左，右侧概括",
    "mint-glass": "薄荷玻璃 · 图形轻浮，居中标题，圆角分组",
    "deep-aurora": "深空极光 · 轨道旋转，左文右图，三栏证据",
    "titanium": "石墨钛金 · 分段扫描，纵向流程，工程清单",
    "amber": "琥珀信标 · 表盘回转，流程与数据逐级升高",
    "cobalt": "钴蓝电场 · 方框纵深，粗体标题，大图标流程",
    "orchid": "雾紫光谱 · 花瓣旋转，标题分列，中间步骤抬高",
    "rose": "玫瑰铜 · 拱形描线，宋体标题，左侧条目与右侧提问",
    "aurora-silk": "极光丝绸 · 波纹起伏，宽幅标题，分行阅读",
}


def _namespace_fragment_ids(raw_html: str, prefix: str) -> str:
    expanded = expand_data_qrs(icat.expand_data_icons(raw_html))
    declared = _collect_declared_ids(expanded)
    if not declared:
        return expanded
    return _rewrite_html_id_refs(expanded, {oid: f"{prefix}-{oid}" for oid in declared})


def generate_visual_styles_preview(
    out_path: Path,
    *,
    title: str = "otto-slide Visual Style Presets",
    ratio: str = "16:9",
    deck_links: bool = False,
) -> dict[str, Any]:
    """Render all 9 opt-in `visual_style` presets across cover/diagram/reading roles."""
    canvas_w, canvas_h, ratio_str = ds.resolve_canvas_dimensions(ratio=ratio)
    if canvas_w * 9 != canvas_h * 16:
        raise ValueError("--visual-styles requires a 16:9 canvas")

    catalog: dict[str, dict[str, Any]] = json.loads((_VS_ROOT / "catalog.json").read_text(encoding="utf-8"))
    components_css = style_components()
    font_faces_css, disp_stack, body_stack, num_stack, mono_stack = ds._build_font_faces("sans")

    role_fragments: dict[str, str] = {}
    for idx, (page, _, _, fname) in enumerate(_PAGES, start=1):
        frag_path = _VS_ROOT / "layouts" / fname
        parsed = ds.parse_slide_fragment_html(
            frag_path.read_text(encoding="utf-8"), default_slide_number=idx, source_name=fname
        )
        role_fragments[page] = str(parsed["html"])

    assets: dict[str, bytes] = {}
    options_summary: list[dict[str, Any]] = []
    cards_html: list[str] = []
    clean_title = (title or "otto-slide Visual Style Presets").strip()

    for style_key, entry in catalog.items():
        st_title = str(entry["title"])
        motif = str(entry.get("motif") or "aurora")
        t_cfg: dict[str, str] = dict(entry["theme"])
        pol = str(t_cfg.get("polarity") or "light")
        acc2_val = str(t_cfg.get("accent_2") or t_cfg["accent"])
        theme_snippet_obj = {
            "visual_style": style_key,
            "title": clean_title,
            "lang": "zh-CN",
            "motion": "cinematic" if style_key in ("deep-aurora", "aurora-silk", "cobalt") else "refined",
        }
        if motif == "silk":
            theme_snippet_obj["ambient"] = "webgl-silk"
        theme_json_compact = json.dumps(theme_snippet_obj, ensure_ascii=False)
        options_summary.append({
            "id": style_key,
            "badge": f"{st_title} ({style_key})",
            "title": st_title,
            "motif": motif,
            "polarity": pol,
            "roles": _ROLES,
            "theme": theme_snippet_obj,
            "tokens": t_cfg,
        })

        token_vars = (
            f"--bg:{t_cfg['bg']};--ink:{t_cfg['ink']};--ink-muted:{t_cfg['ink_muted']};"
            f"--accent:{t_cfg['accent']};--accent-2:{acc2_val};--surface:{t_cfg['surface']};--border:{t_cfg['border']};"
        )
        triptych_cols: list[str] = []
        for page, role, role_badge, _ in _PAGES:
            rel_plate = f"media/otto-styles/{style_key}/{role}.png"
            assets[rel_plate] = (_VS_ROOT / style_key / f"{role}.png").read_bytes()
            ns_inner = _namespace_fragment_ids(compose_fragment(role_fragments[page], style_key), f"vsp-{style_key}-{page}")
            zoom_label = f"{st_title} · {role_badge}"
            triptych_cols.append(f"""          <div class="role-cell">
            <div class="role-cap"><span>{html_lib.escape(role_badge)}</span><code>visual_role: "{role}"</code></div>
            <div class="vs-vp js-vs-zoom" data-label="{html_lib.escape(zoom_label, quote=True)}" role="button" tabindex="0" aria-label="放大检视 {html_lib.escape(zoom_label, quote=True)}">
              <div class="vs-scale vs-stage-canvas" data-design="{style_key}" data-polarity="{html_lib.escape(pol, quote=True)}" data-role="{page}" style="{html_lib.escape(token_vars, quote=True)}background-color:{html_lib.escape(t_cfg['bg'], quote=True)};background-image:url('{rel_plate}');background-size:cover;background-position:center;">
{ns_inner}
              </div>
            </div>
          </div>""")

        swatches = "".join(
            f'<span class="sw" style="background:{html_lib.escape(t_cfg[k], quote=True)}" title="{k}: {html_lib.escape(t_cfg[k], quote=True)}"></span>'
            for k in ("bg", "accent", "accent_2", "ink", "ink_muted", "border")
            if k in t_cfg
        )
        note_txt = _STYLE_NOTES.get(style_key, "")
        links = ""
        if deck_links:
            links = (f'<a class="t-btn" target="_blank" rel="noopener" href="{style_key}/index.html">播放 HTML</a>'
                     f'<a class="t-btn" href="{style_key}/slides.pptx" download>分步 PPTX</a>'
                     f'<a class="t-btn" href="{style_key}/sync.pptx" download>同步 PPTX</a>')
        cards_html.append(f"""      <section class="preset-card" data-visual-style="{html_lib.escape(style_key, quote=True)}" data-polarity="{html_lib.escape(pol, quote=True)}">
        <header class="preset-head">
          <div>
            <div class="preset-title-row">
              <h2>{html_lib.escape(st_title)}</h2>
              <code class="slug-pill">{html_lib.escape(style_key)}</code>
              <span class="pol-pill pol-{html_lib.escape(pol, quote=True)}">{html_lib.escape(pol.upper())}</span>
              <span class="sw-group">{swatches}</span>
            </div>
            <p class="preset-note">{html_lib.escape(note_txt)}</p>
          </div>
          <div class="copy-box">{links}
            <code class="theme-code">{html_lib.escape(theme_json_compact)}</code>
            <button type="button" class="copy-btn js-copy-theme" data-theme-json="{html_lib.escape(theme_json_compact, quote=True)}">复制 theme.json</button>
          </div>
        </header>
        <div class="triptych-grid">
{chr(10).join(triptych_cols)}
        </div>
      </section>""")

    page_options = "".join(f'<option value="{key}">{label}</option>' for key, _, label, _ in _PAGES)
    page_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html_lib.escape(clean_title)} — {len(catalog)} Visual Styles &times; 8 Slides</title>
  <link rel="icon" href="data:," />
  <style>
{font_faces_css}
    :root {{
      --bg: #0f1218;
      --ink: #ecf0f7;
      --ink-muted: #9aa5b8;
      --accent: #7aa2f7;
      --card: #161c26;
      --border: rgba(236, 240, 247, 0.15);
      --font-display: {disp_stack};
      --font-sans: {body_stack};
      --font-num: {num_stack};
      --font-mono: {mono_stack};
    }}
    *, *::before, *::after {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      background: var(--bg);
      color: var(--ink);
      font-family: var(--font-sans);
      -webkit-font-smoothing: antialiased;
    }}
    body.is-grayscale .vs-vp {{ filter: grayscale(100%); }}
    .topbar {{
      position: sticky;
      top: 0;
      z-index: 50;
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 16px;
      padding: 18px 36px;
      background: rgba(15, 18, 24, 0.90);
      backdrop-filter: blur(12px);
      border-bottom: 1px solid var(--border);
    }}
    .topbar h1 {{ margin: 0; font-size: 21px; font-weight: 800; }}
    .topbar p {{ margin: 4px 0 0; font-size: 13px; color: var(--ink-muted); }}
    .toolbar {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
    .t-btn, .copy-btn {{
      appearance: none;
      border: 1px solid var(--border);
      background: rgba(255, 255, 255, 0.05);
      color: var(--ink);
      font: 600 12px/1 var(--font-mono);
      padding: 9px 14px;
      border-radius: 999px;
      cursor: pointer;
    }}
    .t-btn.is-active, .copy-btn.is-copied {{
      background: rgba(122, 162, 247, 0.20);
      border-color: var(--accent);
      color: #ffffff;
    }}
    .board {{ max-width: 1820px; margin: 0 auto; padding: 26px 36px 64px; display: flex; flex-direction: column; gap: 24px; }}
    .preset-card {{ background: var(--card); border: 1px solid var(--border); border-radius: 16px; padding: 20px 22px 22px; }}
    .preset-card.is-hidden {{ display: none; }}
    .preset-head {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 14px; margin-bottom: 16px; }}
    .preset-title-row {{ display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }}
    .preset-title-row h2 {{ margin: 0; font-size: 19px; font-weight: 780; }}
    .slug-pill, .pol-pill {{ font: 600 12px/1 var(--font-mono); padding: 4px 10px; border-radius: 999px; border: 1px solid var(--border); }}
    .pol-dark {{ color: #9cd5ff; background: rgba(156, 213, 255, 0.10); }}
    .pol-light {{ color: #fde68a; background: rgba(253, 230, 138, 0.10); }}
    .sw-group {{ display: inline-flex; gap: 5px; margin-left: 4px; }}
    .sw {{ width: 14px; height: 14px; border-radius: 50%; border: 1px solid rgba(255,255,255,0.28); }}
    .preset-note {{ margin: 6px 0 0; font-size: 13px; color: var(--ink-muted); }}
    a.t-btn {{ text-decoration:none }}
    .copy-box {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }}
    .theme-code {{ font: 500 12px/1.3 var(--font-mono); color: var(--ink-muted); background: rgba(0,0,0,0.28); padding: 7px 11px; border-radius: 8px; border: 1px solid rgba(255,255,255,0.08); user-select: all; }}
    .triptych-grid {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 16px; }}
    @media (max-width: 1200px) {{ .triptych-grid {{ grid-template-columns:repeat(2,minmax(0,1fr)); }} }}
    @media (max-width: 760px) {{
      .triptych-grid {{ grid-template-columns: 1fr; }}
      .topbar {{ position:static; padding:16px; }}
      .board {{ padding:12px; }}
      .preset-card {{ padding:12px; }}
      .role-cell,.copy-box {{ min-width:0; overflow-wrap:anywhere; }}
    }}
    .role-cap {{ display: flex; justify-content: space-between; align-items: center; font: 600 12px/1.2 var(--font-mono); color: var(--ink-muted); margin-bottom: 7px; }}
    .vs-vp {{ position: relative; width: 100%; aspect-ratio: 16 / 9; overflow: hidden; border-radius: 10px; border: 1px solid rgba(255,255,255,0.12); cursor: zoom-in; }}
    .vs-stage-canvas {{ position: absolute; left: 0; top: 0; width: {canvas_w}px; height: {canvas_h}px; transform-origin: 0 0; overflow: hidden; }}
    .zoom-modal {{ position: fixed; inset: 0; z-index: 200; display: none; flex-direction: column; align-items: center; justify-content: center; background: rgba(7, 10, 16, 0.93); cursor: zoom-out; }}
    .zoom-modal.is-open {{ display: flex; }}
    .zoom-bar {{ position: fixed; z-index:1; top: 8px; left: 2vw; right: 2vw; display: flex; gap:6px; align-items:center; cursor:default; }}
    .zoom-bar button {{ font:inherit; font-size:13px; padding:8px; border-radius:5px; }}
    #vs-zoom-label {{ margin-right:auto; font-size:14px; }}
    .zoom-stage-wrap {{ position:absolute; left:50%; top:calc(50% + 24px); width:{canvas_w}px; height:{canvas_h}px; transform-origin:0 0; }}
    .theme-code {{ display:none; }}
    .board.single {{ display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:18px; }}
    @media(max-width:1100px) {{ .board.single {{ grid-template-columns:repeat(2,minmax(0,1fr)); }} }}
    @media(max-width:760px) {{ .board.single {{ grid-template-columns:1fr; }} }}
    .board.single .triptych-grid {{ grid-template-columns:1fr; }}
    .board.single :is(.role-cap,.slug-pill,.pol-pill,.sw-group) {{ display:none; }}
    .board.single .preset-head {{ align-items:flex-start; min-height:70px; }}
    .board.single .preset-title-row h2 {{ font-size:17px; }}
    .board.single .preset-note {{ font-size:12px; }}
    .board.single .copy-btn {{ padding:7px; font-size:11px; }}
    .board.single .preset-card {{ padding:14px; min-width:0; }}
    select.t-btn option {{ background:#161c26; color:white; }}
    .zoom-modal {{ background:#090d14; }}
    .theme-code.manual {{ display:block; max-width:420px; overflow-wrap:anywhere; }}
    body:has(.zoom-modal.is-open) {{ overflow:hidden; }}
    @media(max-width:650px) {{
      .zoom-bar {{ flex-wrap:wrap; justify-content:center; gap:4px; }}
      #vs-zoom-label {{ width:100%; text-align:center; }}
      .zoom-bar button {{ padding:7px 5px; }}
      .zoom-stage-wrap {{ top:calc(50% + 36px); }}
    }}
{components_css}
  </style>
</head>
<body>
  <header class="topbar">
    <div>
      <h1>{html_lib.escape(clean_title)}</h1>
      <p>同一份中文稿 · {len(catalog)} 种设计 × {len(_PAGES)} 页。点击放大播放，← → 切换主题，↑ ↓ 切换页面。</p>
    </div>
    <div class="toolbar">
      <select class="t-btn" id="role-picker" aria-label="对照页型">
        <option value="">整套 · 8 页</option>{page_options}
      </select>
      <button type="button" class="t-btn js-pol-btn is-active" data-pol="all">全部 ({len(catalog)})</button>
      <button type="button" class="t-btn js-pol-btn" data-pol="dark">暗场 ({sum(e['theme']['polarity'] == 'dark' for e in catalog.values())})</button>
      <button type="button" class="t-btn js-pol-btn" data-pol="light">浅场 ({sum(e['theme']['polarity'] == 'light' for e in catalog.values())})</button>
      <button type="button" class="t-btn" id="vs-gray-btn" aria-pressed="false">Grayscale 灰度: OFF</button>
    </div>
  </header>
  <main class="board">
{chr(10).join(cards_html)}
  </main>
  <div class="zoom-modal" id="vs-zoom-modal" role="dialog" aria-modal="true" aria-label="Slide zoom preview">
    <div class="zoom-bar">
      <span id="vs-zoom-label" aria-live="polite"></span>
      <button class="t-btn" data-move="prev">← 主题</button>
      <button class="t-btn" data-move="next">主题 →</button>
      <button class="t-btn" data-move="page">切换页型</button>
      <button class="t-btn" data-move="replay">重播</button>
      <button class="t-btn" data-move="close">关闭</button>
    </div>
    <div class="zoom-stage-wrap" id="vs-zoom-stage"></div>
  </div>
  <script>
    (function () {{
      const cards = Array.from(document.querySelectorAll('.preset-card'));
      const polBtns = Array.from(document.querySelectorAll('.js-pol-btn'));
      const grayBtn = document.getElementById('vs-gray-btn');
      const modal = document.getElementById('vs-zoom-modal');
      const zoomStage = document.getElementById('vs-zoom-stage');
      const zoomLabel = document.getElementById('vs-zoom-label');

      function fitAll() {{
        document.querySelectorAll('.vs-vp').forEach((vp) => {{
          const w = vp.clientWidth;
          const inner = vp.querySelector('.vs-scale');
          if (w && inner) inner.style.transform = `scale(${{(w / {canvas_w}).toFixed(5)}})`;
        }});
        if (modal.classList.contains('is-open')) {{
          const reserve = window.innerWidth <= 650 ? 90 : 64;
          const zs = Math.min(window.innerWidth * .96 / {canvas_w}, (window.innerHeight - reserve) / {canvas_h});
          zoomStage.style.transform = `scale(${{zs.toFixed(6)}}) translate(-50%, -50%)`;
        }}
      }}

      const picker = document.getElementById('role-picker');
      function filterRole() {{
        document.querySelector('.board').classList.toggle('single', !!picker.value);
        document.querySelectorAll('.role-cell').forEach(cell => {{
          cell.hidden = !!picker.value && cell.querySelector('.vs-stage-canvas').dataset.role !== picker.value;
        }});
        requestAnimationFrame(fitAll);
      }}
      picker.addEventListener('change', filterRole);
      if (Array.from(picker.options).some(o => o.value === location.hash.slice(1))) picker.value = location.hash.slice(1);
      filterRole();
      polBtns.forEach((btn) => {{
        btn.addEventListener('click', () => {{
          const pol = btn.dataset.pol;
          polBtns.forEach((b) => b.classList.toggle('is-active', b === btn));
          cards.forEach((c) => c.classList.toggle('is-hidden', pol !== 'all' && c.dataset.polarity !== pol));
          requestAnimationFrame(fitAll);
        }});
      }});

      grayBtn.addEventListener('click', () => {{
        const on = document.body.classList.toggle('is-grayscale');
        grayBtn.classList.toggle('is-active', on);
        grayBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
        grayBtn.textContent = 'Grayscale 灰度: ' + (on ? 'ON' : 'OFF');
      }});

      document.querySelectorAll('.js-copy-theme').forEach((btn) => {{
        btn.addEventListener('click', () => {{
          const raw = btn.getAttribute('data-theme-json') || '';
          const done = () => {{
            btn.classList.add('is-copied');
            btn.textContent = '已复制 theme.json';
            setTimeout(() => {{ btn.classList.remove('is-copied'); btn.textContent = '复制 theme.json'; }}, 1600);
          }};
          const manual = () => {{
            const code = btn.previousElementSibling;
            code.classList.add('manual');
            window.getSelection().selectAllChildren(code);
            btn.textContent = '请手动复制';
          }};
          if (navigator.clipboard?.writeText) navigator.clipboard.writeText(raw).then(done).catch(manual);
          else manual();
        }});
      }});

      let current, opener;
      function openZoom(vp) {{
        current = vp;
        if (!modal.classList.contains('is-open')) opener = vp;
        const canvas = vp.querySelector('.vs-stage-canvas');
        if (!canvas) return;
        zoomStage.innerHTML = '';
        const clone = canvas.cloneNode(true);
        clone.style.transform = 'none';
        clone.querySelectorAll('[id]').forEach((n) => n.removeAttribute('id'));
        clone.querySelectorAll('[aria-labelledby]').forEach((n) => n.removeAttribute('aria-labelledby'));
        zoomStage.appendChild(clone);
        zoomLabel.textContent = vp.getAttribute('data-label') || '';
        modal.classList.add('is-open');
        document.querySelector('.board').inert = true;
        document.querySelector('.topbar').inert = true;
        if (!modal.contains(document.activeElement)) modal.querySelector('button').focus();
        fitAll();
      }}

      document.querySelectorAll('.js-vs-zoom').forEach((vp) => {{
        vp.addEventListener('click', () => openZoom(vp));
        vp.addEventListener('keydown', (e) => {{
          if (e.key === 'Enter' || e.key === ' ') {{ e.preventDefault(); openZoom(vp); }}
        }});
      }});

      function move(action) {{
        if (action === 'close') {{
          modal.classList.remove('is-open');
          zoomStage.replaceChildren();
          document.querySelector('.board').inert = false;
          document.querySelector('.topbar').inert = false;
          opener.focus({{preventScroll:true}});
          return;
        }}
        const visible = cards.filter(c => !c.classList.contains('is-hidden'));
        const card = current.closest('.preset-card');
        const pages = Array.from(card.querySelectorAll('.js-vs-zoom'));
        const row = visible.indexOf(card) + (action === 'prev' ? -1 : action === 'next' ? 1 : 0);
        const col = pages.indexOf(current) + (action === 'page' ? 1 : action === 'back' ? -1 : 0);
        const target = visible[(row + visible.length) % visible.length];
        openZoom(target.querySelectorAll('.js-vs-zoom')[(col + pages.length) % pages.length]);
      }}
      modal.addEventListener('click', e => {{
        if (e.target.dataset.move) move(e.target.dataset.move);
        else if (!e.target.closest('.zoom-bar')) move('close');
      }});
      document.addEventListener('keydown', (e) => {{
        if (!modal.classList.contains('is-open')) return;
        const action = ({{Escape:'close', ArrowLeft:'prev', ArrowRight:'next', ArrowUp:'back', ArrowDown:'page'}})[e.key];
        if (action) {{ e.preventDefault(); move(action); }}
      }});
      window.addEventListener('resize', fitAll);
      fitAll();
    }})();
  </script>
</body>
</html>
"""

    out_abs = Path(out_path).resolve()
    publish_style_assets(out_abs.parent, assets)
    out_abs.parent.mkdir(parents=True, exist_ok=True)
    out_abs.write_text(page_html, encoding="utf-8")

    json_path = out_abs.with_suffix(".json")
    manifest: dict[str, Any] = {
        "ok": True,
        "mode": "visual-styles",
        "out_html": str(out_abs),
        "out_json": str(json_path),
        "ratio": ratio_str,
        "canvas": {"width": canvas_w, "height": canvas_h},
        "roles": _ROLES,
        "pages": [key for key, _, _, _ in _PAGES],
        "options": options_summary,
    }
    json_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest
