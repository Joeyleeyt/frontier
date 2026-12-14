// logointro/js/v_gold.js — GOLD ("prestige"): the mark as a bevelled metal relief that light reveals.
// Darkness, dust drifting in a shaft of light → a thin line of light runs along the mark's edges → a broad softbox
// reflection sweeps across and the whole face turns to metal (brand accent as the metal's colour) → an anamorphic flare
// and a sparkle of dust on the peak → it holds with a slow living sheen, a second quick glint → out.
"use strict";
(function () {
  const K = window.LIK;
  const TL = { edge0: 0.55, edge1: 1.70, sweep0: 1.35, sweep1: 2.55, peak: 2.05, glint0: 4.15, glint1: 4.75, title: 2.7, hold: 5.6, end: 6.2 };

  const FS = K.COMMON + K.SCR + `
  in vec2 vUV; out vec4 o;
  uniform float uEdgeH, uSweep, uGlint, uFill, uFlare, uBevel, uTitleK, uShaft, uScrim;
  float hgt(vec2 p){ return smoothstep(0.0,uBevel,-sdLogo(p)); }
  vec3 env(vec3 R, float t){
    // a dark warm studio: top light, a broad softbox stripe that sweeps, a thin glint stripe, warm ambient
    float top=smoothstep(-0.2,0.9,R.y)*0.35;
    float stripe=exp(-pow((R.x*0.9+R.y*0.25-uSweep)/0.22,2.))*2.6;
    float glint=exp(-pow((R.x*0.9-R.y*0.35-uGlint)/0.07,2.))*3.5;
    float amb=0.06+0.10*uFill;
    float key=exp(-pow((R.x*0.8+R.y*0.3-0.18)/0.55,2.))*1.25*uFill;     // the broad key that stays after the sweep
    float topEdge=smoothstep(0.15,0.8,R.y)*0.9*uFill;                    // bevels facing up catch the top light
    return vec3(amb+top*uFill+stripe+glint+key+topEdge);
  }
  void main(){
    vec2 s=scr();
    float t=uT;
    vec2 p=toLogo(s);
    // ground: the temple plate (or a dark warm room) with a light shaft
    vec3 col=cGround*0.7;
    if(uHasA>0.5) col=plate(uPlateA,s,1.07+t*0.010,vec2(0.,0.),t,uMapA)*mix(0.35,0.75,uShaft);
    float shaft=exp(-pow((s.x*0.85+s.y*0.55-0.10)/0.20,2.))*smoothstep(-0.6,0.5,s.y);
    col+=cGlow*shaft*0.035*uShaft;
    // metal relief (over a bright plate a soft dark scrim keeps the letters readable)
    float sd=sdLogo(p);
    col*=1.0-uScrim*(0.55*exp(-pow(max(sd,0.)/0.45,2.))+0.45*exp(-pow(max(sd,0.)/0.10,2.)))*uFill;
    float e=0.0025;
    float hx=hgt(p+vec2(e,0.))-hgt(p-vec2(e,0.)), hy=hgt(p+vec2(0.,e))-hgt(p-vec2(0.,e));
    vec3 N=normalize(vec3(-hx/(2.*e)*uBevel*0.55,-hy/(2.*e)*uBevel*0.55,1.0));
    // brushed micro-texture
    N.xy+=vec2(fbm2(p*vec2(60.,4.),3),0.)*0.02;
    N=normalize(N);
    vec3 R=reflect(vec3(0.,0.,-1.),N);
    vec3 F0=mix(cAccent,cGlow,0.15);
    vec3 metal=F0*env(R,t);
    // the edge light runs along the outline first
    vec4 f=fieldAt(p);
    float rim=exp(-pow((sd+0.004)/0.006,2.));
    float run=uEdgeH>=0.? smoothstep(uEdgeH,uEdgeH-0.25,f.g)*smoothstep(uEdgeH-0.9,uEdgeH-0.25,f.g)+smoothstep(uEdgeH+0.02,uEdgeH-0.02,f.g)*0.25 : 0.;
    float head=uEdgeH>=0.? exp(-pow((f.g-uEdgeH)/0.012,2.)) : 0.;
    vec3 edgeCol=mix(cGlow,vec3(1.),0.3)*rim*(run*1.4+head*6.0);
    float a=smoothstep(0.0012,-0.0012,sd);
    col=mix(col,metal,a*sat(uFill*1.4+0.12));
    col+=edgeCol*(1.0-0.6*uFill);
    // soft warm bloom behind the letters at the peak
    col+=cAccent*exp(-max(sd,0.)/0.10)*0.10*uFlare;
    // anamorphic flare where the sweep crosses the mark
    vec2 fpos=fromLogo(vec2(uSweep*0.55*uAspectLogo,0.0));
    float fl=exp(-abs(s.y-fpos.y)/0.0028)*exp(-abs(s.x-fpos.x)/0.32)*uFlare;
    col+=mix(cGlow,vec3(0.85,0.9,1.0),0.4)*(fl*1.4+exp(-pow(length(s-fpos)/0.05,2.))*uFlare*0.9);
    // the channel name (when the mark has no words)
    vec4 ti=titleAt(p);
    col=mix(col,toLin(ti.rgb)*mix(0.8,1.0,uTitleK),ti.a*sat(uTitleK));
    o=vec4(col,1.);
  }`;

  const VS_DUST = K.COMMON + `
  layout(location=0) in vec2 aP; out vec2 vQ; out float vA;
  uniform float uShaft, uSpark;
  void main(){
    float fi=float(gl_InstanceID);
    vec2 h=hash22(vec2(fi*1.31,7.7));
    float z=hash11(fi*3.9);
    vec2 pos=vec2(h.x*1.9-0.95,h.y*1.1-0.55);
    pos+=vec2(sin(uT*0.25+fi)*0.03, uT*(0.006+0.012*z)-0.0*cos(uT*0.2+fi));
    pos.y=mod(pos.y+0.55,1.1)-0.55;
    float shaft=exp(-pow((pos.x*0.85+pos.y*0.55-0.10)/0.22,2.));
    float tw=0.5+0.5*sin(uT*(2.0+3.0*z)+fi*1.7);
    vA=(0.15+0.85*shaft)*tw*uShaft*(0.4+0.6*z)+uSpark*step(0.75,z)*exp(-pow(length(pos-uC)/0.35,2.));
    float r=0.0016+0.0035*z*z;
    vQ=aP;
    vec2 w=pos+aP*r*3.0;
    gl_Position=vec4(w.x*uRes.y/uRes.x*2.,w.y*2.,0.,1.);
  }`;
  const FS_DUST = `uniform vec3 cGlow; in vec2 vQ; in float vA; out vec4 o; void main(){ float d=length(vQ)*3.0; o=vec4(cGlow*exp(-d*d*1.2)*vA*1.6,0.); }`;

  const V = {
    dur: TL.end,
    shutter: 0.5,
    samples(t) { return Math.max(1, Math.round(((t > TL.sweep0 && t < TL.sweep1) || (t > TL.glint0 && t < TL.glint1) ? 6 : 3) * (window.SCENE.quality || 1))); },
    init(api) {
      this.api = api; this.c = K.brand(api); this.lay = K.layout(api, { maxW: 0.52, maxH: 0.36 });
      const M = api.M, P = api.S.params || {};
      this.bevel = Math.max(0.006, Math.min(0.03, Math.abs(M.sd_min || 0.03) * 0.7));
      this.mapA = P.map_a !== undefined ? P.map_a : 0.15;
      this.exit = P.exit || "fade";
      this.scrim = Math.max(0.3, P.scrim || 0);
      this.cues = [
        { t: 0.0, kind: "bed", gain: -26, dur: TL.end },
        { t: 0.25, kind: "wind", gain: -24, dur: 2.0 },
        { t: TL.edge0, kind: "shimmer", gain: -19 },
        { t: TL.peak, kind: "riser_to", dur: 1.2, gain: -14 },
        { t: TL.peak - 0.03, kind: "whoosh_deep", gain: -12 },
        { t: TL.peak, kind: "impact", gain: -6 },
        { t: TL.peak + 0.02, kind: "glint", gain: -12 },
        { t: TL.peak + 0.10, kind: "swell", gain: -20, dur: 3.0 },
        { t: (TL.glint0 + TL.glint1) / 2, kind: "glint", gain: -17 },
      ];
      if (this.lay.titleOn) this.cues.push({ t: TL.title, kind: "shimmer", gain: -22 });
    },
    state(t) {
      const L = K.L;
      return {
        edgeH: (t > TL.edge0 && t < TL.edge1 + 0.4) ? K.eIO(L(TL.edge0, TL.edge1, t)) * 1.25 : -1,
        sweep: -1.6 + 3.2 * K.eIO(L(TL.sweep0, TL.sweep1, t)),
        glint: -1.6 + 3.2 * K.eIO(L(TL.glint0, TL.glint1, t)),
        fill: K.eOut(L(TL.sweep0 + 0.2, TL.sweep1, t)),
        flare: Math.exp(-Math.pow((t - TL.peak) / 0.28, 2)),
      };
    },
    render(t, target) {
      const A = this.api, st = this.state(t), L = K.L;
      const U = K.uniforms(A, this.lay, Object.assign({ uT: t, uScale: 1.0 + 0.04 * K.eIO(L(0, TL.end, t)), uShake: K.shake(t, 0.3),
        uEdgeH: st.edgeH, uSweep: st.sweep, uGlint: st.glint, uFill: st.fill, uFlare: st.flare, uBevel: this.bevel,
        uTitleK: L(TL.title, TL.title + 1.0, t), uShaft: K.eOut(L(0.0, 1.2, t)), uMapA: this.mapA, uSpark: st.flare,
        uScrim: this.scrim }, this.c));
      A.pass("gold", FS, U, target);
      A.quads("dust", VS_DUST, FS_DUST, 170, U, target, "add");
    },
    post(t) {
      const st = this.state(t);
      return { exposure: 0.15 * st.flare, bloom: 0.40 + 0.35 * st.flare, thresh: 1.0, vignette: 0.5, grain: 0.035, ca: 0.25,
        fade: Math.max(1 - t / 0.25, this.exit === "fade" ? K.L(TL.hold, TL.end, t) : 0) };
    },
  };
  window.VARIANTS = window.VARIANTS || {};
  window.VARIANTS.gold = V;
})();
