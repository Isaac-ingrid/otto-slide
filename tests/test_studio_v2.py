"""End-to-end HTTP and workflow regression tests for Studio v2."""
import base64
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import studio
from _studio_projects import atomic_json, project_file, recent


def _http_json(server, path, method="GET", body=None, headers=None):
    hdrs = {"Host": server.origin[7:]}
    if headers:
        hdrs.update(headers)
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
        hdrs.setdefault("Origin", server.origin)
    req = Request(server.url + path, data=data, headers=hdrs, method=method)
    with urlopen(req, timeout=30) as resp:
        raw = resp.read()
        ctype = resp.headers.get("Content-Type", "")
        return resp.status, dict(resp.headers), (json.loads(raw.decode("utf-8")) if "json" in ctype else raw)


class StudioV2HttpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.tmp.name)
        self.profile_dir = self.root / ".profile"
        self.profile_dir.mkdir()
        self.profile_patch = patch.object(
            studio, "profile_path", return_value=self.profile_dir / "brand.json"
        )
        self.personal_patch = patch.object(
            studio.personal, "profile_path", return_value=self.profile_dir / "brand.json"
        )
        self.profile_patch.start()
        self.personal_patch.start()
        self.server = studio.Studio(self.root / "out")
        self.thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.profile_patch.stop()
        self.personal_patch.stop()
        self.tmp.cleanup()

    def test_options_and_offline_html_security_headers(self):
        status, headers, raw_html = _http_json(self.server, "")
        self.assertEqual(status, 200)
        html = raw_html.decode("utf-8")
        self.assertIn("otto-slide", html)
        self.assertNotIn("cdn.tailwindcss.com", html)
        self.assertNotIn("fonts.googleapis.com", html)
        self.assertIn("default-src 'self'", headers.get("Content-Security-Policy", ""))
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(headers.get("Referrer-Policy"), "no-referrer")

        status, _, opts = _http_json(self.server, "options")
        self.assertEqual(status, 200)
        self.assertIn("swiss", opts["theme_palettes"])
        self.assertEqual(opts["theme_palettes"]["swiss"]["accent"], "#CB3025")
        self.assertEqual(opts["templates"], [])
        self.assertIn("swiss", opts["template_bases"])

        # Bad Origin on POST must be rejected with 403
        with self.assertRaises(HTTPError) as ctx:
            _http_json(
                self.server,
                "save-template",
                method="POST",
                body={"name": "BadOrigin", "theme": "swiss"},
                headers={"Origin": "http://evil.example"},
            )
        self.assertEqual(ctx.exception.code, 403)
        ctx.exception.close()

    def test_personal_template_save_list_apply_and_security(self):
        # Save a personal template
        status, _, saved = _http_json(
            self.server,
            "save-template",
            method="POST",
            body={
                "name": "禾间零售年度汇报",
                "theme": "自动",
                "resolved_theme": "swiss",
                "motion": "轻量",
                "density": "标准",
                "brand": {"name": "禾间零售集团", "accent": "#CB3025", "footer": "集团运营中心"},
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(saved["template"]["name"], "禾间零售年度汇报")
        self.assertEqual(saved["template"]["theme"], "swiss")
        self.assertEqual(saved["template"]["company"], "禾间零售集团")
        self.assertNotIn("logo_png", saved["template"])
        self.assertNotIn("path", saved["template"])

        # Duplicate save without replace must fail cleanly (400)
        with self.assertRaises(HTTPError) as dup:
            _http_json(
                self.server,
                "save-template",
                method="POST",
                body={"name": "禾间零售年度汇报", "theme": "swiss"},
            )
        self.assertEqual(dup.exception.code, 400)
        dup.exception.close()

        # Duplicate save with replace=True succeeds
        status, _, replaced = _http_json(
            self.server,
            "save-template",
            method="POST",
            body={"name": "禾间零售年度汇报", "theme": "consult", "replace": True},
        )
        self.assertEqual(status, 200)
        self.assertEqual(replaced["template"]["theme"], "consult")

        # GET templates returns safe list
        status, _, listed = _http_json(self.server, "templates")
        self.assertEqual(status, 200)
        self.assertEqual(len(listed["templates"]), 1)
        self.assertEqual(listed["templates"][0]["name"], "禾间零售年度汇报")

        # Path traversal / raw .json path injection MUST be rejected
        for bad_name in ("../outside", "evil.json", "C:\\Windows\\win.ini", "CON"):
            with self.assertRaises(HTTPError) as err:
                _http_json(
                    self.server,
                    "plan",
                    method="POST",
                    body={"content": "# 汇报\n## 第一页\n正文", "template_name": bad_name},
                )
            self.assertEqual(err.exception.code, 400)
            err.exception.close()

        # Plan with personal template resolves template theme and forces compare off
        status, _, planned = _http_json(
            self.server,
            "plan",
            method="POST",
            body={
                "content": "# 年度经营复盘\n\n## 第四季度营收增长 28.6%\n核心要点一\n核心要点二",
                "template_name": "禾间零售年度汇报",
                "compare": True,
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(planned["theme"], "consult")
        self.assertEqual(planned["template_name"], "禾间零售年度汇报")
        self.assertEqual(len(planned["pages"]), 2)
        self.assertEqual(planned["pages"][0]["layout_label"], "封面")

        # Fast preview with personal template propagates template_name and returns capabilities
        status, _, prev = _http_json(
            self.server,
            "preview",
            method="POST",
            body={
                "content": "# 年度经营复盘\n\n## 第四季度营收增长 28.6%\nQ4 营收 3,600 万元\n同比增幅 24.8%",
                "template_name": "禾间零售年度汇报",
                "compare": True,
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(prev["template_name"], "禾间零售年度汇报")
        self.assertEqual(len(prev["checks"]), 1)
        self.assertEqual(prev["checks"][0]["theme"], "consult")
        self.assertTrue(prev["pages"][1]["capabilities"]["tighten"])
        self.assertTrue(prev["pages"][1]["capabilities"]["emphasize_metric"])
        self.assertTrue(prev["pages"][1]["capabilities"]["proofread"])
        self.assertEqual(prev["deliveries"][0]["theme"], "consult")

        # History classifies preview vs draft cleanly
        status, _, hist = _http_json(self.server, "recent")
        self.assertEqual(status, 200)
        self.assertEqual(hist[0]["kind"], "preview")
        status, _, restored = _http_json(self.server, "restore", method="POST", body={"id": hist[0]["id"]})
        self.assertEqual(status, 200)
        self.assertEqual(restored["template_name"], "禾间零售年度汇报")

    def test_preserve_pptx_import_and_cancel_job_id(self):
        sample_pptx = ROOT / "docs" / "showcase" / "swiss.pptx"
        if not sample_pptx.is_file():
            self.skipTest("docs/showcase/swiss.pptx not present")
        b64 = base64.b64encode(sample_pptx.read_bytes()).decode("ascii")
        status, _, imported = _http_json(
            self.server,
            "import",
            method="POST",
            body={"mode": "preserve-pptx", "files": [{"name": "legacy.pptx", "data": b64}]},
        )
        self.assertEqual(status, 200)
        self.assertEqual(imported["mode"], "preserve-pptx")
        self.assertIn("deck", imported)
        self.assertTrue(imported["deck"]["pages"])
        self.assertTrue(imported["conservation_manifest"])
        self.assertIn("page_ids", imported["conservation_manifest"][0])

        # Cancel with mismatched job_id does not set cancelled
        with self.server.job_lock:
            self.server.job = dict(job_id="abc12345", running=True, stage="排版", cancelled=False)
            self.server.cancelled.clear()
        status, _, job = _http_json(self.server, "cancel", method="POST", body={"job_id": "wrong-id"})
        self.assertEqual(status, 200)
        self.assertFalse(job["cancelled"])
        self.assertFalse(self.server.cancelled.is_set())

        # Cancel with matching job_id sets cancelled cleanly
        status, _, job = _http_json(self.server, "cancel", method="POST", body={"job_id": "abc12345"})
        self.assertEqual(status, 200)
        self.assertTrue(job["cancelled"])
        self.assertTrue(self.server.cancelled.is_set())

    def test_recent_distinguishes_draft_preview_and_export(self):
        out_dir = self.root / "out"
        # Draft
        draft_key = "draft-0123456789abcdef"
        atomic_json(project_file(out_dir, draft_key), {"content": "# 草稿演示\n正文"})
        # Preview folder (no slides.pptx)
        prev_key = "20261229-120000-aaaaaa"
        atomic_json(project_file(out_dir, prev_key), {"content": "# 预览演示\n正文"})
        # Export folder (has slides.pptx)
        exp_key = "20261229-120001-bbbbbb"
        atomic_json(project_file(out_dir, exp_key), {"content": "# 导出演示\n正文"})
        (out_dir / exp_key / "slides.pptx").write_bytes(b"PK\x03\x04")
        rows = {r["id"]: r["kind"] for r in recent(out_dir)}
        self.assertEqual(rows[draft_key], "draft")
        self.assertEqual(rows[prev_key], "preview")
        self.assertEqual(rows[exp_key], "export")

    def test_revise_lock_split_proofread_and_deliveries_audit(self):
        # Generate a fast preview first, then lock/unlock/split & apply proofread via HTTP
        status, _, prev = _http_json(
            self.server,
            "preview",
            method="POST",
            body={
                "content": "# 季度经营复盘\n\n## 核心结论\n第一条关键业务结论。\n第二条关键业务结论。",
                "theme": "swiss",
            },
        )
        self.assertEqual(status, 200)
        pid = prev["pages"][1]["id"]
        self.assertTrue(prev["pages"][1]["capabilities"]["split"])
        self.assertTrue(prev["pages"][1]["capabilities"]["proofread"])

        # Lock page 2 -> capabilities immediately flip
        status, _, locked = _http_json(
            self.server,
            "action",
            method="POST",
            body={"folder": prev["folder"], "page_id": pid, "action": "lock"},
        )
        self.assertEqual(status, 200)
        self.assertTrue(locked["deck"]["pages"][1]["locked"])

        # Proofread edit on unlocked deck works via HTTP apply-proofread
        status, _, proofed = _http_json(
            self.server,
            "apply-proofread",
            method="POST",
            body={
                "folder": prev["folder"],
                "page_id": pid,
                "patch": {
                    "project_id": prev["project_id"],
                    "changes": [{"page_id": pid, "field": "headline", "before": "核心结论", "after": "核心业务结论"}],
                },
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(proofed["deck"]["pages"][1]["headline"], "核心业务结论")

        # Full calibrated generate surfaces structured deliveries[] with real privacy_audit
        status, _, delivered = _http_json(
            self.server,
            "generate",
            method="POST",
            body={
                "content": "# 季度经营复盘\n\n## 核心结论\n第一条关键业务结论。\n第二条关键业务结论。",
                "theme": "swiss",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(delivered["stage"], "delivered")
        self.assertTrue(delivered["deliveries"])
        first_delivery = delivered["deliveries"][0]
        self.assertEqual(first_delivery["theme"], "swiss")
        self.assertEqual(first_delivery["pptx"], "slides.pptx")
        self.assertEqual(first_delivery["share_zip"], "share.zip")
        self.assertTrue(first_delivery["privacy_audit"]["ok"])
        self.assertTrue(first_delivery["privacy_audit"]["notes_removed"])
        self.assertTrue(first_delivery["privacy_audit"]["proof_removed"])


    def test_thumb_route_allowlist_and_security(self):
        import urllib.error, urllib.request
        # Valid cover, chart, table, hero, hero-chart return WebP with strict CSP
        for sub in ("thumb/ice-fog/cover", "thumb/ice-fog/chart", "thumb/ice-fog/table", "thumb/ice-fog/hero", "thumb/ice-fog/hero-chart"):
            req = urllib.request.Request(self.server.url + sub, method="GET")
            with urllib.request.urlopen(req, timeout=10) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.headers.get("Content-Type"), "image/webp")
                csp = resp.headers.get("Content-Security-Policy", "")
                self.assertIn("object-src 'none'", csp)
                self.assertIn("form-action 'none'", csp)
                data = resp.read()
                self.assertEqual(data[:4], b"RIFF")
                self.assertEqual(data[8:12], b"WEBP")

        # Invalid theme, invalid kind, and path traversal return 404
        for bad in (
            "thumb/unknown-theme/cover",
            "thumb/ice-fog/invalid",
            "thumb/..%2F..%2FSKILL.md/cover",
            "thumb/ice-fog/cover/extra",
            "thumb/swiss/hero",
        ):
            req = urllib.request.Request(self.server.url + bad, method="GET")
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req, timeout=10)
            self.assertEqual(ctx.exception.code, 404)

    def test_personal_template_replace_preserves_logo_and_fields(self):
        import base64
        import _personal as personal
        # Minimal valid 1x1 PNG
        png_1x1 = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
        )
        name = "测试徽标保留模板"
        spec = {
            "schema": personal.VERSION,
            "name": name,
            "theme": "swiss",
            "motion": "轻量",
            "density": "标准",
            "company": "原公司名",
            "logo_png": base64.b64encode(png_1x1).decode("ascii"),
        }
        personal.validate(spec)
        personal.write(spec, replace=True)

        # Overwrite via Studio save-template API changing only footer -> logo_png & theme & company must stay!
        status, _, reply = _http_json(
            self.server,
            "save-template",
            method="POST",
            body={
                "name": name,
                "theme": "swiss",
                "resolved_theme": "swiss",
                "motion": "轻量",
                "density": "标准",
                "brand": {"footer": "财务部 · 2026"},
                "replace": True,
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(reply["template"]["has_logo"])
        saved_after = personal.read_file(personal.location(name))
        self.assertEqual(saved_after["logo_png"], spec["logo_png"])
        self.assertEqual(saved_after["company"], "原公司名")
        self.assertEqual(saved_after["footer"], "财务部 · 2026")
        self.assertEqual(saved_after["theme"], "swiss")

    def test_offline_studio_embedded_19_theme_catalog(self):
        import re
        html = (ROOT / "assets" / "stage" / "studio.html").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"https?://[^\s\"'<>]+", html), [])
        m = re.search(
            r'<script\s+type="application/json"\s+id="builtin-theme-catalog">(.*?)</script>',
            html,
            re.S,
        )
        self.assertIsNotNone(m)
        cat = json.loads(m.group(1).replace("<\\/", "</"))
        themes = cat["themes"]
        self.assertEqual(len(themes), 19)
        self.assertEqual(set(themes.keys()), set(studio.NAMES.keys()))
        groups = {}
        for t in themes.values():
            groups[t["group"]] = groups.get(t["group"], 0) + 1
            self.assertEqual(len(t["ramp"]), 10)
            self.assertTrue(t["thumb_cover"].startswith("data:image/webp;base64,"))
        self.assertEqual(groups, {"视觉": 9, "商务": 6, "创意": 4})

    def test_docs_showcase_site_contracts_and_assets(self):
        import hashlib
        docs = ROOT / "docs"
        archive = docs / "otto-slide.zip"
        index_html = (docs / "index.html").read_text(encoding="utf-8")
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        self.assertIn(digest, index_html)
        self.assertIn(f"bytes={archive.stat().st_size},", index_html)
        for req_id in (
            "normal", "fast", "progress", "digest", "manual", "share",
            "msg", "cmd", "example", "pip", "mirror", "demo", "chart", "table",
        ):
            self.assertIn(f'id="{req_id}"', index_html)
        for key in studio.NAMES:
            self.assertTrue((docs / "showcase" / f"{key}.pptx").is_file(), f"Missing {key}.pptx")
            for kind in ("cover", "chart", "table"):
                self.assertTrue((docs / "showcase" / "themes" / f"{key}-{kind}.jpg").is_file(), f"Missing {key}-{kind}.jpg")
        for extra in ("edit-data.gif", "studio-welcome.jpg", "studio-input.jpg", "studio-preview.jpg"):
            self.assertTrue((docs / "showcase" / extra).is_file(), f"Missing {extra}")
        self.assertTrue((docs / "demo.pptx").is_file())

    def test_structured_project_preserves_original_images_and_clear_template(self):
        """Structured project.json preserves original_images; bind_project only clears embedded template on clear_template=True."""
        import _deck_project as dp
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            plan = studio.route("测试汇报", "# 标题\n## 第二页\n- 要点一", theme="ice-fog", motion="无", transition="无", density="标准", compare=False)
            plan["pages"], plan["scaffold"] = studio.paginate("测试汇报", "# 标题\n## 第二页\n- 要点一", plan, {})
            studio.identify(plan["pages"], {}, [])
            deck = dp.from_plan(plan, {}, brand={"name": "测试品牌"})
            deck["theme"]["template"] = {"schema": "otto-slide/template-1", "name": "自定义模板", "theme": "consult", "motion": "无", "density": "标准"}

            # 1. Without clear_template=True, embedded template survives bind_project
            bound_keep = studio.bind_project(
                {"content": "# 标题", "deck": json.loads(json.dumps(deck)), "theme": "ice-fog", "template_name": "", "clear_template": False},
                root,
            )
            self.assertIn("template", bound_keep["theme"])

            # 2. With clear_template=True, embedded template is cleanly cleared
            bound_clr = studio.bind_project(
                {"content": "# 标题", "deck": json.loads(json.dumps(deck)), "theme": "ice-fog", "template_name": "", "clear_template": True},
                root,
            )
            self.assertNotIn("template", bound_clr["theme"])

            # 3. Fast preview of structured project persists original_images in project.json
            fake_img = {"[图1]": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="}
            folder, _res = studio.generate(
                {
                    "content": "# 标题",
                    "deck": json.loads(json.dumps(deck)),
                    "theme": "ice-fog",
                    "original_outline": "# 标题\n## 第二页\n[图1]\n要点一",
                    "original_images": fake_img,
                },
                root,
                preview=True,
            )
            saved_proj = json.loads((folder / "project.json").read_text(encoding="utf-8"))
            self.assertEqual(saved_proj.get("original_images"), fake_img)
            self.assertIn("[图1]", saved_proj.get("original_outline", ""))

if __name__ == "__main__":
    unittest.main()
