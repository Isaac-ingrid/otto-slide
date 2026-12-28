#!/usr/bin/env python3
"""Create offline cover, story or visual-style comparison boards and theme manifests.

Example: python scripts/preview_styles.py --story assets/previews/global-ev-sales.zh-CN.json
    --out preview/story.html --json
"""
from __future__ import annotations

import argparse
import html as html_lib
import json
import os
import sys
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
import _color_oklch as okc
import _runtime_utils as ru
import _story_preview as sp
import _visual_style_preview as vsp
import deck_shell as ds
import verify_contrast as vc

DEFAULT_DIRECTIONS: list[dict[str, Any]] = [
    {
        "id": "option-a",
        "badge": "Option A · Editorial Paper & Asymmetric Metric",
        "skin": "flexoki",
        "palette": "observable",
        "font_style": "editorial",
        "layout": "editorial-ledger",
        "rationale": "Warm Flexoki paper, high-contrast literary serif headline, hairline Swiss ledger rules, and oversized anchor metric.",
    },
    {
        "id": "option-b",
        "badge": "Option B · Crisp Technical Blueprint & Vector Topology",
        "skin": "corporate",
        "palette": "paired",
        "font_style": "tech",
        "layout": "technical-blueprint",
        "rationale": "Cool slate engineering canvas, Space Grotesk + monospace labels, and a single-focal SVG architecture topology preview.",
    },
    {
        "id": "option-c",
        "badge": "Option C · Dark Stage Spotlight & High-Impact Contrast",
        "skin": "tokyo",
        "palette": "cyber",
        "font_style": "poster",
        "layout": "dark-spotlight",
        "rationale": "Deep low-glare stage backdrop, bold poster typography, crisp terminal/status pills, and high-luminance focal accent.",
    },
]


def _calibrate_brand_accent(brand_hex: str, bg_hex: str, fallback_accent: str) -> tuple[str, float, bool]:
    """Use brand_hex if >= 4.5:1 against bg_hex; otherwise solve perceptual lightness along OKLCH L."""
    return okc.calibrate_brand_accent_oklch(brand_hex, bg_hex, fallback_accent, min_ratio=4.5)


