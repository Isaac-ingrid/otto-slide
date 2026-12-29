#!/usr/bin/env python3
"""Deterministic CJK/mixed-copy tokenization, semantic line-fit ladder, and DOM/static fit checks.

Pure Python 3.10+ standard library. Implements v0.6.0 M1 typography safeguards:
  1. Protected token spans (explicit terms, year/quarter ranges, qualified numbers + units,
     book titles, and contiguous Latin/code identifiers) plus CJK Kinsoku punctuation rules.
  2. Deterministic 4-step fit ladder:
       semantic_wrap -> expand_title_zone -> long_title_layout -> font_scale_ladder
     preserving verbatim copy under `copy_policy='strict'` and recording `rewrite_diff` under `'editable'`.
  3. Dual-path fit measurement: headless Chrome/Edge via `_cdp_dom.CdpBrowserSession` across
     `1440x900`, `1280x650`, and zoom modal, or honest `estimated` fallback when browser is unavailable.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import tempfile
from typing import Any

import _cdp_dom as cdp_dom
import _runtime_utils as ru
from _svg_guards import estimate_char_width_px

NO_LINE_START = frozenset("，。、；：？！）》】」』”’—…·%‰℃,.;:?!)]}")
NO_LINE_END = frozenset("（《【「『“‘([{¥$€£")
CLAUSE_AFTER = frozenset("，、；：—）》《】？！ ")
CLAUSE_BEFORE = frozenset("与及和或并向对从在按但而")

_PROTECTED_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"《[^》]{1,48}》"),
    re.compile(r"\d{4}\s*[—–\-~至到]\s*\d{2,4}\s*(?:年(?:度)?|Q[1-4])?"),
    re.compile(r"\d{4}\s*(?:年(?:度)?|Q[1-4])"),
    re.compile(
        r"(?:超|近|约|逾|达|不足|至少|≥|<=|>=|<|>|[+\-±])?\s*"
        r"\d[\d,]*(?:\.\d+)?\s*(?:万亿|亿|万|千|百)?\s*"
        r"(?:辆|台|人|次|项|页|倍|%|‰|℃|个百分点|分钟|毫秒|小时|秒|个月|元|天|家|日|月|[a-zA-Zμ]+|:1)"
    ),
    re.compile(r"[<>]?[A-Za-z0-9][A-Za-z0-9._%+:/\-<>]+"),
)
_CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_EDITABLE_YEAR_PREFIX_RE = re.compile(r"^(\d{4}\s*[—–\-~至到]\s*\d{2,4}\s*年)\s*(.+)$")
_EDITABLE_TAIL_SPLIT_RE = re.compile(r"^(.{6,}?)(?:与|及)([^与及]{4,}(?:展望|分析|路径|策略|演进))$")

COVER_FONT_LADDER: tuple[int, ...] = (84, 76, 68, 60, 54, 48, 44)
SECTION_FONT_LADDER: tuple[int, ...] = (60, 52, 46, 42, 38, 34)


@dataclass(frozen=True)
class FitPlan:
    role: str
    original_text: str
    rendered_text: str
    lines: tuple[str, ...]
    font_size_px: int
    line_height: float
    max_width_px: int
    max_height_px: int
    layout_variant: str
    fit_status: str  # "passed" | "warning" | "blocked"
    attempted_fixes: tuple[str, ...]
    diagnostics: tuple[dict[str, Any], ...]
    rewrite_diff: dict[str, Any] | None = None


def verify_locked_copy_integrity(original: str, rendered_lines: list[str] | tuple[str, ...]) -> bool:
    return "".join(original.split()) == "".join("".join(rendered_lines).split())


def extract_protected_spans(text: str, protected_terms: list[str] | tuple[str, ...] = ()) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for term in sorted({t.strip() for t in protected_terms if isinstance(t, str) and t.strip()}, key=len, reverse=True):
        pos = 0
        while (idx := text.find(term, pos)) >= 0:
            spans.append((idx, idx + len(term)))
            pos = idx + len(term)
    for pat in _PROTECTED_PATTERNS:
        for m in pat.finditer(text):
            s, e = m.span()
            if e > s and text[s:e].strip():
                spans.append((s, e))
    spans.sort(key=lambda item: (item[0], -(item[1] - item[0])))
    merged: list[tuple[int, int]] = []
    for s, e in spans:
        if not merged or s >= merged[-1][1]:
            merged.append((s, e))
        elif e > merged[-1][1]:
            merged[-1] = (merged[-1][0], e)
    return merged


def tokenize_cjk_aware(text: str, protected_terms: list[str] | tuple[str, ...] = ()) -> list[str]:
    clean = " ".join(text.replace("\r", "\n").split())
    if not clean:
        return []
    raw_units: list[str] = []
    pos = 0
    for s, e in extract_protected_spans(clean, protected_terms):
        while pos < s:
            raw_units.append(clean[pos])
            pos += 1
        raw_units.append(clean[s:e])
        pos = e
    while pos < len(clean):
        raw_units.append(clean[pos])
        pos += 1

    merged: list[str] = []
    carry = ""
    for unit in raw_units:
        if unit == " ":
            if merged and not merged[-1].endswith(" "):
                merged[-1] += " "
            continue
        cur = carry + unit
        carry = ""
        if len(cur) == 1 and cur in NO_LINE_END:
            carry = cur
        elif merged and len(cur) == 1 and cur in NO_LINE_START:
            merged[-1] += cur
        else:
            merged.append(cur)
    if carry:
        merged[-1] = (merged[-1] + carry) if merged else carry
    return merged


def estimate_span_px(unit: str, fs_px: float, *, bold: bool = True) -> float:
    raw = sum(estimate_char_width_px(ch, fs_px, bold=bold) for ch in unit)
    return raw * (1.05 if _CJK_RE.search(unit) else 1.02)


def heading_pair(text: str, size: int, width: int, *, bold: bool, protected_terms=()):
    """Prefer an authored boundary over a mid-word wrap in a two-line heading."""
    tokens = tokenize_cjk_aware(text, protected_terms)
    choices = []
    for i, token in enumerate(tokens[:-1], 1):
        if not token.endswith((" ", "，", "。", "：", "；", "、", "！", "？", ",", ":", ";")):
            continue
        left, right = "".join(tokens[:i]).strip(), "".join(tokens[i:]).strip()
        if not left or not right or left[-1] in NO_LINE_END or right[0] in NO_LINE_START:
            continue
        widths = [estimate_span_px(s, 1, bold=bold) for s in (left, right)]
        if min(widths) < .36 * max(widths):
            continue
        fit = min(size, int(width * .96 / max(widths)))
        if fit >= size * .75:
            choices.append((abs(widths[0]-widths[1]), fit, [left, right]))
    if choices:
        _, font, pair = min(choices, key=lambda c: c[0])
        return pair, font
    return None


def wrap_semantic_lines(
    text: str, fs_px: float, box_w_px: float, *,
    protected_terms: list[str] | tuple[str, ...] = (), bold: bool = True,
) -> tuple[list[str], bool]:
    # Keep common reporting terms intact when balancing Chinese headings.
    units = tokenize_cjk_aware(text, (*protected_terms, "销量", "增长", "趋势", "市场", "分析",
                                      "展望", "方案", "产品", "用户", "数据", "研发", "技术", "架构", "运行时", "流水线", "校验"))
    if not units:
        return [""], False
    widths = [estimate_span_px(u, fs_px, bold=bold) for u in units]
    total_w = sum(widths)
    if total_w <= box_w_px:
        return ["".join(units).strip()], False

    exp_u: list[str] = []
    exp_w: list[float] = []
    broke_protected = False
    for u, w in zip(units, widths):
        if w <= box_w_px or len(u) <= 1:
            exp_u.append(u)
            exp_w.append(w)
        else:
            broke_protected = True
            for ch in u:
                exp_u.append(ch)
                exp_w.append(estimate_span_px(ch, fs_px, bold=bold))

    n = len(exp_u)
    ideal_w = total_w / max(2, int((total_w / max(120.0, box_w_px)) + 0.999))
    dp = [1e18] * (n + 1)
    nxt = [n] * (n + 1)
    dp[n] = 0.0
    for i in range(n - 1, -1, -1):
        line_w = 0.0
        for j in range(i + 1, n + 1):
            add_w = exp_w[j - 1] - (estimate_span_px(" ", fs_px, bold=bold) if (j == n and exp_u[j - 1].endswith(" ")) else 0.0)
            line_w += add_w
            if line_w > box_w_px and j > i + 1:
                break
            over = (1e9 + (line_w - box_w_px) * 1e4) if (line_w > box_w_px and j == i + 1) else 0.0
            is_last = j == n
            ln_txt = "".join(exp_u[i:j]).strip()
            widow = 4200.0 if (is_last and i > 0 and 0 < len(ln_txt) <= 2 and len(_CJK_RE.findall(ln_txt)) <= 2) else 0.0
            bal = ((box_w_px - line_w) / max(1.0, box_w_px)) ** 2 * (180.0 if is_last else 640.0)
            tgt = ((line_w - ideal_w) / max(1.0, box_w_px)) ** 2 * 320.0
            bonus = 0.0
            if not is_last:
                if (ln_txt[-1:] in CLAUSE_AFTER) or ln_txt.endswith("年"):
                    bonus -= 95.0
                if exp_u[j].lstrip()[:1] in CLAUSE_BEFORE:
                    bonus -= 85.0
            cost = over + widow + bal + tgt + bonus + 90.0 + dp[j]
            if cost < dp[i]:
                dp[i], nxt[i] = cost, j

    lines: list[str] = []
    cur = 0
    while cur < n:
        j = max(cur + 1, nxt[cur])
        lines.append("".join(exp_u[cur:j]).strip())
        cur = j
    return [ln for ln in lines if ln] or [text.strip()], broke_protected


def fit_single_line_font_px(text: str, max_fs: int, min_fs: int, avail_w_px: float) -> int:
    for fs in range(max_fs, min_fs - 1, -2):
        if estimate_span_px(text, float(fs), bold=True) <= avail_w_px:
            return fs
    return min_fs


def propose_editable_title_split(title: str, kicker: str, subtitle: str) -> dict[str, Any] | None:
    clean = " ".join(title.split())
    if len(clean) < 18:
        return None
    eyebrow: str | None = None
    working = clean
    if m_yr := _EDITABLE_YEAR_PREFIX_RE.match(working):
        eyebrow, working = m_yr.group(1).strip(), m_yr.group(2).strip()
    sub_add: str | None = None
    if m_tail := _EDITABLE_TAIL_SPLIT_RE.match(working):
        working, tail_raw = m_tail.group(1).strip(), m_tail.group(2).strip()
        sub_add = f"下一步如何分析{tail_raw[:-4]}" if tail_raw.endswith("分析展望") else tail_raw
    if working == clean:
        return None
    return {
        "changed": True,
        "original_title": clean,
        "display_title": working,
        "original_kicker": kicker,
        "display_kicker": f"{kicker} · {eyebrow}" if (eyebrow and eyebrow not in kicker) else kicker,
        "original_subtitle": subtitle,
        "display_subtitle": f"{sub_add}。{subtitle}" if (sub_add and sub_add not in subtitle) else subtitle,
        "extracted_eyebrow": eyebrow,
        "extracted_subhead": sub_add,
    }


def plan_headline_fit(
    text: str, *, page_id: str, role: str = "cover", direction: str = "swiss-research",
    copy_policy: str = "strict", protected_terms: list[str] | tuple[str, ...] = (),
    kicker: str = "", subtitle: str = "",
    box_w_override: int | None = None, max_h_override: int | None = None,
    font_ladder_override: tuple[int, ...] | None = None,
) -> FitPlan:
    is_cover = role == "cover"
    line_h = 1.18 if _CJK_RE.search(text) else 1.12
    if is_cover:
        base_w = {"editorial": 940, "swiss-research": 1320, "stage": 1400}.get(direction, 1200)
        exp_w, wide_w, base_h, wide_h = min(1600, base_w + 220), 1640, 330, 410
    elif role == "conclusion" and direction == "editorial":
        base_w, exp_w, wide_w, base_h, wide_h = 840, 880, 900, 210, 260
    else:
        base_w, exp_w, wide_w, base_h, wide_h = 1280, 1480, 1540, 150, 210
    ladder = COVER_FONT_LADDER if is_cover else SECTION_FONT_LADDER

    if role == "conclusion":
        ladder = ((54, 52, 46, 42, 38, 34) if direction == "editorial" else (84, 76, 68) + SECTION_FONT_LADDER)
        base_h, wide_h = 240, 320
    if box_w_override is not None:
        bw = max(240, int(box_w_override))
        base_w, exp_w, wide_w = bw, bw, bw
    if max_h_override is not None:
        mh = max(84, int(max_h_override))
        base_h, wide_h = mh, mh
    if font_ladder_override is not None:
        ladder = tuple(int(x) for x in font_ladder_override)
    working = " ".join(text.split())
    rewrite_diff = propose_editable_title_split(working, kicker, subtitle) if (copy_policy == "editable" and is_cover) else None
    if rewrite_diff:
        working = rewrite_diff["display_title"]

    stages: list[tuple[str, str, int, int, int, int]] = [
        ("semantic_wrap", "standard", base_w, base_h, ladder[0], 3 if is_cover else 2),
        ("expand_title_zone", "expanded", exp_w, min(wide_h, base_h + 40) if max_h_override is not None else (base_h + 40), ladder[0], 3 if is_cover else 2),
    ]
    if is_cover and box_w_override is None:
        stages.append(("long_title_layout", "wide-stacked", wide_w, wide_h, ladder[1] if len(ladder) > 1 else ladder[0], 3))
    for fs in ladder[1:]:
        stages.append(("font_scale_ladder", "wide-stacked" if (is_cover and box_w_override is None) else "expanded", wide_w, wide_h, fs, 4 if is_cover else 3))

    attempts: list[str] = []
    chosen: tuple[list[str], str, int, int, int] | None = None
    for fix_name, variant, box_w, max_h, fs, max_lines in stages:
        if fix_name not in attempts:
            attempts.append(fix_name)
        lines, broke = wrap_semantic_lines(working, fs, box_w, protected_terms=protected_terms, bold=True)
        max_lw = max((estimate_span_px(ln, fs, bold=True) for ln in lines), default=0.0)
        if len(lines) <= max_lines and (len(lines) * fs * line_h) <= max_h and max_lw <= box_w + 1.5 and not broke:
            chosen = (lines, variant, box_w, max_h, fs)
            break

    diags: list[dict[str, Any]] = []
    if chosen is not None:
        lines, variant, box_w, max_h, fs = chosen
        status = "passed"
        if len(lines) >= 2 and len(_CJK_RE.findall(working)) > 8 and 0 < len(lines[-1].strip()) <= 2:
            status = "warning"
            diags.append({
                "level": "warning", "code": "widow_last_line", "page_id": page_id, "element": "headline",
                "reason": f"Last line has {len(lines[-1].strip())} char(s): {lines[-1]!r}",
                "attempted_fixes": list(attempts), "suggestion": "Review line break or mark short slogan exception.",
            })
        if copy_policy == "strict" and not verify_locked_copy_integrity(text, lines):
            status = "blocked"
            diags.append({
                "level": "blocking", "code": "locked_copy_mutated", "page_id": page_id, "element": "headline",
                "reason": "Strict copy policy detected character drift.", "attempted_fixes": list(attempts),
                "suggestion": "Restore exact source text.",
            })
        return FitPlan(role, text, working, tuple(lines), fs, line_h, box_w, max_h, variant, status, tuple(attempts), tuple(diags), rewrite_diff)

    floor_fs = ladder[-1]
    lines, broke = wrap_semantic_lines(working, floor_fs, wide_w, protected_terms=protected_terms, bold=True)
    diags.append({
        "level": "blocking", "code": "headline_overflow", "page_id": page_id, "element": "headline",
        "reason": "Protected token exceeds width" if broke else f"Requires {len(lines)} lines at {floor_fs}px (> {wide_h}px safe zone)",
        "attempted_fixes": list(attempts),
        "suggestion": "Set copy_policy='editable' to split eyebrow/subtitle, shorten headline, or split across two slides.",
    })
    return FitPlan(
        role, text, working, tuple(lines), floor_fs, line_h, wide_w, wide_h,
        "wide-stacked" if is_cover else "expanded", "blocked", tuple(attempts), tuple(diags), rewrite_diff,
    )


_DOM_FIT_AUDIT_JS = """(viewName) => {
  const slides = [];
  document.querySelectorAll('.slide[data-page], section.slide[data-slide]').forEach((sl) => {
    if (viewName === 'zoom-modal' && !sl.closest('dialog')) return;
    let sr = sl.getBoundingClientRect();
    let tempActivated = false;
    if ((sr.width < 4 || sr.height < 4) && sl.matches('section.slide[data-slide]') && !sl.closest('dialog')) {
      sl.classList.add('is-active');
      tempActivated = true;
      sr = sl.getBoundingClientRect();
    }
    if (sr.width < 4 || sr.height < 4) {
      if (tempActivated) sl.classList.remove('is-active');
      return;
    }
    const sx = sr.width / (sl.offsetWidth || 1920), tol = Math.max(1.5, 2.5 * sx);
    const boxes = [], overflows = [], overlaps = [];
    sl.querySelectorAll('[data-fit-box]').forEach((el) => {
      const role = el.getAttribute('data-fit-box'), er = el.getBoundingClientRect(), cs = getComputedStyle(el);
      if (er.bottom > sr.bottom + tol || er.right > sr.right + tol || er.top < sr.top - tol || er.left < sr.left - tol) {
        overflows.push({ element: role, bottom_px: +((er.bottom - sr.bottom) / sx).toFixed(1), right_px: +((er.right - sr.right) / sx).toFixed(1) });
      }
      if (el.clientWidth && el.scrollWidth > el.clientWidth + 3) {
        overflows.push({ element: role, internal_overflow_x_px: el.scrollWidth - el.clientWidth });
      }
      if (el.scrollHeight > el.clientHeight + 3 && cs.overflowY !== 'visible') {
        overflows.push({ element: role, internal_clip_y_px: +(el.scrollHeight - el.clientHeight).toFixed(1) });
      }
      boxes.push({ role, left: er.left, top: er.top, right: er.right, bottom: er.bottom });
    });
    for (let i = 0; i < boxes.length; i++) {
      for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i], b = boxes[j];
        const ix = Math.min(a.right, b.right) - Math.max(a.left, b.left);
        const iy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
        if (ix > tol && iy > tol) overlaps.push({ a: a.role, b: b.role, w: +(ix / sx).toFixed(1), h: +(iy / sx).toFixed(1) });
      }
    }
    slides.push({
      opt: sl.closest('[data-opt]')?.getAttribute('data-opt') || 'deck',
      page_id: sl.getAttribute('data-page-id') || sl.getAttribute('id') || sl.getAttribute('data-slide') || '',
      overflows, overlaps
    });
    if (tempActivated) sl.classList.remove('is-active');
  });
  return { view: viewName, ua: navigator.userAgent, slides };
}"""


def measure_html_fit(
    html_text: str, *, use_browser: bool = True,
    viewports: tuple[tuple[int, int], ...] = ((1440, 900), (1280, 650)),
    check_zoom_dialog: bool = True,
) -> dict[str, Any]:
    if not use_browser:
        return {"mode": "estimated", "browser": None, "viewports_checked": [], "skipped_checks": [{"check": "browser_dom_fit", "reason": "disabled_by_no_browser_flag"}], "views": []}
    browser_bin = ru.find_browser()
    if not browser_bin:
        return {"mode": "estimated", "browser": None, "viewports_checked": [], "skipped_checks": [{"check": "browser_dom_fit", "reason": "browser_binary_not_found"}], "views": []}
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile("w", suffix=".html", prefix="otto-fit-", encoding="utf-8", delete=False) as tf:
            tf.write(html_text)
            tmp_path = Path(tf.name)
        views: list[dict[str, Any]] = []
        w0, h0 = viewports[0] if viewports else (1440, 900)
        with cdp_dom.CdpBrowserSession(w0, h0, offline=True) as sess:
            assert sess.ws is not None
            sess.ws.call("Page.navigate", {"url": tmp_path.as_uri()}, timeout=sess.nav_timeout)
            sess.evaluate_json(
                "new Promise((r) => { const d = () => (document.fonts ? document.fonts.ready.then(() => r(true)) : r(true));"
                " if (document.readyState === 'complete') d(); else window.addEventListener('load', d, {once: true}); })"
            )
            for vw, vh in viewports:
                sess.ws.call("Emulation.setDeviceMetricsOverride", {"width": int(vw), "height": int(vh), "deviceScaleFactor": 1, "mobile": False})
                sess.evaluate_json("window.dispatchEvent(new Event('resize')); true;")
                if isinstance(res := sess.evaluate_json(f"({_DOM_FIT_AUDIT_JS})('{vw}x{vh}')"), dict):
                    views.append(res)
            if check_zoom_dialog:
                z_res = sess.evaluate_json(
                    "(() => { const buttons = document.querySelectorAll('.open'), d = document.querySelector('dialog');"
                    " if (!buttons.length || !d) return null; const slides = [];"
                    " for (const b of buttons) { b.click();"
                    f" const r = ({_DOM_FIT_AUDIT_JS})('zoom-modal');"
                    " for (const sl of r.slides) { const optEl = b.closest('[data-opt]'); slides.push({...sl, opt: optEl ? optEl.dataset.opt : ''}); }"
                    " d.close(); } return {view:'zoom-modal', slides}; })()"
                )
                if isinstance(z_res, dict):
                    views.append(z_res)
        return {"mode": "browser-cdp", "browser": (views[0].get("ua") if views else Path(browser_bin).name), "viewports_checked": [v["view"] for v in views], "skipped_checks": [], "views": views}
    except Exception as exc:
        return {"mode": "estimated", "browser": None, "viewports_checked": [], "skipped_checks": [{"check": "browser_dom_fit", "reason": f"cdp_launch_failed: {exc}"}], "views": []}
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


def verify_dom_measurement_completeness(
    fit_meas: dict[str, Any], *, expected_page_ids: list[str],
    expected_option_ids: list[str] | None = None, context: str = "deck",
) -> list[str]:
    """Verify live browser DOM measurement actually audited all expected slides/page IDs (Item 6)."""
    exp_ids = [str(pid) for pid in expected_page_ids]
    if fit_meas.get("mode") != "browser-cdp":
        fit_meas["dom_completeness"] = {
            "complete": None, "expected_page_count": len(exp_ids), "expected_page_ids": exp_ids, "errors": [],
        }
        return []
    views = [v for v in (fit_meas.get("views") or []) if isinstance(v, dict) and v.get("view") != "zoom-modal"]
    errors: list[str] = []
    if not views:
        errors.append(f"{context} DOM measurement returned 0 viewport views (expected {len(exp_ids)} pages: {exp_ids})")
    else:
        exp_set = set(exp_ids)
        for v in views:
            vname = str(v.get("view") or "unknown")
            slides = v.get("slides") or []
            if expected_option_ids is None:
                measured_ids = [str(sl.get("page_id") or "") for sl in slides]
                if measured_ids != exp_ids:
                    missing = [pid for pid in exp_ids if pid not in set(measured_ids)]
                    extra = [pid for pid in measured_ids if pid not in exp_set]
                    errors.append(
                        f"{context} view {vname} measured {len(measured_ids)}/{len(exp_ids)} slide(s) "
                        f"(expected={exp_ids}, measured={measured_ids}, missing={missing}, unexpected={extra})"
                    )
            else:
                by_opt: dict[str, list[str]] = {}
                for sl in slides:
                    by_opt.setdefault(str(sl.get("opt") or ""), []).append(str(sl.get("page_id") or ""))
                for opt_id in expected_option_ids:
                    opt_ids = by_opt.get(str(opt_id), [])
                    opt_set = set(opt_ids)
                    missing = [pid for pid in exp_ids if pid not in opt_set]
                    extra = [pid for pid in opt_ids if pid not in exp_set]
                    if missing or extra or len(opt_ids) < len(exp_ids):
                        errors.append(
                            f"{context} option {opt_id!r} view {vname} measured {len(opt_ids)} slide(s) "
                            f"(expected >= {len(exp_ids)} covering {exp_ids}, missing={missing}, unexpected={extra})"
                        )
    fit_meas["dom_completeness"] = {
        "complete": len(errors) == 0,
        "expected_page_count": len(exp_ids),
        "expected_page_ids": exp_ids,
        "errors": list(errors),
    }
    return errors
