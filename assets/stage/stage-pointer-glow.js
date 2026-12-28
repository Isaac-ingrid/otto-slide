  <script>
    (function () {
      'use strict';
      const body = document.body, stage = document.getElementById('deck-stage');
      if (!stage || !body || body.dataset.pointerGlow !== 'on') return;
      if (body.classList.contains('capture-mode') || body.classList.contains('presenter-mode')) return;
      if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;

      document.querySelectorAll('#deck-pointer-glow, [data-otto-pointer-glow]').forEach((n) => n.remove());
      const radius = Math.max(80, Math.min(280, parseInt(body.dataset.pointerGlowRadius || '185', 10) || 185));
      const panelRadius = Math.max(72, Math.min(240, Math.round(radius * 0.88)));
      const rgb1 = (body.dataset.pointerGlowRgb || '255,164,88').trim();
      const rgb2 = (body.dataset.pointerGlowRgb2 || rgb1).trim();

      const glow = document.createElement('div');
      glow.id = 'deck-pointer-glow';
      glow.setAttribute('data-otto-pointer-glow', '1');
      glow.setAttribute('aria-hidden', 'true');
      glow.style.setProperty('--pg-size', `${radius * 2}px`);
      glow.style.setProperty('--pg-rgb', rgb1);
      glow.style.setProperty('--pg-rgb2', rgb2);
      stage.style.setProperty('--pg-rgb', rgb1);
      stage.style.setProperty('--pg-rgb2', rgb2);
      stage.style.setProperty('--pg-panel-r', `${panelRadius}px`);
      stage.appendChild(glow);

      const canvasParts = String(body.dataset.canvas || '1920x1080').split('x');
      const canvasW = Math.max(320, parseInt(canvasParts[0], 10) || 1920);
      const canvasH = Math.max(320, parseInt(canvasParts[1], 10) || 1080);

      let tx = canvasW * 0.5, ty = canvasH * 0.5, cx = tx, cy = ty;
      let hasPos = false, visible = false, rafId = 0, idleTimer = 0;
      let hoveredPanel = null;

      function clearPanelHover() {
        if (!hoveredPanel) return;
        hoveredPanel.classList.remove('is-pg-hover');
        hoveredPanel.style.removeProperty('--pg-lx');
        hoveredPanel.style.removeProperty('--pg-ly');
        hoveredPanel = null;
      }

      function activeSlide() {
        return stage.querySelector('.slide.is-active');
      }

      function syncSlideState() {
        const sl = activeSlide();
        const blocked = !sl || sl.dataset.pointerGlow === 'off' ||
          body.classList.contains('edit-mode') ||
          body.classList.contains('capture-mode') ||
          body.classList.contains('presenter-mode') ||
          body.classList.contains('overview-open');
        const pol = (sl && sl.dataset.polarity) || body.dataset.polarity || 'dark';
        glow.setAttribute('data-polarity', pol);
        if (blocked) {
          clearPanelHover();
          hideGlow();
          return false;
        }
        return true;
      }

      function hideGlow() {
        visible = false;
        glow.classList.remove('is-visible');
        clearPanelHover();
        if (idleTimer) { window.clearTimeout(idleTimer); idleTimer = 0; }
      }

      function tick() {
        rafId = 0;
        if (!visible) return;
        cx += (tx - cx) * 0.26;
        cy += (ty - cy) * 0.26;
        glow.style.transform = `translate3d(${(cx - radius).toFixed(1)}px, ${(cy - radius).toFixed(1)}px, 0)`;
        if (Math.abs(tx - cx) > 0.35 || Math.abs(ty - cy) > 0.35) {
          rafId = window.requestAnimationFrame(tick);
        }
      }

      function onPointerMove(e) {
        if (e.pointerType === 'touch') return;
        if (!syncSlideState()) return;
        const rect = stage.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        const inside = e.clientX >= rect.left && e.clientX <= rect.right && e.clientY >= rect.top && e.clientY <= rect.bottom;
        if (!inside) { hideGlow(); return; }

        const sx = ((e.clientX - rect.left) / rect.width) * canvasW;
        const sy = ((e.clientY - rect.top) / rect.height) * canvasH;
        tx = Math.max(0, Math.min(canvasW, sx));
        ty = Math.max(0, Math.min(canvasH, sy));
        if (!hasPos) {
          cx = tx; cy = ty; hasPos = true;
          glow.style.transform = `translate3d(${(cx - radius).toFixed(1)}px, ${(cy - radius).toFixed(1)}px, 0)`;
        }
        if (!visible) {
          visible = true;
          glow.classList.add('is-visible');
        }
        if (!rafId) rafId = window.requestAnimationFrame(tick);

        const sl = activeSlide();
        const el = document.elementFromPoint(e.clientX, e.clientY);
        const panel = el && el.closest ? el.closest('.vs-panel') : null;
        if (panel && sl && sl.contains(panel)) {
          if (hoveredPanel && hoveredPanel !== panel) clearPanelHover();
          hoveredPanel = panel;
          const pr = panel.getBoundingClientRect();
          if (pr.width > 0 && pr.height > 0) {
            const lx = ((e.clientX - pr.left) / pr.width) * panel.offsetWidth;
            const ly = ((e.clientY - pr.top) / pr.height) * panel.offsetHeight;
            panel.style.setProperty('--pg-lx', `${lx.toFixed(1)}px`);
            panel.style.setProperty('--pg-ly', `${ly.toFixed(1)}px`);
            panel.classList.add('is-pg-hover');
          }
        } else {
          clearPanelHover();
        }

        if (idleTimer) window.clearTimeout(idleTimer);
        idleTimer = window.setTimeout(hideGlow, 2200);
      }

      window.addEventListener('pointermove', onPointerMove, { passive: true });
      document.addEventListener('pointerleave', hideGlow, { passive: true });
      window.addEventListener('blur', hideGlow, { passive: true });

      const mo = new MutationObserver(() => { syncSlideState(); });
      Array.from(stage.querySelectorAll(':scope > .slide')).forEach((sl) => {
        mo.observe(sl, { attributes: true, attributeFilter: ['class'] });
      });
      mo.observe(body, { attributes: true, attributeFilter: ['class'] });
      syncSlideState();
    })();
  </script>
