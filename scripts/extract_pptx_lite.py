#!/usr/bin/env python3
"""Zero-dependency .pptx content & media extractor for otto-slide (Tier 0).

Pure Python 3.10+ standard library (zipfile + xml.etree.ElementTree + struct).
Extracts per-slide titles, body paragraphs, tables, speaker notes, slide dimensions,
and deduplicated embedded images (with pure-stdlib PNG/JPEG/GIF/WEBP dimension sniffing)
without requiring python-pptx or Pillow.

Usage:
  python scripts/extract_pptx_lite.py input.pptx [--out-dir assets/media/pptx-import] [--write-manifest] [--json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import posixpath
import struct
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
import _runtime_utils as ru

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}
R_ID_ATTR = f"{{{NS['r']}}}id"
R_EMBED_ATTR = f"{{{NS['r']}}}embed"
NOTES_REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide"


def sniff_image_dimensions(blob: bytes) -> list[int] | None:
    """Sniff [width, height] from PNG, GIF, WEBP, or JPEG headers using pure stdlib."""
    if len(blob) < 16:
        return None
    # PNG
    if blob[:8] == b"\x89PNG\r\n\x1a\n" and blob[12:16] == b"IHDR" and len(blob) >= 24:
        w, h = struct.unpack(">II", blob[16:24])
        return [int(w), int(h)] if w > 0 and h > 0 else None
    # GIF
    if blob[:6] in (b"GIF87a", b"GIF89a"):
        w, h = struct.unpack("<HH", blob[6:10])
        return [int(w), int(h)] if w > 0 and h > 0 else None
    # WEBP (VP8 / VP8L / VP8X)
    if blob[:4] == b"RIFF" and blob[8:12] == b"WEBP" and len(blob) >= 30:
        chunk = blob[12:16]
        if chunk == b"VP8X":
            w = 1 + int.from_bytes(blob[24:27], "little")
            h = 1 + int.from_bytes(blob[27:30], "little")
            return [w, h]
        if chunk == b"VP8 " and len(blob) >= 30 and blob[23:26] == b"\x9d\x01\x2a":
            w, h = struct.unpack("<HH", blob[26:30])
            return [w & 0x3FFF, h & 0x3FFF]
        if chunk == b"VP8L" and len(blob) >= 25 and blob[20] == 0x2F:
            bits = int.from_bytes(blob[21:25], "little")
            w = (bits & 0x3FFF) + 1
            h = ((bits >> 14) & 0x3FFF) + 1
            return [w, h]
    # JPEG
    if blob[:2] == b"\xff\xd8":
        i = 2
        n = len(blob)
        sof_markers = {
            0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
            0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF,
        }
        while i + 4 <= n:
            if blob[i] != 0xFF:
                i += 1
                continue
            while i < n and blob[i] == 0xFF:
                i += 1
            if i >= n:
                break
            marker = blob[i]
            i += 1
            if marker in (0xD8, 0xD9) or (0xD0 <= marker <= 0xD7):
                continue
            if i + 2 > n:
                break
            seg_len = struct.unpack(">H", blob[i : i + 2])[0]
            if seg_len < 2 or i + seg_len > n:
                break
            if marker in sof_markers and seg_len >= 7:
                h, w = struct.unpack(">HH", blob[i + 3 : i + 7])
                return [int(w), int(h)] if w > 0 and h > 0 else None
            i += seg_len
    return None


def _resolve_zip_rel(source_part: str, target: str) -> str:
    if target.startswith("/"):
        return target.lstrip("/")
    base_dir = posixpath.dirname(source_part)
    return posixpath.normpath(posixpath.join(base_dir, target))


def _load_rels(zf: zipfile.ZipFile, part_path: str) -> dict[str, tuple[str, str]]:
    """Return {rId: (resolved_target_path, rel_type)} for a package part."""
    base_dir = posixpath.dirname(part_path)
    base_name = posixpath.basename(part_path)
    rels_path = posixpath.normpath(posixpath.join(base_dir, "_rels", f"{base_name}.rels"))
    if rels_path not in zf.namelist():
        return {}
    root = ET.fromstring(zf.read(rels_path))
    out: dict[str, tuple[str, str]] = {}
    for rel in root.findall("rel:Relationship", NS):
        rid = rel.attrib.get("Id", "")
        target = rel.attrib.get("Target", "")
        rtype = rel.attrib.get("Type", "")
        if rid and target and rel.attrib.get("TargetMode", "") != "External":
            out[rid] = (_resolve_zip_rel(part_path, target), rtype)
    return out


def _extract_paragraphs(tx_body: ET.Element | None) -> list[str]:
    if tx_body is None:
        return []
    paras: list[str] = []
    for p_el in tx_body.findall("a:p", NS):
        runs: list[str] = []
        for node in p_el.iter():
            tag = node.tag
            if tag == f"{{{NS['a']}}}t" and node.text:
                runs.append(node.text)
            elif tag == f"{{{NS['a']}}}br":
                runs.append(" ")
        line = "".join(runs).strip()
        if line:
            paras.append(line)
    return paras


def _extract_bbox_pct(sp_pr: ET.Element | None, slide_w_emu: int, slide_h_emu: int) -> list[float] | None:
    if sp_pr is None or slide_w_emu <= 0 or slide_h_emu <= 0:
        return None
    xfrm = sp_pr.find("a:xfrm", NS)
    if xfrm is None:
        return None
    off = xfrm.find("a:off", NS)
    ext = xfrm.find("a:ext", NS)
    if off is None or ext is None:
        return None
    try:
        x = float(off.attrib.get("x", "0"))
        y = float(off.attrib.get("y", "0"))
        cx = float(ext.attrib.get("cx", "0"))
        cy = float(ext.attrib.get("cy", "0"))
        return [
            round(x / slide_w_emu * 100.0, 1),
            round(y / slide_h_emu * 100.0, 1),
            round(cx / slide_w_emu * 100.0, 1),
            round(cy / slide_h_emu * 100.0, 1),
        ]
    except ValueError:
        return None


def extract_pptx_package(
    pptx_path: Path,
    *,
    out_dir: Path | None = None,
    rel_prefix: str | None = None,
    write_manifest: bool = False,
) -> dict[str, Any]:
    """Extract ordered slides (title, texts, tables, speaker notes, images) using pure stdlib."""
    src = Path(pptx_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"PPTX file not found: {src}")

    if out_dir is not None:
        out_dir = Path(out_dir).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)
    prefix = (rel_prefix or (out_dir.as_posix() if out_dir is not None else "")).rstrip("/")

    seen_hashes: dict[str, dict[str, Any]] = {}
    unique_images: list[dict[str, Any]] = []
    slides_data: list[dict[str, Any]] = []
    warnings: list[str] = []
    total_image_refs = 0
    notes_count = 0

    with zipfile.ZipFile(src, "r") as zf:
        names = set(zf.namelist())
        if "ppt/presentation.xml" not in names:
            raise ValueError(f"Invalid PPTX archive (missing ppt/presentation.xml): {src}")

        pres_root = ET.fromstring(zf.read("ppt/presentation.xml"))
        pres_rels = _load_rels(zf, "ppt/presentation.xml")

        sld_sz = pres_root.find("p:sldSz", NS)
        slide_w_emu = int(sld_sz.attrib.get("cx", "0")) if sld_sz is not None else 0
        slide_h_emu = int(sld_sz.attrib.get("cy", "0")) if sld_sz is not None else 0

        slide_parts: list[str] = []
        sld_id_lst = pres_root.find("p:sldIdLst", NS)
        if sld_id_lst is not None:
            for sld_id in sld_id_lst.findall("p:sldId", NS):
                rid = sld_id.attrib.get(R_ID_ATTR, "")
                if rid in pres_rels:
                    part_target = pres_rels[rid][0]
                    if part_target in names:
                        slide_parts.append(part_target)

        if not slide_parts:
            slide_parts = sorted(
                n for n in names if n.startswith("ppt/slides/slide") and n.endswith(".xml")
            )

        for slide_idx, slide_part in enumerate(slide_parts, start=1):
            slide_root = ET.fromstring(zf.read(slide_part))
            slide_rels = _load_rels(zf, slide_part)

            title_text = ""
            texts: list[str] = []
            tables: list[list[list[str]]] = []
            images: list[dict[str, Any]] = []
            img_seq = 0

            def _walk_tree(container: ET.Element) -> None:
                nonlocal title_text, img_seq, total_image_refs
                for child in list(container):
                    tag = child.tag
                    if tag == f"{{{NS['p']}}}sp":
                        ph_el = child.find("p:nvSpPr/p:nvPr/p:ph", NS)
                        ph_type = (ph_el.attrib.get("type", "") if ph_el is not None else "").lower()
                        if ph_type in ("sldnum", "dt", "ftr", "hdr"):
                            continue
                        paras = _extract_paragraphs(child.find("p:txBody", NS))
                        if paras:
                            if ph_type in ("title", "ctrtitle") and not title_text:
                                title_text = " ".join(paras)
                            else:
                                texts.extend(paras)
                    elif tag == f"{{{NS['p']}}}grpSp":
                        _walk_tree(child)
                    elif tag == f"{{{NS['p']}}}graphicFrame":
                        for tbl in child.findall(".//a:tbl", NS):
                            rows_out: list[list[str]] = []
                            for tr in tbl.findall("a:tr", NS):
                                cells: list[str] = []
                                for tc in tr.findall("a:tc", NS):
                                    c_paras = _extract_paragraphs(tc.find("a:txBody", NS))
                                    cells.append(" ".join(c_paras).strip())
                                if any(cells):
                                    rows_out.append(cells)
                            if rows_out:
                                tables.append(rows_out)
                    elif tag == f"{{{NS['p']}}}pic" and out_dir is not None:
                        blip = child.find("p:blipFill/a:blip", NS)
                        rid = blip.attrib.get(R_EMBED_ATTR, "") if blip is not None else ""
                        if not rid or rid not in slide_rels:
                            continue
                        media_part = slide_rels[rid][0]
                        if media_part not in names:
                            warnings.append(f"Slide {slide_idx}: missing embedded media {media_part}")
                            continue
                        blob = zf.read(media_part)
                        if not blob:
                            continue
                        raw_ext = posixpath.splitext(media_part)[1].lower().lstrip(".") or "bin"
                        if raw_ext == "jpeg":
                            raw_ext = "jpg"
                        digest = hashlib.sha256(blob).hexdigest()
                        bbox_pct = _extract_bbox_pct(child.find("p:spPr", NS), slide_w_emu, slide_h_emu)

                        if digest in seen_hashes:
                            cached = seen_hashes[digest]
                            entry: dict[str, Any] = {
                                "path": cached["path"],
                                "ext": cached["ext"],
                                "bytes": cached["bytes"],
                                "sha256": digest[:12],
                                "reused": True,
                            }
                            if cached.get("size_px"):
                                entry["size_px"] = list(cached["size_px"])
                            if bbox_pct is not None:
                                entry["bbox_pct"] = bbox_pct
                            images.append(entry)
                            total_image_refs += 1
                        else:
                            img_seq += 1
                            size_px = sniff_image_dimensions(blob)
                            filename = f"slide{slide_idx:02d}_img{img_seq:02d}.{raw_ext}"
                            target_path = out_dir / filename
                            target_path.write_bytes(blob)
                            rel_path = f"{prefix}/{filename}" if prefix else filename
                            record: dict[str, Any] = {
                                "path": rel_path,
                                "ext": raw_ext,
                                "bytes": len(blob),
                                "sha256": digest[:12],
                                "first_slide": slide_idx,
                            }
                            if size_px:
                                record["size_px"] = size_px
                            seen_hashes[digest] = record
                            unique_images.append(record)

                            slide_entry = dict(record)
                            slide_entry.pop("first_slide", None)
                            slide_entry["reused"] = False
                            if bbox_pct is not None:
                                slide_entry["bbox_pct"] = bbox_pct
                            images.append(slide_entry)
                            total_image_refs += 1

            sp_tree = slide_root.find("p:cSld/p:spTree", NS)
            if sp_tree is not None:
                _walk_tree(sp_tree)

            if not title_text and texts:
                title_text = texts.pop(0)

            notes_text = ""
            for _rid, (target_part, rel_type) in slide_rels.items():
                if rel_type == NOTES_REL_TYPE and target_part in names:
                    notes_root = ET.fromstring(zf.read(target_part))
                    notes_chunks: list[str] = []
                    for n_sp in notes_root.findall(".//p:sp", NS):
                        ph_el = n_sp.find("p:nvSpPr/p:nvPr/p:ph", NS)
                        ph_type = (ph_el.attrib.get("type", "") if ph_el is not None else "").lower()
                        if ph_type in ("sldnum", "dt", "ftr", "hdr", "sldimg"):
                            continue
                        n_paras = _extract_paragraphs(n_sp.find("p:txBody", NS))
                        if n_paras:
                            notes_chunks.extend(n_paras)
                    notes_text = "\n".join(notes_chunks).strip()
                    if notes_text:
                        notes_count += 1
                    break

            slides_data.append(
                {
                    "slide_number": slide_idx,
                    "title": title_text,
                    "texts": texts,
                    "tables": tables,
                    "notes": notes_text,
                    "images": images,
                }
            )

    slide_w_in = round(slide_w_emu / 914400.0, 2) if slide_w_emu > 0 else None
    slide_h_in = round(slide_h_emu / 914400.0, 2) if slide_h_emu > 0 else None
    result: dict[str, Any] = {
        "ok": True,
        "source": str(src),
        "slide_count": len(slides_data),
        "slide_size_in": [slide_w_in, slide_h_in] if slide_w_in and slide_h_in else None,
        "notes_slides": notes_count,
        "image_refs": total_image_refs,
        "unique_images_count": len(unique_images),
        "unique_images": unique_images,
        "slides": slides_data,
        "warnings": warnings,
    }
    if write_manifest and out_dir is not None:
        manifest_path = out_dir / "extracted-slides.json"
        manifest_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        result["manifest"] = str(manifest_path)
    return result


def main(argv: list[str] | None = None) -> int:
    ru.configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Extract text, tables, notes, and media from a .pptx using stdlib.")
    parser.add_argument("pptx", type=Path, help="Input .pptx file")
    parser.add_argument("--out-dir", type=Path, default=None, help="Directory to extract deduplicated media images")
    parser.add_argument("--rel-prefix", type=str, default=None, help="Relative path prefix for reported media paths")
    parser.add_argument("--write-manifest", action="store_true", help="Write extracted-slides.json into --out-dir")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    try:
        res = extract_pptx_package(
            args.pptx,
            out_dir=args.out_dir,
            rel_prefix=args.rel_prefix,
            write_manifest=args.write_manifest,
        )
    except (FileNotFoundError, ValueError, zipfile.BadZipFile) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(
            f"Extracted {res['slide_count']} slide(s), {res['notes_slides']} note(s), "
            f"{res['unique_images_count']} unique image(s) from {res['source']}"
        )
        for sl in res["slides"]:
            print(f"  [Slide {sl['slide_number']:02d}] {sl['title'] or '(untitled)'} ({len(sl['texts'])} paras, {len(sl['tables'])} tables)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
