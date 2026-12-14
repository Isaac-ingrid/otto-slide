#!/usr/bin/env python3
"""8-preset x 3-role (cover / diagram / reading) 16:9 visual_style preview board generator."""
from __future__ import annotations

import html as html_lib
import json
from pathlib import Path
from typing import Any

import _icon_catalog as icat
from _pptx_steps import _collect_declared_ids, _rewrite_html_id_refs
from _qr_svg import expand_data_qrs
from _visual_styles import publish_style_assets
import deck_shell as ds

_VS_ROOT = Path(__file__).resolve().parents[1] / "assets" / "visual-styles"
_ROLE_SPECIMENS: tuple[tuple[str, str, str], ...] = (
    ("cover", "01 · Cover", "s01-signal-cover.html"),
    ("diagram", "02 · Diagram", "s02-icon-flow.html"),
    ("reading", "03 · Reading", "s03-evidence-thesis.html"),
)
_STYLE_NOTES: dict[str, str] = {
    "ice-fog": "冰蓝雾面浅场 · 适合技术讲义、研究汇报与常规架构评审",
    "mint-glass": "薄荷玻璃浅场 · 适合安全边界、本机工作区与开发者工具链",
    "deep-aurora": "深空极光暗场 · 适合主题演讲开场、AI 产品发布与章节高潮",
    "titanium": "石墨钛金暗场 · 适合正式工程简报、硬件/基础设施亮相",
    "amber": "琥珀信标暗场 · 适合路线图里程碑、复盘诊断与关键告警演进",
    "cobalt": "钴蓝电场暗场 · 适合云原生拓扑、网关隧道与高并发系统架构",
    "orchid": "雾紫光谱浅场 · 适合模型研究、方法论教学与趋势洞察报告",
    "rose": "玫瑰铜箔浅场 · 适合设计复盘、案例拆解与合作提案简报",
    "aurora-silk": "黑曜石 3D 丝绸暗场（可选 ambient: webgl-silk）· 适合高管战略汇报、旗舰发布会与客户 Keynote",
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
) -> dict[str, Any]:
    """Render all 8 opt-in `visual_style` presets across cover/diagram/reading roles."""
    canvas_w, canvas_h, ratio_str = ds.resolve_canvas_dimensions(ratio=ratio)
    if canvas_w * 9 != canvas_h * 16:
        raise ValueError("--visual-styles requires a 16:9 canvas")

    catalog: dict[str, dict[str, Any]] = json.loads((_VS_ROOT / "catalog.json").read_text(encoding="utf-8"))
    components_css = (_VS_ROOT / "components.css").read_text(encoding="utf-8")
    font_faces_css, disp_stack, body_stack, num_stack, mono_stack = ds._build_font_faces("sans")

    role_fragments: dict[str, str] = {}
    for idx, (role, _, fname) in enumerate(_ROLE_SPECIMENS, start=1):
        frag_path = _VS_ROOT / "layouts" / fname
        parsed = ds.parse_slide_fragment_html(
            frag_path.read_text(encoding="utf-8"), default_slide_number=idx, source_name=fname
        )
        role_fragments[role] = str(parsed["html"])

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
            "motion": "refined" if motif == "silk" else "none",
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
            "roles": [r for r, _, _ in _ROLE_SPECIMENS],
            "theme": theme_snippet_obj,
            "tokens": t_cfg,
        })

        token_vars = (
            f"--bg:{t_cfg['bg']};--ink:{t_cfg['ink']};--ink-muted:{t_cfg['ink_muted']};"
            f"--accent:{t_cfg['accent']};--accent-2:{acc2_val};--surface:{t_cfg['surface']};--border:{t_cfg['border']};"
        )
        triptych_cols: list[str] = []
        for role, role_badge, _ in _ROLE_SPECIMENS:
            rel_plate = f"media/otto-styles/{style_key}/{role}.png"
            assets[rel_plate] = (_VS_ROOT / style_key / f"{role}.png").read_bytes()
            ns_inner = _namespace_fragment_ids(role_fragments[role], f"vsp-{style_key}-{role}")
            zoom_label = f"{st_title} ({style_key}) · {role_badge}"
            triptych_cols.append(f"""          <div class="role-cell">
            <div class="role-cap"><span>{html_lib.escape(role_badge)}</span><code>visual_role: "{role}"</code></div>
            <div class="vs-vp js-vs-zoom" data-label="{html_lib.escape(zoom_label, quote=True)}" role="button" tabindex="0" aria-label="放大检视 {html_lib.escape(zoom_label, quote=True)}">
              <div class="vs-scale vs-stage-canvas" data-polarity="{html_lib.escape(pol, quote=True)}" data-role="{role}" style="{html_lib.escape(token_vars, quote=True)}background-color:{html_lib.escape(t_cfg['bg'], quote=True)};background-image:url('{rel_plate}');background-size:cover;background-position:center;">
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
          <div class="copy-box">
            <code class="theme-code">{html_lib.escape(theme_json_compact)}</code>
            <button type="button" class="copy-btn js-copy-theme" data-theme-json="{html_lib.escape(theme_json_compact, quote=True)}">复制 theme.json</button>
          </div>
        </header>
        <div class="triptych-grid">
{chr(10).join(triptych_cols)}
        </div>
      </section>""")

    page_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html_lib.escape(clean_title)} — {len(catalog)} Visual Styles &times; 3 Roles</title>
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
    .copy-box {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }}
    .theme-code {{ font: 500 12px/1.3 var(--font-mono); color: var(--ink-muted); background: rgba(0,0,0,0.28); padding: 7px 11px; border-radius: 8px; border: 1px solid rgba(255,255,255,0.08); user-select: all; }}
    .triptych-grid {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; }}
    @media (max-width: 1180px) {{ .triptych-grid {{ grid-template-columns: 1fr; }} }}
    .role-cap {{ display: flex; justify-content: space-between; align-items: center; font: 600 12px/1.2 var(--font-mono); color: var(--ink-muted); margin-bottom: 7px; }}
    .vs-vp {{ position: relative; width: 100%; aspect-ratio: 16 / 9; overflow: hidden; border-radius: 10px; border: 1px solid rgba(255,255,255,0.12); cursor: zoom-in; }}
    .vs-stage-canvas {{ position: absolute; left: 0; top: 0; width: {canvas_w}px; height: {canvas_h}px; transform-origin: 0 0; overflow: hidden; }}
    .zoom-modal {{ position: fixed; inset: 0; z-index: 200; display: none; flex-direction: column; align-items: center; justify-content: center; background: rgba(7, 10, 16, 0.93); cursor: zoom-out; }}
    .zoom-modal.is-open {{ display: flex; }}
    .zoom-bar {{ position: fixed; top: 18px; left: 28px; right: 28px; display: flex; justify-content: space-between; align-items: center; font: 600 13px/1 var(--font-mono); color: var(--ink-muted); pointer-events: none; }}
    .zoom-stage-wrap {{ position: relative; width: {canvas_w}px; height: {canvas_h}px; transform-origin: center center; }}
{components_css}
  </style>
