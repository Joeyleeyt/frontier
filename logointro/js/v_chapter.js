// logointro/js/v_chapter.js — CHAPTER: the channel's mark as a metal title over a collage toned in the brand colour
// (Robin's reference: the "KAPITOLA I." card on a red collage of money and photos). Black → the collage comes up in one
// colour (the niche's own objects, drawn once per channel; a procedural ground without them) with a slow push →
// the mark appears dim and a sheen brightens it to bevelled metal (its own colours, tinted toward the brand) → the
// channel's line types in under it → it holds, the sheen keeps moving → a flash in the brand colour closes it.
"use strict";
(function () {
  const K = window.LIK;
  const TL = { up0: 0.35, up1: 1.45, title0: 0.85, title1: 2.05, sheen0: 1.55, sheen1: 2.45, line0: 1.75, line1: 2.55,
    hold: 4.75, flash: 4.85, end: 5.35 };

  const FS = K.COMMON + K.SCR + `
  in vec2 vUV; out vec4 o;
  uniform float uUp, uReveal, uSheen, uLine, uFlash, uBevel, uHasLine, uLineA, uLineH, uLineY, uTint;
  uniform sampler2D uLineTex;
  vec3 duo(float l){
    vec3 a=vec3(0.0), b=cAccent*0.18, c=cAccent*0.85, d=mix(cAccent,cGlow,0.65);
    return l<0.30? mix(a,b,l/0.30) : l<0.72? mix(b,c,(l-0.30)/0.42) : mix(c,d,(l-0.72)/0.28);
  }
  float hgt(vec2 p){ return smoothstep(0.0,uBevel,-sdLogo(p)); }
  vec4 lineAt(vec2 p){
    vec2 q=(p-vec2(0.,uLineY))/uLineH;
    vec2 uv=vec2(q.x/uLineA+0.5,q.y+0.5);
    return texture(uLineTex,clamp(uv,0.,1.))*inBox(uv)*uHasLine;
  }
  void main(){
    vec2 s=scr();
    float t=uT;
    vec2 p=toLogo(s);
    // the collage, toned to one colour, pushing in slowly; a procedural paper-and-photo ground without a plate
    float l;
    if(uHasA>0.5){
      vec2 ps=rot(0.012*sin(t*0.4))*s;
      vec3 c=plate(uPlateA,ps,1.10+0.05*t/5.0,vec2(0.002*t,0.0),t,0.0);
      l=pow(sat(luma(c)*1.25),0.9);
    } else {
      float n=fbm2(s*vec2(2.2,3.0)+vec2(t*0.02,0.),5)*0.5+0.5;
      float cards=0.;
      for(int i=0;i<9;i++){
        float fi=float(i);
        vec2 c=vec2(hash11(fi*3.1)*1.7-0.85,hash11(fi*7.3)*0.9-0.45);
        vec2 q=rot(hash11(fi)*0.8-0.4)*(s-c);
        vec2 hb=vec2(0.10+0.10*hash11(fi*2.),0.07+0.06*hash11(fi*5.));
        vec2 d=abs(q)-hb;
        float inside=step(max(d.x,d.y),0.);
        cards=max(cards,inside*(0.35+0.4*fbm2(q*9.+fi,4)*0.5+0.2));
      }
      l=sat(n*0.35+cards*0.8);
    }
    vec3 col=duo(l)*uUp;
    // darker toward the edges and behind the title (the card must read)
    float r=length(s*vec2(0.85,1.15));
    col*=1.0-0.75*smoothstep(0.35,1.1,r);
    float sdl=sdLogo(p);
    col*=1.0-0.45*exp(-pow(max(sdl,0.)/0.45,2.))*uReveal;
    // the title: bevelled metal, the mark's own colours tinted toward the brand, a shadow under it
    float e=0.0025;
    float hx=hgt(p+vec2(e,0.))-hgt(p-vec2(e,0.)), hy=hgt(p+vec2(0.,e))-hgt(p-vec2(0.,e));
    vec3 N=normalize(vec3(-hx/(2.*e)*uBevel*0.6,-hy/(2.*e)*uBevel*0.6,1.0));
    vec3 R=reflect(vec3(0.,0.,-1.),N);
    float yb=sat(R.y*0.5+0.5);
    float band=mix(0.50,1.18,smoothstep(0.15,0.85,yb+0.18*(p.y)));
    float sheen=exp(-pow((p.x*0.75+p.y*0.45-uSheen)/0.16,2.))*1.4;
    vec4 lt=logoTex(p);
    vec3 base=toLin(lt.rgb);
    vec3 tint=mix(vec3(1.),mix(cGlow,cAccent,0.35),uTint);
    vec3 metal=base*tint*(band+sheen)+vec3(1.)*pow(sat(R.y),6.)*0.35;
    float sh=smoothstep(0.02,-0.04,sdLogo(p-vec2(0.018,-0.026)));
    col=mix(col,col*0.35,sh*0.75*uReveal);
    float a=smoothstep(0.0012,-0.0012,sdl)*lt.a;
    col=mix(col,metal*mix(0.30,1.0,uReveal),a*smoothstep(0.0,0.25,uReveal));
    // the channel's line under it, typed in from the left
    vec4 li=lineAt(p);
    float typed=step((p.x/(uLineH*uLineA))+0.5,uLine*1.02);
    col=mix(col,mix(cAccent,cGlow,0.55)*1.15,li.a*typed);
    vec4 ti=titleAt(p);
    col=mix(col,toLin(ti.rgb)*tint*band,ti.a*smoothstep(0.2,0.6,uReveal));
    // the closing flash in the brand colour
    col=mix(col,cAccent*2.2,uFlash);
    o=vec4(col,1.);
  }`;

  const V = {
    dur: TL.end,
    shutter: 0.5,
    samples(t) { return Math.max(1, Math.round(((t > TL.flash - 0.1) ? 4 : 2) * (window.SCENE.quality || 1))); },
    init(api) {
      this.api = api; this.c = K.brand(api); this.lay = K.layout(api, { maxW: 0.50, maxH: 0.30 });
      const M = api.M, P = api.S.params || {};
      this.bevel = Math.max(0.006, Math.min(0.03, Math.abs(M.sd_min || 0.03) * 0.75));
      this.hasLine = api.T.line ? 1 : 0;
      this.lineA = M.line_aspect || 12;
      // the line sits under the mark (and under the name, when the mark has its name under it)
      this.lineH = Math.min(0.11, (1.6 * Math.max(1, M.aspect)) / this.lineA);
      this.lineY = this.lay.titleOn ? this.lay.titleY - this.lay.titleH * 0.5 - 0.22 - this.lineH * 0.5 : -0.5 - 0.26 - this.lineH * 0.5;
      // a white mark takes the brand's colour into its metal; a coloured one keeps most of its own
      const mainSat = (M.palette && M.palette[0]) ? M.palette[0].sat : 0;
      this.tint = mainSat > 0.35 ? 0.25 : 0.65;
      this.exit = P.exit || "flash";
      this.cues = [
        { t: 0.0, kind: "bed", gain: -25, dur: TL.end },
        { t: TL.up0, kind: "boom", gain: -11 },
        { t: TL.up0 + 0.2, kind: "page", gain: -20 },
        { t: TL.title1, kind: "riser_to", dur: 1.2, gain: -15 },
        { t: TL.title1, kind: "impact", gain: -6 },
        { t: (TL.sheen0 + TL.sheen1) / 2, kind: "glint", gain: -15 },
        { t: TL.line0 + 0.05, kind: "type", gain: -20 },
        { t: TL.flash - 0.12, kind: "whoosh_fast", gain: -12 },
        { t: TL.flash + 0.05, kind: "impact", gain: -8 },
      ];
    },
    render(t, target) {
      const A = this.api, L = K.L;
      const U = K.uniforms(A, this.lay, Object.assign({ uT: t, uScale: 1.04 - 0.04 * K.eIO(L(0, TL.end, t)), uShake: K.shake(t, 0.25),
        uUp: K.eOut(L(TL.up0, TL.up1, t)), uReveal: K.eIO(L(TL.title0, TL.title1, t)),
        uSheen: -1.5 + 3.0 * K.eIO(L(TL.sheen0, TL.sheen1, t)) + 0.0 * t, uLine: K.eIO(L(TL.line0, TL.line1, t)),
        uFlash: this.exit === "flash" ? Math.max(0, 1 - Math.abs(t - TL.flash - 0.1) / 0.16) * 0.85 : 0,
        uBevel: this.bevel, uHasLine: this.hasLine, uLineTex: A.T.line || A.T.logo, uLineA: this.lineA, uLineH: this.lineH,
        uLineY: this.lineY, uTint: this.tint }, this.c));
      A.pass("chapter", FS, U, target);
    },
    post(t) {
      const flash = Math.max(0, 1 - Math.abs(t - TL.flash - 0.1) / 0.18);
      const out = this.exit === "flash" ? K.L(TL.flash + 0.15, TL.end, t) : (this.exit === "fade" ? K.L(TL.hold, TL.end, t) : 0);
      return { exposure: 0.6 * flash, bloom: 0.30 + 0.4 * flash, thresh: 0.95, vignette: 0.35, grain: 0.05, ca: 0.25,
        fade: Math.max(1 - K.L(0.0, 0.35, t), out), contrast: 1.06 };
    },
  };
  window.VARIANTS = window.VARIANTS || {};
  window.VARIANTS.chapter = V;
})();
