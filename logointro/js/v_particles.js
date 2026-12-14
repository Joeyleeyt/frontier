// logointro/js/v_particles.js — PARTICLES ("swarm"): thousands of motes become the mark, then the wind takes it.
// A dark room with a breath of haze → a swirling cloud of light motes in the brand's glow and accent turns round the
// centre → each mote leaves the swirl on its own clock and flies a curved path to its own place in the mark, colour
// shifting to the mark's own → the last ones land, a pulse and a ring, the mark stands solid under them → it holds with a
// few motes drifting → it breaks into motes again and the wind carries them off to the right.
"use strict";
(function () {
  const K = window.LIK;
  const TL = { swirl0: 0.15, fly0: 0.95, fly1: 2.45, lock: 2.55, hold: 4.55, wind0: 4.6, end: 5.6 };

  const FS = K.COMMON + K.SCR + `
  in vec2 vUV; out vec4 o;
  uniform float uSolid, uPulse, uRing, uWind;
  void main(){
    vec2 s=scr();
    float t=uT;
    vec3 col=cGround*mix(0.55,1.0,exp(-pow(length(s*vec2(0.7,1.0))/0.9,2.)));
    float hz=fbm3(vec3(s*1.6+vec2(t*0.03,0.),t*0.05),4)*0.5+0.5;
    col+=mix(cAccent2,cGlow,0.3)*exp(-pow(length(s-uC)/0.6,2.))*0.05*hz;
    vec2 p=toLogo(s);
    float sd=sdLogo(p);
    // the solid mark under the landed motes; it leaves with the wind from its left edge
    vec4 lt=logoTex(p);
    float front=uWind*1.64;
    float gone=1.0-smoothstep(front-0.08,front+0.08,(p.x/uAspectLogo+0.5)+fbm2(p*8.,3)*0.12);
    float a=lt.a*uSolid*(1.0-gone*step(0.001,uWind));
    col+=mix(cAccent,cGlow,0.4)*exp(-max(sd,0.)/0.06)*0.12*uSolid*(1.0-uWind);
    col=mix(col,toLin(lt.rgb)*(1.0+uPulse*1.5),a);
    vec4 ti=titleAt(p);
    col=mix(col,toLin(ti.rgb),ti.a*uSolid*(1.0-uWind));
    // the ring at the lock
    float r=length((s-uC)/(uL*uScale))-uRing*1.6;
    col+=mix(cGlow,cAccent,0.3)*exp(-pow(r/0.025,2.))*(1.0-uRing)*step(0.001,uRing)*0.9;
    o=vec4(col,1.);
  }`;

  const VS_P = K.COMMON + `
  layout(location=0) in vec2 aP; out vec2 vQ; out vec3 vCol; out float vA;
  uniform highp sampler2D uPts, uPtsCol; uniform float uSide, uN, uFly0, uFly1, uWind0, uEnd;
  void main(){
    int id=gl_InstanceID;
    int side=int(uSide+0.5);
    vec4 P=texelFetch(uPts,ivec2(id%side,id/side),0);
    vec4 C=texelFetch(uPtsCol,ivec2(id%side,id/side),0);
    float fi=float(id);
    vec2 h=hash22(vec2(fi*0.137,fi*0.091+3.1));
    vec2 tgt=vec2((P.x-0.5)*uAspectLogo, 0.5-P.y);                 // logo space
    // the swirl: a slow galaxy round the centre (logo heights), arms from the seed
    float r0=0.30+1.55*pow(h.x,0.85);
    float arm=floor(hash11(fi*7.7)*3.0);
    float a0=arm*TAU/3.0+r0*2.4+(hash11(fi*3.3)-0.5)*0.9/(0.6+r0);
    float spin=uT*(0.75/r0+0.12);
    vec2 sw=vec2(cos(a0+spin),sin(a0+spin)*0.55)*r0;
    sw+=curl2(sw*1.3+fi*0.0001,uT*0.2)*0.05;
    // each mote's own flight: later the further right it lands (a sweep), with a little chaos
    float t0=uFly0+(uFly1-uFly0-0.7)*(0.75*(P.x)+0.25*hash11(fi*1.7));
    float k=eIO3(sat((uT-t0)/0.7));
    vec2 mid=mix(sw,tgt,0.5)+vec2(-(tgt-sw).y,(tgt-sw).x)*(hash11(fi*4.3)-0.5)*0.6;
    vec2 pos=mix(mix(sw,mid,k),mix(mid,tgt,k),k);
    // the wind at the end: motes leave from the left edge of the mark, blown right and up with turbulence
    float w=sat((uT-uWind0-0.55*(P.x)-0.1*hash11(fi*9.1))/0.9);
    float ww=w*w;
    pos+=vec2(1.8,0.25)*ww+curl2(tgt*2.0+fi*0.0003,uT*0.6)*0.15*w;
    vec2 world=fromLogo(pos);
    // size and light: big soft motes in the swirl, fine bright points in the mark
    float sz=mix(0.0018+0.0022*h.x*h.x,0.0013,k)*(1.0+ww*0.5);
    vec2 dir=normalize(vec2(1.,0.)+vec2(0.,0.0001));
    vQ=aP;
    gl_Position=vec4((world.x+aP.x*sz)*uRes.y/uRes.x*2.,(world.y+aP.y*sz)*2.,0.,1.);
    vec3 swc=mix(cGlow,cAccent,h.x*0.7);
    vCol=mix(swc,mix(C.rgb*C.rgb,swc,0.25),k);
    float appear=smoothstep(0.15+h.y*0.6,0.6+h.y*0.6,uT);
    float landed=smoothstep(t0+0.7,t0+1.4,uT)*(1.0-w);
    float armLight=0.35+0.65*exp(-pow((hash11(fi*3.3)-0.5)*3.0,2.));
    vA=appear*(1.0-landed*0.85)*(1.0-smoothstep(0.6,1.0,w))*(0.5+0.9*hash11(fi*2.2))*mix(armLight,1.0,k)*0.55;
  }`;
  const FS_P = `in vec2 vQ; in vec3 vCol; in float vA; out vec4 o;
  void main(){ float d=length(vQ); float m=exp(-d*d*3.5); o=vec4(vCol*m*vA*2.2,0.); }`;

  const V = {
    dur: TL.end,
    shutter: 0.5,
    samples(t) { return Math.max(1, Math.round(((t > TL.fly0 && t < TL.lock + 0.2) || t > TL.wind0 ? 5 : 3) * (window.SCENE.quality || 1))); },
    init(api) {
      this.api = api; this.c = K.brand(api); this.lay = K.layout(api);
      const M = api.M, P = api.S.params || {};
      this.n = Math.min(M.n_points || 0, (api.T.pointSide || 0) ** 2);
      this.exit = P.exit || "wind";
      this.cues = [
        { t: 0.0, kind: "bed", gain: -26, dur: TL.end },
        { t: TL.swirl0, kind: "wind", gain: -21, dur: 1.6 },
        { t: TL.swirl0 + 0.1, kind: "shimmer", gain: -18 },
        { t: TL.fly0 + 0.2, kind: "whoosh_deep", gain: -14 },
        { t: TL.lock, kind: "riser_to", dur: 1.4, gain: -14 },
        { t: TL.lock, kind: "impact", gain: -5 },
        { t: TL.lock + 0.03, kind: "glint", gain: -15 },
        { t: TL.lock + 0.05, kind: "tail", dur: TL.wind0 - TL.lock, gain: -24 },
        { t: TL.wind0 + 0.2, kind: "smoke", gain: -14 },
        { t: TL.wind0 + 0.4, kind: "shimmer", gain: -20 },
      ];
    },
    render(t, target) {
      const A = this.api, L = K.L;
      const wind = this.exit === "wind" ? L(TL.wind0, TL.end - 0.1, t) : 0;
      const U = K.uniforms(A, this.lay, Object.assign({ uT: t, uScale: 1.0 + 0.03 * K.eIO(L(0, TL.end, t)), uShake: [0, 0],
        uSolid: K.eOut(L(TL.lock - 0.35, TL.lock + 0.25, t)), uPulse: Math.max(0, 1 - Math.abs(t - TL.lock) / 0.25),
        uRing: L(TL.lock, TL.lock + 0.6, t), uWind: wind }, this.c));
      A.pass("particlesBg", FS, U, target);
      if (this.n > 0) {
        A.quads("particles", VS_P, FS_P, this.n, Object.assign({ uPts: A.T.points, uPtsCol: A.T.pointCols, uSide: A.T.pointSide,
          uN: this.n, uFly0: TL.fly0, uFly1: TL.fly1, uWind0: this.exit === "wind" ? TL.wind0 : 99, uEnd: TL.end }, U), target, "add");
      }
    },
    post(t) {
      const flash = Math.max(0, 1 - Math.abs(t - TL.lock) / 0.25);
      return { exposure: 0.25 * flash, bloom: 0.55 + 0.25 * flash, thresh: 0.9, vignette: 0.45, grain: 0.03, ca: 0.3,
        fade: Math.max(1 - t / 0.25, this.exit === "fade" ? K.L(TL.hold, TL.end, t) : (t > TL.end - 0.2 ? K.L(TL.end - 0.2, TL.end, t) : 0)) };
    },
  };
  window.VARIANTS = window.VARIANTS || {};
  window.VARIANTS.particles = V;
})();
