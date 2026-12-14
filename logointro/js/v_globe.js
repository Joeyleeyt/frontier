// logointro/js/v_globe.js — GLOBE (documentary): a dotted globe turns, places light up and arcs fly from one of them,
// the globe swings that place to the front and the camera pushes in, then it match-cuts into the mark (a round emblem
// takes the globe's place exactly; any other mark draws itself where the globe was) → the mark holds over a faint giant
// globe turning behind it, the channel name settles in. Pins: params.pins [[lat, lon], …] (first = the hub).
"use strict";
(function () {
  const K = window.LIK;
  const TL = { pins0: 0.35, pins1: 1.9, arcs0: 0.8, swing0: 1.9, swing1: 3.0, match0: 2.95, match1: 3.55, title: 3.8, hold: 5.7, end: 6.3 };
  const CITIES = [[51.5, -0.13], [48.86, 2.35], [40.71, -74.0], [35.68, 139.69], [55.75, 37.62], [39.9, 116.4], [-33.87, 151.2],
    [-23.55, -46.63], [19.43, -99.13], [30.04, 31.24], [28.61, 77.21], [1.35, 103.82], [-1.29, 36.82], [64.15, -21.94],
    [37.57, 126.98], [41.0, 28.98], [34.05, -118.24], [-34.6, -58.38], [52.52, 13.4], [25.2, 55.27], [13.75, 100.5], [6.52, 3.38]];
  const NA = 11, SEG = 40;

  const GL = `
  uniform sampler2D uLand; uniform vec2 uGC; uniform float uGR, uYaw, uTilt;
  mat3 rotX(float a){ float c=cos(a),s=sin(a); return mat3(1,0,0, 0,c,s, 0,-s,c); }
  mat3 rotY(float a){ float c=cos(a),s=sin(a); return mat3(c,0,-s, 0,1,0, s,0,c); }
  vec3 llToP(float lat, float lon){ return vec3(cos(lat)*sin(lon), sin(lat), cos(lat)*cos(lon)); }
  vec3 toView(vec3 P, float yaw, float tilt){ return rotX(tilt)*(rotY(yaw)*P); }
  `;

  const FS = K.COMMON + K.SCR + GL + `
  in vec2 vUV; out vec4 o;
  uniform float uGlobeA, uBackA, uDraw, uFill, uTitleK, uPulse, uNP;
  uniform vec4 uPins[12];          // lat, lon (rad), pop time, hub flag
  float lineAA(float x, float w){ float f=abs(fract(x)-0.5); float fw=fwidth(x); return smoothstep(0.5-w-fw,0.5-w,f); }
  vec3 globe(vec2 s, vec2 gc, float gr, float yaw, float tilt, float t, out float a){
    vec2 d=(s-gc)/gr; float r2=dot(d,d);
    float rr=sqrt(r2);
    vec3 outc=vec3(0.);
    // atmosphere rim (outside and just inside the limb)
    float rim=exp(-max(rr-1.0,0.)*gr/0.006)*smoothstep(0.90,1.0,rr);
    outc+=mix(cAccent2,cGlow,0.35)*rim*0.30;
    a=sat(rim*0.6);
    if(r2>=1.0) return outc;
    float z=sqrt(1.0-r2);
    vec3 N=vec3(d,z);
    vec3 P=transpose(rotY(yaw))*(transpose(rotX(tilt))*N);
    float lat=asin(clamp(P.y,-1.,1.)), lon=atan(P.x,P.z);
    // even dots on the sphere
    float D=0.0215*(0.45/max(gr,0.05));
    D=clamp(D,0.012,0.05);
    float rowI=floor((lat+PI*0.5)/D);
    float latC=(rowI+0.5)*D-PI*0.5;
    float n=max(1.,floor(TAU*cos(latC)/D));
    float cw=TAU/n;
    float lonC=(floor((lon+PI)/cw)+0.5)*cw-PI;
    vec2 dd=vec2((lon-lonC)*cos(lat),lat-latC)/D;
    float landC=texture(uLand,vec2(lonC/TAU+0.5,latC/PI+0.5)).r;
    float dotm=smoothstep(0.34,0.22,length(dd))*step(0.5,landC);
    // graticule
    float g=max(lineAA(lon/(PI/9.),0.006),lineAA(lat/(PI/9.),0.006));
    // light
    float lam=sat(dot(N,normalize(vec3(-0.45,0.55,0.70))));
    float limb=pow(z,0.35);
    vec3 ocean=mix(cGround*1.1,mix(cGround,cAccent2,0.25),0.35)*(0.30+0.70*lam)*limb;
    vec3 col=ocean;
    col=mix(col,mix(cInk,cGlow,0.3)*(0.55+0.75*lam),dotm);
    col+=mix(cInk,cAccent2,0.5)*g*0.10*limb;
    col+=outc;
    a=1.0;
    return col;
  }
  void main(){
    vec2 s=scr();
    float t=uT;
    vec2 p=toLogo(s);
    vec3 col=cGround*0.85+mix(cAccent2,cGlow,0.2)*exp(-pow(length((s-uC)*vec2(0.7,1.0))/0.7,2.))*0.035;
    // the giant globe behind the held mark
    float ab;
    vec3 back=globe(s,vec2(0.,-1.32),1.25,uYaw*0.25+t*0.05,0.25,t,ab);
    float underTitle=1.0-0.75*exp(-pow((s.y-(uC.y+uL*uScale*uTitleY))/0.06,2.))*uTitleOn;
    col=mix(col,back*0.55+col*0.45,ab*uBackA*0.32*underTitle);
    // the hero globe
    float ag;
    vec3 gcol=globe(s,uGC,uGR,uYaw,uTilt,t,ag);
    // pins
    for(int i=0;i<12;i++){
      if(float(i)>=uNP) break;
      vec4 pin=uPins[i];
      float age=t-pin.z;
      if(age<0.) continue;
      vec3 V=toView(llToP(pin.x,pin.y),uYaw,uTilt);
      if(V.z<0.05) continue;
      vec2 sp=uGC+V.xy*uGR;
      float dd=length(s-sp);
      float pop=eOutBack(sat(age/0.25),2.2);
      float hub=pin.w;
      gcol+=cAccent*smoothstep(0.0075*pop*(1.+hub*0.6),0.0045*pop,dd)*2.4*smoothstep(0.05,0.25,V.z);
      float ring=fract(age*0.9+float(i)*0.17);
      float rr=0.008+ring*0.05*(1.+hub);
      gcol+=cAccent*exp(-pow((dd-rr)/0.0025,2.))*(1.-ring)*0.9*smoothstep(0.05,0.3,V.z);
    }
    col=mix(col,gcol,ag*uGlobeA);
    // the mark: draws its outline where the globe was, then fills
    float sd=sdLogo(p);
    vec4 f=fieldAt(p);
    float drawn=smoothstep(uDraw*1.1,uDraw*1.1-0.08,f.g);
    float stroke=exp(-pow((sd+0.004)/0.0065,2.))*drawn*(1.0-uFill);
    col+=mix(cInk,cGlow,0.3)*stroke*2.4;
    vec4 lt=logoTex(p);
    col+=mix(cAccent,cGlow,0.4)*exp(-max(sd,0.)/0.08)*0.08*uFill;
    col=mix(col,toLin(lt.rgb)*(1.0+uPulse*1.2),lt.a*uFill);
    vec4 ti=titleAt(p);
    col=mix(col,toLin(ti.rgb),ti.a*sat(uTitleK));
    o=vec4(col,1.);
  }`;

  // flight arcs: instanced segments, hub → every other pin, lifted off the surface, hidden behind the globe
  const VS_ARC = K.COMMON + GL + `
  layout(location=0) in vec2 aP; out float vA; out vec2 vQ;
  uniform vec4 uPins[12]; uniform float uNP, uArcT0, uGlobeA;
  void main(){
    int id=gl_InstanceID;
    int ai=id/${SEG}+1; int k=id-(ai-1)*${SEG};
    vA=0.; vQ=aP;
    if(float(ai)>=uNP){ gl_Position=vec4(2.,2.,0.,1.); return; }
    vec4 h=uPins[0], e=uPins[ai];
    vec3 A=llToP(h.x,h.y), B=llToP(e.x,e.y);
    float om=acos(clamp(dot(A,B),-1.,1.));
    float f0=float(k)/${SEG}.0, f1=float(k+1)/${SEG}.0;
    float start=uArcT0+float(ai)*0.12;
    float grow=eOut3(sat((uT-start)/0.75));
    float fade=1.0;
    if(f0>grow){ gl_Position=vec4(2.,2.,0.,1.); return; }
    f1=min(f1,grow);
    vec3 P0=normalize(sin((1.-f0)*om)*A+sin(f0*om)*B), P1=normalize(sin((1.-f1)*om)*A+sin(f1*om)*B);
    float lift=0.02+0.07*om/PI;
    P0*=1.0+lift*sin(PI*f0); P1*=1.0+lift*sin(PI*f1);
    vec3 V0=toView(P0,uYaw,uTilt), V1=toView(P1,uYaw,uTilt);
    float hid0=(V0.z<0.&&length(V0.xy)<1.)?1.:0., hid1=(V1.z<0.&&length(V1.xy)<1.)?1.:0.;
    vec2 s0=uGC+V0.xy*uGR, s1=uGC+V1.xy*uGR;
    vec2 dir=normalize(s1-s0+1e-6); vec2 nrm=vec2(-dir.y,dir.x);
    float w=0.0022;
    vec2 pos=mix(s0,s1,aP.x*0.5+0.5)+nrm*aP.y*w*3.0;
    float head=exp(-pow((f1-grow)/0.03,2.));
    vA=(1.0-max(hid0,hid1))*(0.55+1.6*head)*uGlobeA;
    gl_Position=vec4(pos.x*uRes.y/uRes.x*2.,pos.y*2.,0.,1.);
  }`;
  const FS_ARC = `uniform vec3 cAccent, cGlow; in float vA; in vec2 vQ; out vec4 o;
  void main(){ float d=abs(vQ.y)*3.0; o=vec4(mix(cAccent,cGlow,0.25)*(exp(-d*d*2.)*1.4)*vA,0.); }`;

  const V = {
    dur: TL.end,
    shutter: 0.5,
    samples(t) { return Math.max(1, Math.round((t > TL.match0 - 0.2 && t < TL.match1 + 0.2 ? 6 : 4) * (window.SCENE.quality || 1))); },
    init(api) {
      this.api = api; this.c = K.brand(api); this.lay = K.layout(api, { maxH: 0.38 });
      const M = api.M, P = api.S.params || {};
      let pins = (P.pins && P.pins.length ? P.pins : null);
      if (!pins) {
        // no places given: a hub and the cities within ~95° of it (an arc to the far side crosses the whole globe)
        const seed = (api.S.seed || 7) * 7919;
        const rnd = (i) => { const x = Math.sin(seed + i * 12.9898) * 43758.5453; return x - Math.floor(x); };
        const hub = CITIES[Math.floor(rnd(1) * CITIES.length)];
        const ang = (a, b) => { const r = Math.PI / 180, [la1, lo1] = [a[0] * r, a[1] * r], [la2, lo2] = [b[0] * r, b[1] * r];
          return Math.acos(Math.min(1, Math.sin(la1) * Math.sin(la2) + Math.cos(la1) * Math.cos(la2) * Math.cos(lo1 - lo2))); };
        const near = CITIES.filter(c => c !== hub && ang(hub, c) < 1.65).map((c, i) => [c, rnd(i + 3)]).sort((a, b) => a[1] - b[1]).slice(0, 7).map(x => x[0]);
        pins = [hub].concat(near);
      }
      pins = pins.slice(0, 12);
      const d = new Float32Array(12 * 4);
      pins.forEach((p, i) => {
        d[i * 4] = p[0] * Math.PI / 180; d[i * 4 + 1] = p[1] * Math.PI / 180;
        d[i * 4 + 2] = i === 0 ? TL.pins0 : TL.pins0 + 0.2 + (TL.pins1 - TL.pins0 - 0.2) * (i / Math.max(1, pins.length - 1));
        d[i * 4 + 3] = i === 0 ? 1 : 0;
      });
      this.pins = { vec: 4, data: d }; this.nP = pins.length;
      this.hub = pins[0];
      // the mark is round when its box is near-square: the globe then lands exactly on it
      this.round = M.aspect > 0.8 && M.aspect < 1.25;
      this.exit = P.exit || "fade";
      this.cues = [
        { t: 0.0, kind: "bed", gain: -24, dur: TL.end },
        { t: 0.1, kind: "whoosh_deep", gain: -16 },
        { t: TL.pins0, kind: "data", gain: -21, dur: TL.pins1 - TL.pins0 },
        { t: TL.arcs0 + 0.2, kind: "whoosh_fast", gain: -18 },
        { t: TL.swing0 + 0.3, kind: "wind", gain: -19, dur: 1.2 },
        { t: TL.match0 + 0.25, kind: "riser_to", dur: 1.1, gain: -14 },
        { t: TL.match0 + 0.25, kind: "impact", gain: -6 },
        { t: TL.match0 + 0.30, kind: "tail", dur: TL.end - TL.match0, gain: -22 },
      ];
      for (let i = 0; i < pins.length; i++) this.cues.push({ t: d[i * 4 + 2] + 0.02, kind: "glint", gain: -24 });
      if (this.lay.titleOn) this.cues.push({ t: TL.title, kind: "shimmer", gain: -22 });
    },
    state(t) {
      const L = K.L;
      // spin: fast and slowing, then the swing brings the hub to the front (yaw so that hub lon faces +z)
      const hubLon = this.hub[1] * Math.PI / 180, hubLat = this.hub[0] * Math.PI / 180;
      const spin0 = -hubLon - 2.4;                                 // start 2.4 rad before the hub
      const k = K.eIO(L(0.0, TL.swing1, t));
      const yaw = spin0 + 2.4 * (0.35 * L(0, TL.swing1, t) + 0.65 * k);
      const tilt = 0.30 + (hubLat - 0.30) * K.eIO(L(TL.swing0, TL.swing1, t));
      const lay = this.lay;
      const R0 = 0.40, R1 = this.round ? lay.L * 0.5 : 0.30;
      const push = K.eIO(L(TL.swing0, TL.match0, t));
      const shrink = K.eIO(L(TL.match0, TL.match1, t));
      const R = (R0 + 0.06 * push) * (1 - shrink) + R1 * shrink;
      const gc = [lay.C[0], lay.C[1] * shrink + 0.0 * (1 - shrink)];
      return { yaw, tilt, R, gc, globeA: this.round ? 1 - L(TL.match1 - 0.25, TL.match1 + 0.15, t) : 1 - L(TL.match0 + 0.1, TL.match1, t),
        draw: L(TL.match0 + 0.15, TL.match1 + 0.25, t), fill: L(TL.match1 - 0.05, TL.match1 + 0.35, t),
        backA: L(TL.match1, TL.match1 + 1.0, t), pulse: Math.max(0, 1 - Math.abs(t - TL.match1 - 0.15) / 0.25) };
    },
    render(t, target) {
      const A = this.api, st = this.state(t), L = K.L;
      const U = K.uniforms(A, this.lay, Object.assign({ uT: t, uScale: 1.0 + 0.03 * L(TL.match1, TL.end, t), uShake: K.shake(t, 0.3),
        uLand: A.T.asset_land_2k || A.T.logo, uGC: st.gc, uGR: st.R, uYaw: st.yaw, uTilt: st.tilt, uGlobeA: st.globeA,
        uBackA: st.backA, uDraw: st.draw, uFill: st.fill, uTitleK: L(TL.title, TL.title + 0.9, t), uPulse: st.pulse,
        uPins: this.pins, uNP: this.nP, uArcT0: TL.arcs0 }, this.c));
      A.pass("globe", FS, U, target);
      if (st.globeA > 0.01) A.quads("arcs", VS_ARC, FS_ARC, (NA) * SEG, U, target, "add");
    },
    post(t) {
      const st = this.state(t);
      return { exposure: 0.25 * st.pulse, bloom: 0.42 + 0.2 * st.pulse, thresh: 0.95, vignette: 0.45, grain: 0.035, ca: 0.3,
        fade: Math.max(1 - t / 0.3, this.exit === "fade" ? K.L(TL.hold, TL.end, t) : 0) };
    },
  };
  window.VARIANTS = window.VARIANTS || {};
  window.VARIANTS.globe = V;
})();
