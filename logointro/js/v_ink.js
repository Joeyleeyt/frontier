// logointro/js/v_ink.js — INK: ink drops fall on paper and the ink runs into the mark.
// Paper fades in → drops hit the top of every shape (a crown of spatter stays) → the ink spreads through each shape from
// where it landed (a fibrous wet front, darker where it pools at the edge) → a dry-brush stroke in the brand accent paints
// under the mark → it dries and holds. Paper = the brand's light ink colour, ink = its ground (the mark reads as ink).
"use strict";
(function () {
  const K = window.LIK;
  const TL = { paper: 0.0, drop0: 0.35, spread0: 0.55, spread1: 2.55, brush0: 2.45, brush1: 3.25, title: 3.0, hold: 5.4, end: 6.0 };
  const ND = 8;

  const FS = K.COMMON + K.SCR + `
  in vec2 vUV; out vec4 o;
  uniform float uSpread, uBrush, uDry, uTitleK, uPaperK;
  uniform vec4 uDrops[8];        // logo x, y, land time, size
  uniform vec3 cPaper, cInkC;
  float paperN(vec2 s){ return fbm2(s*vec2(9.,38.),4)*0.5+fbm2(s*vec2(70.,16.),3)*0.25; }
  void main(){
    vec2 s=scr();
    float t=uT;
    vec2 p=toLogo(s);
    // paper: fibres, cockle, two faint stains, darker edges
    float fib=paperN(s);
    vec3 col=cPaper*(0.93+0.07*fib);
    col*=1.0-0.06*smoothstep(0.2,0.9,fbm2(s*1.6+3.,4)*0.5+0.5);
    col*=1.0-0.18*smoothstep(0.35,1.15,length(s*vec2(0.85,1.25)));
    float shade=fbm2(s*3.0,3)*0.5+0.5;
    col*=0.96+0.04*shade;
    // ink: drops bloom into one big blot, then the blot draws back into the mark (it condenses into the shapes)
    float sd=sdLogo(p);
    float nB=fbm2(p*4.5+vec2(0.,t*0.04),5)*0.12+pow(1.0-abs(fbm2(p*14.,4)),4.)*0.07+fbm2(p*40.,3)*0.015;
    float blot=-1.0;
    for(int i=0;i<8;i++){
      vec4 d=uDrops[i];
      float age=t-d.z;
      if(age<0.) continue;
      float R=d.w*(1.0+9.0*eOut3(sat(age/0.75)));
      blot=max(blot,R-length((p-d.xy)*vec2(0.8,1.0))+nB*min(1.,age*3.));
    }
    float R=uSpread;                                  // 1 = full blot, 0 = only the mark
    float markD=sd+nB*0.35*R-R*0.75;                  // the blot's edge contracts onto the mark's outline
    float m1=smoothstep(0.004,-0.004,max(-blot,markD));
    float mark=smoothstep(0.0035,-0.0035,sd+fbm2(p*60.,3)*0.004);
    float ink=max(m1,mark*smoothstep(0.85,0.2,R)*step(0.,1.0));
    float rim=exp(-pow(max(-blot,markD)/0.012,2.))*(1.0-uDry)*0.5;
    float gran=0.80+0.30*(fbm2(p*26.,3)*0.5+0.5);
    vec3 inkCol=cInkC*(1.0-0.30*rim)*mix(gran,1.0,mark);
    float sheen=pow(sat(fbm2(p*6.+t*0.05,3)*0.5+0.5),6.)*(1.0-uDry)*ink*0.30;
    col=mix(col,inkCol+vec3(sheen),ink*0.97);
    // spatter around every drop (stays)
    for(int i=0;i<8;i++){
      vec4 d=uDrops[i];
      float age=t-d.z;
      if(age<0.02) continue;
      for(int k=0;k<11;k++){
        float a=float(k)*0.571+hash11(float(i*13+k))*0.6;
        float rr=d.w*(5.0+7.0*hash11(float(i*7+k)))*eOut3(sat(age/0.22));
        vec2 sp=d.xy+vec2(cos(a),sin(a))*rr;
        float sz=d.w*(0.25+0.6*hash11(float(i*5+k)));
        col=mix(col,cInkC,smoothstep(sz,sz*0.55,length(p-sp)+fbm2((p-sp)*80.,2)*0.003));
      }
    }
    // the dry-brush stroke in the accent, under the mark
    vec2 bq=p-vec2(0.,-0.66-(uTitleOn>0.5?0.18:0.0));
    float bw=uAspectLogo*0.46;
    float along=(bq.x/bw)*0.5+0.5;
    float band=smoothstep(0.075,0.045,abs(bq.y+0.02*sin(bq.x*3.)+fbm2(vec2(bq.x*6.,0.),3)*0.02));
    float streak=smoothstep(0.25,0.65,fbm2(vec2(bq.x*2.,bq.y*90.),3)*0.5+0.5+0.25*(1.-abs(along-0.5)*2.));
    float painted=smoothstep(uBrush*1.05,uBrush*1.05-0.04,along)*step(0.,along)*step(along,1.0);
    float taper=smoothstep(0.0,0.08,along)*smoothstep(1.0,0.86,along);
    col=mix(col,cAccent*(0.85+0.15*fib),band*streak*painted*taper*0.92);
    // the channel name, in ink
    vec4 ti=titleAt(p);
    col=mix(col,cInkC,ti.a*sat(uTitleK));
    col*=uPaperK;
    o=vec4(col,1.);
  }`;

  const V = {
    dur: TL.end,
    shutter: 0.5,
    samples(t) { return Math.max(1, Math.round((t < TL.spread0 + 0.4 ? 5 : 2) * (window.SCENE.quality || 1))); },
    init(api) {
      this.api = api; this.c = K.brand(api); this.lay = K.layout(api, { maxH: 0.34 });
      const M = api.M, B = api.S.brand || {};
      // paper from the brand's light colour, ink from its ground
      const ink = K.lin(B.ink || "#f2ece0"), gr = K.lin(B.ground || "#121212");
      const lum = (c) => 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
      this.c.cPaper = lum(ink) > 0.35 ? ink.map(v => Math.min(1, v * 0.95 + 0.02)) : [0.85, 0.82, 0.76];
      this.c.cInkC = lum(gr) < 0.08 ? gr.map(v => v * 0.9 + 0.004) : [0.012, 0.012, 0.016];
      // drops spread along the mark, left to right, big enough that their blots overlap and cover it
      const n = Math.max(3, Math.min(7, Math.round(M.aspect * 2)));
      const span = M.aspect * 0.9, gap = span / n;
      const Rf = Math.max(0.55, 0.78 * gap);
      const d = new Float32Array(ND * 4);
      for (let k = 0; k < ND; k++) {
        if (k < n) {
          const r = (x) => { const v = Math.sin((k + 1) * 91.7 + x) * 43758.5453; return v - Math.floor(v); };
          d[k * 4] = -span / 2 + gap * (k + 0.5) + (r(1) - 0.5) * gap * 0.3;
          d[k * 4 + 1] = (r(2) - 0.5) * 0.25;
          d[k * 4 + 2] = TL.drop0 + k * 0.075 + r(3) * 0.04;
          d[k * 4 + 3] = (Rf * (0.85 + 0.3 * r(4))) / 10;
        } else d[k * 4 + 2] = 99;
      }
      this.drops = { vec: 4, data: d };
      this.dropTimes = Array.from({ length: ND }, (_, i) => d[i * 4 + 2]).filter(x => x < 50);
      this.exit = (api.S.params || {}).exit || "fade";
      this.cues = [{ t: 0.0, kind: "bed", gain: -28, dur: TL.end }];
      this.dropTimes.forEach((tt, i) => this.cues.push({ t: tt, kind: "ink", gain: i === 0 ? -10 : -14 }));
      this.cues.push({ t: TL.spread0 + 0.1, kind: "wind", gain: -22, dur: 2.0 });
      this.cues.push({ t: TL.spread1, kind: "impact", gain: -9 });
      this.cues.push({ t: TL.brush0 + 0.05, kind: "paper", gain: -14 });
      this.cues.push({ t: TL.spread1 + 0.05, kind: "tail", gain: -24, dur: TL.end - TL.spread1 });
    },
    render(t, target) {
      const A = this.api, L = K.L;
      const U = K.uniforms(A, this.lay, Object.assign({ uT: t, uScale: 1.06 - 0.06 * K.eOut(L(0, TL.end, t)), uShake: [0, 0],
        uSpread: t < TL.spread0 + 0.6 ? 1.0 : 1.0 - K.eIO(L(TL.spread0 + 0.6, TL.spread1, t)), uBrush: K.eIO(L(TL.brush0, TL.brush1, t)), uDry: L(TL.spread1, TL.spread1 + 1.5, t),
        uTitleK: L(TL.title, TL.title + 0.8, t), uPaperK: 1.0, uDrops: this.drops }, this.c));
      A.pass("ink", FS, U, target);
    },
    post(t) {
      return { exposure: 0, bloom: 0.08, thresh: 1.2, vignette: 0.25, grain: 0.03, ca: 0.1, sat: 1.0,
        fade: Math.max(1 - t / 0.3, this.exit === "fade" ? K.L(TL.hold, TL.end, t) : 0) };
    },
  };
  window.VARIANTS = window.VARIANTS || {};
  window.VARIANTS.ink = V;
})();
