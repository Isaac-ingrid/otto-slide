#!/usr/bin/env python3
"""Environment capability detector for otto-slide (Tier 0 stdlib vs Tier 1 media/PPTX).

Pure Python 3.10+ standard library. Never prints or logs secret values from environment variables.

Usage:
  python scripts/doctor.py [--smoke] [--json]
"""
from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
import os
import platform
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from time import monotonic
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
import _runtime_utils as ru
from _first_run import installation, workbook_status


def _probe_pkg(module_name: str, dist_name: str) -> dict[str, Any]:
    spec = importlib.util.find_spec(module_name)
    if spec is None:
        return {"installed": False, "version": None}
    version: str | None = None
    try:
        version = importlib.metadata.version(dist_name)
    except importlib.metadata.PackageNotFoundError:
        version = "unknown"
    return {"installed": True, "version": version}


def _version_alignment() -> dict[str, Any]:
    def version(path):
        try:
            text = path.read_text("utf-8-sig")
        except (OSError, UnicodeError):
            return None
        match = re.search(r"""(?m)^\s*version:\s*['"]?([\w.+-]+)""", text)
        return match[1] if match else None

    local = _SCRIPTS_DIR.parent / "SKILL.md"
    current = version(local)
    copies, warnings = {}, []
    for host in (".agents", ".codex", ".claude"):
        relative = Path(host) / "skills/otto-slide/SKILL.md"
        path = Path.home() / relative
        installed = version(path)
        if not installed or path.resolve() == local.resolve():
            continue
        copies[relative.as_posix()] = installed
        if current and current != installed:
            warnings.append(f"版本不一致，当前仓库 {current}，~/{relative.as_posix()} 为 {installed}。请核对宿主加载的技能版本。")
    return dict(current=current, installed=copies, warnings=warnings)


def smoke_browser() -> dict[str, Any]:
    from _cdp_dom import CdpBrowserSession
    started = monotonic()
    session = CdpBrowserSession(800, 600, offline=True)
    result = {"ok": False, "stage": "launch"}
    closing = None
    try:
        with TemporaryDirectory(prefix="otto-doctor-") as tmp:
            page = Path(tmp) / "offline.html"
            page.write_text('<div id="deck-stage"><section class="slide is-active" data-slide="1" '
                            'style="width:321px;height:123px"></section></div>', encoding="utf8")
            with session:
                try:
                    result["stage"] = "navigation"
                    session.goto_slide(page.as_uri(), 1)
                    result["stage"] = "measurement"
                    result["width_px"] = session.evaluate_json(
                        "document.querySelector('.slide').getBoundingClientRect().width")
                    if result["width_px"] != 321:
                        raise ValueError("浏览器返回的页面宽度异常")
                    result["stage"] = "shutdown"
                finally:
                    closing = monotonic()
            result["exit_seconds"] = round(monotonic() - closing, 3)
            result["ok"] = (session.exit_code == 0 and not session.forced_exit
                            and not session.cleanup_warnings and result["exit_seconds"] <= 4)
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    result.update(exit_code=session.exit_code, forced_exit=session.forced_exit,
                  cleanup_warnings=session.cleanup_warnings, elapsed_seconds=round(monotonic()-started, 3))
    if result["ok"]:
        result["stage"] = "complete"
    return result


