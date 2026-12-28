#!/usr/bin/env python3
"""Stage A regression suite: narrative photo composition, explicit asset attribution,
structural image integrity, safe-zone/crop guards, callout ownership, capacity bounds,
3-direction differentiation, and HTML/PPTX geometry + alt-text parity.
"""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from xml.etree import ElementTree as ET
from zipfile import ZipFile
import zlib

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _deck_css as deck_css
import _runtime_utils as ru
import _story_narrative_assets as nar_assets
import _story_renderers as stories
import deck_shell as ds
import extract_pptx_lite as epl
import html_to_pptx as h2p
import lint_deck as ld
import verify_deck as vd

PREVIEW_CLI = ROOT / "scripts/preview_styles.py"
DECK_CLI = ROOT / "scripts/deck_shell.py"
PPTX_CLI = ROOT / "scripts/html_to_pptx.py"
VERIFY_CLI = ROOT / "scripts/verify_deck.py"

PREVIEWS_DIR = ROOT / "assets/previews"
COAST_JPG = PREVIEWS_DIR / "blue_hour_lighthouse_coastal.jpg"
DIAL_JPG = PREVIEWS_DIR / "silver_audio_controlle.jpg"
CLAY_JPG = PREVIEWS_DIR / "artisan_ceramic_hands_wheel.jpg"

EMU_PER_PX = 6350.0


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _make_valid_png_bytes(width: int, height: int, rgb: tuple[int, int, int] = (32, 64, 96)) -> bytes:
    """Pure-stdlib valid RGB PNG generator for exact dimension / aspect-ratio boundary tests."""
    def _chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    row = b"\x00" + bytes(rgb) * width
    raw = zlib.compress(row * height, level=1)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", raw) + _chunk(b"IEND", b"")


def _make_truncated_png_header(width: int = 1248, height: int = 832) -> bytes:
    """24-byte PNG signature + IHDR type/dims without full IHDR CRC, IDAT, or IEND."""
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", width, height)


def _make_truncated_jpeg_header(width: int = 1248, height: int = 832) -> bytes:
    """SOI + valid SOF0 carrying real dimensions, but missing SOS scan payload and EOI."""
    sof0_payload = struct.pack(">BHHB", 8, height, width, 3) + b"\x01\x11\x00\x02\x11\x01\x03\x11\x01"
    return b"\xff\xd8\xff\xc0" + struct.pack(">H", len(sof0_payload) + 2) + sof0_payload


def _pptx_foreground_pics(pptx_path: Path, slide_number: int) -> list[dict[str, float | str]]:
    out: list[dict[str, float | str]] = []
    with ZipFile(pptx_path) as zf:
        root = ET.fromstring(zf.read(f"ppt/slides/slide{slide_number}.xml"))
        for pic in root.findall(".//{*}pic"):
            cnv = pic.find(".//{*}nvPicPr/{*}cNvPr")
            off = pic.find(".//{*}spPr/{*}xfrm/{*}off")
            ext = pic.find(".//{*}spPr/{*}xfrm/{*}ext")
            if off is not None and ext is not None:
                x = int(off.get("x", "0")) / EMU_PER_PX
                y = int(off.get("y", "0")) / EMU_PER_PX
                w = int(ext.get("cx", "0")) / EMU_PER_PX
                h = int(ext.get("cy", "0")) / EMU_PER_PX
                if w > 0 and h > 0:
                    out.append({
                        "x": x, "y": y, "w": w, "h": h, "ratio": w / h,
                        "descr": (cnv.get("descr", "") if cnv is not None else ""),
                    })
    return out


def _pptx_slide_bg_name(pptx_path: Path, slide_number: int) -> str:
    with ZipFile(pptx_path) as zf:
        root = ET.fromstring(zf.read(f"ppt/slides/slide{slide_number}.xml"))
    csld = root.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}cSld")
    return csld.get("name", "") if csld is not None else ""


def _pptx_bg_src_rect(pptx_path: Path, slide_number: int) -> dict[str, int] | None:
    with ZipFile(pptx_path) as zf:
        root = ET.fromstring(zf.read(f"ppt/slides/slide{slide_number}.xml"))
    el = root.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}bg//{http://schemas.openxmlformats.org/drawingml/2006/main}srcRect")
    if el is None:
        return None
    return {k: int(el.get(k, "0")) for k in ("l", "t", "r", "b")}


def _collect_all_json_strings(obj: object) -> list[str]:
    out: list[str] = []
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            out.extend(_collect_all_json_strings(v))
    elif isinstance(obj, list):
        for v in obj:
            out.extend(_collect_all_json_strings(v))
    return out


