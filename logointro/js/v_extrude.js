// logointro/js/v_extrude.js — MONUMENT (3D): the mark extruded into a solid, bevelled object; the camera flies round it.
// Darkness, a rim light finds the silhouette → the camera swings from a low side view to the front while the key light
// comes up (the sides are brushed metal in the brand accent, the face wears the mark's own colours) → a light sweep
// crosses the face as it lands front-on (the hit) → it holds on a glossy floor that reflects it, slow drift → out.
// Raymarched from the logo's signed-distance field (exact extrusion SDF), no meshes.
"use strict";
(function () {
  const K = window.LIK;
  const TL = { rim: 0.0, key0: 0.9, land: 2.9, sweep0: 2.45, sweep1: 3.35, title: 3.2, hold: 5.45, end: 6.05 };

  const FS = K.COMMON + K.SCR + `
  in vec2 vUV; out vec4 o;
  uniform vec3 uCam, uTgt; uniform float uFov, uDepth, uBev, uKey, uRim, uSweep, uTitleK, uFloorY, uLs;
  float mapD(vec3 P){
    float d2=sdLogo(P.xy/uLs)*uLs+uBev;
    vec2 w=vec2(d2,abs(P.z)-uDepth+uBev);
    return min(max(w.x,w.y),0.)+length(max(w,0.))-uBev;
  }
  vec3 nrm(vec3 P){
    vec2 e=vec2(0.0035,0.);
    return normalize(vec3(mapD(P+e.xyy)-mapD(P-e.xyy), mapD(P+e.yxy)-mapD(P-e.yxy), mapD(P+e.yyx)-mapD(P-e.yyx)));
  }
  float march(vec3 ro, vec3 rd, float tmax, out float hit){
    float t=0.; hit=0.;
    for(int i=0;i<110;i++){
      vec3 P=ro+rd*t;
      float d=mapD(P);
      if(d<0.0006*(1.+t)){ hit=1.; break; }
      t+=d*0.85;
      if(t>tmax) break;
    }
    return t;
  }
  vec3 envC(vec3 R){
    // studio: a floor-to-ceiling gradient, two softboxes, the sweep stripe, a hot rim from behind in the accent
    float up=sat(R.y*0.5+0.5);
    vec3 c=mix(cGround*0.6, mix(cGround,cAccent2,0.35)*0.9, up);
    c+=vec3(1.)*exp(-pow((atan(R.x,-R.z)+0.9)/0.18,2.))*smoothstep(-0.1,0.5,R.y)*1.6*uKey;
    c+=vec3(1.)*exp(-pow((atan(R.x,-R.z)-1.1)/0.25,2.))*smoothstep(0.0,0.6,R.y)*0.9*uKey;
    c+=vec3(1.)*exp(-pow((R.x*0.9+R.y*0.3-uSweep)/0.12,2.))*2.2;
    c+=cAccent*exp(-pow((R.z-0.85)/0.25,2.))*1.4*uRim;
    return c;
  }
  vec3 shade(vec3 P, vec3 rd, vec3 N){
    vec3 V=-rd;
    vec3 R=reflect(rd,N);
    float face=smoothstep(0.85,0.97,abs(N.z));
    vec4 lt=logoTex(P.xy/uLs);
    vec3 faceCol=lt.a>0.05? toLin(lt.rgb/max(lt.a,0.05)) : cInk*0.8;
    vec3 metal=mix(cAccent,cGlow,0.25);
    float fres=pow(1.-sat(dot(N,V)),5.);
    vec3 L1=normalize(vec3(-0.6,0.7,0.8)), L2=normalize(vec3(0.7,0.3,-0.6));
    float dif=sat(dot(N,L1))*uKey;
    float rim=pow(sat(dot(N,L2)),2.)*uRim + fres*uRim*0.6;
    vec3 side=metal*(envC(R)*0.55+dif*0.25)+cAccent*rim*0.9;
    vec3 front=faceCol*(0.10+0.85*dif)+envC(R)*0.10*(0.4+0.6*fres)+cAccent*rim*0.25;
    return mix(side,front,face);
  }
  void main(){
    vec2 s=scr();
    float t=uT;
    // camera
    vec3 ro=uCam, ta=uTgt;
    vec3 fw=normalize(ta-ro), rt=normalize(cross(fw,vec3(0.,1.,0.))), up=cross(rt,fw);
    vec3 rd=normalize(fw+(s.x*rt+s.y*up)*tan(uFov*0.5)*2.0);
    // background: dark studio with a floor glow
    vec3 col=mix(cGround*0.35, mix(cGround,cAccent2,0.25)*0.5, smoothstep(-0.5,0.6,rd.y));
    col+=mix(cAccent,cGlow,0.3)*exp(-pow(length(s*vec2(0.55,1.0)-vec2(0.,0.05))/0.55,2.))*0.07*(0.3+0.7*uKey);
    float hit;
    float tt=march(ro,rd,12.,hit);
    // the floor (glossy, reflects the object, soft contact shadow)
    float tf=rd.y<-1e-4? (uFloorY-ro.y)/rd.y : 1e9;
    if(tf>0. && (hit<0.5 || tf<tt)){
      vec3 Pf=ro+rd*tf;
      float fade=exp(-length(Pf.xz)*0.35);
      vec3 rrd=reflect(rd,vec3(0.,1.,0.));
      float h2;
      float t2=march(Pf+rrd*0.002,rrd,6.,h2);
      vec3 refl=vec3(0.);
      if(h2>0.5){ vec3 P2=Pf+rrd*t2; refl=shade(P2,rrd,nrm(P2)); }
      float sh=1.0-0.6*exp(-pow(length(Pf.xy*vec2(0.5,1.)),2.)*0.5)*smoothstep(0.6,0.0,abs(Pf.z));
      float pool=exp(-pow(length(Pf.xz*vec2(0.55,0.9))/1.2,2.))*(0.3+0.7*uKey);
      vec3 fl=(cGround*0.25+mix(cAccent,cGlow,0.4)*pool*0.10)*sh+refl*0.34*(0.6+0.4*fbm2(Pf.xz*30.,2));
      col=mix(col,fl,fade);
      hit=0.;
    }
    if(hit>0.5){
      vec3 P=ro+rd*tt;
      col=shade(P,rd,nrm(P));
    }
    // the channel name, flat on screen under the object once it lands
    vec2 p=toLogo(s);
    vec4 ti=titleAt(p);
    col=mix(col,toLin(ti.rgb),ti.a*sat(uTitleK));
    o=vec4(col,1.);
  }`;

  const V = {
    dur: TL.end,
    shutter: 0.5,
    samples(t) { return Math.max(1, Math.round((t < TL.land + 0.3 ? 5 : 2) * (window.SCENE.quality || 1))); },
    init(api) {
      this.api = api; this.c = K.brand(api); this.lay = K.layout(api, { maxH: 0.34 });
      if (this.lay.titleOn) { this.lay.titleY -= 0.18; }
      const M = api.M, P = api.S.params || {};
      // the object in world units: logo height 1.0 × ls
      this.ls = 1.0;
      this.depth = Math.max(0.035, Math.min(0.09, 0.045 * Math.max(1, M.aspect * 0.8)));
      this.bev = Math.max(0.004, Math.min(0.02, Math.abs(M.sd_min || 0.04) * 0.35));
      this.exit = P.exit || "fade";
      this.cues = [
        { t: 0.0, kind: "bed", gain: -26, dur: TL.end },
        { t: 0.15, kind: "wind", gain: -21, dur: 2.0 },
        { t: 0.55, kind: "whoosh_deep", gain: -14 },
        { t: TL.key0, kind: "shimmer", gain: -22 },
        { t: TL.land, kind: "riser_to", dur: 1.4, gain: -15 },
        { t: TL.land, kind: "impact", gain: -5 },
        { t: (TL.sweep0 + TL.sweep1) / 2, kind: "glint", gain: -16 },
        { t: TL.land + 0.05, kind: "tail", dur: TL.end - TL.land, gain: -23 },
      ];
      if (this.lay.titleOn) this.cues.push({ t: TL.title, kind: "shimmer", gain: -23 });
    },
    cam(t) {
      const L = K.L, k = K.eIO(L(0.2, TL.land, t));
      const M = this.api.M;
      const yaw = (1 - k) * 1.15 + 0.045 * Math.sin(t * 0.6) * L(TL.land, TL.end, t);
      const pitch = (1 - k) * 0.06 + k * 0.10;
      // distance so the mark fills ~the layout size at the end
      const span = Math.max(1, M.aspect * 0.62);
      const dist = (1 - k) * (1.75 * span) + k * (2.95 * span) + 0.15 * L(TL.land, TL.end, t);
      const cy = 0.0;
      const ty = this.lay.titleOn ? -0.20 : -0.05;
      return { ro: [Math.sin(yaw) * Math.cos(pitch) * dist, ty + Math.sin(pitch) * dist, Math.cos(yaw) * Math.cos(pitch) * dist], ta: [0, ty, 0] };
    },
    render(t, target) {
      const A = this.api, L = K.L, c = this.cam(t);
      const U = K.uniforms(A, this.lay, Object.assign({ uT: t, uCam: c.ro, uTgt: c.ta, uFov: 0.62, uDepth: this.depth, uBev: this.bev,
        uKey: K.eOut(L(TL.key0, TL.land, t)), uRim: 0.35 + 0.65 * K.eOut(L(0.0, 1.2, t)),
        uSweep: -1.6 + 3.2 * K.eIO(L(TL.sweep0, TL.sweep1, t)), uTitleK: L(TL.title, TL.title + 0.9, t),
        uFloorY: -0.56, uLs: this.ls }, this.c));
      A.pass("extrude", FS, U, target);
    },
    post(t) {
      const flash = Math.max(0, 1 - Math.abs(t - TL.land) / 0.3);
      return { exposure: 0.15 * flash, bloom: 0.35 + 0.2 * flash, thresh: 1.0, vignette: 0.45, grain: 0.03, ca: 0.25,
        fade: Math.max(1 - t / 0.4, this.exit === "fade" ? K.L(TL.hold, TL.end, t) : 0) };
    },
  };
  window.VARIANTS = window.VARIANTS || {};
  window.VARIANTS.extrude = V;
})();
