#!/usr/bin/env python3
"""Narrative asset integrity validation, explicit scene/image attribution, and geometry policy.

Pure Python 3.10+ standard library (with optional Pillow decode reinforcement when installed).
Separates asset validation, ownership resolution, and framing/crop decisions from HTML rendering.
"""
from __future__ import annotations

import base64
import colorsys
import hashlib
import io
import math
from pathlib import Path
import struct
from typing import Any
import zlib

try:
    from PIL import Image as _PILImage
except ImportError:
    _PILImage = None  # type: ignore[assignment]

CANVAS_W = 1920
CANVAS_H = 1080
CANVAS_RATIO = CANVAS_W / CANVAS_H

# Shared across HTML framing policy and PPTX <p:bg> <a:srcRect> center-crop decisions:
# 0.05% (<1px on 1920x1080) tolerates integer-pixel rounding like 1366x768 while
# rejecting any ratio mismatch >= 0.1% when allow_crop is false.
EXACT_RATIO_TOL = 0.0005

_VALID_PHOTO_MODES = frozenset({"contain", "split", "full-bleed"})
_VALID_PHOTO_ANCHORS = frozenset({"auto", "left", "right"})
_VALID_TEXT_ZONES = frozenset({"none", "bottom-left", "top-left", "bottom-right", "top-right"})
_ALL_QUADRANTS = frozenset({"top-left", "top-right", "bottom-left", "bottom-right"})
_SAFE_ZONE_QUADRANTS: dict[str, frozenset[str]] = {
    "right": frozenset({"top-right", "bottom-right"}),
    "right-half": frozenset({"top-right", "bottom-right"}),
    "right-third": frozenset({"top-right", "bottom-right"}),
    "right-horizon": frozenset({"top-right", "bottom-right"}),
    "left": frozenset({"top-left", "bottom-left"}),
    "left-half": frozenset({"top-left", "bottom-left"}),
    "left-third": frozenset({"top-left", "bottom-left"}),
    "left-horizon": frozenset({"top-left", "bottom-left"}),
    "top": frozenset({"top-left", "top-right"}),
    "top-half": frozenset({"top-left", "top-right"}),
    "upper": frozenset({"top-left", "top-right"}),
    "upper-band": frozenset({"top-left", "top-right"}),
    "bottom": frozenset({"bottom-left", "bottom-right"}),
    "bottom-half": frozenset({"bottom-left", "bottom-right"}),
    "lower": frozenset({"bottom-left", "bottom-right"}),
    "lower-band": frozenset({"bottom-left", "bottom-right"}),
    "top-left": frozenset({"top-left"}),
    "top-right": frozenset({"top-right"}),
    "bottom-left": frozenset({"bottom-left"}),
    "bottom-right": frozenset({"bottom-right"}),
    "center": _ALL_QUADRANTS,
    "all": _ALL_QUADRANTS,
    "full": _ALL_QUADRANTS,
    "full-frame": _ALL_QUADRANTS,
    "entire": _ALL_QUADRANTS,
    "full-base-and-shadow": _ALL_QUADRANTS,
    "hands-rim-wheel": _ALL_QUADRANTS,
}


_PNG_COLOR_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
_PNG_VALID_DEPTHS = {0: {1, 2, 4, 8, 16}, 2: {8, 16}, 3: {1, 2, 4, 8}, 4: {8, 16}, 6: {8, 16}}
_ADAM7_PASSES = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))
_VALIDATED_IMAGE_CACHE: dict[tuple[str, str], list[int]] = {}


