// logointro/js/v_film.js — FILM ("archive"): the mark as an old film reel puts it on screen.
// A film leader runs through the gate (perforations moving, the sweep hand, 3-2-1, crosshair) → the film burns through
// in the brand colour → the mark is projected: grain, flicker on a 24-frame cadence, gate weave that settles when the
// projector catches, scratches and dust, halation in the accent round the bright edges, a warm light leak crossing →
// the reel runs out: the frame slips, the light flares, black.
"use strict";
(function () {
  const K = window.LIK;
  const TL = { leader1: 1.86, burn0: 1.42, burn1: 1.86, lock: 2.05, leak0: 2.2, leak1: 3.6, slip: 4.85, end: 5.7 };

  const FS = K.COMMON + K.SCR + `
  in vec2 vUV; out vec4 o;
  uniform sampler2D uDigits; uniform float uLeader, uBurn, uWeaveAmt, uLeak, uSlip, uOut, uFrame;
  float frameHash(float k){ return hash11(floor(uFrame)+k*17.3); }
  vec3 leader(vec2 s){
    // film base, a warm grey; perforated strip edges moving through; crosshair, two rings, sweep, the digit
    vec3 base=vec3(0.42,0.40,0.37)*0.9;
    float lt=uT;
    float sec=floor(lt/0.5);
    float ph=fract(lt/0.5);
    vec2 c=vec2(0.0,0.0);
    float r=length(s-c);
    float ang=atan(s.x-c.x,s.y-c.y);              // 0 at 12 o'clock, clockwise
    float sweep=step(ang+PI,ph*TAU);
    vec3 col=mix(base,base*0.62,sweep*step(r,0.42));
    col=mix(col,vec3(0.9),smoothstep(0.004,0.0,abs(r-0.36))+smoothstep(0.004,0.0,abs(r-0.42)));
    col=mix(col,vec3(0.9),(smoothstep(0.0025,0.0,abs(s.x-c.x))+smoothstep(0.0025,0.0,abs(s.y-c.y)))*step(r,0.5));
    // the digit: 3, 2, 1
    float di=clamp(sec,0.,2.);
    vec2 q=(s-c)/0.30+0.5;
    vec2 uv=vec2((q.x+di)/3.0,q.y);
    vec4 dg=texture(uDigits,clamp(uv,vec2(di/3.,0.),vec2((di+1.)/3.,1.)))*inBox(q);
    col=mix(col,vec3(0.05),dg.a);
    // perforations at both edges, moving down with the transport
    float py=fract(s.y*7.0+lt*24.0*0.25);
    for(int side=0;side<2;side++){
      float x0=side==0? -0.84 : 0.84;
      vec2 d=abs(vec2(s.x-x0,(py-0.5)/7.0))-vec2(0.022,0.028);
      float hole=step(max(d.x,d.y),0.);
      col=mix(col,vec3(0.02),hole);
    }
    return col;
  }
  void main(){
    vec2 s=scr();
    float t=uT;
    // gate weave: a small jump every film frame plus a slow drift; big before the projector catches, small after
    vec2 weave=(vec2(frameHash(1.),frameHash(2.))-0.5)*0.006*uWeaveAmt+vec2(sin(t*1.7),cos(t*1.3))*0.002*uWeaveAmt;
    weave.y+=uSlip;                                // the run-out: the frame slips upward
    vec2 sw=s+weave;
    sw.y=sw.y>0.5? sw.y-1.0 : sw.y;                // a slipped frame shows the next one under the frame line
    float frameLine=smoothstep(0.012,0.0,abs(s.y+weave.y-0.5))*step(0.001,uSlip);
    vec3 col;
    if(uLeader>0.5){
      col=leader(sw);
    } else {
      // projection: dark warm ground, the mark in its own colours, halation in the accent, a light leak crossing
      col=cGround*0.55+vec3(0.02,0.015,0.01);
      vec2 p=toLogo(sw);
      float sd=sdLogo(p);
      vec4 lt=logoTex(p);
      vec3 ink=toLin(lt.rgb);
      col+=cAccent*(exp(-max(sd,0.)/0.03)*0.30+exp(-max(sd,0.)/0.12)*0.10);    // halation
      col=mix(col,ink*1.05,lt.a);
      vec2 lc=vec2(mix(-1.4,1.4,uLeak),0.25+0.2*sin(uLeak*3.0));
      float leak=exp(-pow(length((sw-lc)*vec2(0.55,1.0))/0.55,2.))*sin(uLeak*PI);
      col+=mix(cAccent,vec3(1.0,0.62,0.25),0.5)*leak*1.1;
      vec4 ti=titleAt(p);
      col=mix(col,toLin(ti.rgb),ti.a);
    }
    // the burn: a hot blob eating the frame from one point, rimmed in the accent
    if(uBurn>0.0){
      vec2 bc=vec2(0.18,-0.06);
      float n=fbm2((s-bc)*6.0+uT*0.5,4)*0.12;
      float rr=length(s-bc)+n;
      float R=uBurn*1.4;
      float core=smoothstep(R,R-0.05,rr);
      float rim=exp(-pow((rr-R)/0.03,2.));
      col=mix(col,vec3(1.2,1.1,0.95),core);
      col+=mix(cAccent,vec3(1.0,0.55,0.1),0.5)*rim*2.5;
    }
    // film stock: flicker on the 24-frame cadence, grain, scratches, dust, frame line, vignette
    float fl=0.94+0.10*frameHash(3.);
    col*=fl;
    float g=hash12(floor(gl_FragCoord.xy/1.5)+floor(uFrame)*7.1)-0.5;
    col+=g*0.06*(0.4+luma(col));
    for(int i=0;i<2;i++){
      float x=fract(frameHash(10.+float(i))*0.9+float(i)*0.37)*1.8-0.9;
      float on=step(0.55,frameHash(20.+float(i)));
      col=mix(col,col*0.5+vec3(0.08),smoothstep(0.0015,0.0,abs(s.x-x))*on*0.8);
    }
    vec2 dc=floor((s+1.0)*vec2(160.,90.));
    float dust=step(0.9993,hash12(dc+floor(uFrame)*3.7));
    col=mix(col,vec3(0.02),dust);
    col=mix(col,vec3(0.0),frameLine);
    col*=1.0-uOut;
    o=vec4(col,1.);
  }`;

  const V = {
    dur: TL.end,
    shutter: 0.5,
    samples(t) { return 1; },                     // film runs at its own cadence: no motion blur, stepped frames
    init(api) {
      this.api = api; this.c = K.brand(api); this.lay = K.layout(api);
      this.exit = (api.S.params || {}).exit || "runout";
      this.cues = [
        { t: 0.0, kind: "film", gain: -18, dur: TL.end - 0.3 },
        { t: 0.02, kind: "beep", gain: -17 }, { t: 0.52, kind: "beep", gain: -17 }, { t: 1.02, kind: "beep", gain: -15 },
        { t: TL.burn0 + 0.05, kind: "burn", gain: -10 },
        { t: TL.lock, kind: "impact", gain: -7 }, { t: TL.lock, kind: "shutter", gain: -14 },
        { t: TL.leak0 + 0.3, kind: "swell", gain: -21, dur: 2.5 },
        { t: TL.slip + 0.05, kind: "whoosh_fast", gain: -15 },
      ];
    },
    render(t, target) {
      const A = this.api, L = K.L;
      const film = Math.floor(t * 24);            // the 24-frame cadence of the stock
      const slip = this.exit === "runout" ? Math.pow(L(TL.slip, TL.end - 0.2, t), 1.6) * 1.2 : 0;
      const U = K.uniforms(A, this.lay, Object.assign({ uT: film / 24, uFrame: film, uDigits: A.T.digits || A.T.logo,
        uLeader: t < TL.burn1 ? 1 : 0, uBurn: (t > TL.burn0 && t < TL.burn1 + 0.05) ? K.eIO(L(TL.burn0, TL.burn1, t)) : 0,
        uWeaveAmt: t < TL.lock ? 2.2 : 1.0 + 1.5 * L(TL.slip, TL.end, t), uLeak: L(TL.leak0, TL.leak1, t),
        uSlip: slip, uOut: L(TL.end - 0.35, TL.end, t), uScale: 1.0 + 0.02 * L(TL.lock, TL.end, t) }, this.c));
      A.pass("film", FS, U, target);
    },
    post(t) {
      const flash = Math.max(0, 1 - Math.abs(t - TL.burn1) / 0.15);
      return { exposure: 0.4 * flash, bloom: 0.35, thresh: 0.95, vignette: 0.62, grain: 0.02, ca: 0.35, sat: 0.92,
        fade: Math.max(1 - t / 0.12, 0) };
    },
  };
  window.VARIANTS = window.VARIANTS || {};
  window.VARIANTS.film = V;
})();