class TestStageANarrativePhoto(unittest.TestCase):
    def test_explicit_image_ref_swaps_image_caption_alt_and_callouts_across_html_and_pptx(self) -> None:
        """Verify two images, captions, alt text (including PPTX @descr), and image-bound Engineering callouts swap deterministically."""
        use_dom = bool(ru.find_browser())
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            img_a = folder / "a-dial.jpg"
            img_b = folder / "b-clay.jpg"
            img_a.write_bytes(DIAL_JPG.read_bytes())
            img_b.write_bytes(CLAY_JPG.read_bytes())
            sha_a = _sha256_file(img_a)
            sha_b = _sha256_file(img_b)

            base_story = {
                "kind": "narrative",
                "lang": "zh-CN",
                "kicker": "器物对照测试",
                "title": "显式选图与图注归属验证",
                "subtitle": "同一份故事包含两张不同图片、图注与各自标注，按 image_ref 精确绑定。",
                "evidence_title": "按场景编号切换画面主体",
                "scenes": [
                    {
                        "id": "scene-dial",
                        "heading": "滚花旋钮侧面",
                        "body": "银色底座前端有一点橙光，侧面布满细密菱形滚花。",
                        "image": "a-dial.jpg",
                        "alt": "银色旋钮与橙色底座指示点",
                        "caption": "图 A  /  银色音量控制器",
                        "callout": {"target": [0.6, 0.46], "label": [0.8, 0.24]},
                    },
                    {
                        "id": "scene-clay",
                        "heading": "陶轮湿泥器口",
                        "body": "双手分别托住外壁与口沿，陶轮带出均匀细纹。",
                        "image": "b-clay.jpg",
                        "alt": "陶工双手在陶轮上拉坯",
                        "caption": "图 B  /  陶轮上的湿泥",
                        "callout": {"target": [0.58, 0.46], "label": [0.84, 0.38]},
                    },
                    {
                        "id": "scene-unowned-note",
                        "heading": "未绑定图片的补充观察",
                        "body": "该场景没有指定 callout.image_ref，不应被误叠加到其他照片。",
                        "callout": {"target": [0.25, 0.25], "label": [0.15, 0.15]},
                    },
                ],
                "pages": [
                    {"id": "cover-01", "role": "cover", "image_ref": None},
                    {
                        "id": "evidence-01",
                        "role": "evidence",
                        "scene_refs": ["scene-dial", "scene-clay", "scene-unowned-note"],
                        "image_ref": "scene-dial",
                    },
                    {"id": "conclusion-01", "role": "conclusion", "image_ref": None},
                ],
                "source": "视觉练习  /  AI 生成示意图",
                "conclusion": "图片、图注、替代文字与标注来自同一归属",
                "takeaway": "修改 image_ref 即可确定性替换主图、替代文字、图注与对应标注。",
            }

            expected_cases = [
                ("scene-dial", sha_a, "图 A  /  银色音量控制器", "银色旋钮与橙色底座指示点", "图 B  /  陶轮上的湿泥", "scene-clay", 1248 / 832, "01", "02"),
                ("scene-clay", sha_b, "图 B  /  陶轮上的湿泥", "陶工双手在陶轮上拉坯", "图 A  /  银色音量控制器", "scene-dial", 864 / 1152, "02", "01"),
            ]
            for pick_id, exp_sha, exp_cap, exp_alt, forbidden_cap, exp_unused, exp_ratio, exp_co_code, forbid_co_code in expected_cases:
                with self.subTest(image_ref=pick_id):
                    st = json.loads(json.dumps(base_story))
                    st["pages"][1]["image_ref"] = pick_id
                    st_path = folder / f"story-{pick_id}.json"
                    st_path.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")

                    out_dir = folder / f"run-{pick_id}"
                    board_html = out_dir / "board.html"
                    pv_res = subprocess.run(
                        [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(st_path), "--out", str(board_html), "--no-browser", "--json"],
                        capture_output=True, encoding="utf-8", check=True,
                    )
                    manifest = json.loads(pv_res.stdout)
                    eng_ev = manifest["options"][2]["pages"][1]
                    self.assertEqual(eng_ev["image_ref"], pick_id)
                    self.assertEqual(eng_ev["image_source"]["scene_id"], pick_id)
                    self.assertEqual(eng_ev["image_source"]["image_sha256"], exp_sha)
                    self.assertEqual(eng_ev["image_source"]["caption"], exp_cap)
                    self.assertEqual(eng_ev["image_source"]["alt"], exp_alt)
                    self.assertEqual(manifest["options"][0]["pages"][0]["unused_image_scene_ids"], [exp_unused])

                    # A-04: Only callouts bound to the active image appear; unowned multi-image callout emits warning and is omitted
                    markers = eng_ev["layout_geom"]["callout_markers"]
                    self.assertEqual(len(markers), 1, markers)
                    self.assertEqual(markers[0]["scene_id"], pick_id)
                    self.assertEqual(markers[0]["image_ref"], pick_id)
                    self.assertEqual(markers[0]["code"], exp_co_code)
                    self.assertTrue(
                        any(d["code"] == "callout_image_ref_unverified" and d.get("scene_id") == "scene-unowned-note" for d in eng_ev["diagnostics"]),
                        eng_ev["diagnostics"],
                    )

                    deck_html = out_dir / "web" / "index.html"
                    subprocess.run(
                        [sys.executable, "-B", str(DECK_CLI), "--from-story-preview", str(board_html.with_suffix(".json")),
                         "--story", str(st_path), "--select", "engineering", "--out", str(deck_html), "--no-browser"],
                        capture_output=True, encoding="utf-8", check=True,
                    )
                    html_txt = deck_html.read_text(encoding="utf-8")
                    self.assertIn(exp_cap, html_txt)
                    self.assertIn(exp_alt, html_txt)
                    self.assertNotIn(forbidden_cap, html_txt)
                    # Check SVG overlay only contains active callout badge number
                    svg_start = html_txt.find('class="st-nar-overlay"')
                    self.assertGreater(svg_start, 0)
                    svg_snippet = html_txt[svg_start : html_txt.find("</svg>", svg_start)]
                    self.assertIn(f">{exp_co_code}</text>", svg_snippet)
                    self.assertNotIn(f">{forbid_co_code}</text>", svg_snippet)
                    self.assertNotIn(">03</text>", svg_snippet)

                    # Verify BOTH static and DOM PPTX preserve media SHA, caption, @descr alt, and callout-after-pic z-order
                    for static_flag in ([True, False] if use_dom else [True]):
                        tag = "static" if static_flag else "dom"
                        pptx_out = out_dir / f"deck-{tag}.pptx"
                        comp = h2p.compile_html_to_pptx(deck_html, pptx_out, no_browser=static_flag, do_audit=True)
                        self.assertTrue(comp["ok"], f"{pick_id}/{tag}: {comp['audit']}")
                        ext = epl.extract_pptx_package(pptx_out)
                        self.assertEqual(len(ext["slides"][1]["images"]), 1)
                        self.assertEqual(ext["slides"][1]["images"][0]["content_sha256"], exp_sha)
                        s2_text = " ".join(" ".join(ext["slides"][1]["texts"]).split())
                        self.assertIn(" ".join(exp_cap.split()), s2_text)
                        self.assertNotIn(" ".join(forbidden_cap.split()), s2_text)
                        pics = _pptx_foreground_pics(pptx_out, 2)
                        self.assertEqual(len(pics), 1)
                        self.assertEqual(pics[0]["descr"], exp_alt, f"{pick_id}/{tag} missing PPTX @descr alt text")
                        self.assertLessEqual(abs(float(pics[0]["ratio"]) - exp_ratio) / exp_ratio, 0.005)
                        # Verify callout badge text appears after <p:pic> in slide2 XML (z-order)
                        with ZipFile(pptx_out) as zf:
                            s2_xml = zf.read("ppt/slides/slide2.xml").decode("utf-8")
                        self.assertLess(s2_xml.index("<p:pic>"), s2_xml.index(f">{exp_co_code}<"))

    def test_ambiguous_multi_image_legacy_story_lists_unused_ids_and_preserves_prior_output(self) -> None:
        """Legacy narrative story with >1 images and no image_ref must fail closed, list unused IDs, and preserve old files."""
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            (folder / "dial.jpg").write_bytes(DIAL_JPG.read_bytes())
            (folder / "clay.jpg").write_bytes(CLAY_JPG.read_bytes())
            target_html = folder / "board.html"
            sentinel = "<!-- previous good output -->"
            target_html.write_text(sentinel, encoding="utf-8")

            ambig_story = {
                "kind": "narrative",
                "lang": "zh-CN",
                "kicker": "多图歧义测试",
                "title": "未显式选图时拒绝猜测",
                "subtitle": "旧稿若含多张图却未提供 image_ref，应报错并列出未使用的场景 ID。",
                "evidence_title": "必须显式指明主图",
                "scenes": [
                    {"id": "img-one", "heading": "图一", "body": "第一张图片说明。", "image": "dial.jpg", "caption": "图 1"},
                    {"id": "img-two", "heading": "图二", "body": "第二张图片说明。", "image": "clay.jpg", "caption": "图 2"},
                ],
                "source": "视觉练习  /  AI 生成示意图",
                "conclusion": "需要显式选图",
                "takeaway": "通过 pages[].image_ref 指定每页主图。",
            }
            st_path = folder / "ambig.json"
            st_path.write_text(json.dumps(ambig_story, ensure_ascii=False), encoding="utf-8")

            res = subprocess.run(
                [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(st_path), "--out", str(target_html), "--no-browser"],
                capture_output=True, encoding="utf-8",
            )
            self.assertEqual(res.returncode, 2)
            for needle in ("evidence-01", "image_ref", "img-one", "img-two", "pages[].image_ref"):
                self.assertIn(needle, res.stderr)
            self.assertEqual(target_html.read_text(encoding="utf-8"), sentinel)

    def test_missing_truncated_corrupt_dangling_and_duplicate_ids_fail_closed_preserving_all_artifacts(self) -> None:
        """Missing/corrupt/truncated PNG+JPEG (file & Data URI, even without Pillow), duplicates, and dangling refs fail closed with page ID & field."""
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            (folder / "ok.jpg").write_bytes(DIAL_JPG.read_bytes())
            (folder / "corrupt.jpg").write_bytes(b"not-a-real-jpeg-binary-payload")
            trunc_png = _make_truncated_png_header(1248, 832)
            trunc_jpg = _make_truncated_jpeg_header(1248, 832)
            (folder / "trunc.png").write_bytes(trunc_png)
            (folder / "trunc.jpg").write_bytes(trunc_jpg)
            trunc_png_uri = "data:image/png;base64," + base64.b64encode(trunc_png).decode("ascii")
            trunc_jpg_uri = "data:image/jpeg;base64," + base64.b64encode(trunc_jpg).decode("ascii")

            good_template = {
                "kind": "narrative",
                "lang": "zh-CN",
                "kicker": "校验测试",
                "title": "错误处理基线",
                "subtitle": "验证错误报告与不覆盖语义。",
                "evidence_title": "引用与素材校验",
                "scenes": [
                    {"id": "s1", "heading": "焦点一", "body": "正常图文描述。", "image": "ok.jpg", "caption": "图 01"},
                    {"id": "s2", "heading": "焦点二", "body": "无图文字场景。"},
                ],
                "pages": [
                    {"id": "cover-01", "role": "cover", "image_ref": None},
                    {"id": "ev-custom", "role": "evidence", "scene_refs": ["s1", "s2"], "image_ref": "s1"},
                    {"id": "conclusion-01", "role": "conclusion", "image_ref": None},
                ],
                "source": "视觉练习  /  AI 生成示意图",
                "conclusion": "失败不覆盖旧产物",
                "takeaway": "每个错误都应指出页 ID 和字段名。",
            }

            # Build valid baseline artifacts first so we verify SHA-256 invariance across HTML, JSON, fragments, and story-lock
            good_path = folder / "good.json"
            good_path.write_text(json.dumps(good_template, ensure_ascii=False), encoding="utf-8")
            out_html = folder / "board.html"
            out_json = folder / "board.json"
            web_html = folder / "web" / "index.html"
            subprocess.run(
                [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(good_path), "--out", str(out_html), "--no-browser"],
                capture_output=True, encoding="utf-8", check=True,
            )
            subprocess.run(
                [sys.executable, "-B", str(DECK_CLI), "--from-story-preview", str(out_json),
                 "--story", str(good_path), "--select", "editorial", "--out", str(web_html), "--no-browser"],
                capture_output=True, encoding="utf-8", check=True,
            )
            watched_files = [
                out_html, out_json, web_html, folder / "web" / "story-lock.json",
                *sorted((folder / "web" / "slides").glob("*.html")),
            ]
            baseline_hashes = {p: _sha256_file(p) for p in watched_files}

            # Pure-stdlib structural check MUST reject truncated PNG & JPEG even when Pillow is unavailable
            with mock.patch.object(nar_assets, "_PILImage", None):
                for bad_label, bad_blob, mime in (("trunc_png", trunc_png, "image/png"), ("trunc_jpg", trunc_jpg, "image/jpeg")):
                    with self.assertRaises(ValueError, msg=f"{bad_label} must fail pure-stdlib validation"):
                        nar_assets._validate_image_payload(bad_blob, mime, ctx_prefix="Page 'ev-custom' field 'image_ref'")

            cases: list[tuple[str, object, tuple[str, ...]]] = [
                ("missing_image_file", lambda s: s["scenes"][0].__setitem__("image", "does-not-exist.jpg"), ("ev-custom", "s1", "image_ref", "not found")),
                ("corrupt_image_file", lambda s: s["scenes"][0].__setitem__("image", "corrupt.jpg"), ("ev-custom", "s1", "image_ref", "unsupported narrative image format")),
                ("truncated_png_file", lambda s: s["scenes"][0].__setitem__("image", "trunc.png"), ("ev-custom", "s1", "image_ref", "png")),
                ("truncated_jpg_file", lambda s: s["scenes"][0].__setitem__("image", "trunc.jpg"), ("ev-custom", "s1", "image_ref", "jpeg")),
                ("truncated_png_data_uri", lambda s: s["scenes"][0].__setitem__("image", trunc_png_uri), ("ev-custom", "s1", "image_ref", "png")),
                ("truncated_jpg_data_uri", lambda s: s["scenes"][0].__setitem__("image", trunc_jpg_uri), ("ev-custom", "s1", "image_ref", "jpeg")),
                ("invalid_image_type", lambda s: s["scenes"][0].__setitem__("image", 12345), ("ev-custom", "s1", "image")),
                ("remote_image_url", lambda s: s["scenes"][0].__setitem__("image", "https://example.com/x.jpg"), ("ev-custom", "forbids remote image")),
                ("duplicate_scene_id", lambda s: s["scenes"][1].__setitem__("id", "s1"), ("ev-custom", "scenes[].id", "s1")),
                ("duplicate_page_id", lambda s: s["pages"][1].__setitem__("id", "cover-01"), ("cover-01", "field 'id'")),
                ("duplicate_scene_ref", lambda s: s["pages"][1].__setitem__("scene_refs", ["s1", "s1"]), ("ev-custom", "scene_refs", "duplicate")),
                ("dangling_scene_ref", lambda s: s["pages"][1].__setitem__("scene_refs", ["s1", "ghost-scene"]), ("ev-custom", "scene_refs", "ghost-scene")),
                ("dangling_image_ref", lambda s: s["pages"][1].__setitem__("image_ref", "missing-id"), ("ev-custom", "image_ref", "missing-id")),
                ("image_ref_without_image", lambda s: s["pages"][1].__setitem__("image_ref", "s2"), ("ev-custom", "image_ref", "s2")),
                ("conclusion_image_ref_rejected", lambda s: s["pages"][2].__setitem__("image_ref", "s1"), ("conclusion-01", "image_ref", "conclusion")),
                ("conclusion_scene_refs_rejected", lambda s: s["pages"][2].__setitem__("scene_refs", ["s1"]), ("conclusion-01", "scene_refs", "conclusion")),
            ]
            for label, mutator, needles in cases:
                with self.subTest(case=label):
                    st = json.loads(json.dumps(good_template))
                    mutator(st)  # type: ignore[operator]
                    st_path = folder / f"{label}.json"
                    st_path.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
                    for cli_cmd in (
                        [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(st_path), "--out", str(out_html), "--no-browser"],
                        [sys.executable, "-B", str(DECK_CLI), "--from-story-preview", str(out_json),
                         "--story", str(st_path), "--select", "editorial", "--out", str(web_html), "--no-browser"],
                    ):
                        res = subprocess.run(cli_cmd, capture_output=True, encoding="utf-8")
                        self.assertEqual(res.returncode, 2, f"{label}: {res.stderr}")
                        for needle in needles:
                            self.assertIn(needle.lower(), res.stderr.lower(), f"{label}: missing {needle!r} in {res.stderr!r}")
                    for p, orig_sha in baseline_hashes.items():
                        self.assertEqual(_sha256_file(p), orig_sha, f"{label} modified prior artifact {p.name}")

    def test_cover_scene_refs_control_order_and_subset_and_conclusion_never_steals_image(self) -> None:
        """A-03: Cover scene_refs actually controls summary/list items & ordering; single-image conclusion binding fails closed."""
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            (folder / "dial.jpg").write_bytes(DIAL_JPG.read_bytes())
            story_base = {
                "kind": "narrative",
                "lang": "zh-CN",
                "kicker": "引用顺序测试",
                "title": "封面显式场景筛选",
                "subtitle": "封面摘要和工程版列表只展示 scene_refs 指定的场景。",
                "evidence_title": "证据页双场景",
                "scenes": [
                    {"id": "alpha", "heading": "第一场景甲", "body": "甲场景正文。", "image": "dial.jpg", "caption": "图 01"},
                    {"id": "beta", "heading": "第二场景乙", "body": "乙场景正文。"},
                    {"id": "gamma", "heading": "第三场景丙", "body": "丙场景正文。"},
                ],
                "pages": [
                    {"id": "cover-01", "role": "cover", "image_ref": "alpha", "scene_refs": ["gamma", "beta"]},
                    {"id": "evidence-01", "role": "evidence", "scene_refs": ["alpha", "beta"], "image_ref": "alpha"},
                    {"id": "conclusion-01", "role": "conclusion", "image_ref": None},
                ],
                "source": "视觉练习  /  AI 生成示意图",
                "conclusion": "顺序与子集精确受控",
                "takeaway": "未被引用的场景不会渗入封面。",
            }
            p_path = folder / "cover-refs.json"
            p_path.write_text(json.dumps(story_base, ensure_ascii=False), encoding="utf-8")
            st_norm = stories.load_and_normalize_story(p_path)
            for direction in ("editorial", "swiss-research", "engineering"):
                html_out, _ = stories.render_story_page(st_norm, direction=direction, page_index=0, svg_prefix="c0")
                self.assertIn("第三场景丙", html_out)
                self.assertIn("第二场景乙", html_out)
                self.assertNotIn("第一场景甲", html_out)
                self.assertLess(html_out.index("第三场景丙"), html_out.index("第二场景乙"))

            # Typographic cover (no image_ref) also honors partial & reordered scene_refs
            story_typo = json.loads(json.dumps(story_base))
            story_typo["pages"][0]["image_ref"] = None
            t_path = folder / "cover-typo-refs.json"
            t_path.write_text(json.dumps(story_typo, ensure_ascii=False), encoding="utf-8")
            t_html, _ = stories.render_story_page(stories.load_and_normalize_story(t_path), direction="editorial", page_index=0, svg_prefix="ct")
            self.assertIn("第三场景丙 · 第二场景乙", t_html)
            self.assertNotIn("第一场景甲", t_html)

            # Single-image story binding image_ref on conclusion with implicit evidence MUST fail closed (no silent image loss)
            bad_conc = json.loads(json.dumps(story_base))
            bad_conc["pages"] = [
                {"id": "cover-01", "role": "cover"},
                {"id": "evidence-01", "role": "evidence"},
                {"id": "end-01", "role": "conclusion", "image_ref": "alpha"},
            ]
            bc_path = folder / "bad-conclusion.json"
            bc_path.write_text(json.dumps(bad_conc, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(ValueError) as ctx:
                stories.load_and_normalize_story(bc_path)
            self.assertIn("end-01", str(ctx.exception))
            self.assertIn("image_ref", str(ctx.exception))

    def test_scene_pool_capacities_0_1_3_5_6_12_for_photo_and_pure_text_without_crash_or_overflow(self) -> None:
        """A-05: Story pool (1-12) vs per-page capacity handles 0, 1, 3, 5, 6, 12 scene_refs cleanly across photo and pure-text."""
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            (folder / "dial.jpg").write_bytes(DIAL_JPG.read_bytes())
            for with_photo in (False, True):
                for count in (0, 1, 3, 5, 6, 12):
                    with self.subTest(with_photo=with_photo, count=count):
                        pool_size = max(1, count)
                        scenes = [
                            {
                                "id": f"sc-{i + 1:02d}",
                                "heading": f"观察点 {i + 1:02d}",
                                "body": f"第 {i + 1} 条核实观察记录。",
                                **({"image": "dial.jpg", "caption": "图 01 / 旋钮", "alt": "银色旋钮"} if (with_photo and i == 0) else {}),
                            }
                            for i in range(pool_size)
                        ]
                        ev_refs = [f"sc-{i + 1:02d}" for i in range(count)]
                        story_obj = {
                            "kind": "narrative",
                            "lang": "zh-CN",
                            "kicker": "容量边界测试",
                            "title": f"{'有图' if with_photo else '纯文'}场景容量 {count}",
                            "subtitle": "验证素材池数量与单页可展示预算解耦。",
                            "evidence_title": "单页容量边界验证",
                            "scenes": scenes,
                            "pages": [
                                {"id": "cover-01", "role": "cover", "image_ref": "sc-01" if with_photo else None},
                                {"id": "evidence-01", "role": "evidence", "scene_refs": ev_refs, "image_ref": "sc-01" if with_photo else None},
                                {"id": "conclusion-01", "role": "conclusion", "image_ref": None},
                            ],
                            "source": "视觉练习  /  容量测试",
                            "conclusion": "超额不崩溃不越界",
                            "takeaway": "超过单页预算时输出明确诊断并安全截断。",
                        }
                        st_path = folder / f"cap-{'img' if with_photo else 'txt'}-{count}.json"
                        st_path.write_text(json.dumps(story_obj, ensure_ascii=False), encoding="utf-8")
                        board_html = folder / f"b-{'img' if with_photo else 'txt'}-{count}.html"
                        pv = subprocess.run(
                            [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(st_path), "--out", str(board_html), "--no-browser", "--json"],
                            capture_output=True, encoding="utf-8", check=True,
                        )
                        manifest = json.loads(pv.stdout)
                        self.assertEqual(len(manifest["options"]), 3)
                        for opt in manifest["options"]:
                            ev_diags = opt["pages"][1]["diagnostics"]
                            codes = {d["code"] for d in ev_diags}
                            if count == 0:
                                self.assertIn("empty_scene_refs", codes)
                            cap_limit = 3 if with_photo else 4
                            if count > cap_limit:
                                self.assertIn("scene_refs_exceeds_page_capacity", codes)
                        # Export Engineering (which previously threw KeyError on 0 and 6+) and verify PPTX compiles cleanly
                        deck_html = folder / f"d-{'img' if with_photo else 'txt'}-{count}" / "index.html"
                        pptx_out = folder / f"p-{'img' if with_photo else 'txt'}-{count}.pptx"
                        subprocess.run(
                            [sys.executable, "-B", str(DECK_CLI), "--from-story-preview", str(board_html.with_suffix(".json")),
                             "--story", str(st_path), "--select", "engineering", "--out", str(deck_html), "--no-browser"],
                            capture_output=True, encoding="utf-8", check=True,
                        )
                        comp = h2p.compile_html_to_pptx(deck_html, pptx_out, no_browser=True, do_audit=True)
                        self.assertTrue(comp["ok"], comp["audit"])

    def test_data_uri_input_never_leaks_into_json_manifests_and_survives_fragment_reassembly(self) -> None:
        """A-06: Real JPEG Data URI never enters board.json or story-lock.json, yet renders and reassembles cleanly."""
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            raw_jpg = DIAL_JPG.read_bytes()
            jpg_sha = hashlib.sha256(raw_jpg).hexdigest()
            data_uri = "data:image/jpeg;base64," + base64.b64encode(raw_jpg).decode("ascii")
            story_obj = {
                "kind": "narrative",
                "lang": "zh-CN",
                "kicker": "Data URI 清单卫生测试",
                "title": "原图载荷不写入清单",
                "subtitle": "JSON 清单仅保留摘要与元数据，独立分片仍能完整还原图片。",
                "evidence_title": "Data URI 图文验证",
                "scenes": [
                    {"id": "u1", "heading": "旋钮滚花", "body": "通过 Data URI 传入原图。", "image": data_uri, "caption": "图 01 / 旋钮", "alt": "银色音量控制器"},
                ],
                "pages": [
                    {"id": "cover-01", "role": "cover", "image_ref": "u1"},
                    {"id": "evidence-01", "role": "evidence", "scene_refs": ["u1"], "image_ref": "u1"},
                    {"id": "conclusion-01", "role": "conclusion", "image_ref": None},
                ],
                "source": "视觉练习  /  AI 生成示意图",
                "conclusion": "清单轻量且可复现",
                "takeaway": "独立分片重装后图片字节哈希不变。",
            }
            st_path = folder / "data-uri-story.json"
            st_path.write_text(json.dumps(story_obj, ensure_ascii=False), encoding="utf-8")
            board_html = folder / "board.html"
            subprocess.run(
                [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(st_path), "--out", str(board_html), "--no-browser", "--json"],
                capture_output=True, encoding="utf-8", check=True,
            )
            deck_html = folder / "web" / "index.html"
            subprocess.run(
                [sys.executable, "-B", str(DECK_CLI), "--from-story-preview", str(board_html.with_suffix(".json")),
                 "--story", str(st_path), "--select", "editorial", "--out", str(deck_html), "--no-browser"],
                capture_output=True, encoding="utf-8", check=True,
            )
            for mf_path in (board_html.with_suffix(".json"), folder / "web" / "story-lock.json"):
                parsed = json.loads(mf_path.read_text(encoding="utf-8"))
                for s_val in _collect_all_json_strings(parsed):
                    self.assertNotIn("data:image/", s_val.lower(), f"Data URI leaked into {mf_path.name}")
                    self.assertNotIn(";base64,", s_val.lower(), f"Base64 payload leaked into {mf_path.name}")
            lock_data = json.loads((folder / "web" / "story-lock.json").read_text(encoding="utf-8"))
            img_src_meta = lock_data["pages"][0]["image_source"]
            self.assertEqual(img_src_meta["source_kind"], "data-uri")
            self.assertEqual(img_src_meta["mime"], "image/jpeg")
            self.assertEqual(img_src_meta["image_sha256"], jpg_sha)

            reassembled = folder / "web" / "reassembled.html"
            ds.assemble_from_slides_dir(folder / "web" / "slides", reassembled, theme_path=folder / "web" / "theme.json", ratio="16:9")
            pptx_out = folder / "data-uri.pptx"
            comp = h2p.compile_html_to_pptx(reassembled, pptx_out, no_browser=True, do_audit=True)
            self.assertTrue(comp["ok"], comp["audit"])
            ext = epl.extract_pptx_package(pptx_out)
            self.assertEqual(ext["slides"][0]["images"][0]["content_sha256"], jpg_sha)
            self.assertEqual(ext["slides"][1]["images"][0]["content_sha256"], jpg_sha)

    def test_pure_text_narrative_fallback_emits_asset_brief_and_exports_cleanly(self) -> None:
        """Pure-text narrative story (no images) preserves usable typographic fallback and emits ratio/composition/prompt guidance."""
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            pure_text = {
                "kind": "narrative",
                "lang": "zh-CN",
                "kicker": "纯文字回退测试",
                "title": "没有实拍图时的排印构图",
                "subtitle": "缺素材时提供画幅、构图与提示词建议，同时保留可用纯文字交付。",
                "evidence_title": "两条核实观察不依赖虚构配图",
                "scenes": [
                    {"id": "t1", "heading": "第一段观察", "body": "仅陈述已有文本信息，不生成占位图或虚构标志。"},
                    {"id": "t2", "heading": "第二段观察", "body": "三种方向分别通过双栏排印、对齐表和编号轨迹拉开阅读差异。"},
                ],
                "source": "视觉练习  /  纯文字回退样稿",
                "conclusion": "缺图依然可读可交付",
                "takeaway": "后续补充实拍照片后，只需新增 scenes[].image 与 image_ref。",
            }
            st_path = folder / "pure-text.json"
            st_path.write_text(json.dumps(pure_text, ensure_ascii=False, indent=2), encoding="utf-8")

            board_html = folder / "board.html"
            pv = subprocess.run(
                [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(st_path), "--out", str(board_html), "--no-browser", "--json"],
                capture_output=True, encoding="utf-8", check=True,
            )
            manifest = json.loads(pv.stdout)
            self.assertNotIn("<img", board_html.read_text(encoding="utf-8"))
            for opt in manifest["options"]:
                ev = opt["pages"][1]
                self.assertEqual(ev["asset_status"], "fallback-typographic")
                diag = next(d for d in ev["diagnostics"] if d["code"] == "missing_image_typographic_fallback")
                brief = diag.get("asset_brief")
                self.assertIsInstance(brief, dict)
                self.assertTrue(brief.get("recommended_ratio"))
                self.assertTrue(brief.get("composition"))
                self.assertTrue(brief.get("prompt_suggestion"))

            deck_html = folder / "web" / "index.html"
            pptx_out = folder / "deck.pptx"
            subprocess.run(
                [sys.executable, "-B", str(DECK_CLI), "--from-story-preview", str(board_html.with_suffix(".json")),
                 "--story", str(st_path), "--select", "swiss-research", "--out", str(deck_html), "--no-browser"],
                capture_output=True, encoding="utf-8", check=True,
            )
            self.assertEqual(ld.lint_deck_file(deck_html, offline=True, strict_svg=True)["status"], "OK")
            comp = h2p.compile_html_to_pptx(deck_html, pptx_out, no_browser=True, do_audit=True)
            self.assertTrue(comp["ok"], comp["audit"])
            ver = vd.verify_deliverables(deck_html, pptx_path=pptx_out, skip_render=True)
            self.assertTrue(ver["verification_ok"], ver["issues"])

    def test_full_bleed_crop_boundaries_unknown_safe_zone_and_fragment_reassembly(self) -> None:
        """A-02 + A-08: Exact 16:9 full-bleed embeds as <p:bg> with alt name; 0.1%/0.5%/1%/1.1% unauthorized crops & unknown safe zones downgrade; authorized vertical & horizontal crops emit exact <a:srcRect>."""
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            # 1. Authorized exact 16:9 coast cover
            coast_board = folder / "coast-board.html"
            pv = subprocess.run(
                [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(PREVIEWS_DIR / "coast.zh-CN.json"),
                 "--out", str(coast_board), "--no-browser", "--json"],
                capture_output=True, encoding="utf-8", check=True,
            )
            self.assertNotIn("data:image/", coast_board.with_suffix(".json").read_text(encoding="utf-8"))
            manifest = json.loads(pv.stdout)
            cover_rec = manifest["options"][0]["pages"][0]
            self.assertEqual(cover_rec["asset_status"], "full-bleed-background")
            self.assertEqual(cover_rec["layout_geom"]["mode"], "full-bleed")
            self.assertEqual(cover_rec["layout_geom"]["crop"]["axis"], "none")

            deck_html = folder / "coast-web" / "index.html"
            subprocess.run(
                [sys.executable, "-B", str(DECK_CLI), "--from-story-preview", str(coast_board.with_suffix(".json")),
                 "--story", str(PREVIEWS_DIR / "coast.zh-CN.json"), "--select", "editorial", "--out", str(deck_html), "--no-browser"],
                capture_output=True, encoding="utf-8", check=True,
            )
            reassembled_html = folder / "coast-web" / "reassembled.html"
            ds.assemble_from_slides_dir(folder / "coast-web" / "slides", reassembled_html, theme_path=folder / "coast-web" / "theme.json", ratio="16:9")
            self.assertEqual(ld.lint_deck_file(reassembled_html, offline=True, strict_svg=True)["status"], "OK")
            pptx_out = folder / "coast.pptx"
            comp = h2p.compile_html_to_pptx(reassembled_html, pptx_out, no_browser=True, do_audit=True)
            self.assertTrue(comp["ok"], comp["audit"])
            self.assertEqual(comp["warnings"], [])
            self.assertFalse(comp["export_fidelity"]["exact_dom_geometry"])
            self.assertIsNone(_pptx_bg_src_rect(pptx_out, 1))
            self.assertEqual(_pptx_slide_bg_name(pptx_out, 1), "蓝调时刻，海岬右侧亮起灯塔")
            ext = epl.extract_pptx_package(pptx_out)
            self.assertEqual(ext["slides"][0]["bg_image"]["content_sha256"], _sha256_file(COAST_JPG))

            # 2. A-02 aspect-ratio boundary sweep: 0.1%, 0.5%, 1.0%, 1.1% MUST downgrade when allow_crop=False
            base_dial = json.loads((PREVIEWS_DIR / "dial.zh-CN.json").read_text(encoding="utf-8"))
            ratio_cases = [
                ("diff_0.1pct", 1918, 1080),
                ("diff_0.5pct", 1910, 1080),
                ("diff_1.0pct", 1901, 1080),
                ("diff_1.1pct", 1899, 1080),
            ]
            for label, w, h in ratio_cases:
                with self.subTest(boundary=label):
                    fname = f"{label}.png"
                    (folder / fname).write_bytes(_make_valid_png_bytes(w, h))
                    st = json.loads(json.dumps(base_dial))
                    st["scenes"][0]["image"] = fname
                    st["pages"][0]["photo"] = {
                        "mode": "full-bleed", "allow_full_bleed": True, "allow_crop": False,
                        "text_zone": "bottom-left", "subject_safe_zone": "right-horizon",
                    }
                    sp = folder / f"{label}.json"
                    sp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
                    _, rec_d = stories.render_story_page(stories.load_and_normalize_story(sp), direction="editorial", page_index=0, svg_prefix="bd")
                    self.assertEqual(rec_d["asset_status"], "embedded-safe-contain", f"{label} should downgrade when allow_crop=False")
                    self.assertEqual(rec_d["layout_geom"]["mode"], "split-contain")
                    self.assertTrue(any(d["code"] == "full_bleed_downgraded_to_split" for d in rec_d["diagnostics"]))

            # 3. Unknown subject_safe_zone & conflicting subject_safe_zone MUST conservatively downgrade
            (folder / "exact16x9.png").write_bytes(_make_valid_png_bytes(160, 90))
            for bad_sz in ("unknown", "somewhere-nice", "bottom-left", "full-base-and-shadow"):
                with self.subTest(subject_safe_zone=bad_sz):
                    st = json.loads(json.dumps(base_dial))
                    st["scenes"][0]["image"] = "exact16x9.png"
                    st["pages"][0]["photo"] = {
                        "mode": "full-bleed", "allow_full_bleed": True, "allow_crop": False,
                        "text_zone": "bottom-left", "subject_safe_zone": bad_sz,
                    }
                    sp = folder / f"sz-{bad_sz}.json"
                    sp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
                    _, rec_sz = stories.render_story_page(stories.load_and_normalize_story(sp), direction="editorial", page_index=0, svg_prefix="sz")
                    self.assertEqual(rec_sz["asset_status"], "embedded-safe-contain")
                    self.assertTrue(any(d["code"] == "full_bleed_downgraded_to_split" for d in rec_sz["diagnostics"]))

            # 4. Authorized crops (both vertical 3:2 and horizontal 21:9) produce matching axis & magnitude in layout_geom and PPTX <a:srcRect>
            (folder / "silver_audio_controlle.jpg").write_bytes(DIAL_JPG.read_bytes())
            (folder / "wide21x9.png").write_bytes(_make_valid_png_bytes(210, 100))
            for label, img_name, exp_axis in (("vertical_3x2", "silver_audio_controlle.jpg", "vertical"), ("horizontal_21x9", "wide21x9.png", "horizontal")):
                with self.subTest(authorized_crop=label):
                    st = json.loads(json.dumps(base_dial))
                    st["scenes"][0]["image"] = img_name
                    st["pages"][0]["photo"] = {
                        "mode": "full-bleed", "allow_full_bleed": True, "allow_crop": True,
                        "text_zone": "bottom-left", "subject_safe_zone": "right-horizon",
                    }
                    sp = folder / f"crop-{label}.json"
                    sp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
                    cb = folder / f"cb-{label}.html"
                    pv_c = subprocess.run(
                        [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(sp), "--out", str(cb), "--no-browser", "--json"],
                        capture_output=True, encoding="utf-8", check=True,
                    )
                    crop_meta = json.loads(pv_c.stdout)["options"][0]["pages"][0]["layout_geom"]["crop"]
                    self.assertEqual(crop_meta["axis"], exp_axis)
                    exp_sr = round(crop_meta["crop_fraction_each_side"] * 100000)
                    cw = folder / f"cw-{label}" / "index.html"
                    cp = folder / f"cp-{label}.pptx"
                    subprocess.run(
                        [sys.executable, "-B", str(DECK_CLI), "--from-story-preview", str(cb.with_suffix(".json")),
                         "--story", str(sp), "--select", "editorial", "--out", str(cw), "--no-browser"],
                        capture_output=True, encoding="utf-8", check=True,
                    )
                    self.assertTrue(h2p.compile_html_to_pptx(cw, cp, no_browser=True, do_audit=True)["ok"])
                    sr = _pptx_bg_src_rect(cp, 1)
                    self.assertIsNotNone(sr)
                    if exp_axis == "vertical":
                        self.assertEqual(sr["l"], 0)
                        self.assertEqual(sr["r"], 0)
                        self.assertAlmostEqual(sr["t"], exp_sr, delta=2)
                        self.assertAlmostEqual(sr["b"], exp_sr, delta=2)
                    else:
                        self.assertEqual(sr["t"], 0)
                        self.assertEqual(sr["b"], 0)
                        self.assertAlmostEqual(sr["l"], exp_sr, delta=2)
                        self.assertAlmostEqual(sr["r"], exp_sr, delta=2)

            # 5. Single-image story with explicit image_ref: null on cover auto-adopts sole image on implicit evidence page
            one_img_null_cover = json.loads(json.dumps(base_dial))
            one_img_null_cover["pages"] = [
                {"id": "cover-01", "role": "cover", "image_ref": None},
                {"id": "evidence-01", "role": "evidence", "scene_refs": ["detail", "context"]},
                {"id": "conclusion-01", "role": "conclusion"},
            ]
            oin_path = folder / "dial-null-cover.json"
            oin_path.write_text(json.dumps(one_img_null_cover, ensure_ascii=False), encoding="utf-8")
            oin_norm = stories.load_and_normalize_story(oin_path)
            self.assertIsNone(oin_norm["pages_resolved"][0]["image_ref"])
            self.assertEqual(oin_norm["pages_resolved"][1]["image_ref"], "detail")
            self.assertEqual(oin_norm["pages_resolved"][1]["image_binding"], "legacy-single-image-auto")

            # 6. A-10: Close callout labels (<58px) emit explicit callout_label_collision diagnostic instead of silent drop
            coll_story = json.loads(json.dumps(base_dial))
            coll_story["scenes"][0]["callout"] = {"image_ref": "detail", "target": [0.5, 0.5], "label": [0.40, 0.40]}
            coll_story["scenes"][1]["callout"] = {"image_ref": "detail", "target": [0.6, 0.6], "label": [0.41, 0.41]}
            coll_path = folder / "dial-collision.json"
            coll_path.write_text(json.dumps(coll_story, ensure_ascii=False), encoding="utf-8")
            coll_html, coll_rec = stories.render_story_page(stories.load_and_normalize_story(coll_path), direction="engineering", page_index=1, svg_prefix="co")
            self.assertEqual(len(coll_rec["layout_geom"]["callout_markers"]), 1)
            self.assertTrue(any(d["code"] == "callout_label_collision" for d in coll_rec["diagnostics"]), coll_rec["diagnostics"])
            # BC-10: SVG <desc> must match kept marker count (1), never pre-collision count (2)
            self.assertIn("标注 1 处画面可辨细节编号", coll_html)
            self.assertNotIn("标注 2 处画面可辨细节编号", coll_html)

    def test_three_stage_a_samples_differentiation_geometry_xywh_alt_and_callouts(self) -> None:
        """All 3 samples show 3 distinct directions, zero fabricated tech specs, <=0.5% ratio error, <=1px x/y/w/h parity, PPTX @descr alt, and verified callouts."""
        cases = [
            ("coast", PREVIEWS_DIR / "coast.zh-CN.json", "editorial", 1344 / 756, [2], "蓝调时刻，海岬右侧亮起灯塔"),
            ("dial", PREVIEWS_DIR / "dial.zh-CN.json", "engineering", 1248 / 832, [1, 2], "银色音量控制器，底座上有一点橙光"),
            ("clay", PREVIEWS_DIR / "clay.zh-CN.json", "swiss-research", 864 / 1152, [1, 2], "陶工双手在陶轮上塑造湿润的泥坯"),
        ]
        use_dom = bool(ru.find_browser())
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            for name, story_path, selection, exp_ratio, fg_slide_nums, exp_alt in cases:
                with self.subTest(sample=name, selection=selection):
                    out = folder / name
                    board_html = out / "board.html"
                    pv_cmd = [sys.executable, "-B", str(PREVIEW_CLI), "--story", str(story_path), "--out", str(board_html), "--json"]
                    if not use_dom:
                        pv_cmd.append("--no-browser")
                    pv = subprocess.run(pv_cmd, capture_output=True, encoding="utf-8", check=True)
                    manifest = json.loads(pv.stdout)
                    self.assertTrue(all(opt["selectable"] for opt in manifest["options"]))
                    ev_layouts = [opt["pages"][1]["layout_id"] for opt in manifest["options"]]
                    self.assertEqual(len(set(ev_layouts)), 3, ev_layouts)
                    ed_img_x = manifest["options"][0]["pages"][1]["layout_geom"]["image_bounds"]["x"]
                    res_img_x = manifest["options"][1]["pages"][1]["layout_geom"]["image_bounds"]["x"]
                    self.assertLess(ed_img_x, 300.0)
                    self.assertGreater(res_img_x, 900.0)

                    # A-10: Verify Engineering evidence slide has 2 ordered observable callout markers with no collisions
                    eng_ev = manifest["options"][2]["pages"][1]
                    markers = eng_ev["layout_geom"]["callout_markers"]
                    self.assertEqual([m["code"] for m in markers], ["01", "02"])
                    self.assertTrue(all(m["image_ref"] == "detail" for m in markers))
                    self.assertFalse(any(d["code"] == "callout_label_collision" for d in eng_ev["diagnostics"]))

                    board_main = board_html.read_text(encoding="utf-8").split("<main", 1)[1].split("</main>", 1)[0]
                    visible_copy = deck_css.extract_visible_html_text(board_main)
                    for fake_tok in ("dB", "GHz", "FPS", "ISO ", "f/1.", "f/2.", "%"):
                        self.assertNotIn(fake_tok, visible_copy)

                    deck_html = out / "web" / "index.html"
                    deck_cmd = [
                        sys.executable, "-B", str(DECK_CLI),
                        "--from-story-preview", str(board_html.with_suffix(".json")),
                        "--story", str(story_path), "--select", selection,
                        "--out", str(deck_html), "--json",
                    ]
                    if not use_dom:
                        deck_cmd.append("--no-browser")
                    subprocess.run(deck_cmd, capture_output=True, encoding="utf-8", check=True)
                    lint_rep = ld.lint_deck_file(deck_html, offline=True, strict_svg=True)
                    self.assertEqual(lint_rep["status"], "OK", lint_rep["errors"])
                    self.assertEqual(lint_rep["warnings"], [], lint_rep["warnings"])

                    lock_pages = json.loads((out / "web" / "story-lock.json").read_text(encoding="utf-8"))["pages"]
                    for static_flag in ([True, False] if use_dom else [True]):
                        tag = "static" if static_flag else "dom"
                        pptx_p = out / f"deck-{tag}.pptx"
                        comp = h2p.compile_html_to_pptx(deck_html, pptx_p, no_browser=static_flag, do_audit=True)
                        self.assertTrue(comp["ok"], f"{name}/{tag}: {comp['audit']}")
                        if name == "coast":
                            self.assertEqual(_pptx_slide_bg_name(pptx_p, 1), exp_alt)
                        for sn in fg_slide_nums:
                            pics = _pptx_foreground_pics(pptx_p, sn)
                            self.assertEqual(len(pics), 1, f"{name}/{tag} slide {sn}")
                            rel_err = abs(float(pics[0]["ratio"]) - exp_ratio) / exp_ratio
                            self.assertLessEqual(rel_err, 0.005, f"{name}/{tag} slide {sn} ratio err {rel_err:.5f}")
                            self.assertEqual(pics[0]["descr"], exp_alt, f"{name}/{tag} slide {sn} alt mismatch")
                            # A-07: Strict <= 1.0px x/y/w/h parity between shared layout_geom and PPTX <p:pic>
                            exp_b = lock_pages[sn - 1]["layout_geom"]["image_bounds"]
                            for axis in ("x", "y", "w", "h"):
                                self.assertLessEqual(
                                    abs(float(pics[0][axis]) - float(exp_b[axis])), 1.0,
                                    f"{name}/{tag} slide {sn} {axis}: pptx={pics[0][axis]} vs geom={exp_b[axis]}",
                                )
                        ver = vd.verify_deliverables(deck_html, pptx_path=pptx_p, skip_render=True)
                        self.assertTrue(ver["verification_ok"], f"{name}/{tag}: {ver['issues']}")

    def test_bc01_bc07_bc15_strict_image_integrity_exact_ratio_and_no_pillow_matrix(self) -> None:
        """BC-01, BC-07, BC-15: Reject 1-byte+EOI JPEG & IHDR-widened PNG (with & without Pillow), enforce exact 16:9 without allow_crop, and verify no-Pillow stdlib fallback."""
        import _story_narrative_assets as nar_assets
        import _pptx_ooxml as pptx_ooxml
        from unittest import mock

        orig_jpg = DIAL_JPG.read_bytes()
        sos_pos = orig_jpg.index(b"\xff\xda")
        sos_len = struct.unpack(">H", orig_jpg[sos_pos + 2 : sos_pos + 4])[0]
        trunc_eoi_jpg = orig_jpg[: sos_pos + 2 + sos_len + 1] + b"\xff\xd9"
        trunc_eoi_jpg_uri = "data:image/jpeg;base64," + base64.b64encode(trunc_eoi_jpg).decode("ascii")

        # R2-01: Build JPEG DQT negative controls in memory (no DQT, missing referenced DQT table 1, invalid SOF qt selector 4)
        def _mutate_jpeg_dqt(blob: bytes, mode: str) -> bytes:
            out_b = bytearray(blob[:2])
            p, n_b = 2, len(blob)
            while p < n_b:
                if blob[p] != 0xFF:
                    out_b.extend(blob[p:])
                    break
                m_start = p
                while p < n_b and blob[p] == 0xFF:
                    p += 1
                marker = blob[p]
                p += 1
                if marker == 0xDA or marker == 0xD9:
                    out_b.extend(blob[m_start:])
                    break
                seg_len = struct.unpack(">H", blob[p : p + 2])[0]
                seg_body = blob[p + 2 : p + seg_len]
                seg_raw = blob[m_start : p + seg_len]
                p += seg_len
                if marker == 0xDB:
                    if mode == "strip_all":
                        continue
                    if mode == "keep_only_t0":
                        kept = bytearray()
                        q = 0
                        while q < len(seg_body):
                            pq, tq = seg_body[q] >> 4, seg_body[q] & 0x0F
                            sz = 65 if pq == 0 else 129
                            if tq == 0:
                                kept.extend(seg_body[q : q + sz])
                            q += sz
                        if kept:
                            out_b.extend(b"\xff\xdb" + struct.pack(">H", len(kept) + 2) + kept)
                        continue
                if marker in (0xC0, 0xC1, 0xC2) and mode == "bad_qt_ref":
                    mut_seg = bytearray(seg_body)
                    mut_seg[8] = 4  # invalid quantization table selector (> 3)
                    out_b.extend(bytes([0xFF, marker]) + struct.pack(">H", len(mut_seg) + 2) + mut_seg)
                    continue
                out_b.extend(seg_raw)
            return bytes(out_b)

        no_dqt_jpg = _mutate_jpeg_dqt(orig_jpg, "strip_all")
        partial_dqt_jpg = _mutate_jpeg_dqt(orig_jpg, "keep_only_t0")
        bad_qt_ref_jpg = _mutate_jpeg_dqt(orig_jpg, "bad_qt_ref")
        no_dqt_uri = "data:image/jpeg;base64," + base64.b64encode(no_dqt_jpg).decode("ascii")
        partial_dqt_uri = "data:image/jpeg;base64," + base64.b64encode(partial_dqt_jpg).decode("ascii")
        bad_qt_ref_uri = "data:image/jpeg;base64," + base64.b64encode(bad_qt_ref_jpg).decode("ascii")

        valid_png = _make_valid_png_bytes(64, 36, (40, 80, 120))
        ihdr_data = struct.pack(">IIBBBBB", 9000, 36, 8, 2, 0, 0, 0)
        bad_ihdr_chunk = struct.pack(">I", 13) + b"IHDR" + ihdr_data + struct.pack(">I", zlib.crc32(b"IHDR" + ihdr_data) & 0xFFFFFFFF)
        inflated_png = valid_png[:8] + bad_ihdr_chunk + valid_png[8 + 25 :]
        inflated_png_uri = "data:image/png;base64," + base64.b64encode(inflated_png).decode("ascii")

        with tempfile.TemporaryDirectory() as td:
            folder = Path(td)
            (folder / "ok.jpg").write_bytes(orig_jpg)
            (folder / "trunc-eoi.jpg").write_bytes(trunc_eoi_jpg)
            (folder / "no-dqt.jpg").write_bytes(no_dqt_jpg)
            (folder / "partial-dqt.jpg").write_bytes(partial_dqt_jpg)
            (folder / "bad-qt-ref.jpg").write_bytes(bad_qt_ref_jpg)
            (folder / "inflated.png").write_bytes(inflated_png)

            base_story = {
                "schema_version": "0.6.0", "kind": "narrative", "lang": "zh-CN", "kicker": "图像完整性测试",
                "title": "坏图阻断测试", "subtitle": "验证截断扫描体与错配扫描行长度在有/无 Pillow 均被拦截。",
                "evidence_title": "证据页",
                "scenes": [{"id": "s1", "heading": "测试图", "body": "正文说明。", "image": "ok.jpg", "caption": "图 01"}],
                "pages": [
                    {"id": "cover-01", "role": "cover", "headline": "坏图阻断测试", "takeaway": "封面", "image_ref": None},
                    {"id": "ev-01", "role": "evidence", "headline": "证据页", "image_ref": "s1", "scene_refs": ["s1"]},
                    {"id": "conclusion-01", "role": "conclusion", "headline": "结论", "takeaway": "收束"},
                ],
                "source": "测试", "conclusion": "结论", "takeaway": "收束",
            }
            ok_story_p = folder / "ok.json"
            ok_story_p.write_text(json.dumps(base_story, ensure_ascii=False), encoding="utf-8")
            prior_board = folder / "prior.html"
            subprocess.run([sys.executable, "-B", str(PREVIEW_CLI), "--story", str(ok_story_p), "--out", str(prior_board), "--no-browser"], check=True, capture_output=True)
            prior_html_sha = _sha256_file(prior_board)
            prior_json_sha = _sha256_file(prior_board.with_suffix(".json"))

            for pil_mode in ("with_pillow", "no_pillow"):
                ctx_mgr = mock.patch.object(nar_assets, "_PILImage", None) if pil_mode == "no_pillow" else mock.MagicMock()
                with ctx_mgr:
                    for bad_name, img_val in (
                        ("trunc_eoi_jpg_file", "trunc-eoi.jpg"),
                        ("trunc_eoi_jpg_uri", trunc_eoi_jpg_uri),
                        ("no_dqt_jpg_file", "no-dqt.jpg"),
                        ("no_dqt_jpg_uri", no_dqt_uri),
                        ("partial_dqt_jpg_file", "partial-dqt.jpg"),
                        ("partial_dqt_jpg_uri", partial_dqt_uri),
                        ("bad_qt_ref_jpg_file", "bad-qt-ref.jpg"),
                        ("bad_qt_ref_jpg_uri", bad_qt_ref_uri),
                        ("inflated_png_file", "inflated.png"),
                        ("inflated_png_uri", inflated_png_uri),
                    ):
                        with self.subTest(pil_mode=pil_mode, case=bad_name):
                            bad_s = json.loads(json.dumps(base_story))
                            bad_s["scenes"][0]["image"] = img_val
                            bad_p = folder / f"{pil_mode}-{bad_name}.json"
                            bad_p.write_text(json.dumps(bad_s, ensure_ascii=False), encoding="utf-8")
                            with self.assertRaises(ValueError) as cm:
                                stories.load_and_normalize_story(bad_p)
                            err = str(cm.exception)
                            self.assertIn("ev-01", err)
                            self.assertIn("s1", err)
                            self.assertIn("image_ref", err)

            for bad_cli_img in ("trunc-eoi.jpg", "no-dqt.jpg", "partial-dqt.jpg"):
                bad_cli_s = json.loads(json.dumps(base_story))
                bad_cli_s["scenes"][0]["image"] = bad_cli_img
                bad_cli_p = folder / f"bad-cli-{bad_cli_img}.json"
                bad_cli_p.write_text(json.dumps(bad_cli_s, ensure_ascii=False), encoding="utf-8")
                p_fail = subprocess.run([sys.executable, "-B", str(PREVIEW_CLI), "--story", str(bad_cli_p), "--out", str(prior_board), "--no-browser"], capture_output=True, encoding="utf-8")
                self.assertEqual(p_fail.returncode, 2, bad_cli_img)
                self.assertEqual(_sha256_file(prior_board), prior_html_sha)
                self.assertEqual(_sha256_file(prior_board.with_suffix(".json")), prior_json_sha)

            with mock.patch.object(nar_assets, "_PILImage", None):
                ok_norm = stories.load_and_normalize_story(ok_story_p)
                self.assertEqual(ok_norm["scenes_resolved"][0]["dimensions"], [1248, 832])
                self.assertEqual(nar_assets.extract_narrative_photo_seed_hex(ok_norm), "#57534e")
                ok_uri_s = json.loads(json.dumps(base_story))
                ok_uri_s["scenes"][0]["image"] = "data:image/png;base64," + base64.b64encode(valid_png).decode("ascii")
                ok_uri_p = folder / "ok-uri.json"
                ok_uri_p.write_text(json.dumps(ok_uri_s, ensure_ascii=False), encoding="utf-8")
                self.assertEqual(stories.load_and_normalize_story(ok_uri_p)["scenes_resolved"][0]["dimensions"], [64, 36])

            for dims, exp_exact in (([1344, 756], True), ([4095, 2304], False), ([3838, 2160], False), ([1600, 905], False)):
                sc_fake = {"dimensions": dims}
                pol_no = {"mode": "full-bleed", "allow_full_bleed": True, "allow_crop": False, "text_zone": "bottom-left", "subject_safe_zone": "right-horizon"}
                mode_no, _, crop_no = nar_assets._evaluate_photo_mode(sc_fake, pol_no, pid="cover-01")
                self.assertEqual(mode_no, "full-bleed" if exp_exact else "split-contain", dims)
                self.assertEqual(crop_no["axis"], "none")
                pol_yes = dict(pol_no, allow_crop=True)
                mode_yes, _, crop_yes = nar_assets._evaluate_photo_mode(sc_fake, pol_yes, pid="cover-01")
                self.assertEqual(mode_yes, "full-bleed", dims)
                if not exp_exact:
                    self.assertIn(crop_yes["axis"], ("vertical", "horizontal"))
                    self.assertGreater(crop_yes["crop_fraction_each_side"], 0.0)
            tiny_non169 = _make_valid_png_bytes(819, 462, (10, 20, 30))
            self.assertIn("<a:srcRect", pptx_ooxml._bg_cover_src_rect_xml(tiny_non169, 1920, 1080))
            exact_169 = _make_valid_png_bytes(160, 90, (10, 20, 30))
            self.assertEqual(pptx_ooxml._bg_cover_src_rect_xml(exact_169, 1920, 1080), "")


if __name__ == "__main__":
    unittest.main()
