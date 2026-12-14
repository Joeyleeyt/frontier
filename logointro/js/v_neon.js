// logointro/js/v_neon.js — NEON: the grammar of Robin's main reference (a creator's neon logo intro), as our own variant.
// Grammar: dark room → soft bokeh orbs drift in → each orb streaks onto a point of the logo's outline and the neon tube
// grows from where it lands (the logo starts big and out of focus, settles sharp) → ignition stutter, a glint runs
// along the tubes, the glow swells → a smoke ring bursts from the logo and opens a dramatic sky → the logo stands solid
// with a soft halo, slow push-out, one letter glitches once → hold, out. Colours: brand ground / accent / accent2 / glow.
"use strict";
(function () {
  const U8 = (h) => { h = String(h || "#ffffff").replace("#", ""); return [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16) / 255); };
  const lin = (h) => U8(h).map(v => Math.pow(v, 2.2));
  const clamp01 = (x) => Math.min(1, Math.max(0, x));
  const L = (a, b, x) => clamp01((x - a) / (b - a));
  const eOut = (x) => 1 - Math.pow(1 - clamp01(x), 3);

  const TL = {
    orbsIn: 0.08, flyT0: 0.40, flyTS: 0.60,      // reveal clock unit → seconds: t = flyT0 + REV*flyTS
    ignite: 1.06, glint0: 1.16, glint1: 1.66, swell0: 1.46, burst: 1.66, burstEnd: 2.30,
    glitch: 3.40, hold: 4.95, end: 5.45,
  };

  const COMMON = `
  uniform float uT, uL, uScale, uRot; uniform vec2 uC, uShake;
  uniform vec3 cGround, cAccent, cAccent2, cGlow, cInk, cNeon;
  uniform sampler2D uPlateA, uPlateB; uniform float uHasA, uHasB, uMapA, uMapB;
  vec2 toLogo(vec2 s){ return rot(uRot)*(s-uC-uShake)/(uL*uScale); }
  vec3 ramp(float x){                                   // brand gradient map: ground → accent2 → accent → glow
    vec3 a=cGround*0.6, b=mix(cGround,cAccent2,0.65), c=cAccent, d=cGlow;
    return x<0.33? mix(a,b,x/0.33) : x<0.7? mix(b,c,(x-0.33)/0.37) : mix(c,d,(x-0.7)/0.3);
  }
  vec3 plate(sampler2D tex, vec2 s, float zoom, vec2 pan, float t, float mapAmt){
    vec2 uv=vec2(s.x*(9./16.), s.y)/zoom+0.5+pan;
    uv+=vec2(fbm2(uv*2.5+vec2(t*0.05,0.),3), fbm2(uv*2.5+vec2(5.2,t*0.04),3))*0.0035;
    vec3 c=toLin(texture(tex,uv).rgb);
    float y=sqrt(sat(luma(c)));
    return mix(c, ramp(y)*0.9, mapAmt);
  }
  `;
  const SCR = `vec2 scr(){ return (gl_FragCoord.xy-0.5*uRes)/uRes.y; }\n`;

  // ── scene A: the dark room and the neon tubes ──
  const FS_A = COMMON + SCR + `
  in vec2 vUV; out vec4 o;
  uniform float uT0, uTS, uGapK, uFocus, uIgnite, uNeonPow, uGlintH, uSwell;
  float tube(vec2 p, out float glow, out float head, out float g){
    vec4 f=fieldAt(p);
    float id=f.b;
    vec2 off=(hash22(vec2(id*97.3,3.1))-0.5)*0.08*(1.-eOut3(lin(uT0+0.2,uT0+0.72,uT)));
    f=fieldAt(p-off);
    float sd=(abs(p.x)>uFieldBox.x*0.5-0.01||abs(p.y)>uFieldBox.y*0.5-0.01)? sdLogo(p-off) : f.r;
    g=f.g;
    float rev=uT0+f.a*uTS;
    float on=smoothstep(0.0,0.03,uT-rev);
    head=exp(-pow((uT-rev)/0.03,2.));
    float w=mix(0.030,0.0105,uFocus);
    float d=abs(sd+0.019);
    float gq=fract(f.g*uGapK+hash11(id*31.7));
    float gap=1.0-(1.0-smoothstep(0.005,0.011,abs(gq-0.5)))*smoothstep(0.6,1.0,uFocus);
    float core=smoothstep(w,w*0.32,d)*gap;
    glow=(exp(-d/mix(0.05,0.022,uFocus))*0.55+exp(-d/0.09)*0.10)*on*mix(0.55,1.0,uFocus);
    float fl=uIgnite;
    float k=hash11(id*13.1);
    if(uT>1.04 && uT<1.34){ float ph=floor(uT*30.+k*5.); fl*=mix(1.0,step(0.35,hash11(ph+id*7.)),0.6*step(k,0.55)); }
    glow*=fl;
    return core*on*fl*mix(0.45,1.0,uFocus);
  }
  void main(){
    vec2 s=scr();
    vec2 p=toLogo(s);
    float t=uT;
    float sdl=sdLogo(p);
    float neonLight=uNeonPow*exp(-max(sdl,0.)/0.6);
    vec3 col;
    if(uHasA>0.5){
      col=plate(uPlateA,s,1.06+t*0.012,vec2(0.,0.),t,uMapA)*1.7;
    } else {
      col=cGround*mix(0.5,1.1,smoothstep(0.5,-0.3,s.y));
      float hz=fbm3(vec3(s*vec2(1.6,2.2)+vec2(t*0.035,0.),t*0.05),5)*0.5+0.5;
      col+=cAccent*(exp(-pow((s.x+0.55)/0.22,2.))+exp(-pow((s.x-0.62)/0.26,2.)))*smoothstep(-0.5,0.5,s.y)*(0.03+0.05*hz);
      col*=0.8+0.4*hz;
    }
    // the neon lights the room
    col+=mix(cNeon,cAccent,0.5)*neonLight*0.07;
    col*=1.0-0.35*uSwell*0.0;
    float glow, head, g;
    float c=tube(p,glow,head,g);
    float gl=uGlintH>=0.? exp(-pow((g-uGlintH)/0.010,2.)) : 0.;
    col+=cNeon*c*(3.2+uSwell*3.5+head*5.+gl*9.);
    col+=mix(cNeon,cAccent,0.30)*glow*(1.0+uSwell*1.4);
    o=vec4(col,1.);
  }`;

  // ── orbs → streaks (instanced quads) ──
  const VS_ORB = COMMON + `
  layout(location=0) in vec2 aP; out vec2 vQ; out float vA; out float vLen;
  uniform vec4 uArr[48]; uniform float uNAf;
  #define uNA int(uNAf+0.5)
  void main(){
    int i=gl_InstanceID;
    bool free_=i>=uNA;
    vec4 A=free_? vec4(0.,0.,9.,0.) : uArr[i];        // arrival: logo x, y, land time (s), outline id
    float fi=float(i);
    vec2 h=hash22(vec2(fi*1.37,4.2));
    vec2 start=vec2((h.x-0.5)*1.25,(h.y-0.35)*0.70)+uC;
    float tin=${TL.orbsIn.toFixed(3)}+hash11(fi*2.9)*0.20;
    float tland=A.z;
    float fly=0.17+0.07*hash11(fi*5.3);
    float tf=tland-fly;
    vec2 here=start+vec2(sin(uT*0.9+fi),cos(uT*0.7+fi*1.7))*0.010+vec2(0.,uT*0.012);
    vec2 land=uC+uShake+rot(-uRot)*(A.xy*uL*uScale);
    vec2 bend=vec2(-(land-here).y,(land-here).x)*(hash11(fi*8.1)-0.5)*0.5;
    float k=eIn3(lin(tf,tland,uT)); k=mix(k,k*k*(3.-2.*k),0.4);
    float k2=eIn3(lin(tf,tland,uT-0.010)); k2=mix(k2,k2*k2*(3.-2.*k2),0.4);
    vec2 mid=mix(here,land,0.5)+bend;
    vec2 pos=mix(mix(here,mid,k),mix(mid,land,k),k);
    vec2 prv=mix(mix(here,mid,k2),mix(mid,land,k2),k2);
    vec2 vel=(pos-prv)/0.010;
    float sp=length(vel);
    float r=mix(0.013+0.012*hash11(fi*3.3),0.0045,k);
    float len=r+min(sp*0.018,0.09);
    vec2 dir=sp>1e-4?vel/sp:vec2(1,0);
    vec2 world=pos-dir*(len-r)*0.5+dir*aP.x*len+vec2(-dir.y,dir.x)*aP.y*r;
    vQ=vec2(aP.x*len/r,aP.y);
    vLen=len/r;
    float a=smoothstep(tin,tin+0.18,uT)*(1.-step(tland,uT));
    if(free_){ a=smoothstep(tin,tin+0.25,uT)*(1.-smoothstep(0.85,1.15,uT))*0.55; r=0.016+0.022*hash11(fi*3.3); len=r;
      world=here+aP*r; vQ=aP; vLen=1.0; }
    vA=a*(0.8+1.4*k);
    gl_Position=vec4(world.x*uRes.y/uRes.x*2.,world.y*2.,0.,1.);
  }`;
  const FS_ORB = `
  uniform vec3 cNeon, cGlow; in vec2 vQ; in float vA; in float vLen; out vec4 o;
  void main(){
    float L=vLen;
    float x=clamp(vQ.x,-(L-1.),(L-1.));
    float d=length(vec2(vQ.x-x,vQ.y));
    float round_=step(L,1.3);
    float disc=smoothstep(1.0,mix(0.70,0.88,round_),d);
    float core=exp(-d*d*4.);
    float rim=smoothstep(0.72,0.96,d)*smoothstep(1.0,0.94,d)*0.22*round_;
    float v=mix(disc*0.45+core*0.55, disc*0.80+rim, round_)*vA;
    o=vec4(mix(cNeon,cGlow,0.45)*v*1.35,0.);
  }`;
  const VS_FLASH = COMMON + `
  layout(location=0) in vec2 aP; out vec2 vQ; out float vA;
  uniform vec4 uArr[48];
  void main(){
    vec4 A=uArr[gl_InstanceID];
    float age=uT-A.z;
    vA=(age>0.&&age<0.22)?exp(-age/0.05):0.;
    vec2 land=uC+uShake+rot(-uRot)*(A.xy*uL*uScale);
    float r=0.020+0.03*sat(age/0.10);
    vQ=aP;
    vec2 w=land+aP*r;
    gl_Position=vec4(w.x*uRes.y/uRes.x*2.,w.y*2.,0.,1.);
  }`;
  const FS_FLASH = `uniform vec3 cNeon; in vec2 vQ; in float vA; out vec4 o; void main(){ float d=length(vQ); o=vec4(cNeon*exp(-d*d*10.)*vA*1.4,0.); }`;

  // ── scene B: the sky, the solid logo, the smoke ring that opens it ──
  const FS_B = COMMON + SCR + `
  in vec2 vUV; out vec4 o;
  uniform float uBurstR, uBurstOn, uGlitch, uGlitchIsland, uFlash, uSolid, uSkyZoom, uScrim;
  uniform sampler2D uTitleTex; uniform float uTitleA, uTitleOn, uTitleH, uTitleY;
  vec4 titleAt(vec2 p){
    vec2 q=(p-vec2(0.,uTitleY))/uTitleH;
    vec2 uv=vec2(q.x/uTitleA+0.5, q.y+0.5);
    return texture(uTitleTex,clamp(uv,0.,1.))*inBox(uv)*uTitleOn;
  }
  vec3 skyProc(vec2 s, float t){
    vec3 top=mix(cGround,cAccent2,0.30)*0.40, low=mix(cAccent2*0.4,cAccent,0.45)*0.8;
    vec3 col=mix(low,top,smoothstep(-0.4,0.45,s.y));
    float n=fbm3(vec3(s*vec2(1.4,2.4)+vec2(t*0.01,0.),t*0.03),6);
    float m=smoothstep(-0.1,0.4,n+0.3*(0.05-s.y));
    col=mix(col,mix(cGround*0.5,cAccent*0.9,sat(n*1.5+0.4)),m*0.8);
    return col;
  }
  void main(){
    vec2 s=scr();
    float t=uT;
    vec2 c=uC;
    vec3 col=uHasB>0.5? plate(uPlateB,s,uSkyZoom,vec2(0.,0.004),t,uMapB) : skyProc(s,t);
    // light behind the logo (or, over a bright plate, a soft dark scrim so the mark reads)
    col+=cAccent*exp(-pow(length((s-c)*vec2(0.75,1.3))/0.42,2.))*0.10*uSolid*(1.0-uScrim);
    { vec2 pq=toLogo(s); float sq=sdLogo(pq); col*=1.0-uScrim*(0.55*exp(-pow(max(sq,0.)/0.45,2.))+0.45*exp(-pow(max(sq,0.)/0.10,2.)))*uSolid; }
    // the logo, solid, with a halo; one island glitches once
    vec2 p=toLogo(s);
    float isl=compAt(p);
    float gOn=uGlitch*step(abs(isl-uGlitchIsland),0.5);
    vec2 pg=p;
    if(gOn>0.){ float sl=floor((p.y+0.6)*16.); pg.x-=0.05*(hash11(sl+floor(t*30.))-0.35); pg.y+=0.01; }
    vec4 lt=logoTex(pg);
    float a=lt.a;
    vec3 ink=toLin(lt.rgb);
    if(gOn>0.){ vec4 lr=logoTex(pg+vec2(0.016,0.)), lb=logoTex(pg-vec2(0.016,0.));
      ink=vec3(toLin(lr.rgb).r*lr.a+ink.r*a*0.2, ink.g*a, toLin(lb.rgb).b*lb.a+ink.b*a*0.2); a=max(a,max(lr.a,lb.a)); ink/=max(a,1e-3); }
    float sd=sdLogo(p);
    col+=cGlow*(exp(-max(sd,0.)/0.035)*0.32+exp(-max(sd,0.)/0.16)*0.10)*uSolid;
    col=mix(col,ink*(1.0+uFlash*2.5),a*uSolid);
    vec4 ti=titleAt(p);
    col=mix(col,toLin(ti.rgb),ti.a*smoothstep(0.4,1.0,uSolid));
    float alpha=1.0;
    if(uBurstOn>0.5){
      float r=length(s-c);
      vec2 dirn=(s-c)/max(r,1e-4);
      float wob=fbm3(vec3(dirn*1.3,t*1.6),4)*0.22+fbm3(vec3(dirn*4.0+7.,t*3.1),3)*0.06;
      float R=uBurstR*(1.0+wob);
      float inside=smoothstep(R,R-0.12,r);
      float band=exp(-pow((r-R*0.90)/(0.08+R*0.16),2.));
      float n=fbm3(vec3((s-c)*3.0,t*0.9),5)*0.5+0.5;
      float n2=fbm3(vec3((s-c)*7.5+3.,t*1.5),4)*0.5+0.5;
      float dens=band*smoothstep(0.30,0.78,n)*(0.65+0.7*n2)*(1.0-0.5*smoothstep(1.2,2.2,R));
      vec3 smk=mix(cAccent,cGlow,0.10+0.30*n2)*(0.45+0.85*n2);
      col=mix(col,smk,sat(dens*1.15));
      alpha=sat(inside+dens*0.95);
    }
    o=vec4(col*alpha,alpha);
  }`;

  const V = {
    dur: TL.end,
    shutter: 0.5,
    samples(t) {
      const fast = (t > 0.25 && t < 1.12) || (t > TL.burst - 0.08 && t < TL.burstEnd) || Math.abs(t - TL.glitch) < 0.10;
      return Math.max(1, Math.round((fast ? 10 : 3) * (window.SCENE.quality || 1)));
    },
    init(api) {
      this.api = api;
      const S = api.S, M = api.M, B = S.brand || {};
      this.c = { cGround: lin(B.ground || "#0c0a10"), cAccent: lin(B.accent || "#ff3c5a"), cAccent2: lin(B.accent2 || "#5a3cff"),
        cGlow: lin(B.glow || "#ffd6e0"), cInk: lin(B.ink || "#ffffff") };
      const mainSat = (M.palette && M.palette[0]) ? M.palette[0].sat : 0;
      this.c.cNeon = mainSat > 0.35 ? lin(M.main).map(v => 0.45 + 0.55 * v) : lin(B.glow || "#ffe8f0").map(v => 0.82 + 0.18 * v);
      this.L = (S.params && S.params.logo_h) || Math.min(0.33, 0.46 * (16 / 9) / M.aspect);
      this.lay = window.LIK.layout(api);
      this.C = [0, 0.015];
      if (this.lay.titleOn) { this.L = this.lay.L; this.C = this.lay.C; }
      const arr = (M.arrivals || []).slice(0, 48);
      const data = new Float32Array(48 * 4);
      arr.forEach((a, i) => {
        data[i * 4] = (a.x - 0.5) * M.box_w; data[i * 4 + 1] = (0.5 - a.y) * M.box_h;
        data[i * 4 + 2] = TL.flyT0 + a.t * TL.flyTS; data[i * 4 + 3] = a.c;
      });
      this.arr = { vec: 4, data }; this.nArr = arr.length;
      const isl = (M.islands_list || []).map((x, i) => ({ i: i + 1, x: x.cx, a: x.area }));
      const mid = isl.filter(x => x.x > 0.3 && x.x < 0.8).sort((a, b) => b.a - a.a)[0] || isl[0] || { i: 1 };
      this.glitchIsland = mid.i;
      this.hasA = (api.T.plate_a || api.T.plate_room) ? 1 : 0; this.hasB = (api.T.plate_b || api.T.plate_sky) ? 1 : 0;
      const P = S.params || {};
      this.mapA = P.map_room !== undefined ? P.map_room : 0.0; this.mapB = P.map_sky !== undefined ? P.map_sky : 0.25;
      this.exit = P.exit || "fade";
      this.scrim = P.scrim || 0;
      this.cues = [
        { t: 0.0, kind: "room", dur: TL.burst + 0.1, gain: -24 },
        { t: TL.orbsIn + 0.05, kind: "shimmer", gain: -19 },
        { t: TL.flyT0 - 0.12, kind: "whoosh_fast", gain: -13 },
        { t: TL.flyT0 + 0.10, kind: "zap", gain: -20 }, { t: TL.flyT0 + 0.26, kind: "zap", gain: -20 },
        { t: TL.flyT0 + 0.44, kind: "zap", gain: -19 },
        { t: TL.ignite - 0.02, kind: "neon_on", dur: TL.burst - TL.ignite + 0.05, gain: -19 },
        { t: TL.glint0, kind: "glint", gain: -18 },
        { t: TL.burst, kind: "riser_to", dur: TL.burst - 0.75, gain: -16 },
        { t: TL.burst - 0.03, kind: "whoosh_deep", gain: -14 },
        { t: TL.burst, kind: "impact", gain: -4 },
        { t: TL.burst + 0.05, kind: "tail", dur: TL.end - TL.burst, gain: -22 },
        { t: TL.glitch, kind: "glitch", gain: -17 },
      ];
    },
    state(t) {
      const sB = t > TL.burst;
      const scaleA = 1.28 - 0.28 * eOut(L(0.42, 1.10, t)) + 0.03 * L(1.10, TL.burst, t);
      const scaleB = 1.05 - 0.09 * eOut(L(TL.burst, TL.end + 0.6, t));
      let ign = t < TL.ignite ? 0.85 : 1.0;
      if (t >= TL.ignite && t < TL.ignite + 0.24) ign = [0.2, 1.0, 0.4, 1.0, 0.65, 1.0, 1.0, 1.0][Math.min(7, Math.floor((t - TL.ignite) * 30))];
      ign *= 1 + 0.012 * Math.sin(t * 120.0);
      return {
        scale: sB ? scaleB : scaleA,
        shake: [0.0014 * Math.sin(t * 2.3) + 0.0007 * Math.sin(t * 5.1), 0.0010 * Math.cos(t * 1.9) + 0.0006 * Math.sin(t * 4.3)],
        ign, swell: L(TL.swell0, TL.burst, t),
        glintH: (t > TL.glint0 && t < TL.glint1) ? L(TL.glint0, TL.glint1, t) * 1.1 - 0.05 : -1,
        burstR: 2.4 * eOut(L(TL.burst - 0.03, TL.burstEnd, t)),
        glitch: Math.abs(t - TL.glitch) < 0.05 ? 1 : 0,
      };
    },
    render(t, target) {
      const A = this.api, st = this.state(t), c = this.c;
      const U = Object.assign({ uT: t, uL: this.L, uScale: st.scale, uRot: 0.0, uC: this.C, uShake: st.shake,
        uTitleTex: A.T.title || A.T.logo, uTitleA: this.lay.titleA, uTitleOn: this.lay.titleOn, uTitleH: this.lay.titleH,
        uTitleY: this.lay.titleY,
        uFocus: clamp01((t - 0.62) / 0.42), uIgnite: st.ign, uNeonPow: clamp01((t - 0.45) / 0.5) * st.ign * (1 + st.swell),
        uGlintH: st.glintH, uSwell: st.swell, uT0: TL.flyT0, uTS: TL.flyTS, uGapK: 2.0 * Math.max(4, A.M.outlines || 8),
        uPlateA: A.T.plate_a || A.T.plate_room || A.T.logo, uPlateB: A.T.plate_b || A.T.plate_sky || A.T.logo, uHasA: this.hasA, uHasB: this.hasB,
        uMapA: this.mapA, uMapB: this.mapB }, c);
      if (t < TL.burstEnd) {
        A.pass("neonA", FS_A, U, target);
        if (t < TL.flyT0 + TL.flyTS + 0.25) {
          A.quads("orbs", VS_ORB, FS_ORB, this.nArr + 22, Object.assign({ uArr: this.arr, uNAf: this.nArr }, U), target, "add");
          A.quads("flash", VS_FLASH, FS_FLASH, this.nArr, Object.assign({ uArr: this.arr }, U), target, "add");
        }
      }
      if (t >= TL.burst - 0.03) {
        const UB = Object.assign({}, U, { uBurstR: st.burstR, uBurstOn: t < TL.burstEnd ? 1 : 0, uGlitch: st.glitch,
          uGlitchIsland: this.glitchIsland, uFlash: Math.max(0, 1 - (t - TL.burst) / 0.25),
          uSolid: clamp01((t - TL.burst + 0.03) / 0.16), uSkyZoom: 1.05 + 0.05 * L(TL.burst, TL.end, t), uScrim: this.scrim });
        A.pass("neonB", FS_B, UB, target, t < TL.burstEnd ? "over" : null);
      }
    },
    post(t) {
      const st = this.state(t);
      const flash = (t > TL.burst - 0.03 && t < TL.burst + 0.3) ? Math.max(0, 1 - (t - TL.burst) / 0.3) : 0;
      const out = this.exit === "fade" ? L(TL.hold, TL.end, t) : 0;
      return { exposure: 0.25 * st.swell + 0.45 * flash, bloom: 0.42 + 0.35 * st.swell, thresh: 1.0, vignette: 0.40,
        grain: 0.03, ca: 0.45, fade: Math.max(1 - t / 0.10, out), fadeColor: [0, 0, 0] };
    },
  };
  window.VARIANTS = window.VARIANTS || {};
  window.VARIANTS.neon = V;
})();
