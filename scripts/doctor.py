#!/usr/bin/env python3
"""Environment capability detector for otto-slide (Tier 0 stdlib vs Tier 1 media/PPTX).

Pure Python 3.10+ standard library. Never prints or logs secret values from environment variables.

Usage:
  python scripts/doctor.py [--json]
"""
from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
import os
import platform
import shutil
import sys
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


def collect_environment_report() -> dict[str, Any]:
    py_ok = sys.version_info >= (3, 10)
    pkgs = {
        "pillow": _probe_pkg("PIL", "Pillow"),
        "python_pptx": _probe_pkg("pptx", "python-pptx"),
        "lxml": _probe_pkg("lxml", "lxml"),
        "playwright": _probe_pkg("playwright", "playwright"),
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
    skill = installation()
    charts = workbook_status()
    return {
        "ok": py_ok and skill["ready"],
        "skill": skill,
        "chart_workbooks": charts,
        "python_version": platform.python_version(),
        "platform": sys.platform,
        "probe_level": "local discovery and workbook test (browser verified at export)",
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
    args = parser.parse_args(argv)

    report = collect_environment_report()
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
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
