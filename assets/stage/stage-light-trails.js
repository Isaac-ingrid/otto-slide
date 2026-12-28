// The same periodic geometry drives the live stage and the Office loops.
  const tau = 2 * Math.PI, {sin, cos} = Math;
  const period = 8;

  // A trefoil seen obliquely. Phase varies along, rather than around, the tube.
  function knot(u, strand, phase) {
    const t = tau*u, v = tau*strand + 2*t + .26*sin(3*t-phase);
    const a = 2*t + .7, b = 3*t+1.2;
    const r = 345 + 132*cos(b) + 94*cos(v) + 18*sin(b-phase);
    const x = r*cos(a), y = .56*r*sin(a)+115*sin(b)+109*sin(v)+19*cos(4*t-phase);
    return [620+x+.36*y, 520+y-.22*x];
  }

  function wave(u, strand, phase) {
    const v = strand-.5, a = u*tau;
    return [1080*u, 206 + (82+24*cos(a-phase))*sin(1.36*a-phase+.26*v)
      + (148+52*sin(a+phase))*v*cos(1.28*a+.9*sin(phase)) + 14*sin(3*a-phase+v*5)];
  }

  function path(ctx, fn, v, phase, from, to, steps) {
    ctx.beginPath();
    for (let i=0; i<=steps; ++i) {
      const [x,y] = fn(from+(to-from)*i/steps,v,phase);
      if (i) ctx.lineTo(x,y);
      else ctx.moveTo(x,y);
    }
  }

  function flare(ctx,x,y,r,color,star) {
    const g=ctx.createRadialGradient(x,y,0,x,y,r);
    g.addColorStop(0,'#ffffff');
    g.addColorStop(.075,color+'ee');
    g.addColorStop(.32,color+'55');
    g.addColorStop(1,color+'00');
    ctx.fillStyle=g;
    ctx.fillRect(x-r,y-r,2*r,2*r);
    if (!star) return;
    ctx.beginPath();
    ctx.moveTo(x-r*.63,y);
    ctx.quadraticCurveTo(x,y,x,y-r*.81);
    ctx.quadraticCurveTo(x,y,x+r*.63,y);
    ctx.quadraticCurveTo(x,y,x,y+r*.81);
    ctx.quadraticCurveTo(x,y,x-r*.63,y);
    ctx.fillStyle='#fff';
    ctx.fill();
  }

  function draw(ctx, mode, seconds) {
    const ring = mode==='knot', fn = ring ? knot : wave;
    const w=ring ? 1240 : 1080, h=ring ? 1047 : 410;
    const clock = seconds/period, phase = tau*clock;
    ctx.setTransform(ctx.canvas.width/w,0,0,ctx.canvas.height/h,0,0);
    ctx.globalCompositeOperation='source-over';
    ctx.globalAlpha=1;
    ctx.fillStyle='#0c091c';
    ctx.fillRect(0,0,w,h);
    if (ring) { ctx.translate(w*.034,h*.034); ctx.scale(.932,.932); }
    // A broad, dim second exposure under the finer strands.
    const tint=ctx.createLinearGradient(90,0,w-80,h*.77);
    const shift=.064*sin(phase);
    [[0,'#6836fd'],[.16+shift,'#ffa3f2'],[.33+shift,'#9d5cff'],
     [.49+shift,'#ff90dd'],[.67+shift,'#883cff'],[.87+shift,'#56e9ff'],[1,'#ab76ff']]
      .forEach(([p,c])=>tint.addColorStop(p,c));
    ctx.strokeStyle=tint;
    ctx.globalCompositeOperation='lighter';
    ctx.lineJoin='round';
    ctx.lineCap='butt';
    for(let i=0;i<15;i++){
      path(ctx,fn,(i+.37)/15,phase,0,1,ring?172:72);
      ctx.globalAlpha=ring ? .012:.009;
      ctx.lineWidth=ring?54:39;
      ctx.stroke();
    }
    ctx.globalCompositeOperation='source-over';
    const count=ring?90:46;
    for(let i=0;i<count;i++){
      const v=i/count;
      path(ctx,fn,v,phase,0,1,ring?230:95);
      const shine = (.5+.5*cos(3*tau*v-phase*2))**4;
      ctx.lineWidth=ring?1.55+shine*.86:1.4+shine;
      ctx.globalAlpha=(ring ? .39:.42)+.42*shine;
      ctx.stroke();
    }
    // Short packets travel on the same individual strands as the mesh.
    ctx.globalCompositeOperation='lighter';
    ctx.lineCap='round';
    for(let i=0;i<(ring?9:6);i++){
      const v = (i*.381966+.075)%1;
      const u = (clock*(ring?1:2)+i*.2857+.07)%1;
      const color = ['#84faff','#ff80e9','#bd8dff'][i%3];
      const lead=i%3===0;
      const length=ring?(lead ? .06:.026):.145;
      for(let j=0;j<12;j++){
        const from=u-length*(j+1)/12;
        path(ctx,fn,v,phase,from,from+length/12,ring?4:2);
        const strength=(1-j/12)**1.6;
        ctx.strokeStyle=color;
        ctx.lineWidth=lead?16:7;
        ctx.globalAlpha=.15*strength;
        ctx.stroke();
        ctx.lineWidth=lead?3.8:2;
        ctx.globalAlpha=.97*strength;
        ctx.stroke();
      }
      const [x,y]=fn(u,v,phase);
      ctx.globalAlpha=lead ? .97:.73;
      flare(ctx,x,y,lead?(ring?43:23):15,color,lead);
    }
    if(ring) {
      // Stationary stars are landmarks against the moving filaments.
      [[782,253],[208,458],[1033,589],[394,836],[630,508]].forEach(([x,y],i)=>{
        ctx.globalAlpha=.78+.21*sin(phase*2+i*1.8);
        flare(ctx,x,y,39+15*cos(phase*2+i*1.8),'#ad8aff',true);
      });
    } else {
      // Leave the centre free for a large number or several lines of copy.
      ctx.globalCompositeOperation='source-over';
      ctx.globalAlpha=1;
      const fade=ctx.createLinearGradient(0,0,w,0);
      [[0,'38'],[.12,'73'],[.24,'ff'],[.76,'ff'],[.88,'73'],[1,'38']]
        .forEach(([p,a])=>fade.addColorStop(p,'#0c091c'+a));
      ctx.fillStyle=fade;
      ctx.fillRect(0,0,w,h);
    }
  }
