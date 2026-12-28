  // Stage lifecycle: one canvas, only while an illustrated slide is on screen.
  const stage = document.getElementById('deck-stage');
  if (!stage) return;
  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  const canvas = document.createElement('canvas');
  canvas.className = 'trail-surface';
  canvas.setAttribute('aria-hidden','true');
  const ctx = canvas.getContext('2d', {alpha:false});
  if (!ctx) return;
  let frame=0, prev=0, elapsed=0, active=null, visible=true, printing=false;
  function stop() {
    cancelAnimationFrame(frame);
    frame=0;
    prev=0;
    canvas.remove();
    active=null;
  }
  function paint(now) {
    if (!active) return;
    const delta = now-prev;
    if (!prev || delta>=30) {
      if (prev) elapsed+=Math.min(delta,100)/1000;
      prev=now;
      draw(ctx,active.dataset.lightTrail,elapsed);
      // The picture owns the entrance cue. Carry its opacity to the live surface.
      const cs=getComputedStyle(active);
      canvas.style.opacity=cs.opacity;
      canvas.style.clipPath=cs.clipPath;
      canvas.style.transform=cs.transform;
      // Filtering a cutout with an opaque matte would reveal its rectangular edge.
      canvas.style.filter=active.dataset.lightTrail==='sky'?cs.filter:'none';
    }
    frame=requestAnimationFrame(paint);
  }
  function resize() {
    if (!active) return;
    const w=Math.ceil(active.offsetWidth * stage.getBoundingClientRect().width / stage.offsetWidth * Math.min(1.5,devicePixelRatio));
    const width=Math.min(1260,Math.max(320,w));
    const height=Math.round(width * active.offsetHeight / active.offsetWidth);
    if (width!==canvas.width || height!==canvas.height) {
      canvas.width=width;
      canvas.height=height;
      prev=0;
    }
  }
  function sync() {
    const body=document.body;
    const blocked=printing || document.hidden || !visible || reduce.matches ||
      body.dataset.motion==='none' || body.matches('.capture-mode,.presenter-mode,.edit-mode') ||
      document.querySelector('.deck-overview.is-open,.deck-blackout.is-open');
    const next=blocked ? null : stage.querySelector('.slide.is-active img[data-light-trail]');
    for (const old of stage.querySelectorAll('canvas.trail-exit')) {
      if (blocked || !old.closest('.is-leaving')) old.remove();
    }
    if (next===active) return;
    // During a crossfade hold the current exposure on the outgoing slide,
    // otherwise it would jump back to the static poster for a few frames.
    if (!blocked && active && active.closest('.is-leaving')) {
      const still=canvas.cloneNode(false);
      still.classList.add('trail-exit');
      still.getContext('2d').drawImage(canvas,0,0);
      canvas.after(still);
    }
    stop();
    if (!next || !next.offsetWidth) return;
    active=next;
    canvas.style.cssText=active.style.cssText;
    // WAAPI may have already written a transform on the original image.
    canvas.style.transform='none';
    canvas.style.pointerEvents='none';
    active.after(canvas);
    resize();
    elapsed=0;
    paint(performance.now());
  }
  const observer=new MutationObserver(sync);
  for(const el of document.querySelectorAll('#deck-stage .slide,.deck-overview,.deck-blackout,body')){
    observer.observe(el,{attributes:true,attributeFilter:['class','data-motion']});
  }
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(entries=>{visible=entries[0].isIntersecting;sync()}).observe(stage);
  }
  reduce.addEventListener('change',sync);
  document.addEventListener('visibilitychange',sync);
  window.addEventListener('beforeprint',()=>{printing=true;sync()});
  window.addEventListener('afterprint',()=>{printing=false;sync()});
  window.addEventListener('resize',resize);
  window.addEventListener('pagehide',stop);
  window.addEventListener('pageshow',sync);
  sync();
