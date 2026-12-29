"""Public release identity and edition boundaries."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tools")]
import _build_info as info
import build_lite
import doctor


def fixture(root):
    (root / "scripts").mkdir(parents=True)
    (root / "SKILL.md").write_bytes(b'  version: "0.7.0"\n')
    (root / "scripts/a.py").write_bytes(b"pass\r\n")
    return root


class PublicRelease(unittest.TestCase):
    def test_identity(self):
        with TemporaryDirectory() as tmp:
            root = fixture(Path(tmp))
            before = info.runtime_digest(root)
            self.assertEqual(info.build_info(root)["edition"], "installed-copy")
            (root / "scripts/a.py").write_bytes(b"pass\n")
            (root / "build-info.json").write_text('{"edition":"public-lite","source_commit":"abc"}')
            self.assertEqual(info.build_info(root)["source_commit"], "abc")
            self.assertEqual(before, info.runtime_digest(root))
            (root / "scripts/a.py").rename(root / "scripts/b.py")
            self.assertNotEqual(before, info.runtime_digest(root))

    def test_alignment(self):
        with TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)):
            current = fixture(Path(tmp) / ".agents/skills/otto-slide")
            other = fixture(Path(tmp) / ".claude/skills/otto-slide")
            (current / "scripts/b.py").write_bytes(b"")
            (other / "scripts/a.py").write_bytes(b"changed")
            with patch.object(doctor, "_SCRIPTS_DIR", current / "scripts"):
                result = doctor._version_alignment()
            self.assertTrue(result["installed"][".agents/skills/otto-slide"]["same_target"])
            copy = result["installed"][".claude/skills/otto-slide"]
            self.assertEqual(copy["differing_scripts"], ["scripts/a.py"])
            self.assertEqual(copy["missing_scripts"], ["scripts/b.py"])
            self.assertEqual(len(result["warnings"]), 1)
            self.assertIn("版本相同", result["warnings"][0])

    def test_public_imports(self):
        with patch.object(doctor, "_probe_pkg", return_value={"installed": True}):
            report = doctor.collect_environment_report()
        self.assertEqual(report["build"]["version"], "0.7.0")
        for kind in ("docx", "xlsx", "pdf"):
            cap = report["capabilities"]["import_" + kind]
            self.assertTrue(cap["packages_installed"])
            self.assertTrue(cap["available_in_edition"])
            self.assertTrue(cap["ready"])
        with patch.object(doctor, "_probe_pkg", return_value={"installed": False}):
            missing_report = doctor.collect_environment_report()
        for kind in ("docx", "xlsx", "pdf"):
            cap = missing_report["capabilities"]["import_" + kind]
            self.assertTrue(cap["available_in_edition"])
            self.assertFalse(cap["ready"])
            self.assertTrue(cap["missing"])
        with TemporaryDirectory() as tmp:
            fake = fixture(Path(tmp))
            with patch.object(doctor, "_SCRIPTS_DIR", fake / "scripts"),                  patch.object(doctor, "_probe_pkg", return_value={"installed": True}):
                stripped = doctor.collect_environment_report()
            for kind in ("docx", "xlsx", "pdf"):
                cap = stripped["capabilities"]["import_" + kind]
                self.assertFalse(cap["available_in_edition"])
                self.assertFalse(cap["ready"])
                self.assertEqual(cap["reason"], "not_in_public_edition")

    def test_release_snapshot(self):
        with TemporaryDirectory() as tmp, patch.object(build_lite, "encode", side_effect=lambda p, d: d):
            path = Path(tmp) / "release.zip"
            build_lite.build("HEAD", path)
            with zipfile.ZipFile(path) as archive:
                archive.extractall(tmp)
            root = Path(tmp) / "otto-slide"
            metadata = json.loads((root / "build-info.json").read_bytes())
            actual = info.build_info(root, include_files=True)
            del actual["skill_dir"]
            self.assertEqual(metadata, actual)
            self.assertEqual(metadata["edition"], "public-lite")

    def test_public_references(self):
        for path in [ROOT / "SKILL.md", ROOT / "evals/evals.json", *(ROOT / "references").glob("*.md"),
                     *(ROOT / "assets/stage").glob("*.tmpl")]:
            text = path.read_text("utf8").lower()
            for forbidden in ("otto-pilot-site", "package_pilot", "assets/pilot"):
                self.assertNotIn(forbidden, text, str(path))
