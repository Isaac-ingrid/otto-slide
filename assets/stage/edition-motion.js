// Inlined only for the three edition themes. Share the stage cancellation lifecycle.
function editionChoreography(book) {
  return function play(page, previous, direction = 1) {
    if (isMotionDisabled() || !page.animate || editMode) return settleAll();
    let end = sampleSwitch(page,previous,direction);
    const ease = 'cubic-bezier(.2,.76,.19,1)';
    const soft = 'cubic-bezier(.42,0,.29,1)';
    function animate(el, frames, duration, delay = 0, easing = ease) {
      delay = Math.max(0, delay - Number(page.dataset.entryLead || 0));
      trackAnim(el.animate(frames, {duration, delay, easing, fill:'both'}));
      end = Math.max(end, duration + delay);
    }
    function reveal(selector, delay, duration, gap = 0, y = 0) {
      page.querySelectorAll(selector).forEach((el,i) => {
        const frames = y ? [{opacity:0,translate:'0 '+y+'px'}, {opacity:1,translate:'0 0'}] : [{opacity:0},{opacity:1}];
        animate(el,frames,duration,delay+i*gap,y ? ease : soft);
      });
    }
    function trace(selector, delay, duration, gap) {
      page.querySelectorAll(selector).forEach((el,i) => {
        const len = el.getTotalLength();
        animate(el,[{strokeDasharray:String(len),strokeDashoffset:String(len)},
                    {strokeDasharray:String(len),strokeDashoffset:'0'}],duration,delay+i*gap);
      });
    }
    // Keep the typography stationary over the full-bleed photograph.
    function photograph(scale, duration) {
      if (!page.querySelector('.bleed-slide')) return;
      const layer = document.createElement('div');
      layer.setAttribute('aria-hidden','true');
      layer.style.cssText='position:absolute;inset:0;pointer-events:none;background:inherit';
      page.prepend(layer);
      addCleanup(() => layer.remove());
      animate(layer,[{transform:'scale('+scale+')'},{transform:'scale(1)'}],duration,0,'cubic-bezier(.15,.5,.4,1)');
    }
    if (book === 'clay') {
      reveal('.ed-kicker,.chap-kicker,.thesis-kicker,.edition-label,.bleed-kicker',40,350);
      reveal('img',80,560);
      reveal('h1,h2,.chap-num',145,490,0,10);
      reveal('.ed-sub,.edition-copy p,.spot-lead,.spot-spec-title,.spot-spec-note,.spot-caption,.chap-lead,.bleed-caption,.thesis-foot',300,420,65);
      trace('.rail-canvas path',160,540,105);
      reveal('.rail-canvas text',330,350,52);
      reveal('.edition-rule,.chap-step',240,400,85);
    } else if (book === 'dial') {
      const feature = page.querySelector('.mag-slide,.spot-slide,.bleed-slide');
      photograph(1.10,1700);
      page.querySelectorAll('img').forEach(el => {
        animate(el,[{clipPath:'inset(45% 14%)',scale:'1.13'},{clipPath:'inset(0% 0%)',scale:'1'}],840,150);
        animate(el,[{filter:'brightness(.65)'},{filter:'brightness(1.16)',offset:.6},{filter:'brightness(1)'}],1000,140,soft);
      });
      reveal('.edition-label,.bleed-kicker,.min-kicker',140,300);
      reveal('h2',feature ? 370 : 140,480,0,32);
      reveal('.spot-lead,.spot-spec-title,.spot-spec-note,.spot-caption,.mag-body,.bleed-caption,.min-note',650,400,110,14);
      reveal('.edition-rule,.ledger-lead,.term-lead,.quad-head p,.topo-head p,thead',310,340);
      trace('.topo-frame rect,.topo-frame circle:nth-of-type(-n+2)',200,720,75);
      trace('.topo-frame path',720,500,0);
      reveal('.topo-frame circle:nth-of-type(n+3),.topo-frame text',665,270,115);
      trace('.quad-frame path',240,500,0);
      reveal('.quad-frame text,.quad-frame circle',370,280,43);
      reveal('tbody tr,.term-box,.annot-item',415,365,125,12);
    } else {
      photograph(1.055,4800);
      page.querySelectorAll('img').forEach((el,i) => {
        const delay = 80 + i*670;
        animate(el,[{opacity:0},{opacity:1}],1150,delay,soft);
        animate(el,[{scale:'1.032'},{scale:'1'}],3850,delay,'ease-out');
      });
      reveal('.bleed-kicker,.edition-label,.min-kicker,.thesis-kicker',490,760);
      reveal('h2,.kpi-num',760,1080,140,9);
      reveal('.mag-body,.card-sub,.kpi-note,.bleed-caption,.min-note,.thesis-foot,.delta-cols p',1420,930,310);
    }
    settleTimer = setTimeout(settleAll,end + 60);
  };
}
