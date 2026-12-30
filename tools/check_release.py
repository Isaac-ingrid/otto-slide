"""Smoke-test the actual public download independently of the development runtime."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def public_files(names):
    for name in names:
        if any(token in name.lower() for token in
               ("assets/pilot/", "otto-pilot-site/", "package_pilot.py", ".exe", ".env", "dist/ottoslide", ".sqlite", "node_modules")):
            raise ValueError("Private file in public distribution: " + name)


def main():
    names = subprocess.check_output(["git", "ls-files", "--cached", "--others",
                                     "--exclude-standard", "-z"], cwd=ROOT)
    public_files(names.decode().split("\0"))
    archive = DOCS / "otto-slide.zip"
    index = (DOCS / "index.html").read_text("utf8")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    if digest not in index or f"bytes={archive.stat().st_size}," not in index:
        raise ValueError("Download checksum or size mismatch")
    with TemporaryDirectory() as tmp, ZipFile(archive) as z:
        paths = z.namelist()
        public_files(paths)
        if z.testzip() or len(paths) != len(set(paths)):
            raise ValueError("Bad archive")
        for name in paths:
            parts = name.split("/")
            if (len(parts)<2 or parts[0]!="otto-slide" or ":" in name or "\\" in name
                    or any(p in ("", ".", "..") for p in parts)
                    or parts[1] not in {"scripts", "assets", "references", "LICENSE", "README.md",
                                        "SKILL.md", "build-info.json", "THIRD_PARTY_LICENSES.txt"}):
                raise ValueError("Unexpected package member " + name)
        z.extractall(tmp)
        skill = Path(tmp) / "otto-slide"
        for tool, args in [("doctor", []), ("deck_project", ["validate", ROOT/"evals/fixtures/quarter-deck.json"])]:
            raw = subprocess.check_output([sys.executable, "-S", "-X", "utf8",
                                           skill/"scripts"/(tool+".py"), *args, "--json"], cwd=skill)
            report = json.loads(raw)
            if report.get("ok") is False or (tool=="deck_project" and report.get("pages")!=12):
                raise ValueError(f"{tool} smoke failed: {report}")
            print(tool, "OK")
        subprocess.check_call(
            [sys.executable, "-S", "-X", "utf8", "-c",
             "import sys; sys.path.insert(0, 'scripts'); import studio, _imports"],
            cwd=skill,
        )
        studio_src = (ROOT / "assets/stage/studio.html").read_bytes().replace(b"\r\n", b"\n")
        studio_pkg = (skill / "assets/stage/studio.html").read_bytes().replace(b"\r\n", b"\n")
        if studio_pkg != studio_src:
            raise ValueError("Packaged assets/stage/studio.html differs from workspace source")
        expected_thumbs = sorted(p.name for p in (ROOT / "assets/stage/theme-thumbs").glob("*.webp"))
        packaged_thumbs = sorted(p.name for p in (skill / "assets/stage/theme-thumbs").glob("*.webp"))
        if packaged_thumbs != expected_thumbs or len(packaged_thumbs) < 57:
            raise ValueError(f"Packaged theme-thumbs mismatch: {len(packaged_thumbs)} vs {len(expected_thumbs)}")
        print(f"studio + _imports + {len(packaged_thumbs)} theme-thumbs OK")
        print(len(paths), "files,", archive.stat().st_size, "bytes,", digest)


if __name__ == "__main__":
    main()
