#!/usr/bin/env python3
"""Stage C regression suite: preview-to-deck consistency, single-page edit, stale shared-scene
tracking, manual-edit conflict protection, rollback safety, no-browser degradation, and 4-layer reporting.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET
from zipfile import ZipFile
import zlib

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import extract_pptx_lite as epl

PREVIEW_CLI = str(SCRIPTS / "preview_styles.py")
DECK_CLI = str(SCRIPTS / "deck_shell.py")
LINT_CLI = str(SCRIPTS / "lint_deck.py")
PPTX_CLI = str(SCRIPTS / "html_to_pptx.py")
VERIFY_CLI = str(SCRIPTS / "verify_deck.py")
LIGHT_ESSAY = ROOT / "assets" / "previews" / "light-essay.zh-CN.json"
EV_STORY = ROOT / "assets" / "previews" / "global-ev-sales.zh-CN.json"
EMU_PER_PX = 6350.0


def _make_rgb_png(w: int, h: int, rgb: tuple[int, int, int]) -> bytes:
    def _chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + (bytes(rgb) * w) for _ in range(h))
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(raw, 9)) + _chunk(b"IEND", b"")


def _run_cli(cmd: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace", timeout=90)


def _copy_light_essay_workspace(dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    for name in (
        "light-essay.zh-CN.json",
        "blue_hour_lighthouse_coastal.jpg",
        "silver_audio_controlle.jpg",
        "artisan_ceramic_hands_wheel.jpg",
    ):
        shutil.copy2(ROOT / "assets" / "previews" / name, dest / name)
    return dest / "light-essay.zh-CN.json"


def _snapshot_tree_hashes(directory: Path) -> dict[str, str]:
    return {
        str(p.relative_to(directory)).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(directory.rglob("*"))
        if p.is_file()
    }


class TestStageCConsistencyAndPartialEdit(unittest.TestCase):
    def test_preview_manifest_no_base64_and_same_filename_image_mutation_blocked(self) -> None:
        """Preview manifest records digests without base64; mutating image bytes under same filename fails closed."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            story_p = _copy_light_essay_workspace(root / "src")
            board_html = root / "preview" / "board.html"
            board_json = root / "preview" / "board.json"
            web_html = root / "web" / "index.html"

            p_pv = _run_cli([sys.executable, PREVIEW_CLI, "--story", str(story_p), "--no-browser", "--out", str(board_html), "--json"])
            self.assertEqual(p_pv.returncode, 0, p_pv.stderr)
            raw_board_json = board_json.read_text(encoding="utf-8")
            self.assertNotIn("data:image/", raw_board_json)
            manifest = json.loads(raw_board_json)
            self.assertTrue(manifest.get("story_digest"))
            self.assertEqual(sorted(manifest["image_digests"].keys()), ["clay-photo", "coast-photo", "dial-photo"])
            self.assertEqual(len(manifest["page_fingerprints"]), 6)
            self.assertIn("verification_layers", manifest)

            # Materialize initial clean deck
            p_mat = _run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(board_json),
                "--story", str(story_p), "--select", "editorial", "--no-browser", "--out", str(web_html), "--json",
            ])
            self.assertEqual(p_mat.returncode, 0, p_mat.stderr)
            mat = json.loads(p_mat.stdout)
            self.assertTrue(mat["preview_consistency"]["verified"])
            lock_raw = (root / "web" / "story-lock.json").read_text(encoding="utf-8")
            self.assertNotIn("data:image/", lock_raw)
            before_hashes = _snapshot_tree_hashes(root / "web")

            # Replace bytes of silver_audio_controlle.jpg keeping exact same filename (valid JPEG copy from clay jpg)
            shutil.copy2(root / "src" / "artisan_ceramic_hands_wheel.jpg", root / "src" / "silver_audio_controlle.jpg")
            p_stale = _run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(board_json),
                "--story", str(story_p), "--select", "editorial", "--no-browser", "--out", str(web_html), "--json",
            ])
            self.assertEqual(p_stale.returncode, 2)
            self.assertIn("same filename", p_stale.stderr)
            self.assertIn("dial-photo", p_stale.stderr)
            self.assertIn("silver_audio_controlle.jpg", p_stale.stderr)
            self.assertEqual(_snapshot_tree_hashes(root / "web"), before_hashes)

    def test_swapped_dual_image_order_page_reorder_copy_edit_and_legacy_manifest_fallback(self) -> None:
        """Stale preview catches swapped image_refs, page reorder, and copy change; legacy manifests stay compatible."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            story_p = _copy_light_essay_workspace(root / "src")
            board_html = root / "preview" / "board.html"
            board_json = root / "preview" / "board.json"
            self.assertEqual(_run_cli([sys.executable, PREVIEW_CLI, "--story", str(story_p), "--no-browser", "--out", str(board_html), "--json"]).returncode, 0)
            orig_story = json.loads(story_p.read_text(encoding="utf-8"))

            # 1. Swap Page 04 dual-image order [dial-photo, clay-photo] -> [clay-photo, dial-photo]
            swapped = json.loads(json.dumps(orig_story))
            swapped["pages"][3]["image_refs"] = ["clay-photo", "dial-photo"]
            story_p.write_text(json.dumps(swapped, ensure_ascii=False, indent=2), encoding="utf-8")
            p_swap = _run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(board_json),
                "--story", str(story_p), "--select", "editorial", "--no-browser", "--out", str(root / "w1" / "index.html"), "--json",
            ])
            self.assertEqual(p_swap.returncode, 2)
            self.assertIn("compare-04", p_swap.stderr)
            self.assertIn("order swapped", p_swap.stderr)
            self.assertFalse((root / "w1" / "index.html").exists())

            # 2. Reorder inner pages (swap Page 03 & Page 05)
            reordered = json.loads(json.dumps(orig_story))
            reordered["pages"][2], reordered["pages"][4] = reordered["pages"][4], reordered["pages"][2]
            story_p.write_text(json.dumps(reordered, ensure_ascii=False, indent=2), encoding="utf-8")
            p_reord = _run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(board_json),
                "--story", str(story_p), "--select", "editorial", "--no-browser", "--out", str(root / "w2" / "index.html"), "--json",
            ])
            self.assertEqual(p_reord.returncode, 2)
            self.assertIn("page order changed", p_reord.stderr)

            # 3. Restore original story & test legacy theme-only preview manifest (no story_digest / no pages)
            story_p.write_text(json.dumps(orig_story, ensure_ascii=False, indent=2), encoding="utf-8")
            legacy_html = root / "legacy_pv" / "board.html"
            legacy_json = root / "legacy_pv" / "board.json"
            self.assertEqual(_run_cli([sys.executable, PREVIEW_CLI, "--title", "Legacy Theme Only", "--out", str(legacy_html), "--json"]).returncode, 0)
            p_leg = _run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(legacy_json),
                "--story", str(story_p), "--select", "option-a", "--no-browser", "--out", str(root / "w_leg" / "index.html"), "--json",
            ])
            self.assertEqual(p_leg.returncode, 0, p_leg.stderr)
            leg_res = json.loads(p_leg.stdout)
            self.assertTrue(leg_res["legacy_theme_only"])
            self.assertEqual(leg_res["preview_consistency"]["status"], "unverified_legacy_manifest")
            self.assertFalse(leg_res["preview_consistency"]["verified"])
            self.assertIn("story_digest", leg_res["preview_consistency"]["unverified_parts"])
            self.assertIn("page_layouts", leg_res["preview_consistency"]["unverified_parts"])
            self.assertEqual(leg_res["verification_layers"]["preview"]["status"], "skipped")

    def test_page_04_local_caption_edit_and_shared_scene_stale_reporting(self) -> None:
        """Editing Page 04 caption alone preserves 5 pages; editing shared scene flags Page 03 stale."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            story_p = _copy_light_essay_workspace(root / "src")
            board_html = root / "preview" / "board.html"
            board_json = root / "preview" / "board.json"
            web_dir = root / "web"
            web_html = web_dir / "index.html"

            self.assertEqual(_run_cli([sys.executable, PREVIEW_CLI, "--story", str(story_p), "--no-browser", "--out", str(board_html), "--json"]).returncode, 0)
            self.assertEqual(_run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(board_json),
                "--story", str(story_p), "--select", "editorial", "--no-browser", "--out", str(web_html), "--json",
            ]).returncode, 0)

            lock_before = json.loads((web_dir / "story-lock.json").read_text(encoding="utf-8"))
            shas_before = {p["id"]: p["fragment_sha256"] for p in lock_before["pages"]}

            # Case A: Edit ONLY Page 04 caption via page-local image_captions
            story_data = json.loads(story_p.read_text(encoding="utf-8"))
            new_p4_cap = "图 02 / 铝面滚花与斜侧高光对照"
            story_data["pages"][3]["image_captions"] = {"dial-photo": new_p4_cap}
            story_p.write_text(json.dumps(story_data, ensure_ascii=False, indent=2), encoding="utf-8")

            p_u4 = _run_cli([
                sys.executable, DECK_CLI, "--slides-dir", str(web_dir / "slides"),
                "--theme", str(web_dir / "theme.json"), "--story", str(story_p),
                "--update-page", "compare-04", "--no-browser", "--out", str(web_html), "--json",
            ])
            self.assertEqual(p_u4.returncode, 0, p_u4.stderr)
            u4 = json.loads(p_u4.stdout)
            self.assertEqual(u4["story_sync_status"], "synced")
            self.assertEqual(u4["affected_pages"], ["compare-04"])
            self.assertEqual(u4["stale_affected_pages"], [])
            diff_by_id = {d["id"]: d for d in u4["page_diffs"]}
            self.assertEqual(diff_by_id["compare-04"]["action"], "updated")
            self.assertNotEqual(diff_by_id["compare-04"]["after_sha256"], shas_before["compare-04"])
            for untouched in ("cover-01", "pause-02", "dial-03", "clay-05", "conclusion-06"):
                self.assertEqual(diff_by_id[untouched]["action"], "preserved")
                self.assertEqual(diff_by_id[untouched]["after_sha256"], shas_before[untouched])
            self.assertIn(new_p4_cap, (web_dir / "slides" / "s04-compare-04.html").read_text(encoding="utf-8"))
            self.assertNotIn(new_p4_cap, (web_dir / "slides" / "s03-dial-03.html").read_text(encoding="utf-8"))

            # Case B: Edit shared scene `dial-photo` caption (affects BOTH dial-03 and compare-04)
            story_data["pages"][3].pop("image_captions", None)
            for sc in story_data["scenes"]:
                if sc["id"] == "dial-photo":
                    sc["caption"] = "图 02 / 共享旋钮新图注"
            story_p.write_text(json.dumps(story_data, ensure_ascii=False, indent=2), encoding="utf-8")

            p_shared = _run_cli([
                sys.executable, DECK_CLI, "--slides-dir", str(web_dir / "slides"),
                "--theme", str(web_dir / "theme.json"), "--story", str(story_p),
                "--update-page", "compare-04", "--no-browser", "--out", str(web_html), "--json",
            ])
            self.assertEqual(p_shared.returncode, 0, p_shared.stderr)
            sh_res = json.loads(p_shared.stdout)
            self.assertEqual(sh_res["story_sync_status"], "partial_stale")
            self.assertEqual(sh_res["affected_pages"], ["dial-03", "compare-04"])
            self.assertEqual(sh_res["stale_affected_pages"], ["dial-03"])
            self.assertEqual(sh_res["changed_scenes_by_page"].get("dial-03"), ["dial-photo"])
            self.assertTrue(sh_res["warnings"])
            sh_diffs = {d["id"]: d for d in sh_res["page_diffs"]}
            self.assertEqual(sh_diffs["dial-03"]["action"], "stale_preserved")
            self.assertFalse(sh_diffs["dial-03"]["up_to_date"])
            self.assertEqual(sh_diffs["dial-03"]["after_sha256"], shas_before["dial-03"])

            # Lockfile must NOT mark dial-03 synced or promote story_digest to latest_input_story_digest
            lock_mid = json.loads((web_dir / "story-lock.json").read_text(encoding="utf-8"))
            self.assertEqual(lock_mid["story_sync_status"], "partial_stale")
            self.assertEqual(lock_mid["stale_pages"], ["dial-03"])
            self.assertNotEqual(lock_mid["story_digest"], lock_mid["latest_input_story_digest"])
            p3_rec = next(p for p in lock_mid["pages"] if p["id"] == "dial-03")
            self.assertEqual(p3_rec["sync_status"], "stale")

            # Updating dial-03 now resolves stale state cleanly
            p_sync = _run_cli([
                sys.executable, DECK_CLI, "--slides-dir", str(web_dir / "slides"),
                "--theme", str(web_dir / "theme.json"), "--story", str(story_p),
                "--update-page", "dial-03", "--no-browser", "--out", str(web_html), "--json",
            ])
            self.assertEqual(p_sync.returncode, 0, p_sync.stderr)
            sy_res = json.loads(p_sync.stdout)
            self.assertEqual(sy_res["story_sync_status"], "synced")
            self.assertEqual(sy_res["stale_affected_pages"], [])
            self.assertIn("图 02 / 共享旋钮新图注", (web_dir / "slides" / "s03-dial-03.html").read_text(encoding="utf-8"))

    def test_wrong_page_id_manual_edit_conflict_theme_change_and_rollback_safety(self) -> None:
        """Wrong page ID, manual fragment edits, and blocking overflows never overwrite delivered files."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            story_p = _copy_light_essay_workspace(root / "src")
            board_html = root / "preview" / "board.html"
            board_json = root / "preview" / "board.json"
            web_dir = root / "web"
            web_html = web_dir / "index.html"

            self.assertEqual(_run_cli([sys.executable, PREVIEW_CLI, "--story", str(story_p), "--no-browser", "--out", str(board_html), "--json"]).returncode, 0)
            self.assertEqual(_run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(board_json),
                "--story", str(story_p), "--select", "swiss-research", "--no-browser", "--out", str(web_html), "--json",
            ]).returncode, 0)
            snap_clean = _snapshot_tree_hashes(web_dir)

            # 1. Wrong page ID fails closed without touching files
            p_bad_id = _run_cli([
                sys.executable, DECK_CLI, "--slides-dir", str(web_dir / "slides"),
                "--theme", str(web_dir / "theme.json"), "--story", str(story_p),
                "--update-page", "missing-99", "--no-browser", "--out", str(web_html), "--json",
            ])
            self.assertEqual(p_bad_id.returncode, 2)
            self.assertIn("missing-99", p_bad_id.stderr)
            self.assertEqual(_snapshot_tree_hashes(web_dir), snap_clean)

            # 2. Blocking fit error on Page 04 fails closed without overwriting previous successful deck
            orig_story = json.loads(story_p.read_text(encoding="utf-8"))
            broken_story = json.loads(json.dumps(orig_story))
            broken_story["pages"][3]["headline"] = "超长锁定测试标题" * 20
            story_p.write_text(json.dumps(broken_story, ensure_ascii=False, indent=2), encoding="utf-8")
            p_ovf = _run_cli([
                sys.executable, DECK_CLI, "--slides-dir", str(web_dir / "slides"),
                "--theme", str(web_dir / "theme.json"), "--story", str(story_p),
                "--update-page", "compare-04", "--no-browser", "--out", str(web_html), "--json",
            ])
            self.assertEqual(p_ovf.returncode, 2)
            self.assertEqual(_snapshot_tree_hashes(web_dir), snap_clean)
            story_p.write_text(json.dumps(orig_story, ensure_ascii=False, indent=2), encoding="utf-8")

            # 3. Theme change (with clean fragments) triggers full 6-page recheck cleanly
            theme_p = web_dir / "theme.json"
            theme_obj = json.loads(theme_p.read_text(encoding="utf-8"))
            theme_obj["accent"] = "#2f4858"
            theme_p.write_text(json.dumps(theme_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            p_theme = _run_cli([
                sys.executable, DECK_CLI, "--slides-dir", str(web_dir / "slides"),
                "--theme", str(theme_p), "--story", str(story_p),
                "--update-page", "compare-04", "--no-browser", "--out", str(web_html), "--json",
            ])
            self.assertEqual(p_theme.returncode, 0, p_theme.stderr)
            th_res = json.loads(p_theme.stdout)
            self.assertTrue(th_res["full_recheck_triggered"])
            self.assertEqual(len(th_res["updated_pages"]), 6)

            # 4. Manual edit on s04-compare-04.html triggers conflict and preserves user file byte-for-byte
            frag4 = web_dir / "slides" / "s04-compare-04.html"
            manual_marker = "<!-- USER_MANUAL_EDIT_PRESERVE_ME -->\n"
            frag4_manual = frag4.read_text(encoding="utf-8") + manual_marker
            frag4.write_text(frag4_manual, encoding="utf-8")
            snap_manual = _snapshot_tree_hashes(web_dir)

            p_conf = _run_cli([
                sys.executable, DECK_CLI, "--slides-dir", str(web_dir / "slides"),
                "--theme", str(theme_p), "--story", str(story_p),
                "--update-page", "compare-04", "--no-browser", "--out", str(web_html), "--json",
            ])
            self.assertEqual(p_conf.returncode, 2)
            self.assertIn("Manual-edit conflict", p_conf.stderr)
            self.assertIn("compare-04", p_conf.stderr)
            self.assertEqual(frag4.read_text(encoding="utf-8"), frag4_manual)
            self.assertEqual(_snapshot_tree_hashes(web_dir), snap_manual)

            # 5. Manual edit on s04 is preserved when updating unrelated pause-02, but blocks theme-triggered full recheck
            p_other = _run_cli([
                sys.executable, DECK_CLI, "--slides-dir", str(web_dir / "slides"),
                "--theme", str(theme_p), "--story", str(story_p),
                "--update-page", "pause-02", "--no-browser", "--out", str(web_html), "--json",
            ])
            self.assertEqual(p_other.returncode, 0, p_other.stderr)
            self.assertEqual(frag4.read_text(encoding="utf-8"), frag4_manual)
            d4 = next(d for d in json.loads(p_other.stdout)["page_diffs"] if d["id"] == "compare-04")
            self.assertEqual(d4["action"], "preserved_manual_edit")

            theme_obj["accent"] = "#3b4252"
            theme_p.write_text(json.dumps(theme_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            p_th_conf = _run_cli([
                sys.executable, DECK_CLI, "--slides-dir", str(web_dir / "slides"),
                "--theme", str(theme_p), "--story", str(story_p),
                "--update-page", "pause-02", "--no-browser", "--out", str(web_html), "--json",
            ])
            self.assertEqual(p_th_conf.returncode, 2)
            self.assertIn("Manual-edit conflict", p_th_conf.stderr)
            self.assertEqual(frag4.read_text(encoding="utf-8"), frag4_manual)

    def test_no_browser_degradation_four_layer_reporting_and_legacy_kinds_parity(self) -> None:
        """Full --no-browser / --skip-render pipeline succeeds on static path and reports all 4 layers honestly."""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            board_html = root / "preview" / "board.html"
            board_json = root / "preview" / "board.json"
            web_html = root / "web" / "index.html"
            pptx_out = root / "dist" / "deck-static.pptx"

            p_pv = _run_cli([sys.executable, PREVIEW_CLI, "--story", str(LIGHT_ESSAY), "--no-browser", "--out", str(board_html), "--json"])
            self.assertEqual(p_pv.returncode, 0, p_pv.stderr)
            pv = json.loads(p_pv.stdout)
            self.assertEqual(pv["verification_layers"]["preview"]["status"], "degraded_static_only")
            self.assertEqual(pv["verification_layers"]["preview"]["mode"], "estimated")
            self.assertEqual(pv["verification_layers"]["preview"]["dom_fit"], "skipped")
            self.assertEqual(pv["verification_layers"]["html_stage"]["status"], "skipped")
            self.assertEqual(pv["verification_layers"]["pptx_structure"]["status"], "skipped")
            self.assertEqual(pv["verification_layers"]["office_render"]["status"], "skipped")

            p_mat = _run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(board_json),
                "--story", str(LIGHT_ESSAY), "--select", "engineering", "--no-browser", "--out", str(web_html), "--json",
            ])
            self.assertEqual(p_mat.returncode, 0, p_mat.stderr)
            mat = json.loads(p_mat.stdout)
            self.assertEqual(mat["verification_layers"]["preview"]["status"], "passed")
            self.assertEqual(mat["verification_layers"]["html_stage"]["status"], "degraded_static_only")
            self.assertEqual(mat["verification_layers"]["html_stage"]["dom_fit"], "skipped")
            self.assertEqual(mat["verification_layers"]["pptx_structure"]["status"], "skipped")
            self.assertEqual(mat["verification_layers"]["office_render"]["status"], "skipped")

            self.assertEqual(_run_cli([sys.executable, LINT_CLI, str(web_html), "--offline", "--strict-svg", "--json"]).returncode, 0)
            p_pp = _run_cli([sys.executable, PPTX_CLI, "--html", str(web_html), "--out", str(pptx_out), "--no-browser", "--audit", "--json"])
            self.assertEqual(p_pp.returncode, 0, p_pp.stderr)

            p_vr = _run_cli([sys.executable, VERIFY_CLI, "--html", str(web_html), "--pptx", str(pptx_out), "--skip-render", "--json"])
            self.assertEqual(p_vr.returncode, 0, p_vr.stderr)
            vr = json.loads(p_vr.stdout)
            self.assertTrue(vr["verification_ok"], vr["issues"])
            layers = vr["verification_layers"]
            self.assertEqual(set(layers.keys()), {"preview", "html_stage", "pptx_structure", "office_render"})
            self.assertEqual(layers["preview"]["status"], "passed")
            self.assertEqual(layers["html_stage"]["status"], "degraded_static_only")
            self.assertEqual(layers["html_stage"]["browser_screenshots"], "skipped")
            self.assertTrue(layers["html_stage"]["skipped_checks"])
            self.assertEqual(layers["pptx_structure"]["status"], "passed")
            self.assertEqual(layers["pptx_structure"]["compile_mode"], "static-ooxml")
            self.assertFalse(layers["pptx_structure"]["exact_dom_geometry"])
            self.assertEqual(layers["office_render"]["status"], "skipped")

            # Verify numeric comparison story (global-ev-sales) also preserves units & stale-preview guard
            ev_board = root / "ev" / "board.html"
            ev_json = root / "ev" / "board.json"
            ev_html = root / "ev_web" / "index.html"
            ev_pptx = root / "ev_web" / "deck.pptx"
            self.assertEqual(_run_cli([sys.executable, PREVIEW_CLI, "--story", str(EV_STORY), "--no-browser", "--out", str(ev_board), "--json"]).returncode, 0)
            self.assertEqual(_run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(ev_json),
                "--story", str(EV_STORY), "--select", "swiss-research", "--no-browser", "--out", str(ev_html), "--json",
            ]).returncode, 0)
            self.assertEqual(_run_cli([sys.executable, PPTX_CLI, "--html", str(ev_html), "--out", str(ev_pptx), "--no-browser", "--audit", "--json"]).returncode, 0)
            ev_vr = json.loads(_run_cli([sys.executable, VERIFY_CLI, "--html", str(ev_html), "--pptx", str(ev_pptx), "--skip-render", "--json"]).stdout)
            self.assertTrue(ev_vr["verification_ok"], ev_vr["issues"])
            self.assertEqual(ev_vr["verification_layers"]["preview"]["status"], "passed")
            self.assertEqual(ev_vr["verification_layers"]["office_render"]["status"], "skipped")

    def test_bc04_bc05_locked_fragment_integrity_and_atomic_publish_rollback(self) -> None:
        """BC-04 & BC-05: Missing/empty/extra/duplicate slide fragments fail closed; fault-injected publish rolls back all files."""
        import os
        from unittest import mock
        import _story_deck as sdeck
        import deck_shell as ds
        import preview_styles as ps

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            story_p = _copy_light_essay_workspace(root / "src")
            board_html = root / "preview" / "board.html"
            board_json = root / "preview" / "board.json"
            web_dir = root / "web"
            web_html = web_dir / "index.html"

            self.assertEqual(_run_cli([sys.executable, PREVIEW_CLI, "--story", str(story_p), "--no-browser", "--out", str(board_html), "--json"]).returncode, 0)
            self.assertEqual(_run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(board_json),
                "--story", str(story_p), "--select", "editorial", "--no-browser", "--out", str(web_html), "--json",
            ]).returncode, 0)
            clean_web_hashes = _snapshot_tree_hashes(web_dir)

            # BC-04.1: Missing Page 06 fragment MUST fail closed (never silently assemble 5 slides!)
            s06 = web_dir / "slides" / "s06-conclusion-06.html"
            s06_bytes = s06.read_bytes()
            s06.unlink()
            p_m6 = _run_cli([
                sys.executable, DECK_CLI, "--slides-dir", str(web_dir / "slides"),
                "--theme", str(web_dir / "theme.json"), "--story", str(story_p),
                "--update-page", "compare-04", "--no-browser", "--out", str(web_html), "--json",
            ])
            self.assertEqual(p_m6.returncode, 2)
            self.assertIn("conclusion-06", p_m6.stderr)
            self.assertIn("missing", p_m6.stderr.lower())
            s06.write_bytes(s06_bytes)
            self.assertEqual(_snapshot_tree_hashes(web_dir), clean_web_hashes)

            # BC-04.2: Missing middle slide (dial-03) MUST fail closed
            s03 = web_dir / "slides" / "s03-dial-03.html"
            s03_bytes = s03.read_bytes()
            s03.unlink()
            self.assertEqual(_run_cli([
                sys.executable, DECK_CLI, "--slides-dir", str(web_dir / "slides"),
                "--theme", str(web_dir / "theme.json"), "--story", str(story_p),
                "--update-page", "compare-04", "--no-browser", "--out", str(web_html), "--json",
            ]).returncode, 2)
            s03.write_bytes(s03_bytes)

            # BC-04.3: Empty fragment (clay-05) MUST fail closed
            s05 = web_dir / "slides" / "s05-clay-05.html"
            s05_bytes = s05.read_bytes()
            s05.write_bytes(b"   \n")
            p_emp = _run_cli([
                sys.executable, DECK_CLI, "--slides-dir", str(web_dir / "slides"),
                "--theme", str(web_dir / "theme.json"), "--story", str(story_p),
                "--update-page", "compare-04", "--no-browser", "--out", str(web_html), "--json",
            ])
            self.assertEqual(p_emp.returncode, 2)
            self.assertIn("empty", p_emp.stderr.lower())
            s05.write_bytes(s05_bytes)

            # BC-04.4: Extra leftover / duplicate-slide-number file in slides/ MUST fail closed
            for stray_name in ("s07-leftover.html", "s04-backup.html"):
                stray = web_dir / "slides" / stray_name
                stray.write_bytes(s06_bytes)
                p_stray = _run_cli([
                    sys.executable, DECK_CLI, "--slides-dir", str(web_dir / "slides"),
                    "--theme", str(web_dir / "theme.json"), "--story", str(story_p),
                    "--update-page", "compare-04", "--no-browser", "--out", str(web_html), "--json",
                ])
                self.assertEqual(p_stray.returncode, 2, stray_name)
                self.assertIn(stray_name, p_stray.stderr)
                stray.unlink()
            self.assertEqual(_snapshot_tree_hashes(web_dir), clean_web_hashes)

            # BC-05: Fault-injection on os.replace during materialize, update-page, and preview_styles rolls back 100%
            real_replace = os.replace

            def _make_flaky_replace(fail_on_call: int):
                calls = [0]

                def _flaky(src, dst):
                    calls[0] += 1
                    if calls[0] == fail_on_call:
                        raise OSError(f"Simulated write fault on replace #{fail_on_call}: {dst}")
                    return real_replace(src, dst)

                return _flaky

            # 1. Materialize fault on 3rd & last (9th) file preserves existing web/ tree byte-for-byte
            for fail_idx in (3, 9):
                with mock.patch("os.replace", side_effect=_make_flaky_replace(fail_idx)):
                    with self.assertRaises(OSError):
                        sdeck.materialize_story_deck(
                            preview_json_path=board_json, story_path=story_p, select_option="swiss-research",
                            slides_out_dir=web_dir / "slides", theme_out_path=web_dir / "theme.json",
                            deck_out_path=web_html, compose_fn=ds.compose_deck_file, use_browser=False,
                        )
                self.assertEqual(_snapshot_tree_hashes(web_dir), clean_web_hashes, f"materialize fault #{fail_idx}")

            # 2. Update-page fault on 2nd (index.html) & 3rd (story-lock.json) file preserves prior delivery byte-for-byte
            edited_s = json.loads(story_p.read_text(encoding="utf-8"))
            edited_s["pages"][3]["image_captions"] = {"dial-photo": "图 02 / 故障注入测试"}
            story_p.write_text(json.dumps(edited_s, ensure_ascii=False, indent=2), encoding="utf-8")
            for fail_idx in (2, 3):
                with mock.patch("os.replace", side_effect=_make_flaky_replace(fail_idx)):
                    with self.assertRaises(OSError):
                        sdeck.update_story_deck_pages(
                            slides_dir=web_dir / "slides", theme_path=web_dir / "theme.json", story_path=story_p,
                            page_ids=["compare-04"], deck_out_path=web_html, load_slides_fn=ds._load_slides_from_dir,
                            compose_fn=ds.compose_deck_file, use_browser=False,
                        )
                self.assertEqual(_snapshot_tree_hashes(web_dir), clean_web_hashes, f"update fault #{fail_idx}")

            # 3. Preview HTML/JSON pair fault on 2nd file (board.json) rolls back board.html byte-for-byte
            clean_pv_hashes = _snapshot_tree_hashes(root / "preview")
            with mock.patch("os.replace", side_effect=_make_flaky_replace(2)):
                with self.assertRaises(OSError):
                    ps.generate_style_preview(board_html, story_path=story_p, no_browser=True)
            self.assertEqual(_snapshot_tree_hashes(root / "preview"), clean_pv_hashes)

            # R2-03: Re-materialization MUST NEVER delete untracked user files (my-notes.json, backup.html) or user-modified locked fragments;
            # clean shrink (10 -> 6) removes ONLY hash-verified obsolete locked fragments while keeping non-slide user files untouched.
            orig_story_txt = LIGHT_ESSAY.read_text(encoding="utf-8")
            story_p.write_text(orig_story_txt, encoding="utf-8")
            for user_fname, user_body in (("my-notes.json", '{"keep": true}\n'), ("s04-backup.html", "<!-- user backup -->\n")):
                uf = web_dir / "slides" / user_fname
                uf.write_text(user_body, encoding="utf-8")
                snap_with_user = _snapshot_tree_hashes(web_dir)
                p_mat_conflict = _run_cli([
                    sys.executable, DECK_CLI, "--from-story-preview", str(board_json),
                    "--story", str(story_p), "--select", "swiss-research", "--no-browser", "--out", str(web_html), "--json",
                ])
                self.assertEqual(p_mat_conflict.returncode, 2, user_fname)
                self.assertIn(user_fname, p_mat_conflict.stderr)
                self.assertEqual(_snapshot_tree_hashes(web_dir), snap_with_user, f"{user_fname} must stay untouched")
                uf.unlink()

            s05_mod = web_dir / "slides" / "s05-clay-05.html"
            s05_orig_b = s05_mod.read_bytes()
            s05_mod.write_bytes(s05_orig_b + b"\n<!-- manual user edit -->\n")
            snap_mod = _snapshot_tree_hashes(web_dir)
            p_mat_mod = _run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(board_json),
                "--story", str(story_p), "--select", "swiss-research", "--no-browser", "--out", str(web_html), "--json",
            ])
            self.assertEqual(p_mat_mod.returncode, 2)
            self.assertIn("s05-clay-05.html", p_mat_mod.stderr)
            self.assertEqual(_snapshot_tree_hashes(web_dir), snap_mod)
            s05_mod.write_bytes(s05_orig_b)

            # Clean 10-page -> 6-page shrink removes ONLY unmodified locked s07..s10 while preserving unrelated README.txt
            ten_dir = root / "shrink10"
            ten_src = _copy_light_essay_workspace(ten_dir / "src")
            ten_obj = json.loads(ten_src.read_text(encoding="utf-8"))
            extra_pgs = [
                {"id": f"extra-{i:02d}", "role": "interlude", "headline": f"附加页 {i}", "takeaway": "缩减测试", "image_ref": None, "scene_refs": ["coast-horizon"]}
                for i in range(7, 11)
            ]
            ten_obj["pages"] = ten_obj["pages"][:5] + extra_pgs + [ten_obj["pages"][5]]
            ten_src.write_text(json.dumps(ten_obj, ensure_ascii=False, indent=2), encoding="utf-8")
            b10_h, b10_j = ten_dir / "p10" / "b.html", ten_dir / "p10" / "b.json"
            w10_dir, w10_h = ten_dir / "web", ten_dir / "web" / "index.html"
            self.assertEqual(_run_cli([sys.executable, PREVIEW_CLI, "--story", str(ten_src), "--no-browser", "--out", str(b10_h), "--json"]).returncode, 0)
            self.assertEqual(_run_cli([sys.executable, DECK_CLI, "--from-story-preview", str(b10_j), "--story", str(ten_src), "--select", "editorial", "--no-browser", "--out", str(w10_h), "--json"]).returncode, 0)
            self.assertEqual(len(list((w10_dir / "slides").glob("*.html"))), 10)
            user_txt = w10_dir / "slides" / "README.txt"
            user_txt.write_text("keep my user notes untouched\n", encoding="utf-8")
            user_txt_sha = hashlib.sha256(user_txt.read_bytes()).hexdigest()
            self.assertEqual(_run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(board_json),
                "--story", str(story_p), "--select", "editorial", "--no-browser", "--out", str(w10_h), "--json",
            ]).returncode, 0)
            self.assertEqual(len(list((w10_dir / "slides").glob("*.html"))), 6)
            self.assertTrue(user_txt.is_file())
            self.assertEqual(hashlib.sha256(user_txt.read_bytes()).hexdigest(), user_txt_sha)

            # R2-05: Partial staging write failure leaves zero .tmp.* files; rollback failure reports explicit incomplete error & recovery backup
            import _story_renderers as sr
            tx_dir = root / "tx_test"
            tx_dir.mkdir(parents=True, exist_ok=True)
            f1, f2 = tx_dir / "a.txt", tx_dir / "b.txt"
            f1.write_bytes(b"orig-a")
            f2.write_bytes(b"orig-b")
            real_write_bytes = Path.write_bytes
            write_calls = [0]

            def _partial_fail_write(self_p: Path, data: bytes) -> int:
                write_calls[0] += 1
                if write_calls[0] == 2:
                    real_write_bytes(self_p, data[:2])
                    raise OSError("Simulated disk full mid-write")
                return real_write_bytes(self_p, data)

            with mock.patch.object(Path, "write_bytes", _partial_fail_write):
                with self.assertRaises(OSError):
                    sr.atomic_publish_files({f1: b"new-a", f2: b"new-b"})
            self.assertEqual(f1.read_bytes(), b"orig-a")
            self.assertEqual(f2.read_bytes(), b"orig-b")
            self.assertEqual([p.name for p in tx_dir.iterdir() if ".tmp." in p.name], [])

            # Double fault: 2nd os.replace fails AND rollback replace + direct write both fail -> explicit error & preserved .rb.* backup
            rep_calls = [0]

            def _fail_commit_and_rb(src, dst):
                rep_calls[0] += 1
                if rep_calls[0] >= 2:
                    raise OSError(f"Simulated persistent replace failure #{rep_calls[0]}")
                return real_replace(src, dst)

            def _fail_direct_rb(self_p: Path, data: bytes) -> int:
                if self_p.resolve() == f1.resolve():
                    raise OSError("Simulated persistent direct-write failure")
                return real_write_bytes(self_p, data)

            with mock.patch("os.replace", side_effect=_fail_commit_and_rb), mock.patch.object(Path, "write_bytes", _fail_direct_rb):
                with self.assertRaises(OSError) as rb_cm:
                    sr.atomic_publish_files({f1: b"new-a", f2: b"new-b"})
            self.assertIn("rollback/cleanup incomplete", str(rb_cm.exception))
            self.assertIn("recovery backup preserved", str(rb_cm.exception))
            rb_files = [p for p in tx_dir.iterdir() if ".rb." in p.name]
            self.assertEqual(len(rb_files), 1)
            self.assertEqual(rb_files[0].read_bytes(), b"orig-a")

    def test_bc06_bc11_bc14_geometry_parity_honest_layers_full_deck_dom_and_copy_stale(self) -> None:
        """BC-06, BC-11, BC-14: Geometry drift rejected, partial/legacy/post-edit/stale/unrelated lockfile layers honest, untouched manual DOM overflow blocked, and copy-only edits rejected."""
        import _runtime_utils as ru

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            story_p = _copy_light_essay_workspace(root / "src")
            board_html = root / "preview" / "board.html"
            board_json = root / "preview" / "board.json"
            web_dir = root / "web"
            web_html = web_dir / "index.html"

            self.assertEqual(_run_cli([sys.executable, PREVIEW_CLI, "--story", str(story_p), "--no-browser", "--out", str(board_html), "--json"]).returncode, 0)
            orig_manifest = json.loads(board_json.read_text(encoding="utf-8"))
            orig_story = json.loads(story_p.read_text(encoding="utf-8"))

            # BC-06.1: Shifting image_bounds.x by +100px in preview manifest MUST fail parity check
            tampered_geom = json.loads(json.dumps(orig_manifest))
            tampered_geom["options"][0]["pages"][3]["layout_geom"]["image_bounds"]["x"] += 100.0
            bad_geom_json = root / "preview" / "bad-geom.json"
            bad_geom_json.write_text(json.dumps(tampered_geom, ensure_ascii=False), encoding="utf-8")
            p_bg = _run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(bad_geom_json),
                "--story", str(story_p), "--select", "editorial", "--no-browser", "--out", str(root / "w_geom" / "index.html"), "--json",
            ])
            self.assertEqual(p_bg.returncode, 2)
            self.assertIn("layout_geom", p_bg.stderr)

            # BC-06.2: Partial manifest (missing image_digests) MUST NOT claim verified=True
            partial_m = json.loads(json.dumps(orig_manifest))
            partial_m.pop("image_digests", None)
            partial_json = root / "preview" / "partial.json"
            partial_json.write_text(json.dumps(partial_m, ensure_ascii=False), encoding="utf-8")
            p_part = _run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(partial_json),
                "--story", str(story_p), "--select", "editorial", "--no-browser", "--out", str(root / "w_part" / "index.html"), "--json",
            ])
            self.assertEqual(p_part.returncode, 0, p_part.stderr)
            part_res = json.loads(p_part.stdout)
            self.assertEqual(part_res["preview_consistency"]["status"], "unverified_partial_manifest")
            self.assertFalse(part_res["preview_consistency"]["verified"])
            self.assertIn("image_digests", part_res["preview_consistency"]["unverified_parts"])

            # BC-06.3: Stage-B-style legacy manifest WITH pages but WITHOUT story_digest MUST list page_layouts & page_geometry in unverified_parts
            stage_b_m = json.loads(json.dumps(orig_manifest))
            for k in ("story_digest", "image_digests", "page_fingerprints"):
                stage_b_m.pop(k, None)
            stage_b_json = root / "preview" / "stage_b_legacy.json"
            stage_b_json.write_text(json.dumps(stage_b_m, ensure_ascii=False), encoding="utf-8")
            p_sb = _run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(stage_b_json),
                "--story", str(story_p), "--select", "editorial", "--no-browser", "--out", str(root / "w_sb" / "index.html"), "--json",
            ])
            self.assertEqual(p_sb.returncode, 0, p_sb.stderr)
            sb_res = json.loads(p_sb.stdout)
            self.assertIn("page_layouts", sb_res["preview_consistency"]["unverified_parts"])
            self.assertIn("page_geometry", sb_res["preview_consistency"]["unverified_parts"])

            # BC-14: Standalone headline-only, body-only, notes-only, and source-only edits trigger stale-preview rejection
            for label, mutator, exp_tok in (
                ("headline_only", lambda s: s["pages"][3].__setitem__("headline", "修改后的第四页标题"), "headline changed"),
                ("body_only", lambda s: s["scenes"][5].__setitem__("body", "修改后的金属正文细节说明。"), "compare-04"),
                ("notes_only", lambda s: s["pages"][1].__setitem__("notes", "修改后的第二页独立演讲备注。"), "notes changed"),
                ("source_only", lambda s: s.__setitem__("source", "修改后的来源说明  /  AI 生成示意图"), "cover-01"),
            ):
                with self.subTest(bc14_copy_stale=label):
                    s_ed = json.loads(json.dumps(orig_story))
                    mutator(s_ed)
                    ep = root / "src" / f"edit-{label}.json"
                    ep.write_text(json.dumps(s_ed, ensure_ascii=False), encoding="utf-8")
                    pr = _run_cli([
                        sys.executable, DECK_CLI, "--from-story-preview", str(board_json),
                        "--story", str(ep), "--select", "editorial", "--no-browser", "--out", str(root / f"w_{label}" / "index.html"), "--json",
                    ])
                    self.assertEqual(pr.returncode, 2, label)
                    self.assertIn(exp_tok, pr.stderr)

            # Materialize clean deck, then test post-edit divergence, stale pages, and unrelated HTML lockfile check in verify_deck (BC-06)
            self.assertEqual(_run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(board_json),
                "--story", str(story_p), "--select", "editorial", "--no-browser", "--out", str(web_html), "--json",
            ]).returncode, 0)

            # Unrelated HTML sitting next to story-lock.json MUST NOT inherit preview passed
            other_html = web_dir / "other-deck.html"
            other_html.write_text(web_html.read_text(encoding="utf-8") + "\n<!-- unrelated -->\n", encoding="utf-8")
            vr_other = json.loads(_run_cli([sys.executable, VERIFY_CLI, "--html", str(other_html), "--skip-pptx", "--skip-render", "--json"]).stdout)
            self.assertEqual(vr_other["verification_layers"]["preview"]["status"], "skipped")
            self.assertEqual(vr_other["verification_layers"]["preview"]["consistency"], "unmatched_lockfile")
            other_html.unlink()

            # Local edit on Page 04 -> verify_deck reports diverged_after_local_edit (skipped, initial_preview_verified=True), NOT passed
            s_p4 = json.loads(json.dumps(orig_story))
            s_p4["pages"][3]["image_captions"] = {"dial-photo": "图 02 / 局部新图注"}
            story_p.write_text(json.dumps(s_p4, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(_run_cli([
                sys.executable, DECK_CLI, "--slides-dir", str(web_dir / "slides"),
                "--theme", str(web_dir / "theme.json"), "--story", str(story_p),
                "--update-page", "compare-04", "--no-browser", "--out", str(web_html), "--json",
            ]).returncode, 0)
            p_vr_div = _run_cli([sys.executable, VERIFY_CLI, "--html", str(web_html), "--skip-pptx", "--skip-render", "--json"])
            self.assertEqual(p_vr_div.returncode, 0, p_vr_div.stderr)
            vr_div = json.loads(p_vr_div.stdout)
            self.assertTrue(vr_div["verification_ok"])
            self.assertEqual(vr_div["status"], "OK")
            self.assertEqual(vr_div["verification_layers"]["preview"]["status"], "skipped")
            self.assertEqual(vr_div["verification_layers"]["preview"]["consistency"], "diverged_after_local_edit")
            self.assertTrue(vr_div["verification_layers"]["preview"]["initial_preview_verified"])
            self.assertEqual(vr_div["verification_layers"]["preview"]["diverged_pages"], ["compare-04"])

            # Shared-scene edit leaving dial-03 stale -> verify_deck reports preview.status == "failed", verification_ok=False, status="FAIL", CLI exit code 1 (R2-04)
            s_sh = json.loads(json.dumps(orig_story))
            for sc in s_sh["scenes"]:
                if sc["id"] == "dial-photo":
                    sc["caption"] = "图 02 / 共享新图注"
            story_p.write_text(json.dumps(s_sh, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(_run_cli([
                sys.executable, DECK_CLI, "--slides-dir", str(web_dir / "slides"),
                "--theme", str(web_dir / "theme.json"), "--story", str(story_p),
                "--update-page", "compare-04", "--no-browser", "--out", str(web_html), "--json",
            ]).returncode, 0)
            p_vr_st = _run_cli([sys.executable, VERIFY_CLI, "--html", str(web_html), "--skip-pptx", "--skip-render", "--json"])
            self.assertEqual(p_vr_st.returncode, 1)
            vr_st = json.loads(p_vr_st.stdout)
            self.assertFalse(vr_st["verification_ok"])
            self.assertEqual(vr_st["status"], "FAIL")
            self.assertEqual(vr_st["verification_layers"]["preview"]["status"], "failed")
            self.assertEqual(vr_st["verification_layers"]["preview"]["stale_pages"], ["dial-03"])
            self.assertTrue(any("dial-03" in iss for iss in vr_st["issues"]))

            # BC-11: Untouched manually-edited Page 05 overflowing in DOM blocks --update-page compare-04 & preserves files
            if ru.find_browser():
                s05 = web_dir / "slides" / "s05-clay-05.html"
                s05_orig = s05.read_text(encoding="utf-8")
                s05_bad = s05_orig.replace(
                    "图 03  /  陶轮上的泥坯",
                    "图 03 / " + ("严重越界手改说明文本" * 120),
                )
                self.assertNotEqual(s05_bad, s05_orig)
                s05.write_text(s05_bad, encoding="utf-8")
                snap_before_dom = _snapshot_tree_hashes(web_dir)
                p_dom_blk = _run_cli([
                    sys.executable, DECK_CLI, "--slides-dir", str(web_dir / "slides"),
                    "--theme", str(web_dir / "theme.json"), "--story", str(story_p),
                    "--update-page", "compare-04", "--out", str(web_html), "--json",
                ])
                self.assertEqual(p_dom_blk.returncode, 2)
                self.assertIn("clay-05", p_dom_blk.stderr)
                self.assertEqual(_snapshot_tree_hashes(web_dir), snap_before_dom)

    def test_final_p0_p1_missing_lock_sha_process_fingerprints_and_symlink_guards(self) -> None:
        """Items 1, 2, 3: Missing fragment_sha256 refuses overwrite, process cover/unit fingerprints track stale pages, and symlinks are never followed or deleted."""
        import os
        from unittest import mock
        import _story_renderers as sr

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # --- Item 1 (P0): Missing / malformed fragment_sha256 MUST fail closed & preserve manual edits ---
            story_p = _copy_light_essay_workspace(root / "p0_src")
            b_html, b_json = root / "p0_pv" / "board.html", root / "p0_pv" / "board.json"
            w_dir, w_html = root / "p0_web", root / "p0_web" / "index.html"
            self.assertEqual(_run_cli([sys.executable, PREVIEW_CLI, "--story", str(story_p), "--no-browser", "--out", str(b_html), "--json"]).returncode, 0)
            self.assertEqual(_run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(b_json),
                "--story", str(story_p), "--select", "editorial", "--no-browser", "--out", str(w_html), "--json",
            ]).returncode, 0)

            lock_p = w_dir / "story-lock.json"
            s04_p = w_dir / "slides" / "s04-compare-04.html"
            orig_lock_txt = lock_p.read_text(encoding="utf-8")
            manual_marker = "<!-- USER_MANUAL_EDIT_MUST_SURVIVE -->"
            s04_p.write_text(s04_p.read_text(encoding="utf-8") + "\n" + manual_marker + "\n", encoding="utf-8")

            for bad_case, bad_val in (("deleted_key", "__DELETE__"), ("empty_str", ""), ("invalid_short", "deadbeef")):
                with self.subTest(p0_missing_sha=bad_case):
                    lk = json.loads(orig_lock_txt)
                    if bad_val == "__DELETE__":
                        lk["pages"][3].pop("fragment_sha256", None)
                    else:
                        lk["pages"][3]["fragment_sha256"] = bad_val
                    lock_p.write_text(json.dumps(lk, ensure_ascii=False, indent=2), encoding="utf-8")
                    snap_p0 = _snapshot_tree_hashes(w_dir)
                    p_upd = _run_cli([
                        sys.executable, DECK_CLI, "--slides-dir", str(w_dir / "slides"),
                        "--theme", str(w_dir / "theme.json"), "--story", str(story_p),
                        "--update-page", "compare-04", "--no-browser", "--out", str(w_html), "--json",
                    ])
                    self.assertEqual(p_upd.returncode, 2)
                    self.assertIn("fragment_sha256", p_upd.stderr)
                    self.assertIn("compare-04", p_upd.stderr)
                    self.assertIn(manual_marker, s04_p.read_text(encoding="utf-8"))
                    self.assertEqual(_snapshot_tree_hashes(w_dir), snap_p0)

                    # Re-materialization into the same dir MUST ALSO refuse when fragment_sha256 is missing
                    p_mat = _run_cli([
                        sys.executable, DECK_CLI, "--from-story-preview", str(b_json),
                        "--story", str(story_p), "--select", "swiss-research", "--no-browser", "--out", str(w_html), "--json",
                    ])
                    self.assertEqual(p_mat.returncode, 2)
                    self.assertIn("fragment_sha256", p_mat.stderr)
                    self.assertEqual(_snapshot_tree_hashes(w_dir), snap_p0)

            # --- Item 2 (P1): Process cover step-summary & evidence unit dependencies detect cross-page staleness ---
            proc_story = {
                "schema_version": "0.6.0", "kind": "process", "lang": "zh-CN", "kicker": "流程依赖回归",
                "title": "四步发布闸门", "subtitle": "验证步骤名称与单位字段跨页变更触发 partial_stale。",
                "evidence_title": "发布流转机制", "unit": "4 步有序机制",
                "steps": [
                    {"id": "step-read", "code": "S01", "label": "基线读取", "detail": "锁定输入摘要与原图哈希。"},
                    {"id": "step-check", "code": "S02", "label": "规则校验", "detail": "验证页面与素材绑定关系。"},
                    {"id": "step-render", "code": "S03", "label": "离线渲染", "detail": "生成统一画幅离线演示稿。"},
                    {"id": "step-verify", "code": "S04", "label": "四层核验", "detail": "输出预览与结构对账报告。"},
                ],
                "highlight": 1, "source": "工程回归测试", "conclusion": "任一跨页变更必显过期",
                "takeaway": "流程封面与证据页依赖全部纳入指纹。",
            }
            proc_p = root / "proc" / "story.json"
            proc_p.parent.mkdir(parents=True, exist_ok=True)
            proc_p.write_text(json.dumps(proc_story, ensure_ascii=False, indent=2), encoding="utf-8")
            pb_h, pb_j = root / "proc" / "board.html", root / "proc" / "board.json"
            pw_dir, pw_h = root / "proc" / "web", root / "proc" / "web" / "index.html"
            self.assertEqual(_run_cli([sys.executable, PREVIEW_CLI, "--story", str(proc_p), "--no-browser", "--out", str(pb_h), "--json"]).returncode, 0)
            self.assertEqual(_run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(pb_j),
                "--story", str(proc_p), "--select", "editorial", "--no-browser", "--out", str(pw_h), "--json",
            ]).returncode, 0)

            # 2a. Change step 1 label "基线读取" -> "新基线复核", update ONLY evidence-01 -> cover-01 MUST be stale!
            proc_s1 = json.loads(json.dumps(proc_story))
            proc_s1["steps"][0]["label"] = "新基线复核"
            proc_p.write_text(json.dumps(proc_s1, ensure_ascii=False, indent=2), encoding="utf-8")
            r_ev = _run_cli([
                sys.executable, DECK_CLI, "--slides-dir", str(pw_dir / "slides"), "--theme", str(pw_dir / "theme.json"),
                "--story", str(proc_p), "--update-page", "evidence-01", "--no-browser", "--out", str(pw_h), "--json",
            ])
            self.assertEqual(r_ev.returncode, 0, r_ev.stderr)
            res_ev = json.loads(r_ev.stdout)
            self.assertEqual(res_ev["story_sync_status"], "partial_stale")
            self.assertEqual(res_ev["stale_affected_pages"], ["cover-01"])
            p_ver_stale = _run_cli([sys.executable, VERIFY_CLI, "--html", str(pw_h), "--skip-pptx", "--skip-render", "--json"])
            self.assertEqual(p_ver_stale.returncode, 1)
            self.assertFalse(json.loads(p_ver_stale.stdout)["verification_ok"])

            # Sync cover-01 -> now synced and cover HTML displays "新基线复核"
            r_cov = _run_cli([
                sys.executable, DECK_CLI, "--slides-dir", str(pw_dir / "slides"), "--theme", str(pw_dir / "theme.json"),
                "--story", str(proc_p), "--update-page", "cover-01", "--no-browser", "--out", str(pw_h), "--json",
            ])
            self.assertEqual(r_cov.returncode, 0, r_cov.stderr)
            res_cov = json.loads(r_cov.stdout)
            self.assertEqual(res_cov["story_sync_status"], "synced")
            self.assertEqual(res_cov["stale_affected_pages"], [])
            self.assertIn("新基线复核", (pw_dir / "slides" / "s01-cover-01.html").read_text(encoding="utf-8"))

            # 2b. Change process unit -> update ONLY cover-01 -> evidence-01 MUST be marked stale!
            proc_s2 = json.loads(json.dumps(proc_s1))
            proc_s2["unit"] = "4 步双闸门流程"
            proc_p.write_text(json.dumps(proc_s2, ensure_ascii=False, indent=2), encoding="utf-8")
            r_unit = _run_cli([
                sys.executable, DECK_CLI, "--slides-dir", str(pw_dir / "slides"), "--theme", str(pw_dir / "theme.json"),
                "--story", str(proc_p), "--update-page", "cover-01", "--no-browser", "--out", str(pw_h), "--json",
            ])
            self.assertEqual(r_unit.returncode, 0, r_unit.stderr)
            res_unit = json.loads(r_unit.stdout)
            self.assertEqual(res_unit["story_sync_status"], "partial_stale")
            self.assertEqual(res_unit["stale_affected_pages"], ["evidence-01"])

            # --- Item 3 (P1): atomic_publish_files & deck callers NEVER follow symlinks or escape allowed_roots ---
            ext_dir = root / "external_secret"
            ext_dir.mkdir(parents=True, exist_ok=True)
            secret_file = ext_dir / "original-important.json"
            secret_bytes = b'{"secret": "must_never_be_deleted_or_overwritten"}\n'
            secret_file.write_bytes(secret_bytes)

            work_dir = root / "sym_work"
            work_dir.mkdir(parents=True, exist_ok=True)
            normal_file = work_dir / "safe.txt"
            normal_file.write_bytes(b"ok")

            # Outside allowed_roots MUST be refused
            with self.assertRaises(ValueError) as cm_root:
                sr.atomic_publish_files({normal_file: b"new"}, remove_paths=[secret_file], allowed_roots=[work_dir])
            self.assertIn("outside allowed root", str(cm_root.exception))
            self.assertEqual(secret_file.read_bytes(), secret_bytes)

            # Test real symlink when OS allows creating symlinks; always also test mocked os.path.islink
            link_path = work_dir / "s07-linked.html"
            real_link_created = False
            try:
                os.symlink(secret_file, link_path)
                real_link_created = True
            except OSError:
                link_path.write_bytes(b"placeholder")

            if real_link_created:
                with self.assertRaises(ValueError) as cm_rm:
                    sr.atomic_publish_files({normal_file: b"new"}, remove_paths=[link_path], allowed_roots=[work_dir])
                self.assertIn("symlink", str(cm_rm.exception).lower())
                with self.assertRaises(ValueError) as cm_pub:
                    sr.atomic_publish_files({link_path: b"overwrite"}, allowed_roots=[work_dir])
                self.assertIn("symlink", str(cm_pub.exception).lower())
                self.assertTrue(secret_file.is_file())
                self.assertEqual(secret_file.read_bytes(), secret_bytes)
                link_path.unlink()
            else:
                real_islink = os.path.islink
                with mock.patch("os.path.islink", side_effect=lambda p: Path(os.path.abspath(str(p))) == Path(os.path.abspath(str(link_path))) or real_islink(p)):
                    with self.assertRaises(ValueError) as cm_rm:
                        sr.atomic_publish_files({normal_file: b"new"}, remove_paths=[link_path], allowed_roots=[work_dir])
                    self.assertIn("symlink", str(cm_rm.exception).lower())
                    with self.assertRaises(ValueError) as cm_pub:
                        sr.atomic_publish_files({link_path: b"overwrite"}, allowed_roots=[work_dir])
                    self.assertIn("symlink", str(cm_pub.exception).lower())
                self.assertEqual(secret_file.read_bytes(), secret_bytes)

            # Symlink inside slides/ MUST fail closed in both --from-story-preview and --update-page
            lock_p.write_text(orig_lock_txt, encoding="utf-8")
            s04_p.write_bytes(json.loads(orig_lock_txt)["pages"][3]["fragment_sha256"].encode() if False else s04_p.read_bytes())
            slide_sym = w_dir / "slides" / "s09-symlink.html"
            slide_real_link = False
            try:
                os.symlink(secret_file, slide_sym)
                slide_real_link = True
            except OSError:
                pass
            if slide_real_link:
                p_mat_sym = _run_cli([
                    sys.executable, DECK_CLI, "--from-story-preview", str(b_json),
                    "--story", str(story_p), "--select", "editorial", "--no-browser", "--out", str(w_html), "--json",
                ])
                self.assertEqual(p_mat_sym.returncode, 2)
                self.assertIn("symlink", p_mat_sym.stderr.lower())
                p_upd_sym = _run_cli([
                    sys.executable, DECK_CLI, "--slides-dir", str(w_dir / "slides"), "--theme", str(w_dir / "theme.json"),
                    "--story", str(story_p), "--update-page", "cover-01", "--no-browser", "--out", str(w_html), "--json",
                ])
                self.assertEqual(p_upd_sym.returncode, 2)
                self.assertIn("symlink", p_upd_sym.stderr.lower())
                self.assertEqual(secret_file.read_bytes(), secret_bytes)
                slide_sym.unlink()

    def test_final_p2_page_override_validation_plain_cli_warnings_and_dom_completeness(self) -> None:
        """Items 4, 5, 6: Invalid --page-override rejected, plain CLI surfaces partial_stale/degraded warnings, and incomplete DOM measurements fail closed."""
        from unittest import mock
        import _cjk_fit as cf
        import _story_deck as sdeck
        import _story_preview as sp
        import _story_renderers as sr
        import deck_shell as ds

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            story_p = _copy_light_essay_workspace(root / "src")
            b_html, b_json = root / "pv" / "board.html", root / "pv" / "board.json"
            w_dir, w_html = root / "web", root / "web" / "index.html"

            # Item 5: Plain (non---json) preview_styles.py --no-browser prints degraded warning
            p_pv_plain = _run_cli([sys.executable, PREVIEW_CLI, "--story", str(story_p), "--no-browser", "--out", str(b_html)])
            self.assertEqual(p_pv_plain.returncode, 0, p_pv_plain.stderr)
            self.assertIn("degraded_static_only", p_pv_plain.stdout)
            self.assertIn("WARNING:", p_pv_plain.stdout)

            # Item 4 (P2): Typo page ID, bogus role, and empty --page-override MUST fail closed (exit 2)
            for bad_ov in ("evidnce-01=option-c", "bogus-role=option-b", ""):
                with self.subTest(bad_page_override=bad_ov):
                    p_ov = _run_cli([
                        sys.executable, DECK_CLI, "--from-story-preview", str(b_json),
                        "--story", str(story_p), "--select", "editorial",
                        "--page-override", bad_ov, "--no-browser", "--out", str(root / "bad_ov" / "index.html"),
                    ])
                    self.assertEqual(p_ov.returncode, 2)
                    self.assertIn("--page-override", p_ov.stderr)

            # Valid --page-override by page ID and role succeeds, and plain CLI surfaces degraded_static_only warning
            p_mat_plain = _run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(b_json),
                "--story", str(story_p), "--select", "editorial",
                "--page-override", "cover-01=option-a", "--page-override", "conclusion=option-b",
                "--no-browser", "--out", str(w_html),
            ])
            self.assertEqual(p_mat_plain.returncode, 0, p_mat_plain.stderr)
            self.assertIn("degraded_static_only", p_mat_plain.stdout)
            self.assertIn("WARNING:", p_mat_plain.stdout)

            # Item 5 (P2): Plain CLI --update-page with shared-scene stale page MUST show partial_stale, stale_pages, degraded warning & recovery command
            s_sh = json.loads(story_p.read_text(encoding="utf-8"))
            for sc in s_sh["scenes"]:
                if sc["id"] == "dial-photo":
                    sc["caption"] = "图 02 / 普通 CLI 过期提示回归"
            story_p.write_text(json.dumps(s_sh, ensure_ascii=False, indent=2), encoding="utf-8")
            p_upd_plain = _run_cli([
                sys.executable, DECK_CLI, "--slides-dir", str(w_dir / "slides"), "--theme", str(w_dir / "theme.json"),
                "--story", str(story_p), "--update-page", "compare-04", "--no-browser", "--out", str(w_html),
            ])
            self.assertEqual(p_upd_plain.returncode, 0, p_upd_plain.stderr)
            self.assertIn("sync=partial_stale", p_upd_plain.stdout)
            self.assertIn("dial-03", p_upd_plain.stdout)
            self.assertIn("degraded_static_only", p_upd_plain.stdout)
            self.assertIn("--update-page dial-03", p_upd_plain.stdout)
            self.assertIn("WARNING:", p_upd_plain.stdout)

            # Plain verify_deck.py surfaces 4-layer summary and fails on partial_stale
            p_vr_plain = _run_cli([sys.executable, VERIFY_CLI, "--html", str(w_html), "--skip-pptx", "--skip-render"])
            self.assertEqual(p_vr_plain.returncode, 1)
            self.assertIn("preview:failed", p_vr_plain.stdout)
            self.assertIn("html_stage:degraded_static_only", p_vr_plain.stdout)

            # Item 6: Incomplete browser-cdp DOM measurement (missing clay-05 or 0 views) MUST fail closed
            incomplete_5 = {
                "mode": "browser-cdp", "browser": "FakeChrome", "viewports_checked": ["1920x1080"], "skipped_checks": [],
                "views": [{"view": "1920x1080", "slides": [
                    {"opt": "deck", "page_id": pid, "overflows": [], "overlaps": []}
                    for pid in ("cover-01", "pause-02", "dial-03", "compare-04", "conclusion-06")
                ]}],
            }
            empty_views = {"mode": "browser-cdp", "browser": "FakeChrome", "viewports_checked": [], "skipped_checks": [], "views": []}

            story_orig_p = root / "src" / "orig.json"
            story_orig_p.write_text(LIGHT_ESSAY.read_text(encoding="utf-8"), encoding="utf-8")
            for fake_name, fake_meas in (("missing_clay05", incomplete_5), ("zero_views", empty_views)):
                with self.subTest(dom_incomplete_mat=fake_name), mock.patch.object(cf, "measure_html_fit", return_value=json.loads(json.dumps(fake_meas))):
                    with self.assertRaises(ValueError) as cm_m:
                        sdeck.materialize_story_deck(
                            preview_json_path=b_json, story_path=story_orig_p, select_option="editorial",
                            slides_out_dir=root / f"dom_m_{fake_name}" / "slides",
                            theme_out_path=root / f"dom_m_{fake_name}" / "theme.json",
                            deck_out_path=root / f"dom_m_{fake_name}" / "index.html",
                            compose_fn=ds.compose_deck_file, use_browser=True,
                        )
                    self.assertIn("incomplete", str(cm_m.exception).lower())
                    if fake_name == "missing_clay05":
                        self.assertIn("clay-05", str(cm_m.exception))
                    self.assertFalse((root / f"dom_m_{fake_name}" / "index.html").exists())

            snap_before_inc_upd = _snapshot_tree_hashes(w_dir)
            with mock.patch.object(cf, "measure_html_fit", return_value=json.loads(json.dumps(incomplete_5))):
                with self.assertRaises(ValueError) as cm_u:
                    sdeck.update_story_deck_pages(
                        slides_dir=w_dir / "slides", theme_path=w_dir / "theme.json", story_path=story_p,
                        page_ids=["dial-03"], deck_out_path=w_html, load_slides_fn=ds._load_slides_from_dir,
                        compose_fn=ds.compose_deck_file, use_browser=True,
                    )
            self.assertIn("clay-05", str(cm_u.exception))
            self.assertEqual(_snapshot_tree_hashes(w_dir), snap_before_inc_upd)

            # Preview board DOM completeness: missing clay-05 in option-b blocks option-b & sets dom_fit="failed"
            norm_s = sr.load_and_normalize_story(story_orig_p)
            fake_board_meas = {
                "mode": "browser-cdp", "browser": "FakeChrome", "viewports_checked": ["1440x900"], "skipped_checks": [],
                "views": [{"view": "1440x900", "slides": [
                    {"opt": oid, "page_id": pid, "overflows": [], "overlaps": []}
                    for oid in ("option-a", "option-b", "option-c")
                    for pid in ("cover-01", "pause-02", "dial-03", "compare-04", "clay-05", "conclusion-06")
                    if not (oid == "option-b" and pid == "clay-05")
                ]}],
            }
            fake_opts = [
                {"id": oid, "font_style": "sans", "theme": {"bg": "#ffffff", "surface": "#f5f5f5", "ink": "#111111", "ink_muted": "#555555", "accent": "#af3029", "border": "#dddddd"}}
                for oid in ("option-a", "option-b", "option-c")
            ]
            with mock.patch.object(cf, "measure_html_fit", return_value=fake_board_meas):
                _, pv_meas = sp.render_story_with_audit(norm_s, fake_opts, use_browser=True)
            self.assertTrue(fake_opts[0]["selectable"])
            self.assertFalse(fake_opts[1]["selectable"])
            self.assertTrue(fake_opts[2]["selectable"])
            self.assertTrue(any(d.get("code") == "dom_measurement_incomplete" for d in fake_opts[1]["diagnostics"]))
            pv_layer = sp.build_story_preview_manifest_fields(norm_s, fake_opts, pv_meas)["verification_layers"]["preview"]
            self.assertEqual(pv_layer["status"], "failed")
            self.assertEqual(pv_layer["dom_fit"], "failed")
            self.assertEqual(pv_layer["static_fit"], "passed")
            self.assertEqual(pv_layer["blocked_options"], ["option-b"])
            self.assertEqual(pv_layer["dom_blocked_options"], ["option-b"])
            self.assertEqual(pv_layer["static_blocked_options"], [])

    def test_final_p0_01_p1_01_p1_02_path_collision_escape_and_ancestor_symlinks(self) -> None:
        """P0-01, P1-01, P1-02: Cross-role --out collision blocked, fragment traversal & root escapes blocked, and ancestor symlinks/junctions above allowed_root rejected."""
        import os
        from unittest import mock
        import _story_renderers as sr

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            story_p = _copy_light_essay_workspace(root / "src")
            b_html, b_json = root / "pv" / "board.html", root / "pv" / "board.json"
            w_dir, w_html = root / "web", root / "web" / "index.html"
            self.assertEqual(_run_cli([sys.executable, PREVIEW_CLI, "--story", str(story_p), "--no-browser", "--out", str(b_html), "--json"]).returncode, 0)
            self.assertEqual(_run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(b_json),
                "--story", str(story_p), "--select", "editorial", "--no-browser", "--out", str(w_html), "--json",
            ]).returncode, 0)

            # --- P0-01: --out colliding with untouched manually edited pause-02 (even with bad fragment_sha256) MUST fail closed ---
            lock_p = w_dir / "story-lock.json"
            s02_p = w_dir / "slides" / "s02-pause-02.html"
            orig_lock_txt = lock_p.read_text(encoding="utf-8")
            orig_s02_txt = s02_p.read_text(encoding="utf-8")
            manual_note = "<!-- P0-01_UNTOUCHED_MANUAL_EDIT -->"
            s02_p.write_text(orig_s02_txt + "\n" + manual_note + "\n", encoding="utf-8")
            lk_bad = json.loads(orig_lock_txt)
            lk_bad["pages"][1]["fragment_sha256"] = "invalid-sha"
            lock_p.write_text(json.dumps(lk_bad, ensure_ascii=False, indent=2), encoding="utf-8")
            snap_p001 = _snapshot_tree_hashes(w_dir)

            for bad_out in (s02_p, w_dir / "slides" / "index.html", w_dir / "theme.json", lock_p):
                with self.subTest(p001_update_out_collision=bad_out.name):
                    p_col = _run_cli([
                        sys.executable, DECK_CLI, "--slides-dir", str(w_dir / "slides"),
                        "--theme", str(w_dir / "theme.json"), "--story", str(story_p),
                        "--update-page", "cover-01", "--no-browser", "--out", str(bad_out), "--json",
                    ])
                    self.assertEqual(p_col.returncode, 2)
                    self.assertIn("collision", p_col.stderr.lower())
                    self.assertIn(manual_note, s02_p.read_text(encoding="utf-8"))
                    self.assertEqual(_snapshot_tree_hashes(w_dir), snap_p001)

            # P0-01 on materialize_story_deck: --out inside slides/ or colliding with theme.json MUST fail closed
            mat_col_dir = root / "mat_col"
            p_mcol1 = _run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(b_json),
                "--story", str(story_p), "--select", "editorial", "--no-browser",
                "--slides-out", str(mat_col_dir / "slides"), "--theme-out", str(mat_col_dir / "theme.json"),
                "--out", str(mat_col_dir / "slides" / "s01-cover-01.html"), "--json",
            ])
            self.assertEqual(p_mcol1.returncode, 2)
            self.assertIn("collision", p_mcol1.stderr.lower())
            p_mcol2 = _run_cli([
                sys.executable, DECK_CLI, "--from-story-preview", str(b_json),
                "--story", str(story_p), "--select", "editorial", "--no-browser",
                "--slides-out", str(mat_col_dir / "slides"), "--theme-out", str(mat_col_dir / "same.html"),
                "--out", str(mat_col_dir / "same.html"), "--json",
            ])
            self.assertEqual(p_mcol2.returncode, 2)
            self.assertIn("collision", p_mcol2.stderr.lower())

            # --- P1-01: Traversal page IDs, escaping locked fragment_file, & per-path root isolation ---
            for bad_pid in ("foo/../../outside", "../escape", "sub\\slide", ".hidden", "c:evil"):
                with self.subTest(p101_bad_page_id=bad_pid):
                    bad_proc = {
                        "schema_version": "0.6.0", "kind": "process", "lang": "zh-CN", "kicker": "安全测试",
                        "title": "路径越界阻断", "subtitle": "非法页面 ID 必须拒绝。", "evidence_title": "机制",
                        "steps": [
                            {"id": "s1", "code": "S01", "label": "一", "detail": "细节一"},
                            {"id": "s2", "code": "S02", "label": "二", "detail": "细节二"},
                            {"id": "s3", "code": "S03", "label": "三", "detail": "细节三"},
                        ],
                        "pages": [
                            {"id": "cover-01", "role": "cover"},
                            {"id": bad_pid, "role": "evidence"},
                            {"id": "conclusion-01", "role": "conclusion"},
                        ],
                        "highlight": 0, "source": "测试", "conclusion": "拒绝越界", "takeaway": "安全。",
                    }
                    bp = root / f"bad_pid_{abs(hash(bad_pid))}.json"
                    bp.write_text(json.dumps(bad_proc, ensure_ascii=False), encoding="utf-8")
                    with self.assertRaises(ValueError) as cm_pid:
                        sr.load_and_normalize_story(bp)
                    self.assertIn("invalid page id", str(cm_pid.exception).lower())

            # Tampered fragment_file in story-lock.json escaping slides/ MUST fail in both --update-page and re-materialize
            s02_p.write_text(orig_s02_txt, encoding="utf-8")
            for bad_ff in ("../outside.html", "sub/s02-pause-02.html", "C:/evil.html"):
                with self.subTest(p101_bad_lock_ff=bad_ff):
                    lk_esc = json.loads(orig_lock_txt)
                    lk_esc["pages"][1]["fragment_file"] = bad_ff
                    lock_p.write_text(json.dumps(lk_esc, ensure_ascii=False, indent=2), encoding="utf-8")
                    self.assertEqual(_run_cli([
                        sys.executable, DECK_CLI, "--slides-dir", str(w_dir / "slides"), "--theme", str(w_dir / "theme.json"),
                        "--story", str(story_p), "--update-page", "cover-01", "--no-browser", "--out", str(w_html), "--json",
                    ]).returncode, 2)
                    self.assertEqual(_run_cli([
                        sys.executable, DECK_CLI, "--from-story-preview", str(b_json),
                        "--story", str(story_p), "--select", "editorial", "--no-browser", "--out", str(w_html), "--json",
                    ]).returncode, 2)
            lock_p.write_text(orig_lock_txt, encoding="utf-8")

            # Per-path root isolation: slide target inside web/ (outside slides/) MUST fail even when deck_out is allowed in web/
            iso_web = root / "iso_web"
            iso_slides = iso_web / "slides"
            iso_slides.mkdir(parents=True, exist_ok=True)
            with self.assertRaises(ValueError) as cm_iso:
                sr.atomic_publish_files(
                    {iso_web / "outside.html": b"escaped", iso_web / "index.html": b"deck"},
                    path_roots={iso_web / "outside.html": iso_slides, iso_web / "index.html": iso_web},
                )
            self.assertIn("outside allowed root", str(cm_iso.exception))
            self.assertFalse((iso_web / "outside.html").exists())
            self.assertFalse((iso_web / "index.html").exists())

            # --- P1-02: Ancestor symlink / junction ABOVE allowed_root MUST be rejected ---
            ext_real = root / "ext_target"
            (ext_real / "sub").mkdir(parents=True, exist_ok=True)
            link_dir = root / "link_above_root"
            target_under_link = link_dir / "sub" / "index.html"
            allowed_sub = link_dir / "sub"

            # 1) Mocked os.path.islink on ancestor ABOVE allowed_root (works on all OS/privilege levels)
            real_islink = os.path.islink
            link_norm = os.path.normcase(os.path.abspath(str(link_dir)))
            with mock.patch("os.path.islink", side_effect=lambda p: os.path.normcase(os.path.abspath(str(p))) == link_norm or real_islink(p)):
                with self.assertRaises(ValueError) as cm_anc:
                    sr.atomic_publish_files({target_under_link: b"data"}, allowed_roots=[allowed_sub])
                self.assertIn("symlink/reparse", str(cm_anc.exception).lower())

            # 2) Mocked os.path.isjunction on ancestor ABOVE allowed_root (Windows directory junction)
            if hasattr(os.path, "isjunction"):
                real_isj = os.path.isjunction
                with mock.patch("os.path.isjunction", side_effect=lambda p: os.path.normcase(os.path.abspath(str(p))) == link_norm or real_isj(p)):
                    with self.assertRaises(ValueError) as cm_junc:
                        sr.atomic_publish_files({target_under_link: b"data"}, allowed_roots=[allowed_sub])
                    self.assertIn("symlink/reparse", str(cm_junc.exception).lower())

            # 3) Real OS symlink directory above allowed_root when OS permits
            try:
                os.symlink(ext_real, link_dir, target_is_directory=True)
                real_dir_link = True
            except OSError:
                real_dir_link = False
            if real_dir_link:
                with self.assertRaises(ValueError) as cm_real_anc:
                    sr.atomic_publish_files({target_under_link: b"evil"}, allowed_roots=[allowed_sub])
                self.assertIn("symlink/reparse", str(cm_real_anc.exception).lower())
                self.assertFalse((ext_real / "sub" / "index.html").exists())
                os.rmdir(link_dir) if os.name == "nt" else os.unlink(link_dir)

            # 4) Post-staging ancestor flip fault injection (P1-02 all-phase re-verification):
            # Ancestor becomes a junction AFTER Phase 1 staging -> Phase 2/3 replace & remove MUST NOT execute,
            # and cleanup refuses to unlink through compromised ancestor with explicit rollback/cleanup error.
            flip_parent = root / "flip_ancestor"
            flip_sub = flip_parent / "sub"
            flip_sub.mkdir(parents=True, exist_ok=True)
            f_dest = flip_sub / "a.html"
            f_rem = flip_sub / "old.html"
            f_dest.write_bytes(b"orig-a")
            f_rem.write_bytes(b"orig-old")
            flip_norm = os.path.normcase(os.path.abspath(str(flip_parent)))
            flipped = [False]
            replace_calls: list[tuple[str, str]] = []
            real_write_b = Path.write_bytes
            real_replace_f = os.replace

            def _flip_after_stage(self_p: Path, data: bytes) -> int:
                res_n = real_write_b(self_p, data)
                if ".tmp." in self_p.name:
                    flipped[0] = True
                return res_n

            def _track_replace(src, dst):
                replace_calls.append((str(src), str(dst)))
                return real_replace_f(src, dst)

            with (
                mock.patch.object(Path, "write_bytes", _flip_after_stage),
                mock.patch("os.replace", side_effect=_track_replace),
                mock.patch("os.path.islink", side_effect=lambda p: (flipped[0] and os.path.normcase(os.path.abspath(str(p))) == flip_norm) or real_islink(p)),
            ):
                with self.assertRaises((ValueError, OSError)) as cm_flip:
                    sr.atomic_publish_files({f_dest: b"new-a"}, remove_paths=[f_rem], allowed_roots=[flip_sub])
            self.assertEqual(replace_calls, [], "os.replace must NEVER run after ancestor becomes symlink/junction")
            self.assertIn("symlink/reparse", str(cm_flip.exception).lower())
            self.assertEqual(f_dest.read_bytes(), b"orig-a")
            self.assertEqual(f_rem.read_bytes(), b"orig-old")

            # Clean up the leftover staged temp safely (outside mock) and test mid-commit flip before 2nd replace
            for tf in flip_sub.glob("*.tmp.*"):
                tf.unlink()
            f_dest2 = flip_sub / "b.html"
            f_dest2.write_bytes(b"orig-b")
            flipped2 = [False]
            rep2_calls: list[str] = []

            def _flip_after_first_replace(src, dst):
                rep2_calls.append(str(dst))
                res_r = real_replace_f(src, dst)
                flipped2[0] = True
                return res_r

            with (
                mock.patch("os.replace", side_effect=_flip_after_first_replace),
                mock.patch("os.path.islink", side_effect=lambda p: (flipped2[0] and os.path.normcase(os.path.abspath(str(p))) == flip_norm) or real_islink(p)),
            ):
                with self.assertRaises(OSError) as cm_mid:
                    sr.atomic_publish_files({f_dest: b"new-a2", f_dest2: b"new-b2"}, allowed_roots=[flip_sub])
            self.assertEqual(len(rep2_calls), 1, "2nd os.replace must be blocked after ancestor flips mid-commit")
            self.assertIn("rollback/cleanup incomplete", str(cm_mid.exception).lower())
            self.assertIn("symlink/reparse", str(cm_mid.exception).lower())
            self.assertEqual(f_dest2.read_bytes(), b"orig-b")

            # 5) Rollback replace fails, direct write succeeds, then ancestor flips before cleaning up .rb.* temp ->
            # MUST NOT unlink through compromised ancestor AND MUST report cleanup failure with rb_tmp path.
            for tf in flip_sub.glob("*.tmp.*"):
                tf.unlink()
            for rf in flip_sub.glob("*.rb.*"):
                rf.unlink()
            f_dest.write_bytes(b"orig-a3")
            f_dest2.write_bytes(b"orig-b3")
            rep3_count = [0]
            rb_cleanup_flipped = [False]

            def _rep3(src, dst):
                rep3_count[0] += 1
                if rep3_count[0] == 1:
                    return real_replace_f(src, dst)
                raise OSError(f"Simulated replace fail #{rep3_count[0]}")

            def _write3(self_p: Path, data: bytes) -> int:
                n_w = real_write_b(self_p, data)
                if self_p.resolve() == f_dest.resolve() and data == b"orig-a3":
                    rb_cleanup_flipped[0] = True
                return n_w

            with (
                mock.patch("os.replace", side_effect=_rep3),
                mock.patch.object(Path, "write_bytes", _write3),
                mock.patch("os.path.islink", side_effect=lambda p: (rb_cleanup_flipped[0] and os.path.normcase(os.path.abspath(str(p))) == flip_norm) or real_islink(p)),
            ):
                with self.assertRaises(OSError) as cm_rbc:
                    sr.atomic_publish_files({f_dest: b"new-a3", f_dest2: b"new-b3"}, allowed_roots=[flip_sub])
            self.assertIn("rollback/cleanup incomplete", str(cm_rbc.exception).lower())
            self.assertIn("failed to remove rollback temp", str(cm_rbc.exception).lower())
            self.assertIn("symlink/reparse", str(cm_rbc.exception).lower())
            self.assertEqual(f_dest.read_bytes(), b"orig-a3")
            self.assertEqual(len(list(flip_sub.glob("*.rb.*"))), 1)


if __name__ == "__main__":
    unittest.main()
