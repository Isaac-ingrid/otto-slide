#!/usr/bin/env python3
"""Pure-Python 3.10+ zero-dependency SVG QR Code compiler (Byte mode, Version 1-6, ECC Level M).

Expands `<svg data-qr="..." class="...">` at build time into an accessible offline vector matrix
using a single compound `<path d="M...h...v1h-...z"/>` plus one background `<rect>` (2 PPTX shapes).
"""
from __future__ import annotations

import html as html_lib
import re

# Version 1..6 Level M: (total_data_cw, ec_cw_per_blk, g1_blks, g1_cw, g2_blks, g2_cw)
_V_PARAMS_M: dict[int, tuple[int, int, int, int, int, int]] = {
    1: (16, 10, 1, 16, 0, 0), 2: (28, 16, 1, 28, 0, 0), 3: (44, 26, 1, 44, 0, 0),
    4: (64, 18, 2, 32, 0, 0), 5: (86, 24, 2, 43, 0, 0), 6: (108, 16, 4, 27, 0, 0),
}
_ALIGN_POS: dict[int, tuple[int, ...]] = {1: (), 2: (6, 18), 3: (6, 22), 4: (6, 26), 5: (6, 30), 6: (6, 34)}
_CONSUMED_QR_ATTRS = frozenset({"data-qr", "data-qr-fg", "data-qr-bg", "data-qr-title", "viewbox", "role", "aria-labelledby"})

_GF_EXP, _GF_LOG, _v = [0] * 512, [0] * 256, 1
for _i in range(255):
    _GF_EXP[_i], _GF_LOG[_v] = _v, _i
    _v = (_v << 1) ^ (0x11D if (_v & 0x80) else 0)
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    return 0 if (a == 0 or b == 0) else _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_encode(data: list[int], ec_len: int) -> list[int]:
    gen = [1]
    for i in range(ec_len):
        nxt = [0] * (len(gen) + 1)
        for j, c in enumerate(gen):
            nxt[j] ^= c
            nxt[j + 1] ^= _gf_mul(c, _GF_EXP[i])
        gen = nxt
    rem = [0] * ec_len
    for byte in data:
        f = byte ^ rem[0]
        rem = rem[1:] + [0]
        if f:
            for j in range(ec_len):
                rem[j] ^= _gf_mul(gen[j + 1], f)
    return rem


def _pick_version(n_bytes: int) -> int:
    for ver, (cap_cw, *_) in _V_PARAMS_M.items():
        if n_bytes + 2 <= cap_cw:
            return ver
    raise ValueError(f"QR payload too long ({n_bytes} bytes); max supported for Version 6-M is 106 bytes")


