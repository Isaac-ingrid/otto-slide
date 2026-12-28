function annualMotion() {
  return function show(page, previous, direction=1) {
    if (isMotionDisabled() || !page.animate || editMode) return settleAll();
    const css=getComputedStyle(page);
    const k=Number(css.getPropertyValue('--annual-style'));
    const duration=Number(css.getPropertyValue('--annual-duration'));
    const ease='cubic-bezier(.22,.72,.22,1)';
    let end=sampleSwitch(page,previous,direction);
    function run(el,frames,ms,delay=0){
      trackAnim(el.animate(frames,{duration:ms,delay,fill:'both',easing:ease}));
      end=Math.max(end,ms+delay);
    }
    const masks=['0 100% 0 0','0 0 100% 0','40% 40% 40% 40%','0 0 0 100%','0 0 0 0','100% 0 0 0'];
    for(const el of page.querySelectorAll('[data-annual]')){
      const delay=Number(el.dataset.annual);
      const from=[{translate:'-26px 0'},{translate:'0 8px'},{scale:'.962'},{translate:'20px 0'},{translate:'0 4px'},{translate:'0 17px'}][k];
      const frames=el.dataset.graphic==='1' && k!==4 ?
        [{clipPath:'inset('+masks[k]+')'},{clipPath:'inset(0 0 0 0)'}] :
        [{opacity:0,...from},{opacity:1,translate:'0 0',scale:'1'}];
      run(el,frames,Number(el.dataset.annualDur)||duration,delay);
    }
    settleTimer=setTimeout(settleAll,end+50);
  }
}