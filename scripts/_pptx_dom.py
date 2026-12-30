"""Chromium measurement for native PPTX text and supported artwork."""

EXTRACT_JS = r"""
(expectedSlide, groupMode = 'line') => {
  const active = document.querySelector('.deck-stage .slide.is-active, #deck-stage .slide.is-active');
  if (!active || Number(active.dataset.slide) !== expectedSlide) return null;
  const sr = active.getBoundingClientRect();
  if (!sr.width || !sr.height) return null;
  const sx = active.offsetWidth / sr.width;
  const sy = active.offsetHeight / sr.height;
  const box = r => ({x: (r.left - sr.left) * sx, y: (r.top - sr.top) * sy,
                    w: r.width * sx, h: r.height * sy});
  const visible = el => {
    const own = getComputedStyle(el);
    if (own.visibility !== 'visible') return false;
    for (let p = el; p; p = p.parentElement) {
      const cs = getComputedStyle(p);
      if (cs.display === 'none' || Number(cs.opacity) === 0 || cs.contentVisibility === 'hidden') return false;
      if (p === active) break;
    }
    return true;
  };
  const effOpacity = el => {
    let op = 1;
    for (let p = el; p; p = p.parentElement) {
      const v = parseFloat(getComputedStyle(p).opacity || '1');
      if (Number.isFinite(v)) op *= v;
      if (p === active) break;
    }
    return op;
  };
  const zeroSizedImg = el => {
    const aw = el.getAttribute('width');
    const ah = el.getAttribute('height');
    if ((aw !== null && aw.trim() !== '' && Number(aw) === 0) ||
        (ah !== null && ah.trim() !== '' && Number(ah) === 0)) return true;
    const sw = el.style.width.trim();
    const sh = el.style.height.trim();
    return sw === '0' || sw === '0px' || sh === '0' || sh === '0px';
  };
  const imgItemByEl = new Map();
  const images = [];
  for (const el of active.querySelectorAll('img')) {
    if (el.closest('svg,table,script,style,template,noscript,aside.notes') || !visible(el)) continue;
    const src = (el.getAttribute('src') || '').trim();
    if (!src || zeroSizedImg(el)) continue;
    const b = box(el.getBoundingClientRect());
    const brokenUnloaded = !el.complete || el.naturalWidth === 0;
    if ((b.w <= 0 || b.h <= 0) && !brokenUnloaded) continue;
    const item = {
      kind: 'image',
      light_trail: el.dataset.lightTrail || '',
      src,
      alt: (el.getAttribute('alt') || '').trim(),
      x: b.w > 0 ? b.x : 1080,
      y: b.h > 0 ? b.y : 136,
      w: b.w > 0 ? b.w : (Number(el.getAttribute('width')) || 640),
      h: b.h > 0 ? b.h : (Number(el.getAttribute('height')) || 420),
      morph_id: '',
    };
    imgItemByEl.set(el, item);
    images.push(item);
  }
  const anchorEls = Array.from(active.querySelectorAll('[data-morph-id]')).filter(el => {
    if (el.closest('script,style,template,noscript,aside.notes')) return false;
    if (el.closest('svg[aria-hidden="true"]')) return false;
    if (!visible(el)) return false;
    if (el.tagName.toLowerCase() === 'img' && Boolean((el.getAttribute('src') || '').trim()) && !imgItemByEl.has(el)) {
      return false;
    }
    return Boolean((el.getAttribute('data-morph-id') || '').trim());
  });
  const anchorIndex = new Map(anchorEls.map((el, idx) => [el, idx]));
  const idCounts = new Map();
  for (const el of anchorEls) {
    const id = el.getAttribute('data-morph-id').trim();
    idCounts.set(id, (idCounts.get(id) || 0) + 1);
  }
  const anchorRecords = anchorEls.map(el => ({
    el,
    id: el.getAttribute('data-morph-id').trim(),
    tag: el.tagName.toLowerCase(),
    hasNestedMorph: Array.from(el.querySelectorAll('[data-morph-id]')).some(ch => anchorIndex.has(ch)),
    hasNonText: el.matches('svg,table,img') || Array.from(el.querySelectorAll('svg,table,img')).some(ch => {
      const t = ch.tagName.toLowerCase();
      if (t === 'img') return imgItemByEl.has(ch);
      if (t === 'svg' && ch.getAttribute('aria-hidden')?.toLowerCase() === 'true') return false;
      return visible(ch);
    }),
    boxes: [],
    sourceEls: new Set(),
  }));
  const headingSelector = 'h1,h2,h3,h4,h5,h6';
  const semanticBlockSel = 'h1,h2,h3,h4,h5,h6,p,li,dt,dd,blockquote,figcaption,pre';
  const textAtomTags = new Set(['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'p', 'li', 'span', 'strong', 'em', 'b', 'i', 'a', 'label', 'code']);
  const groupedBlocks = new Set();
  const canGroupBlock = blk => (
    Boolean(blk && active.contains(blk))
    && !blk.closest('svg,table,script,style,template,noscript,aside.notes')
    && visible(blk)
    // Distributed flex items have independent text boxes and may use different type scales.
    && !(blk.childElementCount && getComputedStyle(blk).display === 'flex' && getComputedStyle(blk).justifyContent === 'space-between')
    && !blk.querySelector(semanticBlockSel)
    && !blk.querySelector('svg,table,img')
    && !Array.from(blk.querySelectorAll('[data-morph-id]')).some(ch => anchorIndex.has(ch))
  );
  const extractSemanticBlock = (blk, isHeading, lines) => {
    const isPre = blk.tagName.toLowerCase() === 'pre';
    const runs = [];
    const bw = document.createTreeWalker(blk, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    let cur;
    while ((cur = bw.nextNode())) {
      if (cur.nodeType === Node.ELEMENT_NODE) {
        if (cur.tagName.toLowerCase() === 'br' && visible(cur) && runs.length && !runs[runs.length - 1].br) {
          runs.push({br: true});
        }
        continue;
      }
      const pel = cur.parentElement;
      if (!pel || !visible(pel)) continue;
      const rcs = getComputedStyle(pel);
      const rFont = rcs.fontFamily.split(',')[0].trim().replace(/^["']|["']$/g, '');
      const rStyle = {
        fs: parseFloat(rcs.fontSize),
        bold: Number(rcs.fontWeight) >= 650,
        mono: isPre || /mono|consolas|menlo|courier/i.test(rcs.fontFamily),
        css_color: rcs.color,
        opacity: effOpacity(pel),
        latin_font: rFont,
      };
      const parts = isPre ? cur.data.split(/\r?\n/) : [cur.data.replace(/\s+/gu, ' ')];
      parts.forEach((seg, idx) => {
        if (idx > 0 && runs.length && !runs[runs.length - 1].br) runs.push({br: true});
        let txt = (!runs.length || runs[runs.length - 1].br) ? seg.replace(/^\s+/u, '') : seg;
        if (txt) runs.push({...rStyle, text: txt});
      });
    }
    while (runs.length) {
      const tail = runs[runs.length - 1];
      if (tail.br) { runs.pop(); continue; }
      tail.text = tail.text.replace(/\s+$/u, '');
      if (!tail.text) { runs.pop(); continue; }
      break;
    }
    if (!runs.length) return;
    const b = box(blk.getBoundingClientRect());
    if (b.w <= 0 || b.h <= 0) return;
    const bcs = getComputedStyle(blk);
    const ta = (bcs.textAlign || '').toLowerCase();
    const align = ta === 'center' ? 'c' : ((ta === 'right' || ta === 'end') ? 'r' : 'l');
    const fullText = runs.map(r => r.br ? '\n' : r.text).join('').trim();
    if (!fullText) return;
    const item = {
      ...b, kind: 'text', text: fullText, runs, align,
      fs: parseFloat(bcs.fontSize), bold: Number(bcs.fontWeight) >= 650,
      mono: isPre || /mono|consolas|menlo|courier/i.test(bcs.fontFamily),
      css_color: bcs.color, opacity: effOpacity(blk),
      latin_font: bcs.fontFamily.split(',')[0].trim().replace(/^["']|["']$/g, ''),
      morph_id: '', is_title: isHeading && !title.length, single_line: false,
    };
    lines.push(item);
    for (let p = blk; p; p = p.parentElement) {
      const aIdx = anchorIndex.get(p);
      if (aIdx !== undefined) {
        anchorRecords[aIdx].boxes.push(item);
        anchorRecords[aIdx].sourceEls.add(blk);
      }
      if (p === active) break;
    }
  };
  const walker = document.createTreeWalker(active, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  const body = [], title = [];
  let primaryHeading = null;
  let node;
  while ((node = walker.nextNode())) {
    const el = node.parentElement;
    const raw = node.data;
    if (!raw.trim() || !el || el.closest('svg,table,script,style,template,noscript,aside.notes') || !visible(el)) continue;
    const heading = el.closest(headingSelector);
    const semBlk = el.closest(semanticBlockSel);
    if (semBlk && groupedBlocks.has(semBlk)) continue;
    const atom = semBlk || el;
    const precise = el.closest('[data-text-grouping="line"],[data-morph-id],[data-chart-group],[data-data-bound="true"]')
      || atom.querySelector('[data-text-grouping="line"],[data-morph-id],[data-chart-group],[data-data-bound="true"]')
      || /^[+−-]?\d[\d,.]*(?:\s*[%％a-zA-Z元万亿天秒]+)?$/.test(atom.textContent.trim());
    const asBlock = groupMode === 'block' || (groupMode === 'auto' && !precise);
    if (asBlock) {
      if (semBlk && canGroupBlock(semBlk)) {
        groupedBlocks.add(semBlk);
        if (!primaryHeading && heading) primaryHeading = heading;
        const isHeadingBlk = Boolean(heading && heading === primaryHeading);
        extractSemanticBlock(semBlk, isHeadingBlk, isHeadingBlk ? title : body);
        continue;
      }
    }
    const cs = getComputedStyle(el);
    range.selectNodeContents(node);
    const rects = Array.from(range.getClientRects()).filter(r => r.width > 0 && r.height > 0);
    if (!rects.length) continue;
    if (!primaryHeading && heading) primaryHeading = heading;
    const isHeading = Boolean(heading && heading === primaryHeading);
    const lines = isHeading ? title : body;
    const add = (lo, hi) => {
      const chunk = raw.slice(lo, hi);
      const from = chunk.search(/\S/u);
      if (from === -1) return;
      const to = chunk.trimEnd().length;
      range.setStart(node, lo + from);
      range.setEnd(node, lo + to);
      const b = box(range.getBoundingClientRect());
      if (!b.w || !b.h) return;
      const item = {...b, kind: 'text', text: chunk.trim().replace(/\s+/gu, ' '), fs: parseFloat(cs.fontSize),
                    bold: Number(cs.fontWeight) >= 650, css_color: cs.color, opacity: effOpacity(el),
                    latin_font: cs.fontFamily.split(',')[0].trim().replace(/^["']|["']$/g, ''),
                    morph_id: '', is_title: isHeading && !title.length, single_line: !asBlock || cs.whiteSpace === 'nowrap'};
      lines.push(item);
      for (let p = el; p; p = p.parentElement) {
        const aIdx = anchorIndex.get(p);
        if (aIdx !== undefined) {
          anchorRecords[aIdx].boxes.push(item);
          anchorRecords[aIdx].sourceEls.add(el);
        }
        if (p === active) break;
      }
    };
    if (asBlock || rects.length === 1 || cs.whiteSpace === 'nowrap') {
      add(0, raw.length);
      continue;
    }
    // DOM offsets are UTF-16 indices; iterating code points keeps surrogate pairs intact.
    // Split only when the browser actually changed line; a shaped inline run may
    // produce several rects on the same baseline (e.g. bidirectional text).
    let start = 0, cursor = 0, top = null;
    for (const ch of raw) {
      const end = cursor + ch.length;
      if (/\S/u.test(ch)) {
        range.setStart(node, cursor);
        range.setEnd(node, end);
        const r = range.getBoundingClientRect();
        if (r.width > 0 && r.height > 0) {
          if (top !== null && Math.abs(r.top - top) > 0.5) {
            add(start, cursor);
            start = cursor;
          }
          top = r.top;
        }
      }
      cursor = end;
    }
    add(start, cursor);
  }
  const svgMorphAtomTags = new Set(['rect', 'circle', 'ellipse', 'line', 'polygon', 'path', 'text']);
  const validSvgMorphIds = [];
  const morphDiagnostics = [];
  const reportedDuplicates = new Set();
  for (const rec of anchorRecords) {
    const count = idCounts.get(rec.id) || 0;
    if (count > 1) {
      if (!reportedDuplicates.has(rec.id)) {
        reportedDuplicates.add(rec.id);
        morphDiagnostics.push({
          slide: expectedSlide,
          morph_id: rec.id,
          reason: 'duplicate_morph_id',
          message: `slide ${expectedSlide}: duplicate data-morph-id '${rec.id}' appears ${count} times on the same slide; morph anchor skipped`,
        });
      }
      continue;
    }
    if (rec.el.closest('svg')) {
      if (rec.tag === 'svg') {
        morphDiagnostics.push({
          slide: expectedSlide,
          morph_id: rec.id,
          reason: 'no_editable_textbox',
          message: `slide ${expectedSlide}: data-morph-id '${rec.id}' on <svg> container does not map to a single shape; morph anchor skipped`,
        });
      } else if (rec.hasNestedMorph || rec.tag === 'g') {
        morphDiagnostics.push({
          slide: expectedSlide,
          morph_id: rec.id,
          reason: 'multiple_candidates',
          message: `slide ${expectedSlide}: data-morph-id '${rec.id}' wraps multiple SVG elements; morph anchor skipped`,
        });
      } else if (!svgMorphAtomTags.has(rec.tag) || (rec.tag === 'text' && !rec.el.textContent.trim())) {
        morphDiagnostics.push({
          slide: expectedSlide,
          morph_id: rec.id,
          reason: 'no_editable_textbox',
          message: `slide ${expectedSlide}: data-morph-id '${rec.id}' on SVG <${rec.tag}> cannot be exported as a morph shape; morph anchor skipped`,
        });
      } else {
        validSvgMorphIds.push(rec.id);
      }
      continue;
    }
    if (rec.tag === 'img') {
      const imgItem = imgItemByEl.get(rec.el);
      if (!imgItem) {
        morphDiagnostics.push({
          slide: expectedSlide,
          morph_id: rec.id,
          reason: 'no_editable_textbox',
          message: `slide ${expectedSlide}: data-morph-id '${rec.id}' on img without valid src cannot be exported; morph anchor skipped`,
        });
        continue;
      }
      imgItem.morph_id = rec.id;
      continue;
    }
    if (rec.hasNestedMorph || (rec.hasNonText && rec.boxes.length > 0)) {
      morphDiagnostics.push({
        slide: expectedSlide,
        morph_id: rec.id,
        reason: 'multiple_candidates',
        message: `slide ${expectedSlide}: data-morph-id '${rec.id}' wraps multiple candidate elements; morph anchor skipped`,
      });
      continue;
    }
    if (rec.hasNonText || rec.boxes.length === 0) {
      morphDiagnostics.push({
        slide: expectedSlide,
        morph_id: rec.id,
        reason: 'no_editable_textbox',
        message: `slide ${expectedSlide}: data-morph-id '${rec.id}' does not map to an editable text box; morph anchor skipped`,
      });
      continue;
    }
    if (rec.boxes.length > 1) {
      const multiChild = !textAtomTags.has(rec.tag) && rec.sourceEls.size > 1;
      const reason = multiChild ? 'multiple_candidates' : 'split_text_boxes';
      const detail = multiChild
        ? `contains ${rec.boxes.length} candidate text boxes across ${rec.sourceEls.size} elements`
        : `split into ${rec.boxes.length} exported text boxes`;
      morphDiagnostics.push({
        slide: expectedSlide,
        morph_id: rec.id,
        reason,
        box_count: rec.boxes.length,
        message: `slide ${expectedSlide}: data-morph-id '${rec.id}' ${detail}; morph anchor skipped`,
      });
      continue;
    }
    rec.boxes[0].morph_id = rec.id;
  }
  const svgs = Array.from(active.querySelectorAll('svg'))
    .filter(el => !el.parentElement.closest('svg') && (el.hasAttribute('data-icon') || el.getAttribute('aria-hidden')?.toLowerCase() !== 'true') && visible(el))
    .map(el => ({
      ...box(el.getBoundingClientRect()),
      css_color: getComputedStyle(el).color,
    }));
  const tables = Array.from(active.querySelectorAll('table')).filter(el => visible(el)).map(el => ({
    ...box(el.getBoundingClientRect()),
    col_widths_px: Array.from(el.rows[0]?.cells || []).map(c => box(c.getBoundingClientRect()).w),
    row_heights_px: Array.from(el.rows || []).map(r => box(r.getBoundingClientRect()).h),
  }));
  const surfaceSel = '.vs-panel, .vs-metric-pill, .vs-seam, .vs-rail, [data-pptx-surface="true"]';
  const surfaces = [];
  for (const el of active.querySelectorAll(surfaceSel)) {
    if (el.closest('svg,table,script,style,template,noscript,aside.notes') || !visible(el)) continue;
    const b = box(el.getBoundingClientRect());
    if (b.w <= 1 || b.h <= 0.5) continue;
    const cs = getComputedStyle(el);
    let role = 'panel';
    if (el.classList.contains('vs-metric-pill')) role = 'pill';
    else if (el.classList.contains('vs-seam')) role = 'seam';
    else if (el.classList.contains('vs-rail')) role = 'rule';
    else if (el.dataset.pptxSurfaceRole) role = el.dataset.pptxSurfaceRole;
    const bw = Math.max(parseFloat(cs.borderTopWidth) || 0, parseFloat(cs.borderLeftWidth) || 0);
    const brdCss = (parseFloat(cs.borderTopWidth) || 0) >= (parseFloat(cs.borderLeftWidth) || 0) ? cs.borderTopColor : cs.borderLeftColor;
    surfaces.push({
      ...b,
      role,
      rx: parseFloat(cs.borderTopLeftRadius) || 0,
      bg_css: cs.backgroundColor || '',
      border_css: brdCss || '',
      border_w: bw,
      opacity: effOpacity(el),
    });
  }
  // Place all fragments of the primary heading first. The PPTX reader extracts
  // the actual title placeholder before other text, and its continuations follow.
  return {
    text: [...title, ...body],
    titleCount: title.length,
    artBehindTitle: !!active.querySelector('[data-pptx-layer="behind-title"]'),
    images,
    svgs,
    tables,
    surfaces,
    validSvgMorphIds,
    morphDiagnostics,
    attemptedMorphIds: Array.from(idCounts.keys()),
  };
}
"""
