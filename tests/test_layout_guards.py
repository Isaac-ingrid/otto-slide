#!/usr/bin/env python3
"""Focused unit tests for SVG text overlap, OOXML shape overlap, and static fallback guards."""
from __future__ import annotations

import sys
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _layout_guards as lg
import deck_shell
import html_to_pptx
import lint_deck
import verify_contrast
import verify_deck


class TestLayoutAndOverlapGuards(unittest.TestCase):
    def test_readme_svgs_have_zero_text_overlaps(self) -> None:
        for readme_svg in sorted((ROOT / "assets" / "readme").rglob("*.svg")):
            r_rep = lint_deck.lint_deck_file(readme_svg, offline=True, strict_svg=False, check_contrast=False)
            ov_errs = [e for e in r_rep["errors"] if "svg-text-overlap" in e]
            self.assertEqual(ov_errs, [], f"{readme_svg.name}: {ov_errs}")

    def test_svg_text_overlap_relative_units_nested_offset_and_unclosed_svg(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            theme = verify_contrast.resolve_slide_theme("corporate", "paired")

            # 1. Colliding baseline label across bar values is caught; <defs>/<symbol> is ignored
            bad_svg_html = td_path / "bad-svg-overlap.html"
            deck_shell.compose_deck_file(
                [
                    {
                        "slide_number": 1,
                        "html": """<h2>P99 延迟趋势</h2>
<svg viewBox="0 0 880 540" role="img" aria-labelledby="s02-t s02-d">
  <title id="s02-t">P99 网关延迟对比</title>
  <desc id="s02-d">回归复现基准线长文字横穿柱顶数值标签的碰撞场景。</desc>
  <defs><symbol id="unused"><text x="200" y="92" font-size="28">Hidden Symbol</text></symbol></defs>
  <text x="76" y="102" font-size="20" font-weight="700">2025 Q4 同季基准线 184 ms（越低越好）</text>
  <text x="200" y="92" text-anchor="middle" font-size="28" font-weight="700">184 ms</text>
  <text x="450" y="105" text-anchor="middle" font-size="28" font-weight="700">176 ms</text>
</svg>""",
                    }
                ],
                bad_svg_html,
                theme=theme,
            )
            bad_rep = lint_deck.lint_deck_file(bad_svg_html, offline=True, strict_svg=True)
            self.assertEqual(bad_rep["status"], "FAIL")
            overlap_errs = [e for e in bad_rep["errors"] if "svg-text-overlap" in e]
            self.assertGreaterEqual(len(overlap_errs), 2, bad_rep["errors"])
            self.assertTrue(any("184 ms" in e for e in overlap_errs))
            self.assertTrue(any("176 ms" in e for e in overlap_errs))

            # 2. Separated top unit caption + end-anchored baseline passes cleanly
            good_svg_html = td_path / "good-svg-clean.html"
            deck_shell.compose_deck_file(
                [
                    {
                        "slide_number": 1,
                        "html": """<h2>P99 延迟趋势</h2>
<svg viewBox="0 0 880 540" role="img" aria-labelledby="s02-t s02-d">
  <title id="s02-t">P99 网关延迟对比</title>
  <desc id="s02-d">分离单位说明、基准线右对齐标签与柱顶数值后的无碰撞布局。</desc>
  <text x="72" y="38" font-size="20" font-weight="700">单位：ms · P99 网关延迟（越低越好）</text>
  <text x="824" y="154" text-anchor="end" font-size="19" font-weight="700">2025 Q4 同季基准线 184 ms</text>
  <text x="200" y="144" text-anchor="middle" font-size="28" font-weight="700">184 ms</text>
  <text x="450" y="151" text-anchor="middle" font-size="28" font-weight="700">176 ms</text>
  <text x="700" y="236" text-anchor="middle" font-size="32" font-weight="800">118 ms</text>
</svg>""",
                    }
                ],
                good_svg_html,
                theme=theme,
            )
            good_rep = lint_deck.lint_deck_file(good_svg_html, offline=True, strict_svg=True)
            self.assertEqual(good_rep["status"], "OK", good_rep["errors"])

            # 3. Relative em/% SVG lengths (<tspan dy="1.25em">, font-size="125%") and nested <svg x y> pass cleanly
            rel_svg_html = td_path / "relative-units-svg.html"
            deck_shell.compose_deck_file(
                [
                    {
                        "slide_number": 1,
                        "html": """<svg viewBox="0 0 600 300" role="img" aria-labelledby="rel-t rel-d" style="font-size:20px">
  <title id="rel-t">Relative SVG Units</title>
  <desc id="rel-d">Multiline tspan with em dy, percentage font-size, and offset nested svg.</desc>
  <text x="36" y="56" font-size="24"><tspan x="36" dy="0">Line One</tspan><tspan x="36" dy="1.25em">Line Two</tspan></text>
  <text x="36" y="168" font-size="125%">Scaled Percent Copy</text>
  <svg x="320" y="140" width="240" height="120" viewBox="0 0 240 120" role="img" aria-labelledby="in-t in-d">
    <title id="in-t">Inner</title><desc id="in-d">Nested viewport offset.</desc>
    <text x="36" y="56" font-size="22">Offset Nested Copy</text>
  </svg>
</svg>""",
                    }
                ],
                rel_svg_html,
                theme=theme,
            )
            rel_rep = lint_deck.lint_deck_file(rel_svg_html, offline=True, strict_svg=True)
            self.assertEqual(rel_rep["status"], "OK", rel_rep["errors"])

            # 4. Unclosed <svg> on slide 1 is flagged and never suppresses slide 2 overlap checks
            unclosed_html = td_path / "unclosed-svg.html"
            unclosed_html.write_text(
                """<!doctype html><html lang="en"><head><style>:root{--bg:#f4f6f9;--ink:#1e293b;--ink-muted:#475569;--accent:#1d4ed8}</style></head>
<body><div class="deck-stage">
  <section class="slide" data-slide="1"><svg viewBox="0 0 200 100" role="img" aria-labelledby="u1 u2"><title id="u1">T</title><desc id="u2">D</desc><text x="10" y="30">Unclosed</text></section>
  <section class="slide" data-slide="2"><svg viewBox="0 0 400 200" role="img" aria-labelledby="s2t s2d"><title id="s2t">T2</title><desc id="s2d">D2</desc><text x="40" y="80" font-size="28">Overlap Alpha</text><text x="45" y="82" font-size="28">Overlap Beta</text></svg></section>
</div></body></html>""",
                encoding="utf-8",
            )
            unc_rep = lint_deck.lint_deck_file(unclosed_html, offline=True, strict_svg=True)
            self.assertEqual(unc_rep["status"], "FAIL")
            self.assertTrue(any("unclosed <svg>" in e for e in unc_rep["errors"]), unc_rep["errors"])
            self.assertTrue(any("svg-text-overlap" in e for e in unc_rep["errors"]), unc_rep["errors"])

            # 5. SVG text crossing <line>, crossing stroked <rect> border, and exceeding viewBox
            geom_bad_html = td_path / "svg-geom-bad.html"
            deck_shell.compose_deck_file(
                [
                    {
                        "slide_number": 1,
                        "html": """<svg viewBox="0 0 500 260" role="img" aria-labelledby="gb-t gb-d">
  <title id="gb-t">Geometry Guard Checks</title>
  <desc id="gb-d">Text crossing dashed baseline, box border, and viewBox edge.</desc>
  <line x1="40" y1="90" x2="460" y2="90" stroke="#1e293b" stroke-width="2" stroke-dasharray="6 6"/>
  <text x="200" y="98" text-anchor="middle" font-size="28" font-weight="700">184 ms</text>
  <rect x="60" y="150" width="220" height="80" fill="none" stroke="#1d4ed8" stroke-width="2"/>
  <text x="170" y="158" text-anchor="middle" font-size="26" font-weight="700">Border Strike</text>
  <text x="440" y="50" font-size="28" font-weight="700">Clipped Right Label</text>
</svg>""",
                    }
                ],
                geom_bad_html,
                theme=theme,
            )
            geom_rep = lint_deck.lint_deck_file(geom_bad_html, offline=True, strict_svg=True)
            self.assertEqual(geom_rep["status"], "FAIL")
            self.assertTrue(any("svg-text-line-overlap" in e for e in geom_rep["errors"]), geom_rep["errors"])
            self.assertTrue(any("svg-text-border-overlap" in e for e in geom_rep["errors"]), geom_rep["errors"])
            self.assertTrue(any("svg-text-out-of-viewbox" in e for e in geom_rep["errors"]), geom_rep["errors"])

    def test_static_cjk_wrap_ooxml_overlap_audit_token_classes_and_fallback_warning(self) -> None:
        ns = {
            "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
            "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
        }
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            theme = verify_contrast.resolve_slide_theme("corporate", "paired")
            cover_html = td_path / "smoke-cover.html"
            deck_shell.compose_deck_file(
                [
                    {
                        "slide_number": 1,
                        "include_header": False,
                        "html": """<style>
.ed-grid { display: grid; grid-template-columns: 1.38fr 0.92fr; gap: 72px; }
.ed-title { font-size: 86px; font-weight: 800; }
.ed-sub { font-size: 30px; }
.ed-kpi { font-size: 164px; font-weight: 800; }
.ed-kpi-label { font-size: 28px; font-weight: 700; }
.scope-note { font-size: 23px; }
</style>
<div class="ed-grid">
  <div>
    <h1 class="ed-title">Gatekeeper 路由上线后尾部延迟同比降 35.9%</h1>
    <p class="ed-sub">P99 网关延迟由 2025 Q4 同季基准 184 ms 压降至 118 ms（越低越好），切换前 2026 Q2 为 176 ms。</p>
  </div>
  <div class="ed-stat">
    <div class="ed-kpi">118 ms</div>
    <p class="ed-kpi-label">2026 Q4 P99 网关延迟（同比 -35.9%）</p>
    <p class="scope-note">口径：生产美东集群峰值 12k RPS，不含冷启动。</p>
  </div>
</div>""",
                    }
                ],
                cover_html,
                theme=theme,
            )

            # 1. Explicit no_browser=True succeeds with zero overlaps and zero fallback warnings
            explicit_pptx = td_path / "explicit-static.pptx"
            exp_res = html_to_pptx.compile_html_to_pptx(cover_html, explicit_pptx, no_browser=True, do_audit=True)
            self.assertTrue(exp_res["ok"], exp_res.get("audit"))
            self.assertEqual(exp_res["warnings"], [])
            self.assertEqual(exp_res["audit"]["issues"], [])

            # 2a. Zero-dependency CDP live DOM enrichment & screenshot capture when Playwright pkg is absent
            if html_to_pptx.ru.find_browser():
                cdp_pptx = td_path / "cdp-live.pptx"
                cdp_verify_dir = td_path / "cdp-verify"
                with mock.patch.object(html_to_pptx, "HAS_PLAYWRIGHT", False):
                    cdp_res = html_to_pptx.compile_html_to_pptx(cover_html, cdp_pptx, no_browser=False, do_audit=True)
                    self.assertEqual(cdp_res["mode"], "dom-cdp", cdp_res)
                    self.assertTrue(cdp_res["ok"], cdp_res.get("audit"))
                    self.assertEqual(cdp_res["warnings"], [])
                    cdp_verify = verify_deck.verify_deliverables(
                        cover_html, pptx_path=cdp_pptx, out_dir=cdp_verify_dir, skip_render=False
                    )
                self.assertTrue(cdp_verify["verification_ok"], cdp_verify["issues"])
                if verify_deck.mt.HAS_PILLOW:
                    self.assertIn("browser_screenshots", cdp_verify["verified_tiers"])
                    self.assertTrue((cdp_verify_dir / "html-s01.png").is_file())

            # 2b. Implicit fallback (no Playwright AND no local browser) emits degraded-to-static-ooxml in both compiler & verify_deck
            fallback_pptx = td_path / "implicit-fallback.pptx"
            with mock.patch.object(html_to_pptx, "HAS_PLAYWRIGHT", False), mock.patch.object(html_to_pptx.ru, "find_browser", return_value=None):
                fb_res = html_to_pptx.compile_html_to_pptx(cover_html, fallback_pptx, no_browser=False, do_audit=True)
            self.assertEqual(fb_res["mode"], "static-ooxml")
            self.assertTrue(fb_res["ok"], fb_res.get("audit"))
            self.assertTrue(any("degraded-to-static-ooxml" in w for w in fb_res["warnings"]), fb_res["warnings"])
            fb_verify = verify_deck.verify_deliverables(cover_html, pptx_path=fallback_pptx, skip_render=True)
            self.assertTrue(fb_verify["verification_ok"], fb_verify["issues"])
            self.assertTrue(any("degraded-to-static-ooxml" in w for w in fb_verify["warnings"]), fb_verify["warnings"])

            # 3. Mutate PPTX to pre-fix overlapping Title 1 (y=268) + Subtitle (y=533) -> audit fails
            broken_pptx = td_path / "broken-overlap.pptx"
            with zipfile.ZipFile(explicit_pptx, "r") as zin, zipfile.ZipFile(broken_pptx, "w", compression=zipfile.ZIP_DEFLATED) as zout:
                for item in zin.infolist():
                    raw = zin.read(item.filename)
                    if item.filename == "ppt/slides/slide1.xml":
                        sroot = ET.fromstring(raw)
                        for sp in sroot.findall(".//p:sp", ns):
                            txt = "".join(t.text or "" for t in sp.findall(".//a:t", ns))
                            off = sp.find("p:spPr/a:xfrm/a:off", ns)
                            ext = sp.find("p:spPr/a:xfrm/a:ext", ns)
                            if off is not None and ext is not None:
                                if "Gatekeeper 路由上线后" in txt:
                                    off.set("y", str(html_to_pptx.px_emu(268)))
                                    ext.set("cx", str(html_to_pptx.px_emu(998)))
                                    ext.set("cy", str(html_to_pptx.px_emu(237)))
                                elif "P99 网关延迟由" in txt:
                                    off.set("y", str(html_to_pptx.px_emu(533)))
                                    ext.set("cx", str(html_to_pptx.px_emu(998)))
                        raw = ET.tostring(sroot, encoding="utf-8", xml_declaration=True)
                    zout.writestr(item, raw)

            bad_verify = verify_deck.verify_deliverables(cover_html, pptx_path=broken_pptx, skip_render=True)
            self.assertFalse(bad_verify["verification_ok"])
            self.assertTrue(any("pptx-shape-overlap" in iss for iss in bad_verify["issues"]), bad_verify["issues"])

            # 4. .status-banner / .pricing-grid class names must not false-match .ed-stat / .ed-grid
            status_html = td_path / "status-banner.html"
            deck_shell.compose_deck_file(
                [
                    {
                        "slide_number": 1,
                        "include_header": False,
                        "html": '<div class="status-banner"><p>Status line one</p></div><div class="pricing-grid"><p>Body line two</p></div>',
                    }
                ],
                status_html,
                theme=theme,
            )
            status_pptx = td_path / "status-banner.pptx"
            status_res = html_to_pptx.compile_html_to_pptx(status_html, status_pptx, no_browser=True, do_audit=True)
            self.assertTrue(status_res["ok"], status_res.get("audit"))
            with zipfile.ZipFile(status_pptx, "r") as zf:
                sroot_st = ET.fromstring(zf.read("ppt/slides/slide1.xml"))
            xs_st = [int(off.get("x", "0")) // 6350 for off in sroot_st.findall(".//p:sp/p:spPr/a:xfrm/a:off", ns)]
            self.assertEqual(xs_st, [112, 112])

            # 5. Multi-paragraph wrap="none" overlap + float/non-numeric OOXML attributes do not crash
            multi_p_xml = ET.fromstring(
                """<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">
<p:cSld><p:spTree>
  <p:sp>
    <p:nvSpPr><p:cNvPr id="2" name="MultiPara"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>
    <p:spPr><a:xfrm><a:off x="711200.5" y="1270000"/><a:ext cx="5080000" cy="1270000"/></a:xfrm></p:spPr>
    <p:txBody><a:bodyPr wrap="none"/>
      <a:p><a:r><a:rPr sz="2400" b="1"/><a:t>First Line Heading</a:t></a:r></a:p>
      <a:p><a:r><a:rPr sz="2400" b="1"/><a:t>Second Line Heading</a:t></a:r></a:p>
      <a:p><a:r><a:rPr sz="bad" b="1"/><a:t>Third Line Heading</a:t></a:r></a:p>
    </p:txBody>
  </p:sp>
  <p:sp>
    <p:nvSpPr><p:cNvPr id="3" name="CollidingSub"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>
    <p:spPr><a:xfrm><a:off x="711200" y="1841500"/><a:ext cx="5080000" cy="381000"/></a:xfrm></p:spPr>
    <p:txBody><a:bodyPr wrap="none"/><a:p><a:r><a:rPr sz="1600"/><a:t>Subcopy over line 2</a:t></a:r></a:p></p:txBody>
  </p:sp>
</p:spTree></p:cSld></p:sld>"""
            )
            mp_issues = lg.audit_ooxml_slide_overlaps(multi_p_xml, 1, ns)
            self.assertTrue(any("pptx-shape-overlap" in iss for iss in mp_issues), mp_issues)

    def test_25d_spatial_polygon_and_diagonal_polyline_callout_guards_and_pptx_polygons(self) -> None:
        ns = {
            "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
            "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
        }
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            theme = verify_contrast.resolve_slide_theme("corporate", "paired")

            # 1. Diagonal <polyline> elbow leader crossing callout copy AND <text> crossing 2.5D <polygon> edge are flagged
            bad_25d_html = td_path / "bad-25d-callout.html"
            deck_shell.compose_deck_file(
                [
                    {
                        "slide_number": 1,
                        "html": """<svg viewBox="0 0 1200 420" role="img" aria-labelledby="b25-t b25-d">
  <title id="b25-t">2.5D Callout Collision Regression</title>
  <desc id="b25-d">Diagonal polyline elbow leader strikes right label and label strikes isometric polygon border.</desc>
  <polygon points="360,60 720,115 410,190 50,135" fill="var(--accent)" fill-opacity="0.14" stroke="var(--accent)" stroke-width="2.5"/>
  <text x="540" y="96" text-anchor="middle" font-size="24" font-weight="700">Edge Crossing Plane Copy</text>
  <polyline points="724,115 830,72 980,72" fill="none" stroke="var(--accent)" stroke-width="2.5"/>
  <text x="800" y="80" font-size="24" font-weight="700">02 / Guarded Tunnel Layer</text>
</svg>""",
                    }
                ],
                bad_25d_html,
                theme=theme,
            )
            bad_rep = lint_deck.lint_deck_file(bad_25d_html, offline=True, strict_svg=True)
            self.assertEqual(bad_rep["status"], "FAIL")
            line_errs = [e for e in bad_rep["errors"] if "svg-text-line-overlap" in e]
            self.assertGreaterEqual(len(line_errs), 2, bad_rep["errors"])
            self.assertTrue(any("Edge Crossing Plane Copy" in e for e in line_errs), line_errs)
            self.assertTrue(any("02 / Guarded Tunnel Layer" in e for e in line_errs), line_errs)

            # 2. Clean 2.5D isometric <polygon> plane + elbow <polyline> callout passes lint & compiles to OOXML polygons
            good_25d_html = td_path / "good-25d-callout.html"
            good_25d_pptx = td_path / "good-25d-callout.pptx"
            deck_shell.compose_deck_file(
                [
                    {
                        "slide_number": 1,
                        "include_header": False,
                        "html": """<h2>2.5D Spatial Plane</h2>
<svg viewBox="0 0 1200 420" role="img" aria-labelledby="g25-t g25-d">
  <title id="g25-t">Clean 2.5D Spatial Plane</title>
  <desc id="g25-d">Isometric slab with front bevels and non-colliding right-side elbow callout.</desc>
  <polygon points="360,60 720,115 410,190 50,135" fill="var(--accent)" fill-opacity="0.15" stroke="var(--accent)" stroke-width="2.8"/>
  <polygon points="50,135 410,190 410,202 50,147" fill="var(--accent)" fill-opacity="0.25" stroke="none"/>
  <polygon points="410,190 720,115 720,127 410,202" fill="var(--accent)" fill-opacity="0.34" stroke="none"/>
  <text x="385" y="132" text-anchor="middle" fill="var(--ink)" font-size="24" font-weight="700">L2 · Guarded Bridge</text>
  <polyline points="728,115 786,82 854,82" fill="none" stroke="var(--accent)" stroke-width="2.5"/>
  <text x="872" y="90" fill="var(--ink)" font-size="25" font-weight="700">02 / Outbound Tunnel</text>
</svg>""",
                    }
                ],
                good_25d_html,
                theme=theme,
            )
            good_rep = lint_deck.lint_deck_file(good_25d_html, offline=True, strict_svg=True)
            self.assertEqual(good_rep["status"], "OK", good_rep["errors"])
            self.assertEqual(good_rep["warnings"], [])

            comp_rep = html_to_pptx.compile_html_to_pptx(good_25d_html, good_25d_pptx, no_browser=True, do_audit=True)
            self.assertTrue(comp_rep["ok"], comp_rep.get("audit"))
            with zipfile.ZipFile(good_25d_pptx, "r") as zf:
                sroot = ET.fromstring(zf.read("ppt/slides/slide1.xml"))
            poly_shapes = [
                sp for sp in sroot.findall(".//p:sp", ns)
                if (sp.find("p:nvSpPr/p:cNvPr", ns) is not None and "SVG polygon" in sp.find("p:nvSpPr/p:cNvPr", ns).get("name", ""))
                and sp.find("p:spPr/a:custGeom/a:pathLst/a:path/a:close", ns) is not None
            ]
            self.assertEqual(len(poly_shapes), 3)


if __name__ == "__main__":
    unittest.main()
