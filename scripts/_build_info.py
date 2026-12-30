"""Reproducible identity of the local Skill or an in-memory release snapshot."""
import hashlib
import json
from pathlib import Path
import re
import subprocess

SKILL_DIR = Path(__file__).resolve().parents[1]
PROTOCOL_VERSION = "1.0"


def snapshot_info(contents):
    files = {}
    runtime = hashlib.sha256()
    for name, data in sorted(contents.items()):
        data = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        files[name] = hashlib.sha256(data).hexdigest()
        runtime.update(name.encode() + b"\0" + data + b"\0")
    skill = contents["SKILL.md"].decode("utf-8-sig")
    version = re.search(r"""(?m)^\s*version:\s*['"]?([\w.+-]+)""", skill)
    return dict(version=version[1] if version else None, protocol_version=PROTOCOL_VERSION,
                runtime_digest=runtime.hexdigest(), script_count=len(files)-1, files=files)


def _snapshot(root):
    root = Path(root)
    paths = [root / "SKILL.md", *(root / "scripts").glob("*.py")]
    return snapshot_info({p.relative_to(root).as_posix(): p.read_bytes() for p in paths})


def runtime_manifest(root=SKILL_DIR):
    return _snapshot(root)["files"]


def runtime_digest(root=SKILL_DIR):
    return _snapshot(root)["runtime_digest"]


def build_info(root=SKILL_DIR, *, include_files=False):
    root = Path(root).resolve()
    info = _snapshot(root)
    if not include_files:
        del info["files"]
    repo = (root / ".git").exists()
    try:
        metadata = json.loads((root / "build-info.json").read_text("utf-8-sig"))
        if not isinstance(metadata, dict):
            metadata = {}
    except (OSError, ValueError):
        metadata = {}
    commit = metadata.get("source_commit")
    if repo and not commit:
        try:
            commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root,
                                             stderr=subprocess.DEVNULL, timeout=3, text=True).strip()
        except (OSError, subprocess.SubprocessError):
            pass
    return dict(info, skill_dir=str(root), source_commit=commit,
                edition=metadata.get("edition") or ("public-repo" if repo else "installed-copy"))
