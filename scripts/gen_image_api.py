#!/usr/bin/env python3
"""Host-neutral, zero-dependency optional image generation CLI for otto-slide Track B.

Pure Python 3.10+ standard library (urllib.request + json + base64 + mimetypes).
Uses standard environment variables (`GEMINI_API_KEY` / `GOOGLE_API_KEY` or
`OPENAI_API_KEY` / `OTTO_IMAGE_API_KEY`) without any proprietary platform lock-in.

Priority policy in otto-slide:
  1. Host agent's built-in image generation tool (when available).
  2. This optional CLI (`gen_image_api.py`) when the user configured standard API env vars.
  3. Clean fallback to Track A (SVG Editorial) or prompt-pack output if neither is available.

Usage:
  python scripts/gen_image_api.py status [--json]
  python scripts/gen_image_api.py generate --prompt "..." --ratio 16:9 --out assets/reference/s1.png [--ref brand.png] [--dry-run] [--json]
"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
import _runtime_utils as ru

RATIO_SIZES_GEMINI: dict[str, tuple[str, str]] = {
    "16:9": ("1536x864", "16:9"),
    "3:4": ("1104x1472", "3:4"),
    "9:16": ("864x1536", "9:16"),
    "1:1": ("1024x1024", "1:1"),
}

RATIO_SIZES_OPENAI: dict[str, str] = {
    "16:9": "1536x1024",
    "3:4": "1024x1536",
    "9:16": "1024x1536",
    "1:1": "1024x1024",
}


RATIO_CANVAS_ASPECT: dict[str, float] = {
    "16:9": 16.0 / 9.0,
    "3:4": 3.0 / 4.0,
    "9:16": 9.0 / 16.0,
    "1:1": 1.0,
}


def _describe_ratio_fit(size_str: str, aspect_str: str) -> tuple[bool, str | None]:
    m = re.fullmatch(r"(\d+)x(\d+)", size_str.strip().lower())
    target = RATIO_CANVAS_ASPECT.get(aspect_str)
    if not m or not target:
        return True, None
    w, h = int(m.group(1)), max(1, int(m.group(2)))
    exact = abs((w / float(h)) - target) / target <= 0.04
    if exact:
        return True, None
    return (
        False,
        f"Provider size {size_str} differs from {aspect_str} by >4%; pass '--fit crop' to "
        f"'python scripts/media_tools.py export-images --deck . --ratio {aspect_str} --fit crop' when packaging images, "
        f"or use Gemini ({RATIO_SIZES_GEMINI[aspect_str][0]}) / Track A HTML.",
    )


def detect_provider_config(explicit_provider: str | None = None) -> dict[str, Any]:
    """Detect active image API provider from environment variables without exposing secrets."""
    requested = (explicit_provider or os.environ.get("OTTO_IMAGE_PROVIDER") or "auto").strip().lower()
    gemini_key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    openai_key = (os.environ.get("OTTO_IMAGE_API_KEY") or os.environ.get("OPENAI_API_KEY") or "").strip()

    gemini_model = (os.environ.get("GEMINI_IMAGE_MODEL") or "gemini-2.5-flash-image").strip()
    gemini_base = (os.environ.get("GEMINI_BASE_URL") or "https://generativelanguage.googleapis.com/v1beta").strip().rstrip("/")

    openai_model = (os.environ.get("OTTO_IMAGE_MODEL") or os.environ.get("OPENAI_IMAGE_MODEL") or "gpt-image-1").strip()
    openai_base = (
        os.environ.get("OTTO_IMAGE_BASE_URL")
        or os.environ.get("OPENAI_BASE_URL")
        or "https://api.openai.com/v1"
    ).strip().rstrip("/")

    active: str | None = None
    if requested == "gemini":
        active = "gemini" if gemini_key else None
    elif requested == "openai":
        active = "openai" if openai_key else None
    else:
        if gemini_key:
            active = "gemini"
        elif openai_key:
            active = "openai"

    return {
        "configured": active is not None,
        "provider": active,
        "requested_provider": requested,
        "gemini": {
            "key_present": bool(gemini_key),
            "model": gemini_model,
            "base_url": gemini_base,
            "ratio_sizes": {k: v[0] for k, v in RATIO_SIZES_GEMINI.items()},
            "exact_export_ratios": ["16:9", "3:4", "9:16", "1:1"],
        },
        "openai": {
            "key_present": bool(openai_key),
            "model": openai_model,
            "base_url": openai_base,
            "ratio_sizes": dict(RATIO_SIZES_OPENAI),
            "exact_export_ratios": ["1:1"],
            "crop_required_ratios": ["16:9", "3:4", "9:16"],
            "packaging_note": "OpenAI gpt-image-1 emits fixed 3:2 (1536x1024) / 2:3 (1024x1536) / 1:1 (1024x1024); keep safe margins and run 'media_tools.py export-images --fit crop' for 16:9, 3:4, or 9:16 image packs.",
        },
        "_secret_key": gemini_key if active == "gemini" else (openai_key if active == "openai" else ""),
    }


def resolve_size_and_ratio(ratio: str | None, size: str | None, provider: str) -> tuple[str, str]:
    """Return (size_str, aspect_ratio_str) normalized for the target provider."""
    norm_ratio = (ratio or "16:9").strip().replace("×", "x").replace("/", ":")
    if norm_ratio not in RATIO_SIZES_GEMINI:
        if re.fullmatch(r"\d+x\d+", norm_ratio.lower()):
            size = norm_ratio.lower()
            norm_ratio = "16:9"
        else:
            raise ValueError(f"Unsupported ratio {ratio!r} (expected 16:9, 3:4, 9:16, or 1:1)")

    if size:
        cleaned_size = size.strip().lower().replace("×", "x")
        if not re.fullmatch(r"\d+x\d+", cleaned_size):
            raise ValueError(f"Invalid --size {size!r} (expected WxH, e.g. 1536x864)")
        return cleaned_size, norm_ratio

    if provider == "openai":
        return RATIO_SIZES_OPENAI[norm_ratio], norm_ratio
    return RATIO_SIZES_GEMINI[norm_ratio]


def _guess_mime(path: Path) -> str:
    mime, _ = mimetypes.guess_type(str(path))
    if mime and mime.startswith("image/"):
        return mime
    ext = path.suffix.lower().lstrip(".")
    if ext in ("webp", "png", "gif"):
        return f"image/{ext}"
    return "image/jpeg"


def build_request_plan(
    *,
    prompt: str,
    ratio: str | None = "16:9",
    size: str | None = None,
    refs: list[Path] | None = None,
    background: str = "auto",
    provider: str | None = None,
    allow_unconfigured_dry_run: bool = False,
) -> dict[str, Any]:
    """Construct provider endpoint, redacted metadata, and JSON/multipart payload."""
    if not prompt or not prompt.strip():
        raise ValueError("prompt must be non-empty")

    cfg = detect_provider_config(provider)
    eff_provider = cfg["provider"]
    if eff_provider is None:
        if allow_unconfigured_dry_run:
            eff_provider = provider if provider in ("gemini", "openai") else "gemini"
        else:
            raise RuntimeError(
                "No image API key found in environment (set GEMINI_API_KEY / GOOGLE_API_KEY or OPENAI_API_KEY / OTTO_IMAGE_API_KEY)."
            )

    ref_paths = [Path(p).resolve() for p in (refs or [])]
    for rp in ref_paths:
        if not rp.is_file():
            raise FileNotFoundError(f"Reference image not found: {rp}")

    size_str, aspect_str = resolve_size_and_ratio(ratio, size, eff_provider)
    exact_fit, pkg_hint = _describe_ratio_fit(size_str, aspect_str)
    bg_mode = (background or "auto").strip().lower()
    if bg_mode not in ("auto", "transparent", "opaque"):
        raise ValueError(f"Invalid --background {background!r} (expected auto, transparent, or opaque)")

    final_prompt = prompt.strip()
    if bg_mode == "transparent" and eff_provider == "gemini" and "transparent" not in final_prompt.lower():
        final_prompt += "\nIsolated foreground subject on a clean transparent/uniform background, zero text."

    if eff_provider == "gemini":
        model = cfg["gemini"]["model"]
        base_url = cfg["gemini"]["base_url"]
        url = f"{base_url}/models/{urllib.parse.quote(model, safe='')}:generateContent"
        parts: list[dict[str, Any]] = []
        for rp in ref_paths:
            b64 = base64.b64encode(rp.read_bytes()).decode("ascii")
            parts.append({"inlineData": {"mimeType": _guess_mime(rp), "data": b64}})
        parts.append({"text": final_prompt})
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": parts}],
            "generationConfig": {
                "responseModalities": ["IMAGE", "TEXT"],
            },
        }
        return {
            "provider": "gemini",
            "model": model,
            "endpoint": url,
            "size": size_str,
            "aspect_ratio": aspect_str,
            "exact_ratio_match": exact_fit,
            "packaging_hint": pkg_hint,
            "background": bg_mode,
            "ref_count": len(ref_paths),
            "refs": [str(p) for p in ref_paths],
            "payload": payload,
            "_secret_key": cfg["_secret_key"],
        }

    model = cfg["openai"]["model"]
    base_url = cfg["openai"]["base_url"]
    is_edit = len(ref_paths) > 0
    endpoint = f"{base_url}/images/edits" if is_edit else f"{base_url}/images/generations"
    body: dict[str, Any] = {
        "model": model,
        "prompt": final_prompt,
        "size": size_str,
        "n": 1,
    }
    if bg_mode in ("transparent", "opaque"):
        body["background"] = bg_mode
    return {
        "provider": "openai",
        "model": model,
        "endpoint": endpoint,
        "is_multipart_edit": is_edit,
        "size": size_str,
        "aspect_ratio": aspect_str,
        "exact_ratio_match": exact_fit,
        "packaging_hint": pkg_hint,
        "background": bg_mode,
        "ref_count": len(ref_paths),
        "refs": [str(p) for p in ref_paths],
        "payload": body,
        "_secret_key": cfg["_secret_key"],
    }


def _encode_multipart(fields: dict[str, str], files: list[tuple[str, Path]]) -> tuple[bytes, str]:
    boundary = "----OttoSlideImageBoundary7e9a3c2d"
    chunks: list[bytes] = []
    for k, v in fields.items():
        chunks.append(f"--{boundary}\r\n".encode("utf-8"))
        chunks.append(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode("utf-8"))
        chunks.append(f"{v}\r\n".encode("utf-8"))
    for field_name, file_path in files:
        mime = _guess_mime(file_path)
        chunks.append(f"--{boundary}\r\n".encode("utf-8"))
        chunks.append(
            f'Content-Disposition: form-data; name="{field_name}"; filename="{file_path.name}"\r\n'.encode("utf-8")
        )
        chunks.append(f"Content-Type: {mime}\r\n\r\n".encode("utf-8"))
        chunks.append(file_path.read_bytes())
        chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def execute_generation(plan: dict[str, Any], out_path: Path, timeout_sec: int = 120) -> dict[str, Any]:
    """Execute HTTP request for the prepared plan and write decoded image bytes to out_path."""
    secret = str(plan.get("_secret_key") or "").strip()
    if not secret:
        raise RuntimeError("Missing API key for live execution.")

    provider = plan["provider"]
    if provider == "gemini":
        body_bytes = json.dumps(plan["payload"]).encode("utf-8")
        req = urllib.request.Request(
            plan["endpoint"],
            data=body_bytes,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": secret,
            },
        )
    else:
        if plan.get("is_multipart_edit"):
            str_fields = {k: str(v) for k, v in plan["payload"].items()}
            ref_files = [("image[]" if len(plan["refs"]) > 1 else "image", Path(p)) for p in plan["refs"]]
            body_bytes, ctype = _encode_multipart(str_fields, ref_files)
            req = urllib.request.Request(
                plan["endpoint"],
                data=body_bytes,
                method="POST",
                headers={"Content-Type": ctype, "Authorization": f"Bearer {secret}"},
            )
        else:
            body_bytes = json.dumps(plan["payload"]).encode("utf-8")
            req = urllib.request.Request(
                plan["endpoint"],
                data=body_bytes,
                method="POST",
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {secret}"},
            )

    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            resp_data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"{provider} HTTP {exc.code}: {err_body}") from exc

    img_bytes: bytes | None = None
    if provider == "gemini":
        for cand in resp_data.get("candidates") or []:
            for part in (cand.get("content") or {}).get("parts") or []:
                inline = part.get("inlineData") or part.get("inline_data")
                if isinstance(inline, dict) and inline.get("data"):
                    img_bytes = base64.b64decode(inline["data"])
                    break
            if img_bytes:
                break
    else:
        items = resp_data.get("data") or []
        if items and isinstance(items[0], dict):
            if items[0].get("b64_json"):
                img_bytes = base64.b64decode(items[0]["b64_json"])
            elif items[0].get("url"):
                with urllib.request.urlopen(items[0]["url"], timeout=timeout_sec) as dl:
                    img_bytes = dl.read()

    if not img_bytes:
        raise RuntimeError(f"{provider} response did not contain an image payload.")

    out_abs = Path(out_path).resolve()
    out_abs.parent.mkdir(parents=True, exist_ok=True)
    out_abs.write_bytes(img_bytes)
    return {
        "ok": True,
        "provider": provider,
        "model": plan["model"],
        "out": str(out_abs),
        "bytes": len(img_bytes),
        "size": plan["size"],
        "aspect_ratio": plan["aspect_ratio"],
        "exact_ratio_match": plan.get("exact_ratio_match", True),
        "packaging_hint": plan.get("packaging_hint"),
        "ref_count": plan["ref_count"],
    }


def main(argv: list[str] | None = None) -> int:
    ru.configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Optional stdlib image generator for otto-slide Track B.")
    sub = parser.add_subparsers(dest="cmd")

    p_status = sub.add_parser("status", help="Check configured image API environment variables")
    p_status.add_argument("--provider", choices=["auto", "gemini", "openai"], default="auto")
    p_status.add_argument("--json", action="store_true")

    p_gen = sub.add_parser("generate", help="Generate a slide design draft or transparent asset")
    p_gen.add_argument("--prompt", type=str, default=None, help="Prompt string")
    p_gen.add_argument("--prompt-file", type=Path, default=None, help="UTF-8 prompt text file")
    p_gen.add_argument("--ratio", type=str, default="16:9", help="16:9 (default), 3:4, 9:16, or 1:1")
    p_gen.add_argument("--size", type=str, default=None, help="Explicit WxH pixel override")
    p_gen.add_argument("--ref", action="append", type=Path, default=[], help="Reference image path (repeatable)")
    p_gen.add_argument("--background", choices=["auto", "transparent", "opaque"], default="auto")
    p_gen.add_argument("--provider", choices=["auto", "gemini", "openai"], default="auto")
    p_gen.add_argument("--out", type=Path, required=True, help="Output image path")
    p_gen.add_argument("--timeout", type=int, default=120)
    p_gen.add_argument("--dry-run", action="store_true", help="Validate and emit redacted plan without HTTP calls")
    p_gen.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    if not args.cmd or args.cmd == "status":
        prov = getattr(args, "provider", "auto")
        cfg = detect_provider_config(prov)
        cfg.pop("_secret_key", None)
        if getattr(args, "json", False):
            print(json.dumps(cfg, ensure_ascii=False, indent=2))
        else:
            print(f"gen_image_api: configured={cfg['configured']} active_provider={cfg['provider'] or 'none'}")
        return 0 if cfg["configured"] else 3

    prompt_text = args.prompt or ""
    if args.prompt_file:
        if not args.prompt_file.is_file():
            print(f"Error: prompt file not found: {args.prompt_file}", file=sys.stderr)
            return 2
        prompt_text = args.prompt_file.read_text(encoding="utf-8")

    try:
        plan = build_request_plan(
            prompt=prompt_text,
            ratio=args.ratio,
            size=args.size,
            refs=args.ref,
            background=args.background,
            provider=None if args.provider == "auto" else args.provider,
            allow_unconfigured_dry_run=args.dry_run,
        )
        if args.dry_run:
            public_plan = {k: v for k, v in plan.items() if k not in ("_secret_key", "payload")}
            public_plan["dry_run"] = True
            public_plan["out"] = str(args.out.resolve())
            public_plan["prompt_chars"] = len(prompt_text.strip())
            if args.json:
                print(json.dumps(public_plan, ensure_ascii=False, indent=2))
            else:
                print(f"dry-run OK: provider={public_plan['provider']} size={public_plan['size']} refs={public_plan['ref_count']}")
            return 0

        res = execute_generation(plan, args.out, timeout_sec=args.timeout)
    except (ValueError, FileNotFoundError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 3

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"Generated {res['out']} ({res['bytes']} bytes) via {res['provider']}:{res['model']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
