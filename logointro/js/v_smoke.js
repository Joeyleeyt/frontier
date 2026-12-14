// logointro/js/v_smoke.js — SMOKE: the mark is born from smoke.
// Darkness → wisps rise and drift in → the smoke gathers to the centre → the mark condenses out of it (blown apart and
// soft at first, the swirls slow down, the edge sharpens) → it locks with a deep hit and a rim of light runs along its
// edge → the mark stands in its own colours, smoke still flowing around and behind it → the channel name settles in.
"use strict";
(function () {
  const K = window.LIK;
  const TL = { gather0: 0.35, form0: 1.0, lock: 2.55, title: 2.95, hold: 5.25, end: 5.85 };

  const FS = K.COMMON + K.SCR + `
  in vec2 vUV; out vec4 o;
  uniform float uForm, uGather, uLock, uSweep, uTitleK, uSmokeAmt, uFlash;
  float warpN(vec2 q, float t){
    vec2 w1=vec2(fbm3(vec3(q*0.8,t*0.05),3), fbm3(vec3(q*0.8+vec2(5.2,1.3),t*0.05),3));
    vec2 w2=vec2(fbm3(vec3(q*1.2+1.3*w1+vec2(1.7,9.2),t*0.07),3), fbm3(vec3(q*1.2+1.3*w1+vec2(8.3,2.8),t*0.07),3));
    return fbm3(vec3(q*1.5+1.1*w2,t*0.09),5);
  }
  float smokeD(vec2 s, float t){
    vec2 q=s*(1.0+0.6*(1.0-uGather));
    q.y-=t*0.05;
    float n=warpN(q*0.85,t);
    float d=smoothstep(0.02,0.55,n)*0.9+smoothstep(0.30,0.75,n)*0.4;
    float r=length((s-uC)*vec2(0.75,1.0));
    float R=mix(1.15,0.62,uGather);
    return d*exp(-pow(r/R,2.2));
  }
  float logoSmoke(vec2 p, float t, float k, float tex){
    float sd=sdLogo(p+vec2(0.,-0.18*(1.0-k)*(1.0-k)));
    float soft=mix(0.30,0.006,pow(k,0.8));
    float m=smoothstep(soft,-soft*0.5,sd);
    return m*mix(0.25+0.95*tex,1.0,k*k*k);
  }
  void main(){
    vec2 s=scr();
    float t=uT;
    vec2 p=toLogo(s);
    // ground: very dark, a soft warm pool behind the mark
    vec3 col=cGround*0.8;
    if(uHasA>0.5) col=plate(uPlateA,s,1.08+t*0.008,vec2(0.,0.),t,uMapA)*0.55;
    col+=mix(cAccent2,cGlow,0.4)*exp(-pow(length((s-uC)*vec2(0.7,1.1))/0.55,2.))*0.05*(0.4+0.6*uGather);
    // smoke: soft, backlit, lit from the upper left
    vec2 ld=normalize(vec2(-0.6,0.8));
    float d0=smokeD(s,t)*uSmokeAmt;
    float d1=smokeD(s+ld*0.02,t)*uSmokeAmt;
    float sdl=sdLogo(p);
    float part=smoothstep(-0.02,0.35,sdl);
    float partK=mix(1.0,part,uLock);
    d0*=partK; d1*=partK;
    float lit=sat((d0-d1)*3.0+0.5);
    float k=uForm;
    float ls=logoSmoke(p,t,k,d0/max(uSmokeAmt,1e-3))*(1.0-uLock)*smoothstep(0.08,0.55,k);
    float dens=max(d0*(1.0-0.55*k),ls*1.15);
    vec3 thin=mix(cGround,cGlow,0.30)*0.35, thick=mix(cGlow,vec3(1.),0.30)*0.85;
    vec3 smk=mix(thin,thick,lit*0.8+0.2*sat(dens));
    smk+=cAccent*0.10*pow(1.0-lit,2.)*sat(dens*2.);
    float alpha=1.0-exp(-dens*1.25);
    col=mix(col,smk,alpha);
    // the locked mark in its own colours, a rim of light running along its edge
    vec4 lt=logoTex(p);
    vec3 ink=toLin(lt.rgb);
    float halo=exp(-max(sdl,0.)/0.06)*0.10+exp(-max(sdl,0.)/0.25)*0.05;
    col+=mix(cGlow,cAccent,0.3)*halo*uLock;
    col=mix(col,ink*(1.0+uFlash*1.6),lt.a*uLock);
    float edge=exp(-pow((sdl+0.006)/0.012,2.));
    float sweep=exp(-pow((p.x+p.y*0.35-uSweep)/0.10,2.));
    col+=mix(cGlow,vec3(1.),0.5)*edge*sweep*3.0*uLock;
    // the channel name
    vec4 ti=titleAt(p);
    float wipe=smoothstep(uTitleK*1.4-0.2,uTitleK*1.4-0.4,(p.x/(uTitleH*uTitleA)+0.5));
    col=mix(col,toLin(ti.rgb),ti.a*sat(uTitleK*1.5)*wipe);
    o=vec4(col,1.);
  }`;

  const V = {
    dur: TL.end,
    shutter: 0.5,
    samples(t) { return Math.max(1, Math.round(((t > TL.lock - 0.15 && t < TL.lock + 0.35) ? 8 : 3) * (window.SCENE.quality || 1))); },
    init(api) {
      this.api = api; this.c = K.brand(api); this.lay = K.layout(api);
      const P = api.S.params || {};
      this.mapA = P.map_a !== undefined ? P.map_a : 0.35;
      this.exit = P.exit || "fade";
      this.cues = [
        { t: 0.0, kind: "wind", gain: -20, dur: 2.2 },
        { t: 0.55, kind: "smoke", gain: -15 },
        { t: 1.35, kind: "smoke", gain: -16 },
        { t: TL.lock, kind: "riser_to", dur: 1.5, gain: -13 },
        { t: TL.lock - 0.02, kind: "whoosh_deep", gain: -12 },
        { t: TL.lock, kind: "impact", gain: -5 },
        { t: TL.lock + 0.08, kind: "glint", gain: -17 },
        { t: TL.lock + 0.05, kind: "tail", dur: TL.end - TL.lock, gain: -22 },
      ];
      if (this.lay.titleOn) this.cues.push({ t: TL.title, kind: "shimmer", gain: -21 });
    },
    render(t, target) {
      const A = this.api, L = K.L;
      const form = K.eIO(L(TL.form0, TL.lock, t));
      const U = K.uniforms(A, this.lay, Object.assign({ uT: t, uScale: 1.0 + 0.045 * K.eIO(L(0, TL.end, t)), uShake: K.shake(t, 0.6),
        uForm: form, uGather: K.eOut(L(TL.gather0, TL.lock, t)), uLock: L(TL.lock - 0.04, TL.lock + 0.10, t),
        uSweep: -1.6 + 3.4 * K.eOut(L(TL.lock, TL.lock + 1.1, t)), uTitleK: L(TL.title, TL.title + 0.9, t),
        uSmokeAmt: (0.15 + 0.85 * K.eOut(L(0.0, 0.9, t))) * (1 - 0.45 * L(TL.lock, TL.end, t)),
        uFlash: Math.max(0, 1 - Math.abs(t - TL.lock) / 0.22), uMapA: this.mapA }, this.c));
      A.pass("smoke", FS, U, target);
    },
    post(t) {
      const flash = Math.max(0, 1 - Math.abs(t - TL.lock) / 0.25);
      return { exposure: 0.35 * flash, bloom: 0.38 + 0.25 * flash, thresh: 0.9, vignette: 0.45, grain: 0.035, ca: 0.3,
        fade: Math.max(1 - t / 0.2, this.exit === "fade" ? L01(TL.hold, TL.end, t) : 0) };
    },
  };
  const L01 = K.L;
  window.VARIANTS = window.VARIANTS || {};
  window.VARIANTS.smoke = V;
})();
