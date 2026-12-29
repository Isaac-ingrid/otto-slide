#!/usr/bin/env python3
"""Zero-dependency .pptx content & media extractor for otto-slide (Tier 0)."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import posixpath
import re
import struct
import sys
from typing import Any
import xml.etree.ElementTree as ET
import zipfile

_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))
from _pptx_parts import (
    DEFAULT_MAX_MEDIA_PART_BYTES,
    DEFAULT_MAX_MEDIA_PARTS,
    DEFAULT_MAX_TOTAL_BYTES,
    DEFAULT_MAX_XML_PART_BYTES,
    BoundedOpcReader,
)
import _runtime_utils as ru

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "p159": "http://schemas.microsoft.com/office/powerpoint/2015/09/main",
}
R_ID_ATTR, R_EMBED_ATTR = f"{{{NS['r']}}}id", f"{{{NS['r']}}}embed"
NOTES_REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide"
IMAGE_REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"
SLIDE_REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"
_BoundedOpcReader = BoundedOpcReader


def sniff_image_dimensions(blob: bytes) -> list[int] | None:
    """Sniff [width, height] from PNG, GIF, WEBP, or JPEG headers using pure stdlib."""
    if len(blob) < 16:
        return None
    if blob[:8] == b"\x89PNG\r\n\x1a\n" and blob[12:16] == b"IHDR" and len(blob) >= 24:
        w, h = struct.unpack(">II", blob[16:24])
        return [int(w), int(h)] if w > 0 and h > 0 else None
    if blob[:6] in (b"GIF87a", b"GIF89a"):
        w, h = struct.unpack("<HH", blob[6:10])
        return [int(w), int(h)] if w > 0 and h > 0 else None
    if blob[:4] == b"RIFF" and blob[8:12] == b"WEBP" and len(blob) >= 30:
        chunk = blob[12:16]
        if chunk == b"VP8X":
            return [1 + int.from_bytes(blob[24:27], "little"), 1 + int.from_bytes(blob[27:30], "little")]
        if chunk == b"VP8 " and blob[23:26] == b"\x9d\x01\x2a":
            w, h = struct.unpack("<HH", blob[26:30])
            return [w & 0x3FFF, h & 0x3FFF]
        if chunk == b"VP8L" and blob[20] == 0x2F:
            bits = int.from_bytes(blob[21:25], "little")
            return [(bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1]
    if blob[:2] == b"\xff\xd8":
        i, n = 2, len(blob)
        sof = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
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
            if marker in sof and seg_len >= 7:
                h, w = struct.unpack(">HH", blob[i + 3 : i + 7])
                return [int(w), int(h)] if w > 0 and h > 0 else None
            i += seg_len
    return None


def _resolve_zip_rel(source_part: str, target: str) -> str | None:
    raw = (target or "").strip().replace("\\", "/")
    if not raw or "://" in raw:
        return None
    if raw.startswith("/"):
        norm = posixpath.normpath(raw.lstrip("/"))
    else:
        base_dir = posixpath.dirname(source_part)
        norm = posixpath.normpath(posixpath.join(base_dir, raw))
    if norm in ("", ".") or norm == ".." or norm.startswith("../"):
        return None
    return norm


def _load_rels(opc: _BoundedOpcReader, part_path: str) -> dict[str, tuple[str, str]]:
    """Return {rId: (resolved_target_path, rel_type)} for a package part."""
    base_dir = posixpath.dirname(part_path)
    base_name = posixpath.basename(part_path)
    rels_path = posixpath.normpath(posixpath.join(base_dir, "_rels", f"{base_name}.rels"))
    if rels_path not in opc.names:
        return {}
    root = opc.read_xml(rels_path)
    out: dict[str, tuple[str, str]] = {}
    for rel in root.findall("rel:Relationship", NS):
        rid = rel.attrib.get("Id", "")
        target = rel.attrib.get("Target", "")
        rtype = rel.attrib.get("Type", "")
        if rid and target and rel.attrib.get("TargetMode", "") != "External":
            resolved = _resolve_zip_rel(part_path, target)
            if resolved is not None:
                out[rid] = (resolved, rtype)
    return out


def _extract_bg_fill(slide_root: ET.Element) -> dict[str, str | None]:
    bg_el = slide_root.find("p:cSld/p:bg", NS)
    if bg_el is None:
        return {"kind": "inherited", "srgb_hex": None}
    if bg_el.find("p:bgRef", NS) is not None:
        return {"kind": "bg_ref", "srgb_hex": None}
    bg_pr = bg_el.find("p:bgPr", NS)
    if bg_pr is None:
        return {"kind": "other", "srgb_hex": None}
    if bg_pr.find("a:blipFill", NS) is not None:
        return {"kind": "blip", "srgb_hex": None}
    if (sf := bg_pr.find("a:solidFill", NS)) is not None:
        srgb = sf.find("a:srgbClr", NS)
        val = (srgb.attrib.get("val") or "").strip().upper() if srgb is not None else ""
        if srgb is not None and len(list(srgb)) == 0 and len(val) == 6 and all(c in "0123456789ABCDEF" for c in val):
            return {"kind": "solid", "srgb_hex": val}
        return {"kind": "solid_unresolved", "srgb_hex": None}
    for tag, kind in (("a:gradFill", "grad"), ("a:pattFill", "patt"), ("a:noFill", "no_fill")):
        if bg_pr.find(tag, NS) is not None:
            return {"kind": kind, "srgb_hex": None}
    return {"kind": "other", "srgb_hex": None}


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


def _extract_bbox_pct(
    sp_pr: ET.Element | None,
    slide_w_emu: int,
    slide_h_emu: int,
    group_chain: list[tuple[float, float, float, float, float, float, float, float]] | None = None,
) -> list[float] | None:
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
        for gx, gy, gw, gh, chx, chy, chw, chh in reversed(group_chain or []):
            sx = (gw / chw) if chw > 0 else 1.0
            sy = (gh / chh) if chh > 0 else 1.0
            x = gx + (x - chx) * sx
            y = gy + (y - chy) * sy
            cx *= sx
            cy *= sy
        return [
            round(x / slide_w_emu * 100.0, 1),
            round(y / slide_h_emu * 100.0, 1),
            round(cx / slide_w_emu * 100.0, 1),
            round(cy / slide_h_emu * 100.0, 1),
        ]
    except ValueError:
        return None


def _chart_labels(chart: ET.Element):
    """Yield raw labels and numeric display codes. Categories stay literal strings."""
    for plot in chart.findall(".//{*}plotArea/*"):
        cats_emitted = False
        for series in plot.findall("./{*}ser"):
            if not cats_emitted:
                cat_pts = [point.text for point in series.findall("./{*}cat//{*}pt/{*}v") if point.text]
                if cat_pts:
                    cats_emitted = True
                    for txt in cat_pts:
                        yield txt, None
            labels = [node for owner in (series, plot)
                      if (node := owner.find("./{*}dLbls")) is not None]
            overrides = {}
            for node in reversed(labels):
                for label in node.findall("./{*}dLbl"):
                    idx = label.find("./{*}idx")
                    if idx is not None:
                        overrides[idx.get("val")] = label
            cache_code = series.findtext("./{*}val//{*}formatCode", "General")
            for point in series.findall("./{*}val//{*}pt"):
                raw = point.findtext("./{*}v")
                override = overrides.get(point.get("idx"))
                if override is not None:
                    deleted = override.find("./{*}delete")
                    if deleted is not None and deleted.get("val", "1") in ("1", "true"):
                        continue
                settings = ([override] if override is not None else []) + labels
                show = next((v for node in settings if (v := node.find("./{*}showVal")) is not None), None)
                if not raw or show is None or show.get("val", "1") not in ("1", "true"):
                    continue
                code = cache_code
                for node in settings:
                    fmt = node.find("./{*}numFmt")
                    if fmt is None:
                        continue
                    fc = fmt.get("formatCode")
                    if not fc:
                        continue
                    if fmt.get("sourceLinked") in ("1", "true") and fc == "General":
                        continue
                    code = fc
                    break
                yield raw, code


def _chart_rows(chart):
    """Recover category/value caches with original point indices, including gaps."""
    from decimal import Decimal,InvalidOperation
    for plot in chart.findall(".//{*}plotArea/*"):
        columns=[]
        header=["分类"]
        for ser in plot.findall("./{*}ser"):
            def points(key):
                return {int(pt.get("idx")):pt.findtext("./{*}v","") for pt in ser.findall("./{*}"+key+"//{*}pt")
                        if pt.get("idx","").isdigit() and len(pt.get("idx"))<9}
            cats,vals=points("cat"),points("val")
            if not vals or not cats or len(columns)>22:
                continue
            if not columns:
                columns.append(cats)
            if cats!=columns[0]:
                continue
            code=ser.findtext("./{*}val//{*}formatCode","")
            if "%" in code:
                for i,v in list(vals.items()):
                    try:
                        vals[i]=format(Decimal(v)*100,"f")+"%"
                    except InvalidOperation:
                        pass
            header.append(ser.findtext("./{*}tx//{*}pt/{*}v") or ser.findtext("./{*}tx/{*}v") or f"系列{len(columns)}")
            columns.append(vals)
        if columns:
            yield [header,*[[col.get(i,"—") for col in columns] for i in sorted(columns[0])]]


def extract_pptx_package(
    pptx_path: Path,
    *,
    out_dir: Path | None = None,
    rel_prefix: str | None = None,
    write_manifest: bool = False,
    max_xml_part_bytes: int = DEFAULT_MAX_XML_PART_BYTES,
    max_media_part_bytes: int = DEFAULT_MAX_MEDIA_PART_BYTES,
    max_total_bytes: int = DEFAULT_MAX_TOTAL_BYTES,
    max_media_parts: int = DEFAULT_MAX_MEDIA_PARTS,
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
    media_part_cache: dict[str, tuple[str, int, str, list[int] | None]] = {}
    unique_images: list[dict[str, Any]] = []
    slides_data: list[dict[str, Any]] = []
    broken_images: list[dict[str, Any]] = []
    warnings: list[str] = []
    total_image_refs = 0
    notes_count = 0

    with zipfile.ZipFile(src, "r") as zf:
        opc = _BoundedOpcReader(
            zf,
            max_xml_part_bytes=max_xml_part_bytes,
            max_media_part_bytes=max_media_part_bytes,
            max_total_bytes=max_total_bytes,
            max_media_parts=max_media_parts,
        )
        names = opc.names
        macros=any(n.lower().endswith("vbaproject.bin") for n in names)
        master_animation=any(opc.read_xml(n).find(".//p:timing",NS) is not None for n in names if re.fullmatch(r"ppt/slideMasters/slideMaster\d+\.xml",n))
        if "ppt/presentation.xml" not in names:
            raise ValueError(f"Invalid PPTX archive (missing ppt/presentation.xml): {src}")

        pres_root = opc.read_xml("ppt/presentation.xml")
        pres_rels = _load_rels(opc, "ppt/presentation.xml")

        sld_sz = pres_root.find("p:sldSz", NS)
        slide_w_emu = int(sld_sz.attrib.get("cx", "0")) if sld_sz is not None else 0
        slide_h_emu = int(sld_sz.attrib.get("cy", "0")) if sld_sz is not None else 0

        slide_parts: list[str] = []
        sld_id_lst = pres_root.find("p:sldIdLst", NS)
        if sld_id_lst is not None:
            for sld_id in sld_id_lst.findall("p:sldId", NS):
                rid = sld_id.attrib.get(R_ID_ATTR, "")
                if rid in pres_rels:
                    part_target, rel_type = pres_rels[rid]
                    if (not rel_type or rel_type == SLIDE_REL_TYPE) and part_target in names:
                        slide_parts.append(part_target)

        if not slide_parts:
            slide_parts = sorted(
                n for n in names if n.startswith("ppt/slides/slide") and n.endswith(".xml")
            )

        for slide_idx, slide_part in enumerate(slide_parts, start=1):
            slide_root = opc.read_xml(slide_part)
            slide_rels = _load_rels(opc, slide_part)

            title_text = ""
            texts: list[str] = []
            tables: list[list[list[str]]] = []
            images: list[dict[str, Any]] = []
            bg_image_rec: dict[str, Any] | None = None
            img_seq = 0

            def _inspect_media_rid(rid: str, *, role: str, bbox_pct: list[float] | None = None) -> dict[str, Any] | None:
                nonlocal img_seq, total_image_refs
                if not rid or rid not in slide_rels:
                    msg = f"Slide {slide_idx}: missing or unresolved {role} relationship {rid!r}"
                    warnings.append(msg)
                    broken_images.append({"slide": slide_idx, "role": role, "rid": rid, "reason": "missing_relationship"})
                    return None
                media_part, rel_type = slide_rels[rid]
                if rel_type and rel_type != IMAGE_REL_TYPE:
                    msg = f"Slide {slide_idx}: relationship {rid!r} has non-image type {rel_type!r}"
                    warnings.append(msg)
                    broken_images.append({"slide": slide_idx, "role": role, "rid": rid, "target": media_part, "reason": "invalid_rel_type"})
                    return None
                if media_part not in names:
                    msg = f"Slide {slide_idx}: missing embedded media {media_part}"
                    warnings.append(msg)
                    broken_images.append({"slide": slide_idx, "role": role, "rid": rid, "target": media_part, "reason": "missing_media_part"})
                    return None

                if media_part in media_part_cache:
                    digest, blob_len, raw_ext, size_px = media_part_cache[media_part]
                    blob = b""
                else:
                    blob = opc.read_bytes(media_part, part_limit=max_media_part_bytes, is_media=True)
                    if not blob:
                        msg = f"Slide {slide_idx}: empty embedded media {media_part}"
                        warnings.append(msg)
                        broken_images.append({"slide": slide_idx, "role": role, "rid": rid, "target": media_part, "reason": "empty_media_part"})
                        return None
                    raw_ext = posixpath.splitext(media_part)[1].lower().lstrip(".") or "bin"
                    if raw_ext == "jpeg":
                        raw_ext = "jpg"
                    digest = hashlib.sha256(blob).hexdigest()
                    blob_len = len(blob)
                    size_px = sniff_image_dimensions(blob)
                    media_part_cache[media_part] = (digest, blob_len, raw_ext, size_px)

                if digest in seen_hashes:
                    cached = seen_hashes[digest]
                    entry: dict[str, Any] = {
                        "path": cached["path"],
                        "part": media_part,
                        "ext": cached["ext"],
                        "bytes": cached["bytes"],
                        "sha256": digest[:12],
                        "content_sha256": digest,
                        "reused": True,
                    }
                    if cached.get("size_px"):
                        entry["size_px"] = list(cached["size_px"])
                    if bbox_pct is not None:
                        entry["bbox_pct"] = bbox_pct
                    return entry

                img_seq += 1
                filename = f"slide{slide_idx:02d}_img{img_seq:02d}.{raw_ext}"
                if out_dir is not None:
                    if not blob:
                        blob = opc.read_bytes(media_part, part_limit=max_media_part_bytes, is_media=False)
                    (out_dir / filename).write_bytes(blob)
                    rel_path = f"{prefix}/{filename}" if prefix else filename
                else:
                    rel_path = media_part
                record: dict[str, Any] = {
                    "path": rel_path,
                    "part": media_part,
                    "ext": raw_ext,
                    "bytes": blob_len,
                    "sha256": digest[:12],
                    "content_sha256": digest,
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
                return slide_entry

            bg_fill_rec = _extract_bg_fill(slide_root)
            bg_blip = slide_root.find("p:cSld/p:bg//a:blip", NS)
            if bg_blip is not None:
                bg_rid = bg_blip.attrib.get(R_EMBED_ATTR, "")
                bg_image_rec = _inspect_media_rid(bg_rid, role="background")

            chart_tables=[]
            chart_labels: list[str] = []
            chart_label_formats: list[str | None] = []

            def _walk_tree(container: ET.Element, group_chain: list[tuple[float, float, float, float, float, float, float, float]] | None = None) -> None:
                nonlocal title_text, total_image_refs
                chain = group_chain or []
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
                        nxt = chain
                        gxf = child.find("p:grpSpPr/a:xfrm", NS)
                        if gxf is not None:
                            go, ge = gxf.find("a:off", NS), gxf.find("a:ext", NS)
                            co, ce = gxf.find("a:chOff", NS), gxf.find("a:chExt", NS)
                            if go is not None and ge is not None:
                                try:
                                    gx, gy = float(go.attrib.get("x", "0")), float(go.attrib.get("y", "0"))
                                    gw, gh = float(ge.attrib.get("cx", "0")), float(ge.attrib.get("cy", "0"))
                                    chx = float(co.attrib.get("x", str(gx))) if co is not None else gx
                                    chy = float(co.attrib.get("y", str(gy))) if co is not None else gy
                                    chw = float(ce.attrib.get("cx", str(gw))) if ce is not None else gw
                                    chh = float(ce.attrib.get("cy", str(gh))) if ce is not None else gh
                                    nxt = [*chain, (gx, gy, gw, gh, chx, chy, chw, chh)]
                                except ValueError:
                                    pass
                        _walk_tree(child, nxt)
                    elif tag == f"{{{NS['p']}}}graphicFrame":
                        # Native chart labels live in a related chart part, not p:sp.
                        chart_ns = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
                        for ref in child.iter(chart_ns+"chart"):
                            part, rel = slide_rels.get(ref.get(R_ID_ATTR, ""), ("", ""))
                            if part not in names or rel != NS["r"]+"/chart":
                                continue
                            chart = opc.read_xml(part)
                            chart_tables.extend(_chart_rows(chart))
                            for raw, code in _chart_labels(chart):
                                chart_labels.append(raw)
                                chart_label_formats.append(code)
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
                    elif tag == f"{{{NS['p']}}}pic":
                        blip = child.find("p:blipFill/a:blip", NS)
                        rid = blip.attrib.get(R_EMBED_ATTR, "") if blip is not None else ""
                        bbox_pct = _extract_bbox_pct(child.find("p:spPr", NS), slide_w_emu, slide_h_emu, chain)
                        if entry := _inspect_media_rid(rid, role="picture", bbox_pct=bbox_pct):
                            images.append(entry)
                            total_image_refs += 1

            sp_tree = slide_root.find("p:cSld/p:spTree", NS)
            if sp_tree is not None:
                _walk_tree(sp_tree)

            if not title_text and texts:
                title_text = texts.pop(0)

            notes_text = ""
            for _rid, (target_part, rel_type) in slide_rels.items():
                if rel_type == NOTES_REL_TYPE and target_part in names:
                    notes_root = opc.read_xml(target_part)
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

            if slide_root.find(".//p159:morph", NS) is not None:
                transition_kind = "morph"
            elif slide_root.find(".//p:transition/p:fade", NS) is not None:
                transition_kind = "fade"
            elif slide_root.find(".//p:transition/p:push", NS) is not None:
                transition_kind = "push"
            elif slide_root.find(".//p:transition", NS) is not None or slide_root.find("mc:AlternateContent", NS) is not None:
                transition_kind = "other"
            else:
                transition_kind = "none"
            morph_anchors: list[str] = []
            for q_path in (".//p:sp/p:nvSpPr/p:cNvPr", ".//p:cxnSp/p:nvCxnSpPr/p:cNvPr", ".//p:pic/p:nvPicPr/p:cNvPr"):
                for cnv in slide_root.findall(q_path, NS):
                    nm = (cnv.attrib.get("name") or "").strip()
                    if nm.startswith("!!"):
                        morph_anchors.append(nm)
            preserved={k:v for k,v in {"text":len(texts)+int(bool(title_text)),"tables":len(tables),
                       "images":len(images)+int(bool(bg_image_rec)),"notes":int(bool(notes_text))}.items() if v}
            converted={k:v for k,v in {"chart_caches":len(chart_tables),"grouped_shapes":len(slide_root.findall(".//p:grpSp",NS))}.items() if v}
            missing=[]
            if macros:
                missing.append("macros")
            if master_animation:
                missing.append("master_animations")
            if slide_root.find(".//p:timing",NS) is not None:
                missing.append("slide_animations")
            if any("diagram" in n.get("uri","") for n in slide_root.findall(".//a:graphicData",NS)):
                missing.append("SmartArt")
            rels=posixpath.join(posixpath.dirname(slide_part),"_rels",posixpath.basename(slide_part)+".rels")
            if rels in names and any(r.get("TargetMode")=="External" and r.get("Type","").rsplit("/",1)[-1] in
                                    ("image","video","audio","media","oleObject") for r in opc.read_xml(rels)):
                missing.append("external_media")
            if any(img["slide"]==slide_idx for img in broken_images):
                missing.append("unresolved_images")
            if len(slide_root.findall(".//{http://schemas.openxmlformats.org/drawingml/2006/chart}chart"))>len(chart_tables):
                missing.append("unsupported_chart_cache")
            review=["复核标题、阅读顺序与原版式"]
            if chart_tables:
                review.append("图表仅恢复分类和数值缓存，请核对缺失点、单位与原工作簿")
            if converted.get("grouped_shapes"):
                review.append("组合形状已按内容拆解")
            manifest=dict(slide_number=slide_idx,preserved=preserved,converted=converted,
                          not_recovered=missing,needs_review=review)
            slides_data.append(
                {
                    "conservation_manifest":manifest,
                    "chart_tables":chart_tables,
                    "slide_number": slide_idx,
                    "title": title_text,
                    "texts": texts,
                    "chart_labels": chart_labels,
                    "chart_label_formats": chart_label_formats,
                    "tables": tables,
                    "notes": notes_text,
                    "images": images,
                    "bg_image": bg_image_rec,
                    "bg_fill": bg_fill_rec,
                    "has_transition": transition_kind != "none",
                    "transition_kind": transition_kind,
                    "morph_anchors": sorted(morph_anchors),
                }
            )

    slide_w_in = round(slide_w_emu / 914400.0, 2) if slide_w_emu > 0 else None
    slide_h_in = round(slide_h_emu / 914400.0, 2) if slide_h_emu > 0 else None
    result: dict[str, Any] = {
        "ok": len(broken_images) == 0,
        "source": str(src),
        "slide_count": len(slides_data),
        "slide_size_in": [slide_w_in, slide_h_in] if slide_w_in and slide_h_in else None,
        "notes_slides": notes_count,
        "image_refs": total_image_refs,
        "unique_images_count": len(unique_images),
        "unique_images": unique_images,
        "broken_images": broken_images,
        "slides": slides_data,
        "conservation_manifest":[s["conservation_manifest"] for s in slides_data],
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
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