def _validate_png_blob(blob: bytes, *, ctx_prefix: str) -> list[int]:
    if len(blob) < 33 or blob[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"{ctx_prefix}: corrupt or truncated PNG header")
    pos = 8
    n = len(blob)
    dims: list[int] | None = None
    bit_depth = color_type = interlace = 0
    idat_parts: list[bytes] = []
    saw_plte = False
    saw_iend = False
    chunk_idx = 0
    while pos < n:
        if pos + 12 > n:
            raise ValueError(f"{ctx_prefix}: truncated PNG chunk header at offset {pos}")
        length = struct.unpack(">I", blob[pos : pos + 4])[0]
        ctype = blob[pos + 4 : pos + 8]
        data_end = pos + 8 + length
        crc_end = data_end + 4
        if crc_end > n:
            raise ValueError(f"{ctx_prefix}: truncated PNG chunk {ctype!r} (expected {length} payload bytes)")
        cdata = blob[pos + 8 : data_end]
        stored_crc = struct.unpack(">I", blob[data_end:crc_end])[0]
        calc_crc = zlib.crc32(ctype + cdata) & 0xFFFFFFFF
        if calc_crc != stored_crc:
            raise ValueError(f"{ctx_prefix}: corrupt PNG chunk {ctype!r} (CRC mismatch)")
        if chunk_idx == 0:
            if ctype != b"IHDR" or length != 13:
                raise ValueError(f"{ctx_prefix}: PNG must start with a 13-byte IHDR chunk")
            w, h, bit_depth, color_type, comp_m, filt_m, interlace = struct.unpack(">IIBBBBB", cdata)
            if (
                w <= 0 or h <= 0 or color_type not in _PNG_VALID_DEPTHS
                or bit_depth not in _PNG_VALID_DEPTHS[color_type]
                or comp_m != 0 or filt_m != 0 or interlace not in (0, 1)
            ):
                raise ValueError(
                    f"{ctx_prefix}: invalid PNG IHDR parameters ({w}x{h}, depth={bit_depth}, color={color_type}, interlace={interlace})"
                )
            dims = [w, h]
        elif ctype == b"PLTE":
            if length == 0 or (length % 3) != 0 or length > 768:
                raise ValueError(f"{ctx_prefix}: invalid PNG PLTE chunk length {length}")
            saw_plte = True
        elif ctype == b"IDAT":
            idat_parts.append(cdata)
        elif ctype == b"IEND":
            if length != 0:
                raise ValueError(f"{ctx_prefix}: invalid PNG IEND chunk length {length}")
            saw_iend = True
            pos = crc_end
            break
        pos = crc_end
        chunk_idx += 1
    if not dims or not idat_parts or not saw_iend:
        raise ValueError(f"{ctx_prefix}: incomplete PNG payload (requires IHDR, IDAT, and IEND)")
    if color_type == 3 and not saw_plte:
        raise ValueError(f"{ctx_prefix}: indexed-color PNG missing required PLTE chunk")
    try:
        raw_scanlines = zlib.decompress(b"".join(idat_parts))
    except zlib.error as exc:
        raise ValueError(f"{ctx_prefix}: corrupt PNG IDAT deflate stream: {exc}") from exc

    w, h = dims
    channels = _PNG_COLOR_CHANNELS[color_type]
    if interlace == 0:
        row_bytes = (w * channels * bit_depth + 7) // 8
        stride = 1 + row_bytes
        expected_len = h * stride
        if len(raw_scanlines) != expected_len:
            raise ValueError(
                f"{ctx_prefix}: PNG scanline length mismatch (got {len(raw_scanlines)} decompressed bytes, "
                f"expected {expected_len} for {w}x{h} color={color_type} depth={bit_depth})"
            )
        for row_idx in range(h):
            if raw_scanlines[row_idx * stride] > 4:
                raise ValueError(f"{ctx_prefix}: invalid PNG filter byte on scanline {row_idx}")
    else:
        offset = 0
        for x0, y0, dx, dy in _ADAM7_PASSES:
            pw = (w - x0 + dx - 1) // dx if w > x0 else 0
            ph = (h - y0 + dy - 1) // dy if h > y0 else 0
            if pw <= 0 or ph <= 0:
                continue
            stride = 1 + ((pw * channels * bit_depth + 7) // 8)
            need = ph * stride
            if offset + need > len(raw_scanlines):
                raise ValueError(
                    f"{ctx_prefix}: truncated interlaced PNG scanline data (got {len(raw_scanlines)} bytes, need >= {offset + need})"
                )
            for row_idx in range(ph):
                if raw_scanlines[offset + row_idx * stride] > 4:
                    raise ValueError(f"{ctx_prefix}: invalid interlaced PNG filter byte")
            offset += need
        if offset != len(raw_scanlines):
            raise ValueError(f"{ctx_prefix}: interlaced PNG byte length mismatch (got {len(raw_scanlines)}, expected {offset})")
    return dims


def _build_jpeg_huff_table(counts: list[int], symbols: bytes, *, ctx_prefix: str) -> tuple[list[tuple[int, int] | None], dict[tuple[int, int], int]]:
    fast: list[tuple[int, int] | None] = [None] * 1024  # 10-bit prefix lookup
    slow: dict[tuple[int, int], int] = {}
    code = 0
    idx = 0
    for bits in range(1, 17):
        cnt = counts[bits - 1]
        for _ in range(cnt):
            if idx >= len(symbols):
                raise ValueError(f"{ctx_prefix}: invalid JPEG DHT symbol table")
            sym = symbols[idx]
            idx += 1
            if bits <= 10:
                shift = 10 - bits
                base = code << shift
                for pad in range(1 << shift):
                    fast[base | pad] = (sym, bits)
            else:
                slow[(bits, code)] = sym
            code += 1
        code <<= 1
    return fast, slow


def _validate_jpeg_blob(blob: bytes, *, ctx_prefix: str) -> list[int]:
    n = len(blob)
    if n < 16 or blob[:2] != b"\xff\xd8":
        raise ValueError(f"{ctx_prefix}: corrupt or truncated JPEG SOI header")
    pos = 2
    dims: list[int] | None = None
    sof_marker: int | None = None
    comps: dict[int, tuple[int, int, int]] = {}
    defined_qt: set[int] = set()
    max_h = max_v = 1
    dht: dict[tuple[int, int], tuple[list[tuple[int, int] | None], dict[tuple[int, int], int]]] = {}
    restart_interval = 0
    saw_sos = False
    saw_eoi = False
    validated_scan_mcus = False
    sof_markers = frozenset({0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF})
    lossless_sof_markers = frozenset({0xC3, 0xC7, 0xCB, 0xCF})
    standalone = frozenset({0x01, 0xD0, 0xD1, 0xD2, 0xD3, 0xD4, 0xD5, 0xD6, 0xD7})

    while pos < n:
        if blob[pos] != 0xFF:
            raise ValueError(f"{ctx_prefix}: corrupt JPEG marker alignment at offset {pos}")
        while pos < n and blob[pos] == 0xFF:
            pos += 1
        if pos >= n:
            raise ValueError(f"{ctx_prefix}: truncated JPEG marker at EOF")
        marker = blob[pos]
        pos += 1
        if marker == 0xD9:
            saw_eoi = True
            break
        if marker == 0x00 or marker in standalone:
            continue
        if pos + 2 > n:
            raise ValueError(f"{ctx_prefix}: truncated JPEG segment length for marker 0x{marker:02X}")
        seg_len = struct.unpack(">H", blob[pos : pos + 2])[0]
        if seg_len < 2 or pos + seg_len > n:
            raise ValueError(f"{ctx_prefix}: truncated JPEG segment 0x{marker:02X} (len={seg_len})")
        seg_end = pos + seg_len
        seg = blob[pos + 2 : seg_end]
        if marker in sof_markers:
            if len(seg) < 6:
                raise ValueError(f"{ctx_prefix}: invalid JPEG SOF segment length {seg_len}")
            h, w, nf = struct.unpack(">HHB", seg[1:6])
            if w <= 0 or h <= 0 or nf <= 0 or len(seg) < 6 + 3 * nf:
                raise ValueError(f"{ctx_prefix}: invalid JPEG dimensions or components ({w}x{h}, nf={nf})")
            dims = [w, h]
            sof_marker = marker
            comps = {}
            max_h = max_v = 1
            for i in range(nf):
                cid, samp, qt_id = seg[6 + 3 * i : 9 + 3 * i]
                hs, vs = samp >> 4, samp & 0x0F
                if hs <= 0 or vs <= 0:
                    raise ValueError(f"{ctx_prefix}: invalid JPEG sampling factor for component {cid}")
                if marker not in lossless_sof_markers and qt_id > 3:
                    raise ValueError(f"{ctx_prefix}: invalid JPEG quantization table selector {qt_id} for component {cid}")
                comps[cid] = (hs, vs, qt_id)
                if hs > max_h:
                    max_h = hs
                if vs > max_v:
                    max_v = vs
        elif marker == 0xDB:
            p = 0
            if not seg:
                raise ValueError(f"{ctx_prefix}: empty JPEG DQT segment")
            while p < len(seg):
                pq_tq = seg[p]
                pq, tq = pq_tq >> 4, pq_tq & 0x0F
                p += 1
                if pq not in (0, 1) or tq > 3:
                    raise ValueError(f"{ctx_prefix}: invalid JPEG DQT header (pq={pq}, tq={tq})")
                val_bytes = 64 if pq == 0 else 128
                if p + val_bytes > len(seg):
                    raise ValueError(f"{ctx_prefix}: truncated JPEG DQT table {tq}")
                vals = seg[p : p + 64] if pq == 0 else struct.unpack(">64H", seg[p : p + 128])
                if any(v == 0 for v in vals):
                    raise ValueError(f"{ctx_prefix}: invalid zero entry in JPEG DQT table {tq}")
                defined_qt.add(tq)
                p += val_bytes
        elif marker == 0xC4:
            p = 0
            while p < len(seg):
                if p + 17 > len(seg):
                    raise ValueError(f"{ctx_prefix}: truncated JPEG DHT table")
                tc_th = seg[p]
                tc, th = tc_th >> 4, tc_th & 0x0F
                counts = list(seg[p + 1 : p + 17])
                total_syms = sum(counts)
                if p + 17 + total_syms > len(seg):
                    raise ValueError(f"{ctx_prefix}: truncated JPEG DHT symbol payload")
                dht[(tc, th)] = _build_jpeg_huff_table(counts, seg[p + 17 : p + 17 + total_syms], ctx_prefix=ctx_prefix)
                p += 17 + total_syms
        elif marker == 0xDD:
            if len(seg) != 2:
                raise ValueError(f"{ctx_prefix}: invalid JPEG DRI segment length")
            restart_interval = struct.unpack(">H", seg)[0]
        elif marker == 0xDA:
            if not dims or not comps:
                raise ValueError(f"{ctx_prefix}: JPEG SOS encountered before SOF")
            ns = seg[0]
            if ns <= 0 or len(seg) != 1 + 2 * ns + 3:
                raise ValueError(f"{ctx_prefix}: invalid JPEG SOS header")
            scan_comps: list[tuple[int, int, int]] = []
            for i in range(ns):
                cs, td_ta = seg[1 + 2 * i], seg[2 + 2 * i]
                if cs not in comps:
                    raise ValueError(f"{ctx_prefix}: JPEG SOS references unknown component {cs}")
                if sof_marker not in lossless_sof_markers and comps[cs][2] not in defined_qt:
                    raise ValueError(
                        f"{ctx_prefix}: missing JPEG DQT quantization table {comps[cs][2]} for component {cs}"
                    )
                scan_comps.append((cs, td_ta >> 4, td_ta & 0x0F))
            ss, se, ah_al = seg[1 + 2 * ns], seg[2 + 2 * ns], seg[3 + 2 * ns]
            ah = ah_al >> 4
            pos = seg_end

            raw_chunks: list[bytes] = []
            cur = bytearray()
            while pos < n:
                b = blob[pos]
                if b == 0xFF:
                    ff_start = pos
                    while pos < n and blob[pos] == 0xFF:
                        pos += 1
                    if pos >= n:
                        raise ValueError(f"{ctx_prefix}: truncated marker inside JPEG scan")
                    nxt = blob[pos]
                    if nxt == 0x00:
                        cur.append(0xFF)
                        pos += 1
                        continue
                    if 0xD0 <= nxt <= 0xD7:
                        raw_chunks.append(bytes(cur))
                        cur = bytearray()
                        pos += 1
                        continue
                    pos = ff_start
                    break
                cur.append(b)
                pos += 1
            raw_chunks.append(bytes(cur))
            if not any(raw_chunks):
                raise ValueError(f"{ctx_prefix}: empty JPEG entropy scan payload")
            saw_sos = True

            w, h = dims
            if ns == 1:
                hs, vs, _qt = comps[scan_comps[0][0]]
                exp_mcus = ((w * hs + max_h * 8 - 1) // (max_h * 8)) * ((h * vs + max_v * 8 - 1) // (max_v * 8))
                blocks_per_mcu = [(1, scan_comps[0][1], scan_comps[0][2])]
            else:
                exp_mcus = ((w + max_h * 8 - 1) // (max_h * 8)) * ((h + max_v * 8 - 1) // (max_v * 8))
                blocks_per_mcu = [(comps[cs][0] * comps[cs][1], td, ta) for cs, td, ta in scan_comps]

            do_full_seq = sof_marker in (0xC0, 0xC1) and ss == 0 and se == 63 and ah == 0
            do_prog_dc = sof_marker == 0xC2 and ss == 0 and se == 0 and ah == 0
            do_prog_ac_first = sof_marker == 0xC2 and ss > 0 and ah == 0 and ns == 1
            if do_full_seq or do_prog_dc or do_prog_ac_first:
                for _nb, td, ta in blocks_per_mcu:
                    if (do_full_seq or do_prog_dc) and (0, td) not in dht:
                        raise ValueError(f"{ctx_prefix}: missing JPEG DC Huffman table {td}")
                    if (do_full_seq or do_prog_ac_first) and (1, ta) not in dht:
                        raise ValueError(f"{ctx_prefix}: missing JPEG AC Huffman table {ta}")
                mcus_done = 0
                for chunk in raw_chunks:
                    data, dlen = chunk, len(chunk)
                    idx = bitbuf = bitcnt = chunk_mcus = eobrun = 0
                    chunk_limit = restart_interval if restart_interval > 0 else exp_mcus
                    while mcus_done < exp_mcus and chunk_mcus < chunk_limit:
                        for nblocks, td, ta in blocks_per_mcu:
                            dc_tbl = dht[(0, td)] if (do_full_seq or do_prog_dc) else None
                            ac_tbl = dht[(1, ta)] if (do_full_seq or do_prog_ac_first) else None
                            for _ in range(nblocks):
                                if dc_tbl is not None:
                                    dc_fast, dc_slow = dc_tbl
                                    while bitcnt < 10 and idx < dlen:
                                        bitbuf = (bitbuf << 8) | data[idx]
                                        idx += 1
                                        bitcnt += 8
                                    if bitcnt == 0:
                                        raise ValueError(f"{ctx_prefix}: truncated JPEG scan at MCU {mcus_done}/{exp_mcus}")
                                    peek = ((bitbuf >> (bitcnt - 10)) & 0x3FF) if bitcnt >= 10 else ((bitbuf << (10 - bitcnt)) & 0x3FF)
                                    entry = dc_fast[peek]
                                    if entry is not None and entry[1] <= bitcnt:
                                        sym, blen = entry
                                        bitcnt -= blen
                                    else:
                                        code, sym = 0, -1
                                        for bl in range(1, 17):
                                            if bitcnt == 0:
                                                if idx >= dlen:
                                                    raise ValueError(f"{ctx_prefix}: truncated JPEG DC code at MCU {mcus_done}/{exp_mcus}")
                                                bitbuf = data[idx]
                                                idx += 1
                                                bitcnt = 8
                                            bitcnt -= 1
                                            code = (code << 1) | ((bitbuf >> bitcnt) & 1)
                                            if (bl, code) in dc_slow:
                                                sym = dc_slow[(bl, code)]
                                                break
                                        if sym < 0:
                                            raise ValueError(f"{ctx_prefix}: invalid JPEG DC Huffman code at MCU {mcus_done}/{exp_mcus}")
                                    if sym > 15:
                                        raise ValueError(f"{ctx_prefix}: invalid JPEG DC category {sym}")
                                    while bitcnt < sym:
                                        if idx >= dlen:
                                            raise ValueError(f"{ctx_prefix}: truncated JPEG DC bits at MCU {mcus_done}/{exp_mcus}")
                                        bitbuf = (bitbuf << 8) | data[idx]
                                        idx += 1
                                        bitcnt += 8
                                    bitcnt -= sym

                                if ac_tbl is not None:
                                    if do_prog_ac_first and eobrun > 0:
                                        eobrun -= 1
                                        continue
                                    ac_fast, ac_slow = ac_tbl
                                    k = ss if do_prog_ac_first else 1
                                    k_end = se if do_prog_ac_first else 63
                                    while k <= k_end:
                                        while bitcnt < 10 and idx < dlen:
                                            bitbuf = (bitbuf << 8) | data[idx]
                                            idx += 1
                                            bitcnt += 8
                                        if bitcnt == 0:
                                            raise ValueError(f"{ctx_prefix}: truncated JPEG AC scan at MCU {mcus_done}/{exp_mcus}")
                                        peek = ((bitbuf >> (bitcnt - 10)) & 0x3FF) if bitcnt >= 10 else ((bitbuf << (10 - bitcnt)) & 0x3FF)
                                        entry = ac_fast[peek]
                                        if entry is not None and entry[1] <= bitcnt:
                                            sym, blen = entry
                                            bitcnt -= blen
                                        else:
                                            code, sym = 0, -1
                                            for bl in range(1, 17):
                                                if bitcnt == 0:
                                                    if idx >= dlen:
                                                        raise ValueError(f"{ctx_prefix}: truncated JPEG AC code at MCU {mcus_done}/{exp_mcus}")
                                                    bitbuf = data[idx]
                                                    idx += 1
                                                    bitcnt = 8
                                                bitcnt -= 1
                                                code = (code << 1) | ((bitbuf >> bitcnt) & 1)
                                                if (bl, code) in ac_slow:
                                                    sym = ac_slow[(bl, code)]
                                                    break
                                            if sym < 0:
                                                raise ValueError(f"{ctx_prefix}: invalid JPEG AC Huffman code at MCU {mcus_done}/{exp_mcus}")
                                        run, sz = sym >> 4, sym & 0x0F
                                        if sz == 0:
                                            if sym == 0xF0:
                                                k += 16
                                                continue
                                            if do_prog_ac_first and run > 0:
                                                extra_bits = run
                                                while bitcnt < extra_bits:
                                                    if idx >= dlen:
                                                        raise ValueError(f"{ctx_prefix}: truncated JPEG EOBRUN at MCU {mcus_done}/{exp_mcus}")
                                                    bitbuf = (bitbuf << 8) | data[idx]
                                                    idx += 1
                                                    bitcnt += 8
                                                bitcnt -= extra_bits
                                                eobrun = (1 << run) + ((bitbuf >> bitcnt) & ((1 << run) - 1)) - 1
                                                break
                                            if sym == 0:
                                                break
                                            raise ValueError(f"{ctx_prefix}: invalid JPEG AC symbol 0x{sym:02X}")
                                        k += run + 1
                                        if k > k_end + 1:
                                            raise ValueError(f"{ctx_prefix}: JPEG AC block overflow at MCU {mcus_done}/{exp_mcus}")
                                        while bitcnt < sz:
                                            if idx >= dlen:
                                                raise ValueError(f"{ctx_prefix}: truncated JPEG AC bits at MCU {mcus_done}/{exp_mcus}")
                                            bitbuf = (bitbuf << 8) | data[idx]
                                            idx += 1
                                            bitcnt += 8
                                        bitcnt -= sz
                        mcus_done += 1
                        chunk_mcus += 1
                if mcus_done < exp_mcus:
                    raise ValueError(f"{ctx_prefix}: truncated JPEG entropy scan (decoded {mcus_done}/{exp_mcus} MCUs)")
                validated_scan_mcus = True
            continue
        pos = seg_end

    if not dims or not saw_sos or not saw_eoi:
        raise ValueError(f"{ctx_prefix}: incomplete or truncated JPEG stream (requires SOF, SOS scan data, and EOI)")
    if sof_marker not in lossless_sof_markers:
        missing_qts = sorted({qt_id for _hs, _vs, qt_id in comps.values() if qt_id not in defined_qt})
        if not defined_qt or missing_qts:
            raise ValueError(f"{ctx_prefix}: missing JPEG DQT quantization table(s) {missing_qts}")
    if sof_marker in (0xC0, 0xC1, 0xC2) and not validated_scan_mcus:
        raise ValueError(f"{ctx_prefix}: incomplete JPEG stream (no valid decodable scan found)")
    return dims


def _validate_gif_blob(blob: bytes, *, ctx_prefix: str) -> list[int]:
    n = len(blob)
    if n < 14 or blob[:6] not in (b"GIF87a", b"GIF89a"):
        raise ValueError(f"{ctx_prefix}: corrupt or truncated GIF header")
    w, h = struct.unpack("<HH", blob[6:10])
    if w <= 0 or h <= 0:
        raise ValueError(f"{ctx_prefix}: invalid GIF dimensions {w}x{h}")
    packed = blob[10]
    pos = 13 + (3 * (1 << ((packed & 0x07) + 1)) if (packed & 0x80) else 0)
    if pos >= n:
        raise ValueError(f"{ctx_prefix}: truncated GIF color table")
    saw_image = False
    saw_trailer = False

    def _skip_sub_blocks(p: int) -> tuple[int, int]:
        total = 0
        while True:
            if p >= n:
                raise ValueError(f"{ctx_prefix}: truncated GIF sub-block")
            sz = blob[p]
            p += 1
            if sz == 0:
                return p, total
            if p + sz > n:
                raise ValueError(f"{ctx_prefix}: truncated GIF sub-block payload")
            total += sz
            p += sz

    while pos < n:
        intro = blob[pos]
        pos += 1
        if intro == 0x3B:
            saw_trailer = True
            break
        if intro == 0x21:
            if pos >= n:
                raise ValueError(f"{ctx_prefix}: truncated GIF extension")
            pos += 1
            pos, _ = _skip_sub_blocks(pos)
        elif intro == 0x2C:
            if pos + 9 > n:
                raise ValueError(f"{ctx_prefix}: truncated GIF image descriptor")
            lpacked = blob[pos + 8]
            pos += 9 + (3 * (1 << ((lpacked & 0x07) + 1)) if (lpacked & 0x80) else 0)
            if pos >= n:
                raise ValueError(f"{ctx_prefix}: truncated GIF LZW code size")
            pos += 1
            pos, data_bytes = _skip_sub_blocks(pos)
            if data_bytes > 0:
                saw_image = True
        else:
            raise ValueError(f"{ctx_prefix}: invalid GIF block introducer 0x{intro:02X}")
    if not saw_image or not saw_trailer:
        raise ValueError(f"{ctx_prefix}: incomplete GIF stream (requires image data and trailer)")
    return [w, h]


def _validate_image_payload(blob: bytes, mime: str, *, ctx_prefix: str) -> list[int]:
    """Validate complete image structure using pure stdlib, reinforced by Pillow decode when available."""
    cache_key = (mime, hashlib.sha256(blob).hexdigest(), _PILImage is not None)
    if cache_key in _VALIDATED_IMAGE_CACHE:
        return list(_VALIDATED_IMAGE_CACHE[cache_key])
    if mime == "image/png":
        dims = _validate_png_blob(blob, ctx_prefix=ctx_prefix)
    elif mime in ("image/jpeg", "image/jpg"):
        dims = _validate_jpeg_blob(blob, ctx_prefix=ctx_prefix)
    elif mime == "image/gif":
        dims = _validate_gif_blob(blob, ctx_prefix=ctx_prefix)
    else:
        raise ValueError(f"{ctx_prefix}: unsupported narrative image MIME {mime!r} (expected PNG, JPEG, or GIF)")

    if _PILImage is not None:
        try:
            with _PILImage.open(io.BytesIO(blob)) as im:
                im.load()
                if im.size[0] <= 0 or im.size[1] <= 0:
                    raise ValueError("decoded dimensions must be positive")
        except Exception as exc:
            raise ValueError(f"{ctx_prefix}: corrupt or undecodable image payload: {exc}") from exc
    _VALIDATED_IMAGE_CACHE[cache_key] = list(dims)
    return dims


def _load_local_image(img_raw: str, base_dir: Path, *, ctx_prefix: str) -> tuple[str, list[int], str, str, str]:
    """Load and structurally validate a local image file or Data URI.

    Returns `(data_uri, [w, h], sha256, canonical_mime, source_kind)`.
    """
    raw_s = img_raw.strip()
    if raw_s.lower().startswith("data:image/"):
        if ";base64," not in raw_s:
            raise ValueError(f"{ctx_prefix}: data URI must be base64-encoded ({raw_s[:48]!r})")
        head, payload = raw_s.split(";base64,", 1)
        mime_raw = head[5:].split(";", 1)[0].strip().lower()
        if mime_raw not in ("image/png", "image/jpeg", "image/jpg", "image/gif"):
            raise ValueError(f"{ctx_prefix}: unsupported data URI MIME {mime_raw!r}")
        mime = "image/jpeg" if mime_raw == "image/jpg" else mime_raw
        try:
            blob = base64.b64decode("".join(payload.split()), validate=True)
        except Exception as exc:
            raise ValueError(f"{ctx_prefix}: invalid base64 image data: {exc}") from exc
        if len(blob) > 8 * 1024 * 1024:
            raise ValueError(f"{ctx_prefix}: data URI image exceeds 8 MiB offline budget")
        dims = _validate_image_payload(blob, mime, ctx_prefix=ctx_prefix)
        return raw_s, dims, hashlib.sha256(blob).hexdigest(), mime, "data-uri"
    if raw_s.lower().startswith(("http://", "https://")):
        raise ValueError(f"{ctx_prefix}: offline story mode forbids remote image URL {raw_s!r}")
    cand = (base_dir / raw_s).resolve()
    if not cand.is_file():
        raise ValueError(f"{ctx_prefix}: narrative scene image not found: {img_raw!r}")
    blob = cand.read_bytes()
    if len(blob) > 8 * 1024 * 1024:
        raise ValueError(f"{ctx_prefix}: narrative scene image {img_raw!r} exceeds 8 MiB offline budget")
    if blob.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif blob.startswith(b"\xff\xd8\xff"):
        mime = "image/jpeg"
    elif blob.startswith((b"GIF87a", b"GIF89a")):
        mime = "image/gif"
    else:
        raise ValueError(f"{ctx_prefix}: unsupported narrative image format for {img_raw!r} (expected PNG, JPEG, or GIF)")
    dims = _validate_image_payload(blob, mime, ctx_prefix=ctx_prefix)
    data_uri = f"data:{mime};base64,{base64.b64encode(blob).decode('ascii')}"
    return data_uri, dims, hashlib.sha256(blob).hexdigest(), mime, "file"


def _normalize_callout(raw: Any, *, ctx_prefix: str) -> dict[str, Any] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError(f"{ctx_prefix}: field 'callout' must be an object with 'target' and 'label' coordinates")
    out: dict[str, Any] = {}
    for key in ("target", "label"):
        pair = raw.get(key)
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError(f"{ctx_prefix}: field 'callout.{key}' must be a [x, y] pair in [0.04, 0.96]")
        coords: list[float] = []
        for val in pair:
            if type(val) not in (int, float) or not math.isfinite(float(val)) or not (0.04 <= float(val) <= 0.96):
                raise ValueError(f"{ctx_prefix}: field 'callout.{key}' coordinates must be finite numbers in [0.04, 0.96]")
            coords.append(round(float(val), 4))
        out[key] = coords
    if "image_ref" in raw and raw["image_ref"] is not None:
        if not isinstance(raw["image_ref"], str) or not raw["image_ref"].strip():
            raise ValueError(f"{ctx_prefix}: field 'callout.image_ref' must be a nonempty scene id string")
        out["image_ref"] = raw["image_ref"].strip()
    return out


def normalize_narrative_fields(story: dict[str, Any], story_dir: Path, require_text: Any) -> dict[str, Any]:
    scenes_raw = story.get("scenes")
    if not isinstance(scenes_raw, list) or not 1 <= len(scenes_raw) <= 24:
        raise ValueError("Narrative story must include 1–24 scenes")

    raw_pages = story.get("pages") if isinstance(story.get("pages"), list) else []
    page_img_refs: dict[str, list[str]] = {}
    page_img_field: dict[str, str] = {}
    page_scene_ref_pids: dict[str, list[str]] = {}
    page_scene_refs: set[str] = set()
    has_explicit_scene_refs = False
    implicit_evidence_pid = "evidence-01"
    for p_obj in raw_pages:
        if not isinstance(p_obj, dict):
            continue
        pid = str(p_obj.get("id") or "").strip() or "page"
        if str(p_obj.get("role") or "").strip().lower() == "evidence" and str(p_obj.get("id") or "").strip():
            implicit_evidence_pid = str(p_obj.get("id")).strip()
        iref = p_obj.get("image_ref")
        if isinstance(iref, str) and iref.strip():
            page_img_refs.setdefault(iref.strip(), []).append(pid)
            page_img_field.setdefault(iref.strip(), "image_ref")
        if isinstance(p_obj.get("image_refs"), list):
            for ir in p_obj["image_refs"]:
                if isinstance(ir, str) and ir.strip():
                    page_img_refs.setdefault(ir.strip(), []).append(pid)
                    page_img_field.setdefault(ir.strip(), "image_refs")
        if isinstance(p_obj.get("scene_refs"), list):
            has_explicit_scene_refs = True
            for sr in p_obj["scene_refs"]:
                if isinstance(sr, str) and sr.strip():
                    s_clean = sr.strip()
                    page_scene_refs.add(s_clean)
                    page_scene_ref_pids.setdefault(s_clean, []).append(pid)

    def _scene_error_ctx(sid: str, field: str, *, prefer_image_ref: bool = False) -> str:
        pids: list[str] = []
        if prefer_image_ref:
            pids.extend(page_img_refs.get(sid) or [])
        for p in page_scene_ref_pids.get(sid) or []:
            if p not in pids:
                pids.append(p)
        if not prefer_image_ref:
            for p in page_img_refs.get(sid) or []:
                if p not in pids:
                    pids.append(p)
        if not pids:
            pids = [implicit_evidence_pid]
        page_part = f"Page {pids[0]!r}" if len(pids) == 1 else f"Pages {pids!r}"
        if prefer_image_ref and sid in page_img_refs:
            fld = page_img_field.get(sid, "image_ref")
            return f"{page_part} field {fld!r} (scene {sid!r} field {field!r})"
        return f"{page_part} (scene {sid!r} field {field!r})"

    seen_ids: set[str] = set()
    scenes_norm: list[dict[str, Any]] = []
    any_image = False
    for idx, item in enumerate(scenes_raw):
        if not isinstance(item, dict):
            raise ValueError(f"Page {implicit_evidence_pid!r} field 'scenes[{idx}]' must be an object")
        sid = require_text(item, "id")
        if sid in seen_ids:
            raise ValueError(f"{_scene_error_ctx(sid, 'scenes[].id')}: duplicate narrative scene id {sid!r}")
        seen_ids.add(sid)
        heading = str(item.get("heading") or item.get("label") or "").strip()
        body = str(item.get("body") or item.get("copy") or item.get("detail") or "").strip()
        raw_img_val = item.get("image")
        if raw_img_val is not None and not isinstance(raw_img_val, str):
            raise ValueError(f"{_scene_error_ctx(sid, f'scenes[{idx}].image', prefer_image_ref=True)}: must be a string path or data URI")
        img_raw = str(raw_img_val or "").strip()
        caption = str(item.get("caption") or "").strip()
        alt = str(item.get("alt") or caption or heading or sid).strip()

        needs_copy = (not img_raw) or (not has_explicit_scene_refs) or (sid in page_scene_refs)
        if needs_copy and (not heading or not body):
            raise ValueError(f"{_scene_error_ctx(sid, 'heading/body')}: narrative scene requires nonempty 'heading' and 'body'")
        if img_raw and not (heading or caption or alt):
            raise ValueError(f"{_scene_error_ctx(sid, 'caption/alt', prefer_image_ref=True)}: narrative image scene requires nonempty 'caption' or 'alt'")

        resolved_img, dimensions, img_sha, img_mime, img_src_kind, img_label, aspect_ratio = "", None, "", "", "", "", None
        if img_raw:
            ctx = _scene_error_ctx(sid, "image" if sid in page_img_refs else f"scenes[{idx}].image", prefer_image_ref=True)
            resolved_img, dimensions, img_sha, img_mime, img_src_kind = _load_local_image(img_raw, story_dir, ctx_prefix=ctx)
            img_label = f"data-uri:{img_mime};sha256={img_sha[:12]}" if img_src_kind == "data-uri" else img_raw
            aspect_ratio = round(dimensions[0] / dimensions[1], 6)
            any_image = True

        scenes_norm.append({
            "id": sid, "code": f"{idx + 1:02d}", "heading": heading, "body": body,
            "dimensions": dimensions, "aspect_ratio": aspect_ratio, "image_raw": img_raw,
            "image_label": img_label, "image_mime": img_mime, "image_source_kind": img_src_kind,
            "resolved_image": resolved_img, "image_sha256": img_sha, "caption": caption, "alt": alt,
            "callout": _normalize_callout(item.get("callout"), ctx_prefix=_scene_error_ctx(sid, "callout")),
            "callout_image_ref": None, "callout_ownership": "none",
        })
    return {"scenes_resolved": scenes_norm, "has_images": any_image}


def _normalize_photo_policy(raw_photo: Any, *, pid: str, role: str) -> dict[str, Any]:
    if raw_photo is None:
        return {"mode": "split" if role == "cover" else "contain", "anchor": "auto", "allow_full_bleed": False, "allow_crop": False, "text_zone": "none", "subject_safe_zone": ""}
    if not isinstance(raw_photo, dict):
        raise ValueError(f"Page {pid!r} field 'photo' must be an object")
    mode = str(raw_photo.get("mode") or ("split" if role == "cover" else "contain")).strip().lower()
    if mode not in _VALID_PHOTO_MODES:
        raise ValueError(f"Page {pid!r} field 'photo.mode' must be one of {sorted(_VALID_PHOTO_MODES)} (got {mode!r})")
    anchor = str(raw_photo.get("anchor") or "auto").strip().lower()
    if anchor not in _VALID_PHOTO_ANCHORS:
        raise ValueError(f"Page {pid!r} field 'photo.anchor' must be one of {sorted(_VALID_PHOTO_ANCHORS)} (got {anchor!r})")
    for bkey in ("allow_full_bleed", "allow_crop"):
        if not isinstance(raw_photo.get(bkey, False), bool):
            raise ValueError(f"Page {pid!r} field 'photo.{bkey}' must be a boolean")
    text_zone = str(raw_photo.get("text_zone") or "none").strip().lower()
    if text_zone not in _VALID_TEXT_ZONES:
        raise ValueError(f"Page {pid!r} field 'photo.text_zone' must be one of {sorted(_VALID_TEXT_ZONES)} (got {text_zone!r})")
    sz_raw = raw_photo.get("subject_safe_zone", "")
    if sz_raw is not None and not isinstance(sz_raw, str):
        raise ValueError(f"Page {pid!r} field 'photo.subject_safe_zone' must be a string")
    return {
        "mode": mode, "anchor": anchor, "allow_full_bleed": bool(raw_photo.get("allow_full_bleed", False)),
        "allow_crop": bool(raw_photo.get("allow_crop", False)), "text_zone": text_zone,
        "subject_safe_zone": (sz_raw or "").strip(),
    }


def resolve_narrative_pages(story: dict[str, Any], pages_norm: list[dict[str, Any]], raw_pages: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Validate and bind per-page `scene_refs`, `image_ref` / `image_refs`, `photo` policies, `board_pages`, and callout ownership."""
    scenes = story["scenes_resolved"]
    scenes_by_id = {sc["id"]: sc for sc in scenes}
    all_img_ids = [sc["id"] for sc in scenes if sc.get("resolved_image")]
    copy_scene_ids = [sc["id"] for sc in scenes if sc.get("heading") and sc.get("body")]

    raw_list = raw_pages if isinstance(raw_pages, list) else []
    for idx, p_meta in enumerate(pages_norm):
        raw_p = raw_list[idx] if idx < len(raw_list) and isinstance(raw_list[idx], dict) else {}
        pid, role = p_meta["id"], p_meta["role"]

        if "scene_refs" in raw_p and raw_p["scene_refs"] is not None:
            raw_srefs = raw_p["scene_refs"]
            if not isinstance(raw_srefs, list):
                raise ValueError(f"Page {pid!r} field 'scene_refs' must be a list of scene IDs")
            if role == "conclusion" and len(raw_srefs) > 0:
                raise ValueError(f"Page {pid!r} field 'scene_refs': 'conclusion' pages render headline/takeaway only and do not accept 'scene_refs'")
            seen_sr: set[str] = set()
            norm_sr: list[str] = []
            for item in raw_srefs:
                if not isinstance(item, str) or not item.strip():
                    raise ValueError(f"Page {pid!r} field 'scene_refs' entries must be nonempty strings")
                ref = item.strip()
                if ref in seen_sr:
                    raise ValueError(f"Page {pid!r} field 'scene_refs' contains duplicate scene id {ref!r}")
                if ref not in scenes_by_id:
                    raise ValueError(f"Page {pid!r} field 'scene_refs' references unknown scene id {ref!r} (available: {sorted(scenes_by_id)})")
                if not scenes_by_id[ref]["heading"] or not scenes_by_id[ref]["body"]:
                    raise ValueError(f"Page {pid!r} field 'scene_refs' references scene {ref!r} without 'heading' and 'body'")
                seen_sr.add(ref)
                norm_sr.append(ref)
            p_meta["scene_refs"] = norm_sr
        else:
            p_meta["scene_refs"] = list(copy_scene_ids) if role in ("cover", "evidence") else []

        has_iref_key = "image_ref" in raw_p
        has_irefs_key = "image_refs" in raw_p
        raw_iref = raw_p.get("image_ref")
        raw_irefs = raw_p.get("image_refs")
        # Strict mutual exclusion: both image_ref and image_refs cannot be non-null at the same time
        # (even empty list [] or empty string "" conflicts with the sibling field instead of silently swallowing it)
        if has_iref_key and has_irefs_key and raw_iref is not None and raw_irefs is not None:
            raise ValueError(
                f"Page {pid!r} fields 'image_ref' and 'image_refs' are mutually exclusive; "
                "set the unused field to null or omit it (do not combine image_ref with image_refs, even when empty)"
            )

        p_meta["image_refs"] = []
        if has_irefs_key and raw_irefs is not None:
            if not isinstance(raw_irefs, list):
                raise ValueError(f"Page {pid!r} field 'image_refs' must be a list of 2 scene IDs or null")
            if len(raw_irefs) == 0:
                p_meta["image_ref"], p_meta["image_refs"], p_meta["image_binding"] = None, [], "explicit-none"
            else:
                if role != "evidence":
                    raise ValueError(f"Page {pid!r} field 'image_refs': dual-image comparison is only supported on 'evidence' pages (got role {role!r})")
                if len(raw_irefs) != 2:
                    raise ValueError(f"Page {pid!r} field 'image_refs' must specify exactly 2 ordered image scene IDs (got {len(raw_irefs)})")
                seen_ir: set[str] = set()
                norm_ir: list[str] = []
                for item in raw_irefs:
                    if not isinstance(item, str) or not item.strip():
                        raise ValueError(f"Page {pid!r} field 'image_refs' entries must be nonempty scene ID strings")
                    ref = item.strip()
                    if ref in seen_ir:
                        raise ValueError(f"Page {pid!r} field 'image_refs' contains duplicate scene id {ref!r}")
                    if ref not in scenes_by_id:
                        raise ValueError(f"Page {pid!r} field 'image_refs' references unknown scene id {ref!r} (available: {sorted(scenes_by_id)})")
                    if not scenes_by_id[ref].get("resolved_image"):
                        raise ValueError(f"Page {pid!r} field 'image_refs' points to scene {ref!r}, which has no 'image' file")
                    seen_ir.add(ref)
                    norm_ir.append(ref)
                p_meta["image_ref"], p_meta["image_refs"], p_meta["image_binding"] = None, norm_ir, "explicit-dual"
        elif has_iref_key and raw_iref is not None:
            if isinstance(raw_iref, str) and not raw_iref.strip():
                p_meta["image_ref"], p_meta["image_binding"] = None, "explicit-none"
            elif not isinstance(raw_iref, str):
                raise ValueError(f"Page {pid!r} field 'image_ref' must be a scene id string or null")
            else:
                if role not in ("cover", "evidence"):
                    raise ValueError(
                        f"Page {pid!r} field 'image_ref': {role!r} pages are text-only and do not render images; "
                        f"set 'image_ref': null or bind {raw_iref.strip()!r} on a 'cover' or 'evidence' page"
                    )
                iref = raw_iref.strip()
                if iref not in scenes_by_id:
                    raise ValueError(f"Page {pid!r} field 'image_ref' references unknown scene id {iref!r} (available: {sorted(scenes_by_id)})")
                if not scenes_by_id[iref].get("resolved_image"):
                    raise ValueError(f"Page {pid!r} field 'image_ref' points to scene {iref!r}, which has no 'image' file")
                p_meta["image_ref"], p_meta["image_binding"] = iref, "explicit"
        elif has_iref_key or has_irefs_key:
            p_meta["image_ref"], p_meta["image_binding"] = None, "explicit-none"
        else:
            p_meta["image_ref"], p_meta["image_binding"] = None, ("explicit-none" if role == "interlude" else "implicit")

        if "photo" in raw_p and raw_p["photo"] is not None and role not in ("cover", "evidence"):
            raise ValueError(f"Page {pid!r} field 'photo': {role!r} pages do not support photo framing")
        p_meta["photo_policy"] = _normalize_photo_policy(raw_p.get("photo"), pid=pid, role=role)

        # Optional per-page caption overrides (maps scene_id -> page-local caption without mutating shared scene)
        cap_overrides: dict[str, str] = {}
        if "image_captions" in raw_p and raw_p["image_captions"] is not None:
            raw_ic = raw_p["image_captions"]
            if not isinstance(raw_ic, dict):
                raise ValueError(f"Page {pid!r} field 'image_captions' must be an object mapping scene IDs to nonempty strings")
            if role not in ("cover", "evidence"):
                raise ValueError(f"Page {pid!r} field 'image_captions': {role!r} pages do not render images")
            allowed_imgs = set(p_meta["image_refs"]) | ({p_meta["image_ref"]} if p_meta.get("image_ref") else set())
            for k_sid, v_cap in raw_ic.items():
                if not isinstance(k_sid, str) or not k_sid.strip():
                    raise ValueError(f"Page {pid!r} field 'image_captions' keys must be nonempty scene IDs")
                ks = k_sid.strip()
                if ks not in scenes_by_id:
                    raise ValueError(f"Page {pid!r} field 'image_captions' references unknown scene id {ks!r}")
                if allowed_imgs and ks not in allowed_imgs:
                    raise ValueError(f"Page {pid!r} field 'image_captions' scene id {ks!r} is not bound to this page ({sorted(allowed_imgs)})")
                if not isinstance(v_cap, str) or not v_cap.strip():
                    raise ValueError(f"Page {pid!r} field 'image_captions[{ks!r}]' must be a nonempty string")
                cap_overrides[ks] = v_cap.strip()
        p_meta["image_captions"] = cap_overrides

    # Build exact scene -> page reverse index so callout errors cite true owning page(s) (BC-09)
    scene_to_pages: dict[str, list[str]] = {}
    for p in pages_norm:
        p_id = str(p["id"])
        for sid in list(p.get("scene_refs") or []) + ([p["image_ref"]] if p.get("image_ref") else []) + list(p.get("image_refs") or []):
            if sid:
                lst = scene_to_pages.setdefault(str(sid), [])
                if p_id not in lst:
                    lst.append(p_id)

    def _callout_ctx(sid: str) -> str:
        owners = scene_to_pages.get(sid) or []
        if len(owners) == 1:
            return f"Page {owners[0]!r} (scene {sid!r} field 'callout.image_ref')"
        if len(owners) > 1:
            return f"Pages {owners!r} (scene {sid!r} field 'callout.image_ref')"
        return f"Unreferenced scene {sid!r} field 'callout.image_ref'"

    # Bind callout ownership to a verified image scene (never overlay onto an unrelated photo)
    for sc in scenes:
        co = sc.get("callout")
        if not co:
            continue
        if co.get("image_ref"):
            cref = co["image_ref"]
            if cref not in scenes_by_id:
                raise ValueError(f"{_callout_ctx(sc['id'])}: unknown scene id {cref!r} (available: {sorted(scenes_by_id)})")
            if not scenes_by_id[cref].get("resolved_image"):
                raise ValueError(f"{_callout_ctx(sc['id'])}: scene {cref!r} has no 'image' file")
            sc["callout_image_ref"], sc["callout_ownership"] = cref, "explicit"
        elif sc.get("resolved_image"):
            sc["callout_image_ref"], sc["callout_ownership"] = sc["id"], "own-scene"
        elif len(all_img_ids) == 1:
            sc["callout_image_ref"], sc["callout_ownership"] = all_img_ids[0], "single-image-story"
        else:
            sc["callout_image_ref"], sc["callout_ownership"] = None, "unverified"

    # Only pages that actually render images count toward explicit_bound / used_ids
    explicit_bound: set[str] = set()
    for p in pages_norm:
        if p["role"] not in ("cover", "evidence"):
            continue
        if p.get("image_binding") == "explicit" and p.get("image_ref"):
            explicit_bound.add(p["image_ref"])
        elif p.get("image_binding") == "explicit-dual":
            explicit_bound.update(p.get("image_refs") or [])

    for p_meta in pages_norm:
        if p_meta.get("image_binding") != "implicit":
            continue
        pid, role = p_meta["id"], p_meta["role"]
        if role != "evidence":
            p_meta["image_ref"], p_meta["image_binding"] = None, "none"
        elif len(all_img_ids) == 0:
            p_meta["image_ref"], p_meta["image_binding"] = None, "none-typographic-fallback"
        elif len(all_img_ids) == 1 and all_img_ids[0] not in explicit_bound:
            p_meta["image_ref"], p_meta["image_binding"] = all_img_ids[0], "legacy-single-image-auto"
        elif len(all_img_ids) == 1 and all_img_ids[0] in explicit_bound:
            p_meta["image_ref"], p_meta["image_binding"] = None, "none-used-elsewhere"
        else:
            unused = [sid for sid in all_img_ids if sid not in explicit_bound]
            pick_ex = unused[0] if unused else all_img_ids[0]
            raise ValueError(
                f"Page {pid!r} field 'image_ref': story defines multiple scene images ({all_img_ids}) without explicit selection; "
                f"unused image scene ID(s): {unused}. Set pages[].image_ref (or pages[].image_refs) explicitly "
                f'(e.g. {{"id": "{pid}", "role": "evidence", "image_ref": "{pick_ex}"}}) or set "image_ref": null for text-only.'
            )

    used_ids: set[str] = set()
    for p in pages_norm:
        if p["role"] not in ("cover", "evidence"):
            continue
        bound_here: set[str] = set()
        if p.get("image_ref"):
            used_ids.add(p["image_ref"])
            bound_here.add(p["image_ref"])
        for ir in p.get("image_refs") or []:
            used_ids.add(ir)
            bound_here.add(ir)
        for cap_sid in p.get("image_captions") or {}:
            if cap_sid not in bound_here:
                raise ValueError(
                    f"Page {p['id']!r} field 'image_captions' references scene id {cap_sid!r}, "
                    f"which is not bound as an image on this page (bound: {sorted(bound_here)})"
                )

    board_pages_norm: list[str] | None = None
    if (raw_bp := story.get("board_pages")) is not None:
        valid_pids = {p["id"] for p in pages_norm}
        if not isinstance(raw_bp, list) or len(raw_bp) != 3 or any(not isinstance(x, str) or not x.strip() for x in raw_bp):
            raise ValueError("Story field 'board_pages' must be a list of 3 distinct page ID strings")
        cleaned = [x.strip() for x in raw_bp]
        if len(set(cleaned)) != 3:
            raise ValueError(f"Story field 'board_pages' must contain 3 distinct page IDs (got {cleaned})")
        if missing := [x for x in cleaned if x not in valid_pids]:
            raise ValueError(f"Story field 'board_pages' references unknown page ID(s): {missing} (available: {sorted(valid_pids)})")
        board_pages_norm = cleaned

    return {
        "unused_image_scene_ids": [sid for sid in all_img_ids if sid not in used_ids],
        "board_pages_resolved": board_pages_norm,
    }


def _evaluate_photo_mode(img_scene: dict[str, Any], photo_policy: dict[str, Any], *, pid: str) -> tuple[str, list[dict[str, Any]], dict[str, Any]]:
    """Decide full-bleed vs uncropped split-contain using strict safe-zone whitelist & unified crop tolerance."""
    crop_info: dict[str, Any] = {"axis": "none", "crop_fraction_each_side": 0.0}
    if photo_policy["mode"] != "full-bleed":
        return "split-contain", [], crop_info
    reasons: list[str] = []
    if not photo_policy["allow_full_bleed"]:
        reasons.append("photo.allow_full_bleed is not true")
    tz, sz = photo_policy["text_zone"], photo_policy["subject_safe_zone"]
    if tz == "none":
        reasons.append("photo.text_zone does not declare a reliable quiet zone")
    if not sz:
        reasons.append("photo.subject_safe_zone is empty")
    else:
        occupied = _SAFE_ZONE_QUADRANTS.get(sz.lower())
        if occupied is None:
            reasons.append(f"photo.subject_safe_zone ({sz!r}) is unrecognized and cannot guarantee non-overlap with photo.text_zone ({tz!r})")
        elif tz != "none" and tz in occupied:
            reasons.append(f"photo.text_zone ({tz!r}) overlaps photo.subject_safe_zone ({sz!r})")

    iw, ih = img_scene["dimensions"]
    img_r = iw / ih
    ratio_diff = abs(img_r - CANVAS_RATIO) / CANVAS_RATIO
    exact_16_9 = (iw * CANVAS_H == ih * CANVAS_W)
    if not exact_16_9:
        if not photo_policy["allow_crop"]:
            reasons.append(
                f"image aspect {iw}x{ih} ({img_r:.6f}) is not exact 16:9 ({CANVAS_RATIO:.6f}, diff {ratio_diff * 100:.4f}%) "
                "without photo.allow_crop=true"
            )
        elif img_r < CANVAS_RATIO:
            crop_info = {"axis": "vertical", "crop_fraction_each_side": round((1.0 - img_r / CANVAS_RATIO) * 0.5, 6)}
        else:
            crop_info = {"axis": "horizontal", "crop_fraction_each_side": round((1.0 - CANVAS_RATIO / img_r) * 0.5, 6)}

    if reasons:
        return "split-contain", [{
            "level": "warning", "code": "full_bleed_downgraded_to_split", "page_id": pid, "element": "media",
            "reason": "Full-bleed photo cover downgraded to uncropped split layout: " + "; ".join(reasons),
            "suggestion": "Supply an exact 16:9 photo with explicit photo.allow_full_bleed=true, reliable photo.text_zone, and recognized non-overlapping photo.subject_safe_zone (or set photo.allow_crop=true when cropping is authorized).",
        }], {"axis": "none", "crop_fraction_each_side": 0.0}
    return "full-bleed", [], crop_info


def _fit_contain_box(
    frame_x: float, frame_y: float, frame_w: float, frame_h: float,
    iw: int, ih: int, *, align_x: str = "center", align_y: str = "center",
) -> dict[str, Any]:
    scale = min(frame_w / iw, frame_h / ih)
    w, h = round(iw * scale, 3), round(ih * scale, 3)
    x = round(frame_x if align_x == "left" else (frame_x + frame_w - w if align_x == "right" else frame_x + (frame_w - w) / 2.0), 3)
    y = round(frame_y if align_y == "top" else (frame_y + frame_h - h if align_y == "bottom" else frame_y + (frame_h - h) / 2.0), 3)
    nat_r, ren_r = iw / ih, (w / h if h > 0 else 0.0)
    return {
        "x": x, "y": y, "w": w, "h": h, "natural_w": iw, "natural_h": ih,
        "natural_ratio": round(nat_r, 6), "rendered_ratio": round(ren_r, 6),
        "ratio_rel_error": round(abs(ren_r - nat_r) / nat_r if nat_r > 0 else 0.0, 6),
    }


def missing_asset_brief(story: dict[str, Any], p_meta: dict[str, Any], page_scenes: list[dict[str, Any]]) -> dict[str, str]:
    zh = story.get("lang") == "zh-CN"
    topics = "、".join(sc["heading"] for sc in page_scenes[:2] if sc.get("heading")) or p_meta["headline"]
    if p_meta["role"] == "cover":
        return (
            {"recommended_ratio": "16:9", "composition": "远景主体置于画面右侧 1/3，左下保留低纹理深色安静区供标题与副标题排版",
             "prompt_suggestion": f"围绕「{p_meta['headline']}」的纪实摄影构图，自然光线，主体靠右，左下角留出暗调安静背景，无文字无水印，16:9 横幅"}
            if zh else
            {"recommended_ratio": "16:9", "composition": "Place primary subject in right third with a calm low-texture dark quiet zone at bottom-left for display typography.",
             "prompt_suggestion": f"Documentary photography for '{p_meta['headline']}', natural light, subject anchored right, calm low-contrast negative space at bottom-left, no text or logos, 16:9"}
        )
    return (
        {"recommended_ratio": "3:2", "composition": "完整保留主体边缘与自然投影，单焦点清晰构图，避免裁切关键细节",
         "prompt_suggestion": f"围绕「{topics}」的静物/场景特写摄影，柔和侧光，完整保留主体轮廓与周围留白，无文字无虚构标识，3:2 横幅"}
        if zh else
        {"recommended_ratio": "3:2", "composition": "Preserve full subject silhouette and natural cast shadow with clean framing margins.",
         "prompt_suggestion": f"Close-up editorial photograph illustrating '{topics}', directional natural light, full subject margin preserved, no text or fake logos, 3:2"}
    )


def resolve_slide_runtime_meta(story: dict[str, Any], rec: dict[str, Any]) -> dict[str, Any]:
    """Hydrate runtime slide metadata (including base64 `bg_image` & `bg_alt`) without bloating JSON manifests."""
    raw_meta = rec.get("slide_meta")
    if not isinstance(raw_meta, dict) or not raw_meta:
        return {}
    out = {k: v for k, v in raw_meta.items() if k != "bg_image_ref"}
    if bg_ref := raw_meta.get("bg_image_ref"):
        sc = next((s for s in (story.get("scenes_resolved") or []) if s.get("id") == bg_ref), None)
        if sc and sc.get("resolved_image"):
            out["bg_image"] = sc["resolved_image"]
            if sc.get("alt") and not out.get("bg_alt"):
                out["bg_alt"] = sc["alt"]
    return out


def extract_narrative_photo_seed_hex(story: dict[str, Any]) -> str | None:
    """Derive a restrained, gallery-friendly accent seed color from the narrative story's primary photograph.

    Uses Pillow when installed (via `tobytes()` to avoid Pillow 14 deprecation warnings) and falls back
    deterministically to warm neutral stone `#57534e` when Pillow is unavailable.
    """
    if story.get("kind") != "narrative" or not story.get("has_images"):
        return None
    scenes_by_id = {sc["id"]: sc for sc in (story.get("scenes_resolved") or [])}
    primary: dict[str, Any] | None = None
    for p_meta in story.get("pages_resolved") or []:
        if (iref := p_meta.get("image_ref")) and (sc := scenes_by_id.get(iref)) and sc.get("resolved_image"):
            primary = sc
            break
    if primary is None:
        primary = next((sc for sc in (story.get("scenes_resolved") or []) if sc.get("resolved_image")), None)
    if primary is None:
        return None
    if _PILImage is None:
        return "#57534e"
    data_uri = str(primary.get("resolved_image") or "")
    if ";base64," not in data_uri:
        return "#57534e"
    try:
        blob = base64.b64decode(data_uri.split(";base64,", 1)[1], validate=True)
        with _PILImage.open(io.BytesIO(blob)) as im:
            raw_rgb = im.convert("RGB").resize((48, 48), _PILImage.Resampling.BILINEAR).tobytes()
    except Exception:
        return "#57534e"
    wr = wg = wb = wsum = 0.0
    for i in range(0, len(raw_rgb), 3):
        r, g, b = raw_rgb[i], raw_rgb[i + 1], raw_rgb[i + 2]
        _, s, v = colorsys.rgb_to_hsv(r / 255.0, g / 255.0, b / 255.0)
        if v < 0.12 or v > 0.92:
            continue
        w = 0.15 + min(s, 0.65) * 2.2
        wr += r * w
        wg += g * w
        wb += b * w
        wsum += w
    if wsum <= 0.0:
        return "#57534e"
    ar, ag, ab = wr / wsum, wg / wsum, wb / wsum
    h, l, s = colorsys.rgb_to_hls(ar / 255.0, ag / 255.0, ab / 255.0)
    rr, gg, bb = colorsys.hls_to_rgb(h, l, min(s, 0.45))
    return f"#{int(round(rr * 255)):02x}{int(round(gg * 255)):02x}{int(round(bb * 255)):02x}"


def _fit_dual_shared_height_boxes(
    area_x: float, area_y: float, area_w: float, max_h: float, gap: float,
    dims1: list[int], dims2: list[int], *, align_y: str = "top",
) -> tuple[dict[str, Any], dict[str, Any], float]:
    """Place two photos of differing aspect ratios on an exact shared visual height & baseline without stretching."""
    iw1, ih1 = dims1
    iw2, ih2 = dims2
    r1, r2 = iw1 / ih1, iw2 / ih2
    avail_w = max(120.0, area_w - gap)
    h = round(min(max_h, avail_w / (r1 + r2)), 3)
    w1, w2 = round(h * r1, 3), round(h * r2, 3)
    y = round(area_y if align_y == "top" else area_y + (max_h - h) / 2.0, 3)
    x1 = round(area_x, 3)
    x2 = round(area_x + w1 + gap, 3)
    b1 = {
        "x": x1, "y": y, "w": w1, "h": h, "natural_w": iw1, "natural_h": ih1,
        "natural_ratio": round(r1, 6), "rendered_ratio": round(w1 / h, 6),
        "ratio_rel_error": round(abs((w1 / h) - r1) / r1, 6),
    }
    b2 = {
        "x": x2, "y": y, "w": w2, "h": h, "natural_w": iw2, "natural_h": ih2,
        "natural_ratio": round(r2, 6), "rendered_ratio": round(w2 / h, 6),
        "ratio_rel_error": round(abs((w2 / h) - r2) / r2, 6),
    }
    return b1, b2, h


def select_board_page_indices(story: dict[str, Any], *, explicit_ids: list[str] | None = None) -> list[int]:
    """Choose the 3 canonical board showcase page indices deterministically.

    Priority:
      1. Explicit 3 distinct page IDs (`explicit_ids` CLI override or `story["board_pages_resolved"]`).
      2. If deck has <= 3 pages, show all pages in order.
      3. Otherwise: first page, most information-complex inner page (dual-image > single-image > pure-text;
         earliest index breaks ties), and last page.
    """
    pages = story.get("pages_resolved") or []
    n = len(pages)
    pid_to_idx = {p["id"]: i for i, p in enumerate(pages)}
    chosen_ids = explicit_ids if explicit_ids is not None else story.get("board_pages_resolved")
    if chosen_ids is not None:
        if len(chosen_ids) != 3 or len(set(chosen_ids)) != 3:
            raise ValueError(f"--board-pages / board_pages must specify 3 distinct page IDs (got {chosen_ids})")
        missing = [pid for pid in chosen_ids if pid not in pid_to_idx]
        if missing:
            raise ValueError(f"--board-pages references unknown page ID(s): {missing} (available: {sorted(pid_to_idx)})")
        return [pid_to_idx[pid] for pid in chosen_ids]
    if n <= 3:
        return list(range(n))

    def _inner_rank(idx: int) -> tuple[int, int]:
        p = pages[idx]
        if len(p.get("image_refs") or []) >= 2:
            return (0, idx)
        if p.get("image_ref"):
            return (1, idx)
        return (2, idx)

    best_inner = min(range(1, n - 1), key=_inner_rank)
    return [0, best_inner, n - 1]


def cap_page_scenes_for_capacity(
    page_scenes: list[dict[str, Any]], *, max_items: int, pid: str, layout_label: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Separate story scene pool (1-12) from single-page layout capacity with explicit diagnostics."""
    if not page_scenes:
        return [], [{
            "level": "info", "code": "empty_scene_refs", "page_id": pid, "element": "narrative",
            "reason": f"Page {pid!r} has empty scene_refs; rendered without scene detail items.",
        }]
    if len(page_scenes) <= max_items:
        return list(page_scenes), []
    omitted = [sc["id"] for sc in page_scenes[max_items:]]
    return list(page_scenes[:max_items]), [{
        "level": "warning", "code": "scene_refs_exceeds_page_capacity", "page_id": pid, "element": "narrative",
        "requested_count": len(page_scenes), "rendered_count": max_items, "omitted_scene_ids": omitted,
        "reason": f"Page {pid!r} references {len(page_scenes)} scenes, exceeding {layout_label} single-page capacity ({max_items}); rendered first {max_items} scenes to prevent canvas overflow.",
        "suggestion": "Split additional scenes across multiple pages or narrow pages[].scene_refs.",
    }]