def _render_card_canvas_inner(
    direction: dict[str, Any],
    theme_obj: dict[str, Any],
    *,
    title: str,
    subtitle: str,
    kicker: str,
    metric: str,
    metric_label: str,
    idx: int,
) -> str:
    t_esc = html_lib.escape(title)
    sub_esc = html_lib.escape(subtitle)
    kick_esc = html_lib.escape(kicker)
    m_esc = html_lib.escape(metric)
    ml_esc = html_lib.escape(metric_label)

    bg = theme_obj["bg"]
    ink = theme_obj["ink"]
    muted = theme_obj["ink_muted"]
    accent = theme_obj["accent"]
    card = theme_obj["surface"]
    rule = theme_obj["border"]
    cat1 = theme_obj["tokens"].get("--cat-1", accent)
    cat4 = theme_obj["tokens"].get("--cat-4", accent)
    on_acc = theme_obj["tokens"].get("--well-on-accent", "#ffffff")

    _, disp_stack, body_stack, num_stack, mono_stack = ds._build_font_faces(direction["font_style"])
    layout = direction["layout"]

    if layout == "editorial-ledger":
        return f"""
        <div class="pv-canvas" style="background:{bg};color:{ink};font-family:{body_stack};">
          <div style="display:flex;justify-content:space-between;align-items:center;border-bottom:2px solid {ink};padding-bottom:22px;">
            <span style="font-family:{mono_stack};font-size:22px;letter-spacing:0.12em;text-transform:uppercase;color:{accent};font-weight:700;">{kick_esc}</span>
            <span style="font-family:{mono_stack};font-size:22px;color:{muted};">01 / 08</span>
          </div>
          <div style="display:grid;grid-template-columns:1.45fr 0.85fr;gap:72px;margin-top:78px;align-items:end;height:760px;">
            <div style="display:flex;flex-direction:column;justify-content:space-between;height:100%;">
              <h1 style="font-family:{disp_stack};font-size:108px;line-height:1.06;margin:0;font-weight:700;letter-spacing:-0.02em;">{t_esc}</h1>
              <p style="font-size:32px;line-height:1.45;color:{muted};margin:0;max-width:920px;border-top:1px solid {rule};padding-top:28px;">{sub_esc}</p>
            </div>
            <div style="border-left:1px solid {rule};padding-left:56px;display:flex;flex-direction:column;justify-content:flex-end;height:100%;">
              <div style="font-family:{num_stack};font-size:184px;font-weight:800;line-height:0.95;color:{accent};">{m_esc}</div>
              <div style="font-size:28px;font-weight:600;margin-top:18px;color:{ink};">{ml_esc}</div>
              <div style="font-family:{mono_stack};font-size:20px;color:{muted};margin-top:10px;">WCAG Calibrated &middot; {html_lib.escape(theme_obj['skin_name'])}</div>
            </div>
          </div>
        </div>"""

    if layout == "technical-blueprint":
        svg_tid = f"pv-svg-title-{idx}"
        svg_did = f"pv-svg-desc-{idx}"
        return f"""
        <div class="pv-canvas" style="background:{bg};color:{ink};font-family:{body_stack};">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <span style="display:inline-block;padding:8px 18px;border-radius:6px;background:{accent};color:{on_acc};font-family:{mono_stack};font-size:20px;font-weight:700;letter-spacing:0.08em;">{kick_esc}</span>
            <span style="font-family:{mono_stack};font-size:22px;color:{muted};">TRACK A &middot; SVG TOPOLOGY</span>
          </div>
          <div style="display:grid;grid-template-columns:1.08fr 1fr;gap:56px;margin-top:58px;align-items:center;height:790px;">
            <div>
              <h1 style="font-family:{disp_stack};font-size:88px;line-height:1.1;margin:0 0 30px 0;font-weight:800;">{t_esc}</h1>
              <p style="font-size:30px;line-height:1.48;color:{muted};margin:0 0 44px 0;">{sub_esc}</p>
              <div style="display:inline-flex;align-items:baseline;gap:20px;padding:20px 30px;background:{card};border:1px solid {rule};border-radius:12px;">
                <span style="font-family:{num_stack};font-size:64px;font-weight:800;color:{accent};">{m_esc}</span>
                <span style="font-size:24px;color:{muted};font-weight:600;">{ml_esc}</span>
              </div>
            </div>
            <div style="background:{card};border:1.5px solid {rule};border-radius:18px;padding:32px;">
              <svg viewBox="0 0 680 480" role="img" aria-labelledby="{svg_tid} {svg_did}" style="width:100%;height:auto;display:block;">
                <title id="{svg_tid}">System Topology Blueprint</title>
                <desc id="{svg_did}">Three-stage pipeline from Steward Planner to DAG Gate and Verified Worker Pool.</desc>
                <rect x="36" y="52" width="240" height="110" rx="12" fill="{bg}" stroke="{ink}" stroke-width="2" />
                <text x="156" y="102" text-anchor="middle" fill="{ink}" font-size="24" font-weight="700">Steward Spec</text>
                <text x="156" y="134" text-anchor="middle" fill="{muted}" font-size="18">Intent &amp; Budget</text>
                <rect x="220" y="210" width="250" height="114" rx="12" fill="{bg}" stroke="{accent}" stroke-width="3.5" />
                <text x="345" y="260" text-anchor="middle" fill="{accent}" font-size="25" font-weight="800">DAG Dep Gate</text>
                <text x="345" y="294" text-anchor="middle" fill="{ink}" font-size="18">SHA-256 Verified</text>
                <rect x="396" y="360" width="248" height="92" rx="12" fill="{bg}" stroke="{cat4}" stroke-width="2.2" />
                <text x="520" y="414" text-anchor="middle" fill="{ink}" font-size="23" font-weight="700">Execution Runtime</text>
                <path d="M276 108 L345 108 L345 204" fill="none" stroke="{cat1}" stroke-width="3" />
                <polygon points="345,210 338,196 352,196" fill="{cat1}" />
                <path d="M470 267 L520 267 L520 354" fill="none" stroke="{accent}" stroke-width="3" />
                <polygon points="520,360 513,346 527,346" fill="{accent}" />
              </svg>
            </div>
          </div>
        </div>"""

    return f"""
        <div class="pv-canvas" style="background:{bg};color:{ink};font-family:{body_stack};position:relative;">
          <div style="position:absolute;right:-120px;top:-120px;width:680px;height:680px;border-radius:50%;background:radial-gradient(circle, {accent}22 0%, transparent 70%);pointer-events:none;"></div>
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <span style="font-family:{mono_stack};font-size:22px;color:{accent};letter-spacing:0.14em;font-weight:700;">// {kick_esc}</span>
            <span style="padding:8px 20px;border:1px solid {rule};border-radius:999px;font-family:{mono_stack};font-size:20px;color:{muted};">{html_lib.escape(theme_obj['skin_name'])}</span>
          </div>
          <div style="margin-top:110px;max-width:1460px;">
            <h1 style="font-family:{disp_stack};font-size:116px;line-height:1.05;margin:0 0 36px 0;font-weight:900;letter-spacing:-0.015em;">{t_esc}</h1>
            <p style="font-size:34px;line-height:1.45;color:{muted};margin:0;max-width:1180px;">{sub_esc}</p>
          </div>
          <div style="position:absolute;left:112px;right:112px;bottom:86px;display:flex;justify-content:space-between;align-items:flex-end;border-top:1px solid {rule};padding-top:34px;">
            <div>
              <div style="font-family:{mono_stack};font-size:20px;color:{muted};text-transform:uppercase;letter-spacing:0.1em;">Primary Benchmark</div>
              <div style="display:flex;align-items:baseline;gap:22px;margin-top:8px;">
                <span style="font-family:{num_stack};font-size:112px;font-weight:900;line-height:1;color:{accent};">{m_esc}</span>
                <span style="font-size:30px;font-weight:700;color:{ink};">{ml_esc}</span>
              </div>
            </div>
            <div style="display:flex;gap:14px;">
              <span style="padding:12px 22px;border-radius:10px;background:{card};border:1px solid {rule};font-family:{mono_stack};font-size:21px;color:{ink};">16:9 / 3:4 Ready</span>
              <span style="padding:12px 22px;border-radius:10px;background:{accent};color:{on_acc};font-family:{mono_stack};font-size:21px;font-weight:700;">Native PPTX</span>
            </div>
          </div>
        </div>"""