def _encode_codewords(payload: bytes, ver: int) -> list[int]:
    total_cw, ec_len, g1_b, g1_cw, g2_b, g2_cw = _V_PARAMS_M[ver]
    bits = [0, 1, 0, 0] + [(len(payload) >> s) & 1 for s in range(7, -1, -1)]
    for b in payload:
        bits.extend((b >> s) & 1 for s in range(7, -1, -1))
    bits.extend([0] * min(4, total_cw * 8 - len(bits)))
    while len(bits) % 8:
        bits.append(0)
    data = [sum(bits[i + k] << (7 - k) for k in range(8)) for i in range(0, len(bits), 8)]
    while len(data) < total_cw:
        data.append(0xEC if (len(data) - (len(bits) // 8)) % 2 == 0 else 0x11)
    d_blks, e_blks, pos = [], [], 0
    for cnt, cw in ((g1_b, g1_cw), (g2_b, g2_cw)):
        for _ in range(cnt):
            blk = data[pos : pos + cw]
            pos += cw
            d_blks.append(blk)
            e_blks.append(_rs_encode(blk, ec_len))
    out = [b[col] for col in range(max(len(b) for b in d_blks)) for b in d_blks if col < len(b)]
    out.extend(e[col] for col in range(ec_len) for e in e_blks)
    return out


def _format_bits_m(mask_id: int) -> int:
    data = mask_id & 0b111  # ECC Level M = 00
    rem = data << 10
    for s in range(14, 9, -1):
        if (rem >> s) & 1:
            rem ^= 0x537 << (s - 10)
    return ((data << 10) | rem) ^ 0x5412


def _build_base_matrix(ver: int) -> tuple[list[list[int]], list[list[bool]]]:
    n = 17 + 4 * ver
    grid, func = [[0] * n for _ in range(n)], [[False] * n for _ in range(n)]

    def _set(r: int, c: int, val: bool) -> None:
        if 0 <= r < n and 0 <= c < n:
            grid[r][c], func[r][c] = int(val), True

    for top, left in ((0, 0), (0, n - 7), (n - 7, 0)):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                in_7 = 0 <= dr <= 6 and 0 <= dc <= 6
                _set(top + dr, left + dc, in_7 and (dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4)))
    for i in range(8, n - 8):
        _set(6, i, i % 2 == 0)
        _set(i, 6, i % 2 == 0)
    for cy in _ALIGN_POS[ver]:
        for cx in _ALIGN_POS[ver]:
            if (cy <= 8 and cx <= 8) or (cy <= 8 and cx >= n - 9) or (cy >= n - 9 and cx <= 8):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    _set(cy + dr, cx + dc, max(abs(dr), abs(dc)) in (0, 2))
    for i in range(9):
        if i != 6:
            _set(8, i, False)
            _set(i, 8, False)
    for i in range(8):
        _set(8, n - 1 - i, False)
        _set(n - 1 - i, 8, False)
    _set(n - 8, 8, True)
    return grid, func


def _write_format(grid: list[list[int]], mask_id: int) -> None:
    n, fb = len(grid), _format_bits_m(mask_id)
    for i in range(6):
        grid[8][i] = (fb >> (14 - i)) & 1
        grid[5 - i][8] = (fb >> (5 - i)) & 1
    grid[8][7], grid[8][8], grid[7][8] = (fb >> 8) & 1, (fb >> 7) & 1, (fb >> 6) & 1
    for i in range(7):
        grid[n - 1 - i][8] = (fb >> (14 - i)) & 1
    for i in range(8):
        grid[8][n - 8 + i] = (fb >> (7 - i)) & 1


def _mask_bit(m: int, r: int, c: int) -> bool:
    if m == 0: return (r + c) % 2 == 0
    if m == 1: return r % 2 == 0
    if m == 2: return c % 3 == 0
    if m == 3: return (r + c) % 3 == 0
    if m == 4: return ((r // 2) + (c // 3)) % 2 == 0
    if m == 5: return (r * c) % 2 + (r * c) % 3 == 0
    if m == 6: return ((r * c) % 2 + (r * c) % 3) % 2 == 0
    return ((r + c) % 2 + (r * c) % 3) % 2 == 0


def _penalty(grid: list[list[int]]) -> int:
    n, score = len(grid), 0
    p1, p2 = [1, 0, 1, 1, 1, 0, 1, 0, 0, 0, 0], [0, 0, 0, 0, 1, 0, 1, 1, 1, 0, 1]
    for ln in list(grid) + [[grid[r][c] for r in range(n)] for c in range(n)]:
        val, run = ln[0], 1
        for x in ln[1:]:
            if x == val:
                run += 1
            else:
                if run >= 5:
                    score += 3 + run - 5
                val, run = x, 1
        if run >= 5:
            score += 3 + run - 5
        for idx in range(n - 10):
            if ln[idx : idx + 11] in (p1, p2):
                score += 40
    for r in range(n - 1):
        for c in range(n - 1):
            if grid[r][c] == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1]:
                score += 3
    return score + int(abs((sum(sum(row) for row in grid) * 100.0) / (n * n) - 50.0) // 5) * 10


def encode_qr_matrix(text: str) -> list[list[int]]:
    """Encode UTF-8 text (<= 106 bytes) into a square 0/1 QR matrix (Version 1-6, ECC M)."""
    if not text:
        raise ValueError("QR payload text must not be empty")
    payload = text.encode("utf-8")
    bits = [(cw >> s) & 1 for cw in _encode_codewords(payload, _pick_version(len(payload))) for s in range(7, -1, -1)]
    base, func = _build_base_matrix(_pick_version(len(payload)))
    n, b_idx, up, col = len(base), 0, True, len(base) - 1
    while col > 0:
        if col == 6:
            col -= 1
        for r in (range(n - 1, -1, -1) if up else range(n)):
            for dc in (0, -1):
                if not func[r][col + dc]:
                    base[r][col + dc] = bits[b_idx] if b_idx < len(bits) else 0
                    b_idx += 1
        up, col = not up, col - 2
    best: list[list[int]] = []
    best_sc = 10**9
    for m_id in range(8):
        cand = [[base[r][c] ^ int(not func[r][c] and _mask_bit(m_id, r, c)) for c in range(n)] for r in range(n)]
        _write_format(cand, m_id)
        sc = _penalty(cand)
        if sc < best_sc:
            best_sc, best = sc, cand
    return best


def render_qr_svg(
    text: str, *, id_prefix: str = "otto-qr", cls: str = "vs-qr-box", style: str = "",
    quiet_zone: int = 2, fg: str = "#111827", bg: str = "#FFFFFF", title: str | None = None,
    extra_attrs: list[tuple[str, str]] | None = None,
) -> str:
    """Render an accessible 2-shape (`<rect>` + single compound `<path>`) SVG QR code."""
    mat = encode_qr_matrix(text)
    n, qz = len(mat), max(1, int(quiet_zone))
    vb = n + qz * 2
    segs: list[str] = []
    for r, row in enumerate(mat):
        c = 0
        while c < n:
            if row[c]:
                run = 1
                while c + run < n and row[c + run]:
                    run += 1
                segs.append(f"M{c + qz} {r + qz}h{run}v1h-{run}z")
                c += run
            else:
                c += 1
    tid, did = f"{id_prefix}-t", f"{id_prefix}-d"
    cap = (title or "离线矢量二维码").strip()[:56]
    desc = f"QR Code matrix ({n}x{n}, ECC Level M) encoding offline target reference."
    attr_parts = [*( [f'class="{html_lib.escape(cls, quote=True)}"'] if cls else [] ), *( [f'style="{html_lib.escape(style, quote=True)}"'] if style else [] )]
    attr_parts.extend(f'{ak}="{html_lib.escape(av, quote=True)}"' for ak, av in (extra_attrs or []))
    a_prefix = (" " + " ".join(attr_parts)) if attr_parts else ""
    return (
        f'<svg{a_prefix} viewBox="0 0 {vb} {vb}" role="img" aria-labelledby="{html_lib.escape(tid, quote=True)} {html_lib.escape(did, quote=True)}">'
        f'<title id="{html_lib.escape(tid, quote=True)}">{html_lib.escape(cap)}</title>'
        f'<desc id="{html_lib.escape(did, quote=True)}">{html_lib.escape(desc)}</desc>'
        f'<rect x="0" y="0" width="{vb}" height="{vb}" rx="1.5" fill="{html_lib.escape(bg, quote=True)}" stroke="var(--border)" stroke-width="0.35"/>'
        f'<path d="{" ".join(segs)}" fill="{html_lib.escape(fg, quote=True)}"/></svg>'
    )


_DATA_QR_RE = re.compile(r"<svg\b([^>]*?\bdata-qr\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s\"'=<>`]+))[^>]*?)(?:/>|>\s*</svg>)", re.I | re.S)
_ATTR_RE = re.compile(r'([a-zA-Z0-9_:-]+)\s*(?:=\s*(?:"([^"]*)"|\'([^\']*)\'|([^\s"\'=<>`]+)))?')


def expand_data_qrs(raw_html: str, *, slide_num: int = 1) -> str:
    if not raw_html or "data-qr" not in raw_html.lower():
        return raw_html
    seq = 0

    def _repl(m: re.Match[str]) -> str:
        nonlocal seq
        seq += 1
        raw_p = m.group(2) if m.group(2) is not None else (m.group(3) if m.group(3) is not None else (m.group(4) or ""))
        payload = html_lib.unescape(raw_p).strip()
        if not payload:
            raise ValueError(f"slide {slide_num}: <svg data-qr> attribute must not be empty")
        parsed_attrs = [(k, html_lib.unescape(v1 if v1 != "" else (v2 if v2 != "" else v3))) for k, v1, v2, v3 in _ATTR_RE.findall(m.group(1) or "")]
        amap = {k.lower(): v for k, v in parsed_attrs}
        passthrough = [(k, v) for k, v in parsed_attrs if k.lower() not in _CONSUMED_QR_ATTRS and k.lower() not in ("class", "style")]
        return render_qr_svg(
            payload, id_prefix=amap.get("id", "").strip() or f"s{slide_num}-qr{seq}",
            cls=amap["class"] if "class" in amap else "vs-qr-box", style=amap.get("style", ""),
            fg=amap.get("data-qr-fg", "#111827"), bg=amap.get("data-qr-bg", "#FFFFFF"),
            title=amap.get("data-qr-title") or "扫描或访问项目链接", extra_attrs=passthrough,
        )

    return _DATA_QR_RE.sub(_repl, raw_html)
