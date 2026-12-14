// logointro/js/v_vhs.js — VHS ("tape"): the mark plays off an old videotape.
// The VCR's blue screen with PLAY in the corner → tracking noise rolls through, the picture finds its lines → the mark
// on tape: soft horizontally, colour bleeding off it, red and blue apart, interlace lines, the head-switching band
// tearing at the bottom, a gentle warble, a tracking line drifting through once → STOP, the picture folds to a line, blue.
// Brand: the tape's ground and glow take the ground / accent, the mark keeps its own colours (with the tape's damage).
"use strict";
(function () {
  const K = window.LIK;
  const TL = { blue1: 0.75, noise0: 0.6, lock: 1.45, glitch: 2.6, stop: 4.75, fold: 5.05, end: 5.45 };

  const FS = K.COMMON + K.SCR + `
  in vec2 vUV; out vec4 o;
  uniform sampler2D uOsd; uniform float uBlue, uStatic, uWarble, uTrack, uStop, uFold, uOsdWord, uOsdOn, uFrame;
  vec3 picture(vec2 s, float t){
    // the tape's picture: a dark gradient in the brand, the mark with its colour bleeding to the right
    vec3 col=mix(cGround*0.7, mix(cGround,cAccent2,0.35), smoothstep(-0.6,0.6,s.y))*1.1;
    col+=cAccent*exp(-pow(length((s-uC)*vec2(0.6,1.1))/0.6,2.))*0.10;
    vec2 p=toLogo(s);
    vec3 acc=vec3(0.); float aw=0.;
    for(int i=0;i<7;i++){                           // horizontal softness + bleed to the right (chroma lags luma)
      float o=float(i)*0.0045;
      vec4 lt=logoTex(p-vec2(o/(uL*uScale),0.));
      float w=exp(-float(i)*0.45);
      acc+=toLin(lt.rgb)*lt.a*w; aw+=w;
    }
    vec4 l0=logoTex(p);
    vec3 ink=acc/aw;
    vec4 lr=logoTex(p+vec2(0.010/(uL*uScale),0.)), lb=logoTex(p-vec2(0.010/(uL*uScale),0.));
    vec3 split=vec3(toLin(lr.rgb).r*lr.a, ink.g, toLin(lb.rgb).b*lb.a);
    float am=max(l0.a,max(lr.a,lb.a));
    col=mix(col, mix(ink,split,0.65)*1.1, am);
    col+=cAccent*exp(-max(sdLogo(p),0.)/0.05)*0.10;
    vec4 ti=titleAt(p);
    col=mix(col,toLin(ti.rgb)*1.05,ti.a);
    return col;
  }
  void main(){
    vec2 s=scr();
    float t=uT;
    float line=floor(gl_FragCoord.y/2.0);
    // warble: the whole picture breathes sideways; head switching tears the bottom band; one tracking line drifts
    float wob=sin(s.y*9.0+t*1.7)*0.0016*uWarble+sin(s.y*31.0-t*4.0)*0.0007*uWarble;
    float bottom=smoothstep(-0.455,-0.5,s.y);
    float tear=bottom*(hash11(line*0.31+floor(uFrame))*0.06-0.02);
    float ty=fract(t*0.18)*1.2-0.6;
    float trackBand=exp(-pow((s.y-ty)/0.012,2.))*uTrack;
    float shift=wob+tear+trackBand*(hash11(line+floor(uFrame*0.5))-0.5)*0.08;
    vec2 sp=s+vec2(shift,0.);
    // the stop: the picture folds to a horizontal line
    sp.y/=max(1.0-uFold,0.004);
    vec3 col=picture(sp,t);
    float folded=step(abs(s.y),0.5*max(1.0-uFold,0.004));
    col*=folded;
    col+=vec3(1.)*exp(-pow(s.y/0.004,2.))*uFold*(1.0-step(0.999,uFold))*2.0;
    // noise: rolling static bands while it tracks, and a little all the time
    float n=hash12(vec2(gl_FragCoord.x*0.7,line)+floor(uFrame)*13.1);
    float rollY=fract(s.y*1.5-t*2.3);
    float band=smoothstep(0.55,0.75,rollY)*smoothstep(1.0,0.85,rollY);
    float staticAmt=uStatic*(0.55+0.45*band)+0.04+trackBand*0.6+bottom*0.25;
    col=mix(col,vec3(n),sat(staticAmt*0.9));
    // interlace and the tape's limited colour
    col*=0.90+0.10*mod(line,2.0);
    float l=luma(col);
    col=mix(vec3(l),col,0.82);
    // the VCR's blue screen
    vec3 blue=vec3(0.02,0.06,0.55)*0.9;
    col=mix(col,blue,uBlue);
    // the corner text: PLAY ▶ / STOP ■ (VT323), the VCR's own white
    vec2 o0=vec2(-0.74,0.36);
    vec2 oq=(s-o0)/vec2(0.42,0.10)+vec2(0.0,0.5);
    float row=uOsdWord;
    vec4 tx=texture(uOsd,clamp(vec2(oq.x,1.0-(row+(1.0-oq.y))/3.0),0.,1.))*inBox(oq)*uOsdOn;
    vec3 osdc=vec3(0.92,0.96,0.92);
    col=mix(col,osdc,tx.a);
    vec2 g=s-vec2(o0.x+0.165,o0.y);
    float w=0.045;
    float triR=step(0.0,g.x)*step(g.x,w)*step(abs(g.y),(w-g.x)*0.62);
    float sq=step(abs(g.x-w*0.5),w*0.42)*step(abs(g.y),w*0.42);
    col=mix(col,osdc,(row<0.5? triR : sq)*uOsdOn);
    o=vec4(col,1.);
  }`;

  const V = {
    dur: TL.end,
    shutter: 0.35,
    samples(t) { return 2; },
    init(api) {
      this.api = api; this.c = K.brand(api); this.lay = K.layout(api);
      this.cues = [
        { t: 0.0, kind: "vhs", gain: -13 },
        { t: 0.0, kind: "static", gain: -24, dur: TL.end - 0.2 },
        { t: TL.noise0, kind: "glitch", gain: -15 },
        { t: TL.lock, kind: "impact", gain: -7 },
        { t: TL.lock + 0.05, kind: "tail", dur: TL.stop - TL.lock, gain: -25 },
        { t: TL.glitch, kind: "glitch", gain: -19 },
        { t: TL.stop, kind: "vhs", gain: -15 },
        { t: TL.fold, kind: "zap", gain: -16 },
      ];
    },
    render(t, target) {
      const A = this.api, L = K.L;
      const frame = Math.floor(t * 30);
      const word = t < TL.lock ? 0 : (t > TL.stop ? 1 : 2);
      const osdOn = (t < TL.lock + 0.8 && Math.floor(t * 2) % 2 === 0) || (t > TL.stop) || (t > TL.glitch - 0.05 && t < TL.glitch + 0.6) ? 1 : 0;
      const U = K.uniforms(A, this.lay, Object.assign({ uT: t, uFrame: frame, uOsd: A.T.osd || A.T.logo,
        uBlue: 1 - L(TL.blue1 - 0.15, TL.blue1 + 0.1, t) + L(TL.fold + 0.15, TL.end - 0.05, t),
        uStatic: Math.max(L(TL.noise0, TL.noise0 + 0.15, t) * (1 - L(TL.lock - 0.25, TL.lock, t)), Math.abs(t - TL.glitch) < 0.18 ? 0.3 : 0),
        uWarble: 1.0, uTrack: Math.abs(t - TL.glitch) < 0.6 ? 1 : 0.25, uFold: K.eOut(L(TL.fold, TL.fold + 0.25, t)),
        uOsdWord: word === 2 ? 0 : word, uOsdOn: word === 2 ? 0 : osdOn, uScale: 1.0 + 0.02 * L(TL.lock, TL.end, t) }, this.c));
      A.pass("vhs", FS, U, target);
    },
    post(t) {
      return { exposure: 0.0, bloom: 0.35, thresh: 0.95, vignette: 0.40, grain: 0.02, ca: 0.3, fade: Math.max(1 - t / 0.08, 0) };
    },
  };
  window.VARIANTS = window.VARIANTS || {};
  window.VARIANTS.vhs = V;
})();