def generate_style_preview(
    out_path: Path, *, title: str = "Deterministic Slide Architecture",
    subtitle: str = "Dual-track visual synthesis with 16x8 WCAG contrast and editable native PPTX export.",
    kicker: str = "OTTO-SLIDE PREVIEW", metric: str = "4.8x", metric_label: str = "Faster Iteration",
    brand_color: str | None = None, presets: list[str] | None = None, ratio: str = "16:9",
    story_path: Path | None = None, visual_styles: bool = False, no_browser: bool = False,
    board_pages: list[str] | None = None,
) -> dict[str, Any]:
    """Generate a 3-option cover/story comparison or 9x8 visual-styles board plus sibling JSON."""
    if visual_styles and story_path is not None:
        raise ValueError("--visual-styles and --story cannot be combined")
    if visual_styles:
        return vsp.generate_visual_styles_preview(out_path, title=title, ratio=ratio)
    canvas_w, canvas_h, ratio_str = ds.resolve_canvas_dimensions(ratio=ratio)
    if story_path is not None and ratio_str != "16:9":
        raise ValueError("--story currently supports only the 16:9 canvas")
    story = sp.load_story(story_path) if story_path is not None else None
    if story is not None:
        title = story["title"]
    directions = [dict(d) for d in DEFAULT_DIRECTIONS]
    photo_seed_hex = sp.prepare_story_directions(story, directions, brand_color=brand_color, presets=presets)
    if presets:
        for i, spec in enumerate(presets[:3]):
            sk, pk = (spec.split(":", 1) + ["observable"])[:2]
            directions[i]["skin"], directions[i]["palette"] = sk.strip(), pk.strip()

    font_faces_css, _, ui_sans, _, ui_mono = ds._build_font_faces("sans")
    options_summary: list[dict[str, Any]] = []
    cards_html: list[str] = []

    for idx, d in enumerate(directions, start=1):
        resolved = vc.resolve_slide_theme(d["skin"], d["palette"])
        brand_adjusted = False
        if brand_color:
            cal_hex, cal_ratio, brand_adjusted = _calibrate_brand_accent(brand_color, resolved["bg"], resolved["accent"])
            resolved["accent"] = cal_hex
            resolved["tokens"]["--well-accent"] = cal_hex
            resolved["tokens"]["--well-on-accent"] = "#14191f" if vc.relative_luminance(cal_hex) > 0.36 else "#ffffff"
            resolved["brand_accent_contrast"] = cal_ratio
        else:
            sp.apply_photo_accent_harmonization(resolved, photo_seed_hex, idx)

        theme_export = {
            "title": title, "ratio": ratio_str, "skin": resolved["skin"], "palette": resolved["palette"],
            "font_style": d["font_style"], "polarity": resolved["polarity"], "motion": "none",
            "bg": resolved["bg"], "ink": resolved["ink"], "ink_muted": resolved["ink_muted"],
            "accent": resolved["accent"], "surface": resolved["surface"], "border": resolved["border"],
            "tokens": resolved["tokens"],
        }
        options_summary.append({
            "id": d["id"], "badge": d["badge"] if story is None else sp.DIRECTION_NAMES[idx - 1],
            "skin": resolved["skin"], "palette": resolved["palette"], "font_style": d["font_style"],
            "brand_color_adjusted": brand_adjusted, "theme": theme_export,
        })
        if story is not None:
            continue
        inner_slide = _render_card_canvas_inner(
            d, resolved, title=title, subtitle=subtitle, kicker=kicker, metric=metric, metric_label=metric_label, idx=idx
        )
        swatches_html = "".join(
            f'<span class="sw" style="background:{resolved["tokens"][f"--cat-{s}"]}" title="cat-{s}"></span>'
            for s in range(1, 7)
        )
        cards_html.append(
            f"""      <article class="opt-card" data-opt="{d['id']}">
        <div class="opt-head">
          <div>
            <div class="opt-badge">{html_lib.escape(d['badge'])}</div>
            <div class="opt-meta">{html_lib.escape(resolved['skin_name'])} &middot; {html_lib.escape(resolved['palette_name'])} &middot; font: {html_lib.escape(d['font_style'])}</div>
          </div>
          <div class="sw-row">{swatches_html}</div>
        </div>
        <div class="opt-Viewport" data-target="modal-{idx}">
          <div class="opt-scale-wrap">
{inner_slide}
          </div>
        </div>
        <p class="opt-desc">{html_lib.escape(d['rationale'])}</p>
      </article>"""
        )

    story_measurement: dict[str, Any] | None = None
    if story is not None:
        page_html, story_measurement = sp.render_story_with_audit(
            story, options_summary, use_browser=not no_browser, board_pages=board_pages,
        )
    else:
        page_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html_lib.escape(title)} — Style Direction Preview</title>
  <link rel="icon" href="data:," />
  <style>
{font_faces_css}
    :root {{ --bg: #0f1218; --ink: #ecf0f7; --ink-muted: #9aa5b8; --accent: #7aa2f7; --card: #171c24; --border: rgba(236, 240, 247, 0.14); }}
    *, *::before, *::after {{ box-sizing: border-box; }}
    body {{ margin: 0; padding: 32px 40px 56px; background: var(--bg); color: var(--ink); font-family: {ui_sans}; -webkit-font-smoothing: antialiased; }}
    .top-bar {{ max-width: 1680px; margin: 0 auto 28px; display: flex; justify-content: space-between; align-items: flex-end; gap: 24px; border-bottom: 1px solid var(--border); padding-bottom: 18px; }}
    .top-bar h1 {{ margin: 0; font-size: 24px; font-weight: 800; }}
    .top-bar p {{ margin: 6px 0 0; font-size: 14px; color: var(--ink-muted); }}
    .ratio-pill {{ font-family: {ui_mono}; font-size: 12px; padding: 6px 12px; border-radius: 999px; border: 1px solid var(--border); color: var(--ink-muted); }}
    .opt-grid {{
      max-width: 1680px;
      margin: 0 auto;
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(440px, 1fr));
      gap: 24px;
    }}
    .opt-card {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 18px;
      display: flex;
      flex-direction: column;
      gap: 14px;
    }}
    .opt-head {{
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 12px;
    }}
    .opt-badge {{ font-size: 15px; font-weight: 700; color: var(--ink); }}
    .opt-meta {{ font-family: {ui_mono}; font-size: 12px; color: var(--ink-muted); margin-top: 3px; }}
    .sw-row {{ display: flex; gap: 5px; padding-top: 3px; }}
    .sw {{ width: 14px; height: 14px; border-radius: 50%; border: 1px solid rgba(255,255,255,0.22); }}
    .opt-Viewport {{
      position: relative;
      width: 100%;
      aspect-ratio: {canvas_w} / {canvas_h};
      overflow: hidden;
      border-radius: 8px;
      border: 1px solid rgba(255,255,255,0.1);
      cursor: zoom-in;
    }}
    .opt-scale-wrap {{
      position: absolute;
      top: 0;
      left: 0;
      width: {canvas_w}px;
      height: {canvas_h}px;
      transform-origin: top left;
    }}
    .pv-canvas {{
      width: {canvas_w}px;
      height: {canvas_h}px;
      padding: 84px 112px;
      overflow: hidden;
    }}
    .opt-desc {{
      margin: 0;
      font-size: 13px;
      line-height: 1.5;
      color: var(--ink-muted);
    }}
    .zoom-overlay {{
      position: fixed;
      inset: 0;
      z-index: 200;
      background: rgba(8, 10, 14, 0.92);
      display: none;
      align-items: center;
      justify-content: center;
      cursor: zoom-out;
    }}
    .zoom-overlay.is-open {{ display: flex; }}
    .zoom-stage {{
      position: relative;
      width: {canvas_w}px;
      height: {canvas_h}px;
      transform-origin: center center;
    }}
  </style>
</head>
<body>
  <header class="top-bar">
    <div>
      <h1>Choose Visual Direction &middot; {html_lib.escape(title)}</h1>
      <p>Click any cover specimen to inspect full-screen. Tell the agent Option A, B, or C (or mix palette/typography) to generate the full deck.</p>
    </div>
    <span class="ratio-pill">Canvas {ratio_str} ({canvas_w}&times;{canvas_h}) &middot; WCAG &ge; 4.5:1</span>
  </header>
  <main class="opt-grid">
{chr(10).join(cards_html)}
  </main>
  <div class="zoom-overlay" id="zoom-overlay">
    <div class="zoom-stage" id="zoom-stage"></div>
  </div>
  <script>
    (function () {{
      const viewports = Array.from(document.querySelectorAll('.opt-Viewport'));
      const overlay = document.getElementById('zoom-overlay');
      const zoomStage = document.getElementById('zoom-stage');

      function fitThumbs() {{
        viewports.forEach((vp) => {{
          const wrap = vp.querySelector('.opt-scale-wrap');
          if (!wrap) return;
          const s = (vp.clientWidth || 420) / {canvas_w};
          wrap.style.transform = `scale(${{s.toFixed(5)}})`;
        }});
        if (overlay.classList.contains('is-open')) {{
          const zs = Math.min((window.innerWidth * 0.92) / {canvas_w}, (window.innerHeight * 0.92) / {canvas_h});
          zoomStage.style.transform = `scale(${{zs.toFixed(5)}})`;
        }}
      }}

      viewports.forEach((vp) => {{
        vp.addEventListener('click', () => {{
          const canvas = vp.querySelector('.pv-canvas');
          if (!canvas) return;
          zoomStage.innerHTML = '';
          const clone = canvas.cloneNode(true);
          clone.querySelectorAll('[id]').forEach((n) => n.removeAttribute('id'));
          zoomStage.appendChild(clone);
          overlay.classList.add('is-open');
          fitThumbs();
        }});
      }});

      overlay.addEventListener('click', () => overlay.classList.remove('is-open'));
      document.addEventListener('keydown', (e) => {{
        if (e.key === 'Escape') overlay.classList.remove('is-open');
      }});
      window.addEventListener('resize', fitThumbs);
      fitThumbs();
    }})();
  </script>