</head>
<body>
  <header class="topbar">
    <div>
      <h1>8 套渐变风格三联同屏选样看板 &middot; {html_lib.escape(clean_title)}</h1>
      <p>同屏比对 8 套 16:9 风格在 Cover / Diagram / Reading 三种角色下的前景与底板表现；点击任一微缩页全屏放大，选定后一键复制 theme.json。</p>
    </div>
    <div class="toolbar">
      <button type="button" class="t-btn js-pol-btn is-active" data-pol="all">全部风格 (8)</button>
      <button type="button" class="t-btn js-pol-btn" data-pol="dark">暗场极光/金属 (4)</button>
      <button type="button" class="t-btn js-pol-btn" data-pol="light">浅场冰雾/纸感 (4)</button>
      <button type="button" class="t-btn" id="vs-gray-btn" aria-pressed="false">Grayscale 灰度: OFF</button>
    </div>
  </header>
  <main class="board">
{chr(10).join(cards_html)}
  </main>
  <div class="zoom-modal" id="vs-zoom-modal" role="dialog" aria-modal="true" aria-label="Slide zoom preview">
    <div class="zoom-bar"><span id="vs-zoom-label"></span><span>Click anywhere or press Esc to close</span></div>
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
          const zs = Math.min((window.innerWidth * 0.93) / {canvas_w}, (window.innerHeight * 0.88) / {canvas_h});
          zoomStage.style.transform = `scale(${{zs.toFixed(5)}})`;
        }}
      }}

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
          if (navigator.clipboard && navigator.clipboard.writeText) {{
            navigator.clipboard.writeText(raw).then(done).catch(done);
          }} else {{
            done();
          }}
        }});
      }});

      function openZoom(vp) {{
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
        fitAll();
      }}

      document.querySelectorAll('.js-vs-zoom').forEach((vp) => {{
        vp.addEventListener('click', () => openZoom(vp));
        vp.addEventListener('keydown', (e) => {{
          if (e.key === 'Enter' || e.key === ' ') {{ e.preventDefault(); openZoom(vp); }}
        }});
      }});

      modal.addEventListener('click', () => modal.classList.remove('is-open'));
      document.addEventListener('keydown', (e) => {{
        if (e.key === 'Escape') modal.classList.remove('is-open');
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
        "roles": [r for r, _, _ in _ROLE_SPECIMENS],
        "options": options_summary,
    }
    json_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest
