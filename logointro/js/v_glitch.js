// logointro/js/v_glitch.js — GLITCH ("signal"): the fern sting's grammar as our own variant.
// A CRT switches on (a line opens into the frame) over a dark tech ground (grid, drifting panels, a constellation, circuit
// traces with running pulses) → the mark boots: torn horizontal bands slide and flicker, RGB channels split, smeared
// streaks, its shapes swap places like a scramble and lock left to right → a punch locks it whole → it holds with small
// glitches → it tears and collapses back into a line. Colours: brand ground / accent / accent2, the mark in its own.
"use strict";
(function () {
  const K = window.LIK;
  const TL = { line: 0.07, open: 0.30, boot: 0.24, lock: 1.08, micro: [1.95, 2.8, 3.62], out: 4.80, end: 5.35 };

  const FS = K.COMMON + K.SCR + `
  in vec2 vUV; out vec4 o;
  uniform float uOpen, uLine, uBoot, uLockK, uMicro, uOut, uPunch, uFlash, uNI;
  uniform vec4 uIsl[32];          // island centre (logo space) + lock time
  float seg(vec2 p, vec2 a, vec2 b){ vec2 pa=p-a, ba=b-a; float h=sat(dot(pa,ba)/dot(ba,ba)); return length(pa-ba*h); }
  vec3 ground(vec2 s, float t){
    vec3 col=mix(cGround*0.9, mix(cGround,cAccent2,0.30)*1.1, exp(-pow(length(s*vec2(0.7,1.0))/0.75,2.)));
    // grid
    vec2 g=abs(fract((s+vec2(0.,-t*0.01))/0.072)-0.5);
    float gl=smoothstep(0.497,0.5,max(g.x,g.y));
    col+=mix(cAccent2,cInk,0.3)*gl*0.05;
    // drifting panels
    for(int i=0;i<6;i++){
      float fi=float(i);
      vec2 c=vec2(hash11(fi*3.7)*1.6-0.8, hash11(fi*5.1)*0.8-0.4)+vec2(t*0.006*(0.5+hash11(fi)),0.);
      vec2 h=vec2(0.06+0.12*hash11(fi*7.3),0.03+0.06*hash11(fi*2.2));
      vec2 d=abs(s-c)-h;
      float box=step(max(d.x,d.y),0.);
      float edge=smoothstep(0.0022,0.0,abs(max(d.x,d.y)));
      col+=mix(cAccent2,cInk,0.45)*(box*0.035+edge*0.16);
    }
    // constellation
    float lines=0., dots=0.;
    for(int i=0;i<14;i++){
      float fi=float(i);
      vec2 a=vec2(hash11(fi*9.1)*1.7-0.85, hash11(fi*4.3)*0.9-0.45)+0.01*vec2(sin(t*0.4+fi),cos(t*0.3+fi));
      vec2 b=vec2(hash11((fi+1.)*9.1)*1.7-0.85, hash11((fi+1.)*4.3)*0.9-0.45)+0.01*vec2(sin(t*0.4+fi+1.),cos(t*0.3+fi+1.));
      vec2 c=vec2(hash11((fi+3.)*9.1)*1.7-0.85, hash11((fi+3.)*4.3)*0.9-0.45)+0.01*vec2(sin(t*0.4+fi+3.),cos(t*0.3+fi+3.));
      if(length(a-b)<0.55) lines+=smoothstep(0.0016,0.0,seg(s,a,b));
      if(length(a-c)<0.45) lines+=smoothstep(0.0016,0.0,seg(s,a,c))*0.6;
      dots+=smoothstep(0.006,0.0025,length(s-a));
    }
    col+=mix(cAccent,cInk,0.25)*(lines*0.22+dots*1.2);
    // circuit traces with running pulses
    for(int i=0;i<5;i++){
      float fi=float(i);
      vec2 a=vec2(hash11(fi*1.9)*1.8-0.9, hash11(fi*6.6)*0.9-0.45);
      vec2 b=vec2(a.x+0.25+0.3*hash11(fi*2.4), a.y);
      vec2 c=vec2(b.x, b.y+(hash11(fi*8.8)-0.5)*0.4);
      vec2 d=vec2(c.x+0.2+0.2*hash11(fi*3.3), c.y);
      float dd=min(seg(s,a,b),min(seg(s,b,c),seg(s,c,d)));
      float tr=smoothstep(0.0022,0.0,dd);
      // pulse position along the path
      float L1=length(b-a), L2=length(c-b), L3=length(d-c), Lt=L1+L2+L3;
      float u=fract(t*0.35+hash11(fi*4.4))*Lt;
      vec2 pp=u<L1? mix(a,b,u/L1) : u<L1+L2? mix(b,c,(u-L1)/L2) : mix(c,d,(u-L1-L2)/L3);
      float pulse=exp(-pow(length(s-pp)/0.03,2.))*tr;
      col+=cAccent*(tr*0.22+pulse*2.2);
    }
    return col;
  }
  vec4 logoAt(vec2 p, float t){
    // the boot: bands, scramble, smear, flicker; settles by lock; small glitches later
    float st=floor(t*15.);                                 // re-rolled every 2 frames
    float amp=(1.0-uLockK)*mix(0.55,0.0,eOut3(uBoot))+uMicro*0.08+uOut*0.6;
    float bandsA=floor((p.y+0.7)*mix(9.,22.,hash11(st)));
    float bandsB=floor((p.y+0.7)*41.);
    float hA=hash12(vec2(bandsA,st)), hB=hash12(vec2(bandsB,st+3.));
    float on=step(mix(0.75,0.0,eOut3(uBoot))*(1.0-uLockK)+uOut*0.6, hA);
    float dx=(hA-0.5)*amp*(hB>0.7?1.6:1.0);
    vec2 q=p-vec2(dx*uAspectLogo,0.);
    // scramble: an island shows another island's content until its lock time
    float isl=compAt(p);
    if(isl>0.5 && uLockK<1.0 && uBoot>0.0){
      int ii=int(isl)-1;
      vec4 me=uIsl[ii];
      if(t<me.w){
        float jj=floor(hash12(vec2(isl*7.1,st))*uNI);
        vec4 other=uIsl[int(jj)];
        q+=other.xy-me.xy;
      }
    }
    float split=0.012+amp*0.06;
    vec4 cr=logoTex(q+vec2(split,0.)), cg=logoTex(q), cb=logoTex(q-vec2(split,0.));
    vec3 rgb=vec3(toLin(cr.rgb).r*cr.a, toLin(cg.rgb).g*cg.a, toLin(cb.rgb).b*cb.a);
    float a=max(cg.a,max(cr.a,cb.a));
    // smear streaks (pixel-sort look) on a few bands
    if(hB>1.0-0.35*amp){
      for(int k=1;k<7;k++){ vec4 sm=logoTex(q-vec2(float(k)*0.03,0.)); rgb=max(rgb,toLin(sm.rgb)*sm.a*pow(0.78,float(k))); a=max(a,sm.a*pow(0.78,float(k))); }
    }
    // noise blocks
    float nearL=step(abs(p.x),uAspectLogo*0.62)*step(abs(p.y),0.62);
    float blk=step(0.975-0.05*amp,hash12(floor(p*vec2(7.,22.))+st))*nearL;
    rgb=mix(rgb,mix(cAccent,cInk,hash11(st))*1.2,blk*step(0.02,amp));
    a=max(a,blk*step(0.02,amp)*0.85);
    return vec4(rgb,a)*on;
  }
  void main(){
    vec2 s=scr();
    float t=uT;
    vec3 col=ground(s,t);
    vec2 p=toLogo(s);
    float sd=sdLogo(p);
    vec4 lg=logoAt(p,t);
    col+=cAccent*exp(-max(sd,0.)/0.08)*0.10*uLockK;
    col=mix(col,lg.rgb/max(lg.a,1e-3)*(1.0+uFlash*0.9),lg.a);
    vec4 ti=titleAt(p);
    col=mix(col,toLin(ti.rgb),ti.a*uLockK*(1.0-uOut));
    // scanlines
    col*=0.94+0.06*sin(gl_FragCoord.y*1.7);
    // CRT on/off: a line opens into the frame (and closes at the end)
    float h=uOpen*0.62;
    float w=uLine;
    float mask=smoothstep(h+0.004,h,abs(s.y))*smoothstep(w+0.01,w,abs(s.x));
    float lineGlow=exp(-pow(s.y/0.004,2.))*smoothstep(w+0.02,w-0.2,abs(s.x))*(1.0-uOpen)*step(0.001,uLine);
    col=col*mask+vec3(1.)*lineGlow*3.0;
    o=vec4(col,1.);
  }`;

  const V = {
    dur: TL.end,
    shutter: 0.35,
    samples(t) { return Math.max(1, Math.round(((t < TL.lock + 0.3) || t > TL.out ? 4 : 2) * (window.SCENE.quality || 1))); },
    init(api) {
      this.api = api; this.c = K.brand(api); this.lay = K.layout(api, { maxH: 0.30 });
      const M = api.M, isl = (M.islands_list || []).slice(0, 32);
      const d = new Float32Array(32 * 4);
      isl.forEach((x, i) => {
        d[i * 4] = (x.cx - 0.5) * M.aspect; d[i * 4 + 1] = 0.5 - x.cy;
        d[i * 4 + 2] = x.area; d[i * 4 + 3] = 0.52 + 0.45 * x.cx + 0.05 * Math.sin(i * 7.1);
      });
      this.isl = { vec: 4, data: d }; this.nI = Math.max(1, isl.length);
      this.exit = (api.S.params || {}).exit || "crt";
      this.cues = [
        { t: 0.02, kind: "zap", gain: -16 },
        { t: TL.boot + 0.02, kind: "data", gain: -17, dur: TL.lock - TL.boot },
        { t: TL.boot + 0.10, kind: "glitch", gain: -15 },
        { t: TL.lock - 0.35, kind: "glitch", gain: -16 },
        { t: TL.lock, kind: "riser_to", dur: 0.7, gain: -16 },
        { t: TL.lock, kind: "impact", gain: -5 }, { t: TL.lock, kind: "sub", gain: -9 },
        { t: TL.lock + 0.05, kind: "tail", dur: TL.end - TL.lock, gain: -24 },
      ].concat(TL.micro.map(m => ({ t: m, kind: "glitch", gain: -20 })))
       .concat([{ t: TL.out + 0.05, kind: "static", gain: -17 }, { t: TL.out + 0.30, kind: "zap", gain: -16 }]);
    },
    render(t, target) {
      const A = this.api, L = K.L;
      const micro = TL.micro.some(m => t > m && t < m + 0.1) ? 1 : 0;
      const close = this.exit === "crt" ? L(TL.out + 0.25, TL.out + 0.42, t) : 0;
      const open = t < TL.out ? K.eOutExpo(L(TL.line, TL.open, t)) : 1 - K.eOutExpo(close);
      const line = t < TL.out ? K.eOutExpo(L(0.0, TL.line + 0.04, t)) * 0.95 : (1 - L(TL.out + 0.42, TL.out + 0.55, t)) * 0.95;
      const punch = t > TL.lock ? 1 + 0.06 * Math.exp(-(t - TL.lock) / 0.09) * Math.cos((t - TL.lock) * 30) : 1.02;
      const U = K.uniforms(A, this.lay, Object.assign({ uT: t, uScale: punch * (1 + 0.025 * L(TL.lock, TL.end, t)),
        uShake: K.shake(t, 0.4), uOpen: open, uLine: line, uBoot: L(TL.boot, TL.lock, t), uLockK: t >= TL.lock ? 1 : 0,
        uMicro: micro, uOut: L(TL.out, TL.out + 0.3, t), uPunch: punch, uFlash: Math.max(0, 1 - (t - TL.lock) / 0.18) * (t >= TL.lock ? 1 : 0),
        uIsl: this.isl, uNI: this.nI }, this.c));
      A.pass("glitch", FS, U, target);
    },
    post(t) {
      const flash = t >= TL.lock ? Math.max(0, 1 - (t - TL.lock) / 0.25) : 0;
      const micro = TL.micro.some(m => t > m && t < m + 0.1) ? 1 : 0;
      return { exposure: 0.2 * flash, bloom: 0.4 + 0.15 * flash, thresh: 0.95, vignette: 0.45, grain: 0.04,
        ca: 0.6 + 2.5 * flash + 2.0 * micro, fade: this.exit === "fade" ? K.L(TL.out, TL.end, t) : 0 };
    },
  };
  window.VARIANTS = window.VARIANTS || {};
  window.VARIANTS.glitch = V;
})();