</body>
</html>
"""

    out_abs = Path(os.path.abspath(str(out_path)))
    json_path = out_abs.with_suffix(".json")
    manifest: dict[str, Any] = {
        "ok": True, "out_html": str(out_abs), "out_json": str(json_path), "ratio": ratio_str,
        "canvas": {"width": canvas_w, "height": canvas_h}, "brand_color": brand_color, "options": options_summary,
    }
    if story is not None and story_measurement is not None:
        manifest.update(sp.build_story_preview_manifest_fields(story, options_summary, story_measurement))
    sp.atomic_publish_files(
        {out_abs: page_html.encode("utf-8"), json_path: json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")},
        allowed_roots=[out_abs.parent],
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    ru.configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Compare visual directions as covers, 3-page stories, or 9x8 visual_style comparisons.")
    parser.add_argument("--story", type=Path, help="Story JSON (16:9 only; supplies all slide copy and data)")
    parser.add_argument("--visual-styles", action="store_true", help="Render 9 opt-in 16:9 visual_style presets across cover/diagram/reading roles")
    parser.add_argument("--no-browser", action="store_true", help="Skip headless browser DOM fit check and use static estimation")
    parser.add_argument("--title", type=str, default="Deterministic Slide Architecture", help="Cover headline")
    parser.add_argument("--subtitle", type=str, default="Dual-track visual synthesis with 16x8 WCAG contrast and native PPTX.", help="Cover subtitle")
    parser.add_argument("--kicker", type=str, default="OTTO-SLIDE PREVIEW", help="Top eyebrow / kicker text")
    parser.add_argument("--metric", type=str, default="4.8x", help="Sample hero KPI metric")
    parser.add_argument("--metric-label", type=str, default="Faster Iteration", help="Hero KPI caption")
    parser.add_argument("--brand-color", type=str, default=None, help="Optional #HEX brand accent color")
    parser.add_argument("--presets", type=str, default=None, help="Comma-separated 3 skin:palette pairs")
    parser.add_argument("--board-pages", type=str, default=None, help="Comma-separated 3 stable page IDs to highlight on the preview board")
    parser.add_argument("--ratio", type=str, default="16:9", help="Canvas ratio: 16:9 (default), 3:4, 9:16, 1:1")
    parser.add_argument("--out", type=Path, required=True, help="Output HTML file path (e.g. preview/style-options.html)")
    parser.add_argument("--json", action="store_true", help="Emit JSON manifest to stdout")
    args = parser.parse_args(argv)
    preset_list = [p.strip() for p in args.presets.split(",") if p.strip()] if args.presets else None
    board_page_list = [p.strip() for p in args.board_pages.split(",") if p.strip()] if args.board_pages else None
    try:
        res = generate_style_preview(
            args.out, title=args.title, subtitle=args.subtitle, kicker=args.kicker, metric=args.metric,
            metric_label=args.metric_label, brand_color=args.brand_color, presets=preset_list,
            ratio=args.ratio, story_path=args.story, visual_styles=args.visual_styles, no_browser=args.no_browser,
            board_pages=board_page_list,
        )
    except (ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        pv_l = (res.get("verification_layers") or {}).get("preview") or {}
        extra = f" verification={pv_l['status']}" if pv_l.get("status") else ""
        if pv_l.get("blocked_options"):
            extra += f" blocked={','.join(pv_l['blocked_options'])}"
        print(f"preview_styles: wrote {res['out_html']} and {res['out_json']} ({len(res['options'])} options){extra}")
        if pv_l.get("status") in ("degraded_static_only", "degraded_partial_blocked"):
            print("WARNING: Preview verification degraded (dom_fit=skipped); re-run without --no-browser for live DOM audit.")
        if pv_l.get("blocked_options"):
            print(f"WARNING: Blocked option(s) {pv_l['blocked_options']} cannot be selected.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
