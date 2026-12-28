  <script>
    (function () {
      'use strict';
      const body = document.body, stage = document.getElementById('deck-stage');
      if (!stage || !body || body.dataset.ambient !== 'webgl-silk' || body.classList.contains('presenter-mode')) return;

      document.querySelectorAll('#deck-ambient-webgl, [data-otto-ambient-canvas]').forEach((n) => n.remove());
      const canvas = document.createElement('canvas');
      canvas.id = 'deck-ambient-webgl';
      canvas.setAttribute('data-otto-ambient-canvas', '1');
      canvas.setAttribute('aria-hidden', 'true');
      stage.insertBefore(canvas, stage.firstChild);

      const glOpts = { alpha: false, antialias: true, depth: false, stencil: false, powerPreference: 'high-performance', preserveDrawingBuffer: true };
      const gl = canvas.getContext('webgl', glOpts) || canvas.getContext('experimental-webgl', { preserveDrawingBuffer: true });
      if (!gl) { canvas.remove(); return; }

      const hexToVec3 = (hex, fb) => {
        const c = String(hex || '').trim().replace(/^#/, '');
        return /^[0-9a-f]{6}$/i.test(c) ? [parseInt(c.slice(0, 2), 16) / 255, parseInt(c.slice(2, 4), 16) / 255, parseInt(c.slice(4, 6), 16) / 255] : fb.slice();
      };
      let palSpec = {};
      try { palSpec = JSON.parse(body.dataset.ambientPalette || '{}') || {}; } catch (_) { palSpec = {}; }
      const pal = {
        bg: hexToVec3(palSpec.bg, [0.020, 0.015, 0.042]), c1: hexToVec3(palSpec.c1, [0.58, 0.27, 0.98]),
        c2: hexToVec3(palSpec.c2, [0.94, 0.28, 0.66]), c3: hexToVec3(palSpec.c3, [1.00, 0.60, 0.20])
      };
      const isSlideAmbient = (el) => Boolean(el && el.getAttribute('data-ambient-slide') === 'webgl-silk');

      const ROLE_BASE = {
        cover:   { shiftY: -0.02, tilt: 0.00, twist: 1.00, fan: 1.00, energy: 1.04, ribbonGain: 1.00, edgeOnly: 0.00, staticRole: false },
        diagram: { shiftY: -0.18, tilt: 0.09, twist: 0.82, fan: 0.76, energy: 0.74, ribbonGain: 0.46, edgeOnly: 0.28, staticRole: false },
        reading: { shiftY: -0.22, tilt: -0.05, twist: 0.72, fan: 0.86, energy: 0.58, ribbonGain: 0.14, edgeOnly: 1.00, staticRole: true }
      };
      function choreoForSlide(slideEl) {
        const ds = (slideEl && slideEl.dataset) || {};
        const num = Math.max(1, parseInt(ds.sourceSlide || ds.slide || '1', 10) || 1);
        const role = ds.visualRole || (num === 1 ? 'cover' : 'reading');
        const forceStatic = role === 'reading' || /^(dense|dense-table|handout)$/i.test(ds.density || '');
        const base = ROLE_BASE[forceStatic ? 'reading' : role] || ROLE_BASE.reading;
        const idx = num - 1, cov = role === 'cover';
        return {
          shiftY: base.shiftY + (cov ? 0 : Math.cos(idx * 1.15) * 0.06),
          tilt: base.tilt + (cov ? 0 : Math.sin(idx * 1.45) * 0.09),
          twist: base.twist + (cov ? 0 : Math.sin(idx * 0.95) * 0.08),
          fan: base.fan + (cov ? 0 : Math.cos(idx * 1.3) * 0.05),
          energy: base.energy, ribbonGain: base.ribbonGain, edgeOnly: base.edgeOnly,
          staticRole: forceStatic || base.staticRole, phase: idx * 0.85
        };
      }

      const BG_VERT = `attribute vec2 aPos; varying vec2 vUv; void main() { vUv = aPos * 0.5 + 0.5; gl_Position = vec4(aPos, 0.0, 1.0); }`;
      const BG_FRAG = `
        precision highp float; varying vec2 vUv;
        uniform vec3 uBg, uC1, uC2, uC3; uniform float uShiftY, uEnergy, uEdgeOnly, uTime;
        float hash12(vec2 p) { vec3 p3 = fract(vec3(p.xyx) * 0.1031); p3 += dot(p3, p3.yzx + 33.33); return fract((p3.x + p3.y) * p3.z); }
        void main() {
          vec2 uv = vUv; vec3 col = uBg; float pulse = 0.94 + 0.06 * sin(uTime * 0.42);
          vec2 pLowR = mix(vec2(0.70, 0.24 + uShiftY * 0.28), vec2(0.92, 0.16 + uShiftY * 0.18), uEdgeOnly);
          vec2 pTopR = mix(vec2(0.86, 0.86 + uShiftY * 0.20), vec2(0.95, 0.86 - uShiftY * 0.14), uEdgeOnly);
          vec2 pBotC = mix(vec2(0.42, 0.12), vec2(0.72, 0.04), uEdgeOnly);
          float dLowR = length((uv - pLowR) * vec2(0.82, 1.48)), dTopR = length((uv - pTopR) * vec2(0.95, 1.45)), dBotC = length((uv - pBotC) * vec2(0.86, 1.85));
          col += mix(uC1, uC2, 0.46) * exp(-dLowR * dLowR * 3.1) * 0.22 * uEnergy * pulse;
          col += mix(uC2, uC3, 0.68) * exp(-dTopR * dTopR * 3.9) * 0.15 * uEnergy * pulse;
          col += uC1 * exp(-dBotC * dBotC * 3.8) * 0.14 * uEnergy;
          float centerMask = mix(1.0 - 0.80 * exp(-pow(length((uv - vec2(0.22, 0.60)) * vec2(1.18, 1.12)), 2.0) * 2.5), smoothstep(0.54, 0.96, max(uv.x, 1.0 - uv.y * 1.15)), uEdgeOnly);
          col = mix(uBg, col, centerMask) + (hash12(gl_FragCoord.xy + fract(uTime) * 13.0) - 0.5) * (1.5 / 255.0);
          gl_FragColor = vec4(clamp(col, 0.0, 1.0), 1.0);
        }`;

      const RIBBON_MATH = `
        uniform float uTime, uShiftY, uTilt, uTwist, uFan, uPhase;
        vec3 evalRibbon(float u, float v, float id) {
          float t = uTime * 0.185, ph = uPhase + id * 1.42, x = mix(-1.24, 1.24, u);
          float y = 0.0, z = 0.0, width = 0.24, twistAng = 0.0;
          if (id < 0.5) {
            float arch = -0.30 + 1.26 * pow(u, 0.88) + 0.20 * sin(u * 3.35 - 0.32 + t * 0.52 + ph * 0.25);
            y = arch + 0.052 * sin(u * 2.15 + t * 0.84 + ph) + uShiftY * 0.65 + (u - 0.45) * uTilt * 0.55;
            z = -0.20 + 0.16 * sin(u * 2.7 + t * 0.48 + ph);
            width = (0.19 + 0.14 * smoothstep(0.18, 0.92, u)) * uFan;
            twistAng = (0.52 + u * 2.45 * uTwist) + 0.26 * sin(u * 1.85 + t * 0.62 + ph);
          } else if (id < 1.5) {
            float sCurve = -0.92 + 1.58 * smoothstep(-0.04, 1.06, u) - 0.15 * sin(u * 3.14159) + 0.072 * sin(u * 2.55 - t * 0.74 + ph);
            y = sCurve + uShiftY + (u - 0.5) * uTilt * 0.85;
            z = 0.06 + 0.22 * cos(u * 2.4 - t * 0.55 + ph);
            width = 0.25 * (0.72 + 0.54 * smoothstep(0.32, 0.95, u) + 0.20 * (1.0 - smoothstep(0.0, 0.45, u))) * uFan;
            twistAng = (-0.62 + u * 3.35 * uTwist) + 0.30 * sin(u * 2.1 - t * 0.58 + ph);
          } else {
            float lowArc = -0.84 + 0.94 * pow(u, 1.04) + 0.16 * sin(u * 2.80 + 0.42 + t * 0.62 + ph) + 0.045 * cos(u * 3.8 - t * 0.46);
            y = lowArc + uShiftY * 0.80 + (u - 0.5) * uTilt * 0.60;
            z = 0.18 + 0.20 * sin(u * 3.0 + t * 0.50 + ph);
            width = (0.21 + 0.16 * smoothstep(0.22, 0.94, u)) * uFan;
            twistAng = (0.92 + u * 2.85 * uTwist) - 0.24 * cos(u * 2.0 + t * 0.55 + ph);
          }
          float ripple = 0.024 * sin(v * 3.0 + u * 4.2 - t * 0.92 + id * 2.1), cv = cos(twistAng), sv = sin(twistAng);
          float localY = (v * width) * cv + ripple * sv, localZ = (v * width) * sv - ripple * cv, pz = z + localZ, persp = 1.0 / (1.0 - pz * 0.20);
          return vec3((x - localZ * 0.16) * persp, (y + localY) * persp, pz);
        }`;

      const MEMB_VERT = `
        precision highp float; attribute vec4 aUvId; varying float vU, vV, vId, vAura, vGrazing; varying vec2 vScreenUv;
        ${RIBBON_MATH}
        void main() {
          float u = aUvId.x, v = aUvId.y, id = aUvId.z, wMul = aUvId.w;
          vec3 p = evalRibbon(u, v * wMul, id), pu = evalRibbon(min(1.0, u + 0.012), v * wMul, id) - p, pv = evalRibbon(u, clamp(v + 0.06, -1.0, 1.0) * wMul, id) - p;
          vec3 n = normalize(cross(pu, pv) + vec3(0.0, 0.0, 0.0001));
          vGrazing = pow(1.0 - abs(n.z), 1.45); vU = u; vV = v; vId = id; vAura = step(1.2, wMul); vScreenUv = p.xy * 0.5 + 0.5;
          gl_Position = vec4(p.xy, 0.0, 1.0);
        }`;
      const MEMB_FRAG = `
        precision highp float; varying float vU, vV, vId, vAura, vGrazing; varying vec2 vScreenUv;
        uniform vec3 uC1, uC2, uC3; uniform float uEnergy, uRibbonGain, uEdgeOnly, uTime;
        vec3 spectrum(float t) { float k = clamp(t, 0.0, 1.0); return mix(mix(uC1, uC2, smoothstep(0.06, 0.54, k)), uC3, smoothstep(0.50, 0.94, k)); }
        void main() {
          float vFade = (vAura > 0.5) ? exp(-vV * vV * 3.1) : pow(max(0.0, 1.0 - vV * vV), 0.95);
          float uFade = smoothstep(0.0, 0.12, vU) * smoothstep(1.0, 0.88, vU);
          float surge = (0.68 + 0.32 * sin(vU * 4.8 - uTime * 0.52 + vId * 2.1)) * (0.82 + 0.18 * cos(vU * 8.2 - uTime * 0.34 - vV * 2.4 + vId));
          float specT = clamp(vScreenUv.x * 0.52 + vScreenUv.y * 0.50 + (vId < 0.5 ? 0.22 : -0.06) + vV * 0.09, 0.0, 1.0);
          vec3 col = mix(spectrum(specT), vec3(1.0, 0.90, 0.96), 0.24 * vGrazing * (1.0 - vAura));
          float leftSafe = 1.0 - 0.78 * exp(-pow(length((vScreenUv - vec2(0.22, 0.58)) * vec2(1.25, 1.12)), 2.0) * 3.0);
          float edgeMask = mix(1.0, smoothstep(0.66, 0.96, max(vScreenUv.x, 1.0 - vScreenUv.y * 1.2)), uEdgeOnly);
          float baseA = (vAura > 0.5) ? (0.065 + 0.075 * vGrazing) : (0.075 + 0.215 * vGrazing);
          gl_FragColor = vec4(col, baseA * vFade * uFade * surge * leftSafe * edgeMask * uEnergy * uRibbonGain);
        }`;

      const FIL_VERT = `
        precision highp float; attribute vec4 aData; attribute vec2 aMeta; uniform vec2 uRes;
        varying float vSide, vU, vV, vId, vAlphaScale; varying vec2 vScreenUv;
        ${RIBBON_MATH}
        void main() {
          float u = aData.x, v = aData.y, id = aData.z, side = aData.w;
          vec3 p0 = evalRibbon(u, v, id), pA = evalRibbon((u > 0.008) ? (u - 0.008) : u, v, id), pB = evalRibbon((u < 0.992) ? (u + 0.008) : u, v, id);
          vec2 dirPx = (pB.xy - pA.xy) * (uRes * 0.5), perpPx = vec2(-dirPx.y, dirPx.x) / max(length(dirPx), 0.0001);
          vSide = side; vU = u; vV = v; vId = id; vAlphaScale = aMeta.y; vScreenUv = p0.xy * 0.5 + 0.5;
          gl_Position = vec4(p0.xy + (perpPx * aMeta.x * side) / (uRes * 0.5), 0.0, 1.0);
        }`;
      const FIL_FRAG = `
        precision highp float; varying float vSide, vU, vV, vId, vAlphaScale; varying vec2 vScreenUv;
        uniform vec3 uC1, uC2, uC3; uniform float uEnergy, uRibbonGain, uEdgeOnly, uTime;
        vec3 spectrum(float t) { float k = clamp(t, 0.0, 1.0); return mix(mix(uC1, uC2, smoothstep(0.05, 0.54, k)), uC3, smoothstep(0.48, 0.94, k)); }
        void main() {
          float hairline = exp(-vSide * vSide * 22.0), profile = hairline * 0.78 + exp(-vSide * vSide * 2.4) * 0.42;
          float uFade = smoothstep(0.0, 0.08, vU) * smoothstep(1.0, 0.92, vU);
          float shimmer = 0.62 + 0.48 * (0.5 + 0.5 * sin(vU * 5.6 - uTime * 0.64 + vV * 3.8 + vId * 2.1));
          float specT = clamp(vScreenUv.x * 0.52 + vScreenUv.y * 0.50 + (vId < 0.5 ? 0.22 : -0.06) + vV * 0.11, 0.0, 1.0);
          vec3 col = mix(spectrum(specT), vec3(1.0, 0.95, 0.99), 0.52 * hairline);
          float leftSafe = 1.0 - 0.80 * exp(-pow(length((vScreenUv - vec2(0.22, 0.58)) * vec2(1.24, 1.12)), 2.0) * 3.1);
          float edgeMask = mix(1.0, smoothstep(0.68, 0.97, max(vScreenUv.x, 1.0 - vScreenUv.y * 1.22)), uEdgeOnly);
          gl_FragColor = vec4(col, profile * uFade * shimmer * vAlphaScale * leftSafe * edgeMask * uEnergy * uRibbonGain);
        }`;

      const U_SEGS = 104, V_BANDS = 10, FIL_COUNTS = [12, 16, 12];
      const membVerts = [], membDraws = [], filData = [], filMeta = [], filDraws = [];
      for (const wMul of [1.75, 1.0]) {
        for (let id = 0; id < 3; id++) {
          for (let vi = 0; vi < V_BANDS; vi++) {
            const v0 = -1.0 + (2.0 * vi) / V_BANDS, v1 = -1.0 + (2.0 * (vi + 1)) / V_BANDS, first = membVerts.length / 4;
            for (let ui = 0; ui <= U_SEGS; ui++) { const u = ui / U_SEGS; membVerts.push(u, v0, id, wMul, u, v1, id, wMul); }
            membDraws.push([first, (U_SEGS + 1) * 2]);
          }
        }
      }
      for (let id = 0; id < 3; id++) {
        const count = FIL_COUNTS[id];
        for (let k = 0; k < count; k++) {
          const frac = k / (count - 1), rawV = frac * 2.0 - 1.0, v = Math.sign(rawV) * Math.pow(Math.abs(rawV), 0.88);
          const isRim = (k <= 1 || k >= count - 2), isAcc = (k % 3 === 1), widthPx = isRim ? 6.2 : (isAcc ? 5.2 : 4.2);
          const alphaScale = (isRim ? 0.52 : (isAcc ? 0.38 : 0.24)) * (0.65 + 0.35 * Math.sin(frac * Math.PI)) * (id === 0 ? 0.88 : (id === 1 ? 1.24 : 1.12));
          const first = filData.length / 4;
          for (let ui = 0; ui <= U_SEGS; ui++) { const u = ui / U_SEGS; filData.push(u, v, id, -1.0, u, v, id, 1.0); filMeta.push(widthPx, alphaScale, widthPx, alphaScale); }
          filDraws.push([first, (U_SEGS + 1) * 2]);
        }
      }

      let bgProg = null, membProg = null, filProg = null, bgBuf = null, membBuf = null, filDataBuf = null, filMetaBuf = null;
      let bgLoc = null, membLoc = null, filLoc = null, bgAPos = -1, membAUv = -1, filADat = -1, filAMet = -1;

      function makeProg(vsSrc, fsSrc) {
        const compile = (type, src) => {
          const sh = gl.createShader(type);
          if (!sh) return null;
          gl.shaderSource(sh, src); gl.compileShader(sh);
          if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) { gl.deleteShader(sh); return null; }
          return sh;
        };
        const vs = compile(gl.VERTEX_SHADER, vsSrc), fs = compile(gl.FRAGMENT_SHADER, fsSrc);
        if (!vs || !fs) return null;
        const p = gl.createProgram();
        if (!p) return null;
        gl.attachShader(p, vs); gl.attachShader(p, fs); gl.linkProgram(p);
        return gl.getProgramParameter(p, gl.LINK_STATUS) ? p : null;
      }

      function initGlResources() {
        if (!gl || gl.isContextLost()) return false;
        bgProg = makeProg(BG_VERT, BG_FRAG); membProg = makeProg(MEMB_VERT, MEMB_FRAG); filProg = makeProg(FIL_VERT, FIL_FRAG);
        if (!bgProg || !membProg || !filProg) return false;
        const makeBuf = (arr) => {
          const b = gl.createBuffer();
          if (!b) return null;
          gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(arr), gl.STATIC_DRAW);
          return b;
        };
        bgBuf = makeBuf([-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1]);
        membBuf = makeBuf(membVerts); filDataBuf = makeBuf(filData); filMetaBuf = makeBuf(filMeta);
        if (!bgBuf || !membBuf || !filDataBuf || !filMetaBuf) return false;
        const locs = (p, ns) => Object.fromEntries(ns.map((n) => [n, gl.getUniformLocation(p, n)]));
        bgLoc = locs(bgProg, ['uBg', 'uC1', 'uC2', 'uC3', 'uShiftY', 'uEnergy', 'uEdgeOnly', 'uTime']);
        membLoc = locs(membProg, ['uTime', 'uShiftY', 'uTilt', 'uTwist', 'uFan', 'uPhase', 'uC1', 'uC2', 'uC3', 'uEnergy', 'uRibbonGain', 'uEdgeOnly']);
        filLoc = locs(filProg, ['uRes', 'uTime', 'uShiftY', 'uTilt', 'uTwist', 'uFan', 'uPhase', 'uC1', 'uC2', 'uC3', 'uEnergy', 'uRibbonGain', 'uEdgeOnly']);
        bgAPos = gl.getAttribLocation(bgProg, 'aPos'); membAUv = gl.getAttribLocation(membProg, 'aUvId');
        filADat = gl.getAttribLocation(filProg, 'aData'); filAMet = gl.getAttribLocation(filProg, 'aMeta');
        return !gl.isContextLost();
      }
      if (!initGlResources()) { canvas.remove(); return; }

      const isCapture = body.classList.contains('capture-mode');
      const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      const isStaticOnly = () => isCapture || reduced || (body.dataset.motion || 'none') === 'none';
      let destroyed = false, contextLost = false, rafId = 0, lastTs = performance.now(), elapsed = 1.8;

      function resizeCanvas() {
        if (destroyed || contextLost || !gl || gl.isContextLost()) return;
        const dpr = isCapture ? 1.0 : Math.min(window.devicePixelRatio || 1, 1.5);
        const w = Math.round(1920 * dpr), h = Math.round(1080 * dpr);
        if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; gl.viewport(0, 0, w, h); }
      }
      resizeCanvas();

      const initActive = stage.querySelector('.slide.is-active');
      const cur = { ...choreoForSlide(initActive) }, target = { ...cur };
      let activeUsesAmbient = isSlideAmbient(initActive);
      let lastActiveEl = initActive;
      const CHOREO_KEYS = ['shiftY', 'tilt', 'twist', 'fan', 'energy', 'ribbonGain', 'edgeOnly', 'phase'];
      const isSettling = () => CHOREO_KEYS.some((k) => Math.abs(cur[k] - target[k]) > 0.003);

      function applyRibbonUniforms(loc, tSec) {
        gl.uniform1f(loc.uTime, tSec); gl.uniform1f(loc.uShiftY, cur.shiftY); gl.uniform1f(loc.uTilt, cur.tilt);
        gl.uniform1f(loc.uTwist, cur.twist); gl.uniform1f(loc.uFan, cur.fan); gl.uniform1f(loc.uPhase, cur.phase);
        gl.uniform3fv(loc.uC1, pal.c1); gl.uniform3fv(loc.uC2, pal.c2); gl.uniform3fv(loc.uC3, pal.c3);
        gl.uniform1f(loc.uEnergy, cur.energy); gl.uniform1f(loc.uRibbonGain, cur.ribbonGain); gl.uniform1f(loc.uEdgeOnly, cur.edgeOnly);
      }

      function drawFrame(tSec) {
        if (destroyed || contextLost || !gl || gl.isContextLost() || !bgProg) return false;
        gl.disable(gl.BLEND); gl.useProgram(bgProg);
        gl.bindBuffer(gl.ARRAY_BUFFER, bgBuf); gl.enableVertexAttribArray(bgAPos); gl.vertexAttribPointer(bgAPos, 2, gl.FLOAT, false, 0, 0);
        gl.uniform3fv(bgLoc.uBg, pal.bg); gl.uniform3fv(bgLoc.uC1, pal.c1); gl.uniform3fv(bgLoc.uC2, pal.c2); gl.uniform3fv(bgLoc.uC3, pal.c3);
        gl.uniform1f(bgLoc.uShiftY, cur.shiftY); gl.uniform1f(bgLoc.uEnergy, cur.energy);
        gl.uniform1f(bgLoc.uEdgeOnly, cur.edgeOnly); gl.uniform1f(bgLoc.uTime, tSec);
        gl.drawArrays(gl.TRIANGLES, 0, 6);
        if (cur.ribbonGain > 0.004) {
          gl.enable(gl.BLEND); gl.blendFunc(gl.SRC_ALPHA, gl.ONE);
          gl.useProgram(membProg); gl.bindBuffer(gl.ARRAY_BUFFER, membBuf);
          gl.enableVertexAttribArray(membAUv); gl.vertexAttribPointer(membAUv, 4, gl.FLOAT, false, 0, 0);
          applyRibbonUniforms(membLoc, tSec);
          for (let i = 0; i < membDraws.length; i++) gl.drawArrays(gl.TRIANGLE_STRIP, membDraws[i][0], membDraws[i][1]);
          gl.useProgram(filProg); gl.bindBuffer(gl.ARRAY_BUFFER, filDataBuf);
          gl.enableVertexAttribArray(filADat); gl.vertexAttribPointer(filADat, 4, gl.FLOAT, false, 0, 0);
          gl.bindBuffer(gl.ARRAY_BUFFER, filMetaBuf); gl.enableVertexAttribArray(filAMet); gl.vertexAttribPointer(filAMet, 2, gl.FLOAT, false, 0, 0);
          gl.uniform2f(filLoc.uRes, canvas.width, canvas.height); applyRibbonUniforms(filLoc, tSec);
          for (let i = 0; i < filDraws.length; i++) gl.drawArrays(gl.TRIANGLE_STRIP, filDraws[i][0], filDraws[i][1]);
          gl.disableVertexAttribArray(filAMet);
        }
        return !gl.isContextLost();
      }

      const shouldSchedule = () => {
        if (destroyed || contextLost || isStaticOnly() || document.hidden || body.classList.contains('presenter-mode')) return false;
        return isSlideAmbient(stage.querySelector('.slide.is-leaving')) || (activeUsesAmbient && (!target.staticRole || isSettling()));
      };

      const lerp = (a, b, k) => a + (b - a) * k;
      function tick(now) {
        rafId = 0;
        if (destroyed || contextLost || !gl || gl.isContextLost()) return;
        const dt = Math.min(0.05, Math.max(0.001, (now - lastTs) / 1000));
        lastTs = now;
        const leavingAmb = isSlideAmbient(stage.querySelector('.slide.is-leaving'));
        if (!document.hidden && !body.classList.contains('presenter-mode') && (activeUsesAmbient || leavingAmb)) {
          const ks = 1 - Math.exp(-dt * 2.4);
          for (const k of CHOREO_KEYS) cur[k] = lerp(cur[k], target[k], ks);
          if (!isSettling()) Object.assign(cur, target);
          if (!target.staticRole) elapsed += dt;
          drawFrame(elapsed);
        }
        if (shouldSchedule()) rafId = requestAnimationFrame(tick);
      }

      function ensureLoop() {
        if (!rafId && shouldSchedule()) { lastTs = performance.now(); rafId = requestAnimationFrame(tick); }
      }

      function syncActiveSlide(snapImmediate) {
        const activeEl = stage.querySelector('.slide.is-active');
        const slideChanged = activeEl !== lastActiveEl;
        const wasAmbient = activeUsesAmbient;
        activeUsesAmbient = isSlideAmbient(activeEl);
        lastActiveEl = activeEl;
        if (destroyed || contextLost) { canvas.style.opacity = '0'; return; }
        const leavingEl = stage.querySelector('.slide.is-leaving');
        const inTransition = Boolean(leavingEl || stage.querySelector('.slide.is-entering'));
        canvas.style.opacity = (activeUsesAmbient || isSlideAmbient(leavingEl)) ? '1' : '0';
        const staticNow = isStaticOnly();
        if (activeUsesAmbient) {
          if (slideChanged || snapImmediate || !wasAmbient) {
            const nextC = choreoForSlide(activeEl);
            Object.assign(target, nextC);
            if (snapImmediate || !wasAmbient || (!inTransition && slideChanged)) Object.assign(cur, nextC);
          }
          if (staticNow || (target.staticRole && !isSettling())) drawFrame(staticNow ? 1.8 : elapsed);
        }
        if (!shouldSchedule() && rafId) { cancelAnimationFrame(rafId); rafId = 0; }
        ensureLoop();
      }

      const exportDataUrl = (mime, quality) => {
        if (destroyed || contextLost || !gl || gl.isContextLost() || !isSlideAmbient(stage.querySelector('.slide.is-active'))) return null;
        syncActiveSlide(true);
        if (!drawFrame(1.8)) return null;
        const fmt = mime || 'image/jpeg';
        return fmt === 'image/png' ? canvas.toDataURL('image/png') : canvas.toDataURL(fmt, quality || 0.90);
      };

      const api = {
        active: true,
        sync: (snap) => syncActiveSlide(Boolean(snap)),
        isActiveSlideAmbient: () => !destroyed && !contextLost && isSlideAmbient(stage.querySelector('.slide.is-active')),
        currentRoleState: () => {
          const activeEl = stage.querySelector('.slide.is-active'), ch = choreoForSlide(activeEl);
          return { ambient: !destroyed && !contextLost && isSlideAmbient(activeEl), contextLost: destroyed || contextLost, staticRole: Boolean(ch.staticRole), ribbonGain: Number(ch.ribbonGain.toFixed(3)), edgeOnly: Number(ch.edgeOnly.toFixed(3)) };
        },
        exportBackgroundImage: exportDataUrl,
        exportBackgroundPng: () => exportDataUrl('image/png')
      };
      window.__ottoAmbientSilk = api;

      function deactivateWebgl(permanent) {
        contextLost = true; api.active = false;
        if (rafId) { cancelAnimationFrame(rafId); rafId = 0; }
        bgProg = membProg = filProg = null; bgBuf = membBuf = filDataBuf = filMetaBuf = null;
        body.classList.remove('has-webgl-silk');
        canvas.style.opacity = '0'; canvas.style.display = 'none';
        if (permanent) {
          destroyed = true;
          canvas.removeEventListener('webglcontextlost', onContextLost, false);
          canvas.removeEventListener('webglcontextrestored', onContextRestored, false);
          canvas.remove();
        }
      }

      function onContextLost(ev) {
        ev.preventDefault();
        deactivateWebgl(false);
      }

      function onContextRestored() {
        if (destroyed) return;
        for (let i = 0; i < 16 && gl.getError() !== gl.NO_ERROR; i++) { /* clear stale error flags */ }
        canvas.width = 0; canvas.height = 0;
        if (!initGlResources()) { deactivateWebgl(false); return; }
        contextLost = false; resizeCanvas(); canvas.style.display = '';
        const activeEl = stage.querySelector('.slide.is-active');
        activeUsesAmbient = isSlideAmbient(activeEl);
        lastActiveEl = activeEl;
        if (activeUsesAmbient) {
          const nextC = choreoForSlide(activeEl);
          Object.assign(target, nextC); Object.assign(cur, nextC);
        }
        if (!drawFrame(isStaticOnly() ? 1.8 : elapsed) || gl.getError() !== gl.NO_ERROR || gl.isContextLost()) {
          deactivateWebgl(false);
          return;
        }
        api.active = true; body.classList.add('has-webgl-silk');
        syncActiveSlide(true);
      }

      canvas.addEventListener('webglcontextlost', onContextLost, false);
      canvas.addEventListener('webglcontextrestored', onContextRestored, false);

      body.classList.add('has-webgl-silk');
      canvas.style.opacity = activeUsesAmbient ? '1' : '0';
      if (activeUsesAmbient && !drawFrame(isStaticOnly() ? 1.8 : elapsed)) {
        deactivateWebgl(true); return;
      }

      window.addEventListener('resize', () => { resizeCanvas(); if (activeUsesAmbient && !destroyed && !contextLost) drawFrame(isStaticOnly() ? 1.8 : elapsed); ensureLoop(); });
      document.addEventListener('visibilitychange', () => { if (!document.hidden) ensureLoop(); });
      const mo = new MutationObserver(() => syncActiveSlide(isStaticOnly()));
      stage.querySelectorAll('.slide').forEach((el) => mo.observe(el, { attributes: true, attributeFilter: ['class'] }));
      mo.observe(body, { attributes: true, attributeFilter: ['data-motion'] });
      ensureLoop();
    })();
  </script>