// Time is in seconds. The Office loops are rendered with the same functions.
function draw(ctx, mode, seconds) {
  const {PI, cos, sin} = Math;
  const t = 2 * PI * seconds / (mode === 'stack' ? 6 : 9.6);
  const wide = mode === 'sky';
  const [w,h] = mode === 'stack' ? [360,340] : wide ? [1920,1080] : [1080,690];
  ctx.setTransform(ctx.canvas.width/w,0,0,ctx.canvas.height/h,0,0);
  ctx.globalAlpha=1;
  ctx.globalCompositeOperation='source-over';
  function rect(x,y,a,b,fill) {
    ctx.fillStyle=fill;
    ctx.fillRect(x,y,a,b);
  }
  function disc(x,y,r,fill) {
    ctx.beginPath();
    ctx.arc(x,y,r,0,PI*2);
    ctx.fillStyle=fill;
    ctx.fill();
  }
  function path(d,fill) {
    ctx.fillStyle=fill;
    ctx.fill(new Path2D(d));
  }
  function gradient(g,colors) {
    colors.forEach(([p,color])=>g.addColorStop(p,color));
    return g;
  }
  function halo(x,y,r,col) {
    const g=gradient(ctx.createRadialGradient(x,y,0,x,y,r),[[0,col+'ef'],[.22,col+'61'],[1,col+'00']]);
    rect(x-r,y-r,r*2,r*2,g);
  }
  function mix(a,b,k) {
    return 'rgb('+a.map((v,i)=>Math.round(v*(1-k)+b[i]*k)).join(',')+')';
  }

  if (mode==='stack') {
    rect(0,0,w,h,'#edeff2');
    // Three brushed plates. Broad reflections and thin bevel glints move
    // in different directions as a strip light passes across the stack.
    const relief = new Path2D();
    relief.roundRect(-109,-109,218,218,26);
    function face(y,fill,line=false) {
      ctx.save();
      ctx.translate(0,y);
      ctx.scale(1,.56);
      ctx.rotate(PI/4);
      if (line) {
        ctx.strokeStyle=fill;
        ctx.lineWidth=1.65;
        ctx.stroke(relief);
      } else {
        ctx.fillStyle=fill;
        ctx.fill(relief);
      }
      ctx.restore();
    }
    function reflection(x,width,slant,warm) {
      const c=warm?'#fff2ab':'#ffffff';
      return gradient(ctx.createLinearGradient(x-width,0,x+width,slant),[
        [0,c+'00'],[.27,c+'18'],[.45,c+'60'],[.5,c+'e8'],[.57,c+'53'],[.78,c+'1b'],[1,c+'00']]);
    }
    ctx.translate(180,0);
    ctx.save();
    ctx.translate(1,301);
    ctx.scale(1,.18);
    ctx.globalAlpha=.17;
    halo(0,0,147,'#49536c');
    ctx.restore();
    for(let i=0;i<3;i++){
      ctx.save();
      const hot=i===1, phase=t-.43*i;
      const y=224-i*67-2.6*sin(phase)*i;
      ctx.translate(0,y);
      const edge=gradient(ctx.createLinearGradient(-143,0,143,0),hot?
        [[0,'#af2a02'],[.21,'#ff7103'],[.53,'#cd2800'],[.94,'#ff4004'],[1,'#ff9a12']]:
        [[0,'#343943'],[.065,'#ffffff'],[.17,'#7a8391'],[.46,'#373d4c'],[.51,'#e0e3ef'],[.72,'#757d8c'],[.94,'#222532'],[1,'#fafafa']]);
      const drift=18*sin(phase);
      const steel=gradient(ctx.createLinearGradient(-120+drift,-60,111+drift,49),
        [[0,'#fafbff'],[.22,'#a2aab7'],[.44,'#fff'],[.71,'#8e99ad'],[1,'#eff2fc']]);
      const copper=gradient(ctx.createLinearGradient(-123,0,120,0),
        [[0,'#ffa719'],[.27,'#ff7307'],[.69,'#ff3b00'],[1,'#ff6607']]);
      for(let z=17;z>0;z-=1) face(z,edge);
      const x=-194*cos(phase);
      ctx.save();
      ctx.globalCompositeOperation='source-atop';
      // The same curved contour keeps the moving rim light inside the bevel.
      const flash=reflection(-x,33,5,hot);
      for(let z=16;z>1;z-=2) face(z,flash);
      ctx.restore();
      face(0,hot?copper:steel);
      face(0,reflection(x,85,48,hot));
      face(0,hot?'#ffcd77':'#fefeff',true);
      if(i===2){
        ctx.save();
        ctx.scale(1,.56);
        ctx.rotate(-PI/4);
        path('M-58 45v-43h27v43ZM-14 45v-71h27v71ZM30 45v-102h27v102Z','#1d2028');
        ctx.restore();
      }
      const spot=115*sin(phase);
      const sy=84-.56*Math.hypot(spot,12);
      ctx.globalCompositeOperation='lighter';
      ctx.globalAlpha=.52+.4*cos(phase*2);
      halo(spot,sy,hot?21:12,hot?'#ffb443':'#d4efff');
      ctx.restore();
    }
    return;
  }

  const dusk=(1-cos(t))*.5;
  const sx=734+29*sin(t), sy=325+91*dusk;
  if(wide) {
    const sky=gradient(ctx.createLinearGradient(0,0,0,850),[
      [0,mix([255,99,38],[229,100,115],dusk)],
      [.57,mix([255,147,59],[255,127,73],dusk)],
      [1,mix([255,189,84],[255,159,81],dusk)]]);
    rect(0,0,w,h,sky);
    ctx.translate(840,270);
  } else {
    rect(0,0,w,h,'#fff1d9');
  }
  ctx.globalAlpha=wide?.53:.21;
  halo(sx,sy,wide?605:355,'#ffe395');
  ctx.globalAlpha=1;
  const sun=gradient(ctx.createLinearGradient(0,sy-287,0,sy+215),[
    [0,mix([255,247,186],[255,221,159],dusk)],[1,mix([255,163,64],[255,108,55],dusk)]]);
  disc(sx,sy,287,sun);
  // Narrow banks of haze drift across the disk, with a slower distant layer.
  for(let i=0;i<5;i++) {
    const x=612+220*sin(i*9.7+t), y=102+i*63+11*cos(t+i);
    ctx.save();
    ctx.translate(x,y);
    ctx.rotate(-.045);
    ctx.scale(1,.024+.008*(i%3));
    ctx.globalAlpha=.26-.11*dusk;
    halo(0,0,277,'#fff4cd');
    ctx.restore();
  }
  // Static building positions. Only the light changes from frame to frame.
  let seed=210;
  const rand=()=>((seed=(seed*16807)%2147483647)/2147483647);
  function windowLight(x,y,width,height,phase) {
    const lit=Math.max(0,Math.min(1, (dusk-.33*sin(phase)-.24)*3));
    ctx.globalAlpha=.19+lit*.77;
    rect(x,y,width,height,'#ffdc88');
    ctx.globalAlpha=1;
  }
  function district(c,H,W,Y) {
    for(let i=0;i<Math.ceil(1080/W);i++) {
      const x=i*W, height=(rand()**1.6+.12)*H, y=Y-height;
      rect(x,y,W+2,height+2,c);
      rect(x+3,y-11,W*.65,22,c);
      rect(x+9,y-26,2,40,c);
      for(let j=0;j<Math.floor(height/16);j++)
        for(let k=0;k<Math.floor(W/11);k++)
          if(rand()<.32) windowLight(x+5+11*k,y+j*16+4,5,7,i*11+j*8+k);
    }
  }
  if(wide) {
    for(let i=0;i<30;i++) {
      const x=-840+28*i, y=Math.floor(415+49*sin(i*4)+62*cos(i*1.2));
      const c=mix([206,74,42],[154,51,54],dusk);
      rect(x,y,29,560,c);
      rect(x+3,y-9,14,14,c);
      for(let j=0;j<6;j++) windowLight(x+8,y+15+j*22,13,5,i+j);
    }
    for(let i=0;i<15;i++) rect(-840+i*61,495+Math.round(sin(i)*45),62,201,'#541925');
  }
  district(mix([218,77,40],[170,56,58],dusk),208,32,548);
  ctx.globalAlpha=.52-.25*dusk;
  halo(sx,sy+54,235,'#ffb24a');
  ctx.globalAlpha=1;
  district(mix([161,43,38],[115,32,51],dusk),235,46,586);
  district(mix([75,25,35],[59,24,44],dusk),213,61,639);
  const dark='#200f1a';
  rect(-840,585,1920,240,dark);
  path('M590 600V336h16v-26h16v-33h11v-18h12v-60h4v60h12v18h11v33h16v26h16v267Z',dark);
  const gold=mix([255,164,61],[255,225,150],dusk);
  disc(647,382,37,gold);
  path('M644 352h6v28l19 8 -2 6 -23 -10Z',dark);
  for(let j=0;j<6;j++) rect(610,438+j*22,76,5,gold);
  path('M68 589V526L278 438L488 526V596Z',dark);
  for(const y of [513,526])rect(80,y,393,3,gold);
  for(let i=0;i<9;i++) {
    const x=100+42*i;
    const heat=Math.min(1,Math.max(0,3*dusk-i*.21));
    path('M'+x+' 585v-34a12 12 0 0 1 24 0v34Z',mix([224,111,45],[255,232,159],heat));
    ctx.globalAlpha=heat*.39;
    halo(x+12,561,47,'#ff951e');
    ctx.globalAlpha=1;
  }
  path('M776 602V561l152 -61 152 61v40Z',dark);
  for(let j=0;j<7;j++)rect(804+37*j,569,23,23,gold);
  ctx.globalAlpha=.22+.51*dusk;
  halo(647,382,74,'#ffad3b');
  ctx.globalAlpha=1;
}