def collect_environment_report() -> dict[str, Any]:
    py_ok = sys.version_info >= (3, 10)
    pkgs = {
        "pillow": _probe_pkg("PIL", "Pillow"),
        "python_pptx": _probe_pkg("pptx", "python-pptx"),
        "lxml": _probe_pkg("lxml", "lxml"),
        "playwright": _probe_pkg("playwright", "playwright"),
        **{name: _probe_pkg(name, name) for name in ("openpyxl", "pypdfium2", "defusedxml", "xlsxwriter")},
    }

    browser_bin = ru.find_browser()
    pw_cached = ru.find_playwright_cached_chromium()
    soffice_bin = ru.find_soffice_binary()
    pdftoppm_bin = ru.find_pdftoppm_binary()
    uv_bin = shutil.which("uv")

    gemini_key_present = bool((os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip())
    openai_key_present = bool((os.environ.get("OPENAI_API_KEY") or os.environ.get("OTTO_IMAGE_API_KEY") or "").strip())
    custom_base_present = bool((os.environ.get("OTTO_IMAGE_BASE_URL") or os.environ.get("OPENAI_BASE_URL") or "").strip())

    has_builtin_pptx = py_ok
    has_pw_dom = py_ok and pkgs["playwright"]["installed"] and bool(browser_bin)
    has_cdp_dom = py_ok and bool(browser_bin)
    has_dom_pptx = has_pw_dom or has_cdp_dom

    if has_pw_dom:
        pptx_mode = "dom-playwright"
    elif has_cdp_dom:
        pptx_mode = "dom-cdp"
    elif has_builtin_pptx:
        pptx_mode = "static-ooxml"
    else:
        pptx_mode = "html-print-pdf"

    if gemini_key_present or openai_key_present:
        image_api_status = "configured"
    else:
        image_api_status = "unconfigured"

    has_pillow = pkgs["pillow"]["installed"]
    def capability(*requirements):
        missing = [name for name in requirements if not pkgs[name]["installed"]]
        if not py_ok:
            missing.append("Python >= 3.10")
        return {"ready": not missing, "missing": missing}

    skill = installation()
    charts = workbook_status()
    return {
        "ok": py_ok and skill["ready"],
        "skill": skill,
        "chart_workbooks": charts,
        "version_alignment": _version_alignment(),
        "capabilities": {
            "native_pptx_shapes_text": capability(),
            "editable_chart_workbooks": capability("python_pptx", "xlsxwriter", "lxml", "pillow"),
            "extract_pptx": capability(),
            "import_pptx_images": capability("pillow"),
            "import_docx": capability("pillow", "defusedxml"),
            "import_xlsx": capability("pillow", "openpyxl", "defusedxml"),
            "import_pdf": capability("pillow", "pypdfium2"),
            "markdown_images": capability("pillow"),
        },
        "python_version": platform.python_version(),
        "platform": sys.platform,
        "probe_level": "static-discovery (live browser launch verified at compile/verify time)",
        "tier0_ready": py_ok,
        "tier1_media_ready": has_pillow,
        "tier1_pptx_ready": has_builtin_pptx,
        "tier1_dom_pptx_ready": has_dom_pptx,
        "pptx_mode": pptx_mode,
        "predicted_pptx_mode": pptx_mode,
        "deliverable_routes": {
            "track_a_html_and_pdf": {"ready": py_ok, "requires_pillow": False, "requires_browser": "optional_for_print_pdf"},
            "track_a_native_pptx": {"ready": has_builtin_pptx, "predicted_mode": pptx_mode, "requires_pillow": False},
            "track_b_image_pack_export": {
                "ready": py_ok and has_pillow,
                "requires_pillow": True,
                "note": "media_tools.py export-images requires Pillow and ratio-matched s1..sN images (or Track A HTML/PDF portrait cards when Pillow is absent).",
            },
            "track_b_editable_restore": {
                "ready": py_ok and has_pillow,
                "requires_pillow": True,
                "note": "Stage-2 measure_slide_layout.py + crop/sheet-slice require Pillow; fall back to Track A SVG/HTML when Pillow is absent.",
            },
        },
        "packages": pkgs,
        "binaries": {
            "browser": browser_bin,
            "playwright_chromium": pw_cached,
            "soffice": soffice_bin,
            "pdftoppm": pdftoppm_bin,
            "uv": uv_bin,
        },
        "image_api": {
            "status": image_api_status,
            "gemini_env_present": gemini_key_present,
            "openai_compatible_env_present": openai_key_present,
            "custom_base_url_present": custom_base_present,
            "note": "Host native image tool takes priority when available; gen_image_api.py is an optional fallback.",
        },
    }


def main(argv: list[str] | None = None) -> int:
    ru.configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Inspect local otto-slide Tier 0 and Tier 1 runtime capabilities.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report")
    parser.add_argument("--smoke", action="store_true", help="Launch, measure and close a local offline CDP page")
    args = parser.parse_args(argv)

    report = collect_environment_report()
    if args.smoke:
        report["smoke"] = smoke_browser()
        report["ok"] = report["ok"] and report["smoke"]["ok"]
        report["probe_level"] = "static-discovery + live offline CDP"
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"otto-slide doctor (Python {report['python_version']} on {report['platform']})")
        print("  Skill files:", "READY" if report["skill"]["ready"] else report["skill"])
        print("  Editable chart workbooks:", report["chart_workbooks"])
        print(f"  Tier 0 (stdlib HTML / WCAG / SVG / PPTX-extract): {'READY' if report['tier0_ready'] else 'FAIL'}")
        print(f"  Tier 1 Media (Pillow):                            {'READY' if report['tier1_media_ready'] else 'MISSING'}")
        print(f"  Tier 1 Native PPTX ({report['pptx_mode']}):      {'READY' if report['tier1_pptx_ready'] else 'MISSING'}")
        print(f"  Browser binary:                                   {report['binaries']['browser'] or 'not found'}")
        print(f"  LibreOffice (soffice):                            {report['binaries']['soffice'] or 'not found'}")
        print(f"  Optional Image API env:                           {report['image_api']['status']}")
        for task, status in report["capabilities"].items():
            print(f"  {task}: " + ("READY" if status["ready"] else "MISSING " + ", ".join(status["missing"])))
        for message in report["version_alignment"]["warnings"]:
            print("  " + message)
        if args.smoke:
            print("  CDP smoke:", json.dumps(report["smoke"], ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
