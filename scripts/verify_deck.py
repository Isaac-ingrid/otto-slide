#!/usr/bin/env python3
"""Structural, parity, and optional visual verification gate for otto-slide deliverables.

Verifies `web/index.html` and optional `dist/deck.pptx` (plus optional `--ref-dir` Stage-1
reference drafts) and writes a structured `verify/verification-report.json`:
  1. HTML static & accessibility audit via `lint_deck.py` (offline safety, contrast, SVG
     viewBox/a11y, anti-slop rules, floating bleed cutout heuristic).
  2. HTML <-> PPTX structural & copy parity via `extract_pptx_lite.py` + `html_to_pptx.audit_compiled_pptx`:
     checks slide count, editable slide text, table count, and image structure.
  3. Reference layout polarity & background parity via `measure_slide_layout.py` when
     `--ref-dir` and `Pillow` are present.
  4. Honest verification tier reporting (`structural_html`, `structural_pptx`, `ref_parity`,
     `browser_screenshots`), capturing Playwright screenshots when available unless `--skip-render` is set.

Usage:
  python scripts/verify_deck.py --html web/index.html [--pptx dist/deck.pptx] [--ref-dir assets/reference] [--out-dir verify] [--slides 1,2] [--skip-pptx] [--json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
import _cdp_dom as cdp_dom
import _layout_guards as lg
import _pptx_copy_gate as copy_gate
import _runtime_utils as ru
import extract_pptx_lite as epl
import html_to_pptx as h2p
import lint_deck as ld
import measure_slide_layout as msl
import media_tools as mt


def _parse_slide_filter(raw: str | None) -> set[int] | None:
    if not raw or not raw.strip():
        return None
    out: set[int] = set()
    for part in re.split(r"[,\s]+", raw.strip()):
        if not part:
            continue
        if "-" in part:
            lo, hi = part.split("-", 1)
            for k in range(int(lo), int(hi) + 1):
                out.add(k)
        else:
            out.add(int(part))
    return out or None


def _check_floating_bleed_cutouts(html_text: str) -> list[str]:
    """Flag cropped assets with 'bleed' in filename/class that lack edge anchoring (top/bottom/left/right: 0)."""
    issues: list[str] = []
    for m in re.finditer(r"<img\b([^>]+)>", html_text, re.I):
        attrs = m.group(1)
        if "bleed" not in attrs.lower():
            continue
        if not re.search(r"\b(?:top|bottom|left|right)\s*:\s*0(?:px|%)?\b", attrs, re.I):
            issues.append("floating-bleed-cutout: <img> marked as bleed lacks inline edge anchor (top/bottom/left/right: 0)")
    return issues


def verify_deliverables(
    html_path: Path,
    *,
    pptx_path: Path | None = None,
    ref_dir: Path | None = None,
    out_dir: Path | None = None,
    slides_filter: set[int] | None = None,
    skip_pptx: bool = False,
    skip_render: bool = False,
    offline: bool = True,
) -> dict[str, Any]:
    html_abs = html_path.resolve()
    if not html_abs.is_file():
        raise FileNotFoundError(f"HTML file not found: {html_abs}")

    issues: list[str] = []
    warnings: list[str] = []
    verified_tiers: list[str] = ["structural_html"]

    # 1. Static HTML/SVG/WCAG lint
    lint_rep = ld.lint_deck_file(html_abs, offline=offline, strict_svg=True)
    issues.extend(lint_rep["errors"])
    warnings.extend(lint_rep["warnings"])

    raw_html = html_abs.read_text(encoding="utf-8", errors="replace")
    issues.extend(_check_floating_bleed_cutouts(raw_html))

    cw, ch = h2p.detect_canvas_size(raw_html)
    tokens, rules = h2p.parse_css_tokens_and_rules(raw_html)
    static_parser = h2p._StaticDeckParser(tokens, rules, cw, ch)
    static_parser.feed(raw_html)
    static_parser.close()
    html_slides = static_parser.slides

    # 2. Optional Reference Draft Parity
    ref_summary: dict[str, Any] | None = None
    if ref_dir is not None and ref_dir.is_dir() and msl.HAS_PILLOW:
        ref_imgs = msl.find_reference_slides(ref_dir)
        if ref_imgs:
            verified_tiers.append("ref_parity")
            skel = msl.measure_deck_layout(ref_imgs)
            ref_summary = skel["deck_summary"]
            for idx, r_sl in enumerate(skel["slides"]):
                s_num = idx + 1
                if slides_filter and s_num not in slides_filter:
                    continue
                if idx < len(html_slides):
                    h_sl = html_slides[idx]
                    if r_sl["backdrop_recommendation"] == "clean_backdrop_plate" and not h_sl.get("bg_image"):
                        issues.append(
                            f"slide {s_num}: background-mismatch (reference requires clean_backdrop_plate bg_image)"
                        )

    # 3. Optional Native PPTX Parity Audit
    pptx_report: dict[str, Any] | None = None
    text_parity: dict[str, Any] | None = None
    if pptx_path is not None and not skip_pptx:
        p_abs = pptx_path.resolve()
        if not p_abs.is_file():
            issues.append(f"PPTX file not found: {p_abs}")
        else:
            verified_tiers.append("structural_pptx")
            if lg.read_pptx_compile_mode(p_abs) == "static-ooxml-fallback":
                warnings.append(
                    "degraded-to-static-ooxml: PPTX was compiled without live browser DOM measurement; "
                    "install 'playwright' for exact line-break geometry or pass --no-browser if intentional"
                )
            audit = h2p.audit_compiled_pptx(
                p_abs,
                expected_slides=len(html_slides),
                expected_w_emu=h2p.px_emu(cw),
                expected_h_emu=h2p.px_emu(ch),
            )
            issues.extend(audit["issues"])
            extracted = epl.extract_pptx_package(p_abs)
            text_parity = copy_gate.check_copy(raw_html, extracted['slides'], slides_filter)
            if text_parity['checked_slides']:
                verified_tiers.append('pptx_text_parity')
            for missing in text_parity['missing']:
                text = missing['text']
                excerpt = text if len(text) <= 120 else text[:117] + '…'
                issues.append(f"slide {missing['slide']}: pptx-missing-text ({missing['kind']}) {excerpt!r}")
            for idx, h_sl in enumerate(html_slides):
                s_num = idx + 1
                if slides_filter and s_num not in slides_filter:
                    continue
                if idx >= len(extracted["slides"]):
                    break
                p_sl = extracted["slides"][idx]
                html_imgs = [e for e in h_sl["elements"] if e["kind"] == "image"]
                html_tbls = [e for e in h_sl["elements"] if e["kind"] == "table"]
                if len(html_tbls) != len(p_sl["tables"]):
                    issues.append(
                        f"slide {s_num}: pptx-table-mismatch (HTML has {len(html_tbls)}, PPTX has {len(p_sl['tables'])})"
                    )
                if html_imgs:
                    # Only flag missing images if source image actually existed on disk
                    existing_imgs = [
                        e for e in html_imgs if (html_abs.parent / e["src"]).resolve().is_file()
                    ]
                    if len(p_sl["images"]) < len(existing_imgs):
                        issues.append(
                            f"slide {s_num}: pptx-missing-image (HTML has {len(existing_imgs)}, PPTX has {len(p_sl['images'])})"
                        )
            pptx_report = audit

    # 4. Optional Headless Browser Screenshot Capture (Playwright or zero-dep CDP + Pillow)
    rendered_shots: list[str] = []
    contact_sheet: str | None = None
    if out_dir is not None:
        out_abs = out_dir.resolve()
        out_abs.mkdir(parents=True, exist_ok=True)
        if not skip_render and mt.HAS_PILLOW:
            uri = html_abs.as_uri()
            shot_paths: list[Path] = []
            last_render_err: Exception | None = None
            if h2p.HAS_PLAYWRIGHT and h2p.pw_sync is not None:
                try:
                    with h2p.pw_sync.sync_playwright() as p:
                        browser = ru.launch_chromium(p, headless=True)
                        ctx = browser.new_context(viewport={"width": cw, "height": ch}, device_scale_factor=1)
                        page = ctx.new_page()
                        for idx in range(1, len(html_slides) + 1):
                            if slides_filter and idx not in slides_filter:
                                continue
                            page.goto(f"{uri}?slide={idx}", wait_until="load", timeout=15000)
                            sp = out_abs / f"html-s{idx:02d}.png"
                            page.screenshot(path=str(sp))
                            shot_paths.append(sp)
                        ctx.close()
                        browser.close()
                except Exception as exc:
                    last_render_err = exc
                    shot_paths.clear()
            if not shot_paths and ru.find_browser():
                try:
                    with cdp_dom.CdpBrowserSession(cw, ch) as sess:
                        for idx in range(1, len(html_slides) + 1):
                            if slides_filter and idx not in slides_filter:
                                continue
                            sess.goto_slide(uri, idx)
                            sp = out_abs / f"html-s{idx:02d}.png"
                            sp.write_bytes(sess.screenshot_png())
                            shot_paths.append(sp)
                except Exception as exc:
                    last_render_err = exc
                    shot_paths.clear()
            if shot_paths:
                rendered_shots.extend(str(sp) for sp in shot_paths)
                verified_tiers.append("browser_screenshots")
                sheet_p = out_abs / "html-overview.png"
                mt.stitch_contact_sheet(shot_paths, sheet_p, cols=min(2, len(shot_paths)))
                contact_sheet = str(sheet_p)
            elif last_render_err is not None:
                warnings.append(f"headless screenshot capture skipped: {last_render_err}")

    ok = len(issues) == 0
    report: dict[str, Any] = {
        "verification_ok": ok,
        "status": "OK" if ok else "FAIL",
        "html": str(html_abs),
        "pptx": str(pptx_path.resolve()) if (pptx_path and not skip_pptx) else None,
        "slide_count": len(html_slides),
        "canvas": {"width": cw, "height": ch},
        "verified_tiers": verified_tiers,
        "unverified_tiers": [
            t for t in ("browser_screenshots", "soffice_pptx_render") if t not in verified_tiers
        ],
        "pptx_audit": pptx_report,
        "pptx_text_parity": text_parity,
        "ref_summary": ref_summary,
        "screenshots": rendered_shots,
        "contact_sheet": contact_sheet,
        "issues": issues,
        "warnings": warnings,
    }
    if out_dir is not None:
        rep_file = out_dir.resolve() / "verification-report.json"
        rep_file.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        report["report_path"] = str(rep_file)
    return report


def main(argv: list[str] | None = None) -> int:
    ru.configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Verify otto-slide HTML deck and native .pptx deliverables.")
    parser.add_argument("--html", type=Path, required=True, help="Assembled web/index.html")
    parser.add_argument("--pptx", type=Path, default=None, help="Optional compiled dist/deck.pptx")
    parser.add_argument("--ref-dir", type=Path, default=None, help="Optional Stage-1 assets/reference directory")
    parser.add_argument("--out-dir", type=Path, default=None, help="Directory for verification report and screenshots")
    parser.add_argument("--slides", type=str, default=None, help="Comma/range filter for incremental slide checks (e.g. 1,3-4)")
    parser.add_argument("--skip-pptx", action="store_true", help="Verify HTML only")
    parser.add_argument("--skip-render", action="store_true", help="Skip headless browser screenshot capture")
    parser.add_argument("--allow-remote", action="store_true", help="Allow external HTTP(S) font/media links")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    args = parser.parse_args(argv)

    try:
        rep = verify_deliverables(
            args.html,
            pptx_path=args.pptx,
            ref_dir=args.ref_dir,
            out_dir=args.out_dir,
            slides_filter=_parse_slide_filter(args.slides),
            skip_pptx=args.skip_pptx,
            skip_render=args.skip_render,
            offline=not args.allow_remote,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(
            f"verify_deck: verification_ok={rep['verification_ok']} slides={rep['slide_count']} "
            f"tiers={','.join(rep['verified_tiers'])} issues={len(rep['issues'])}"
        )
        for iss in rep["issues"]:
            print(f"  [ISSUE] {iss}", file=sys.stderr)
    return 0 if rep["verification_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
