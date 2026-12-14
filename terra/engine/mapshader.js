// TERRA map shaders (GLSL ES 3.00 via three.js ShaderMaterial, WebGL2).
// Conventions: world X east, Y north, 0..1000 (Web Mercator square); texture v = 0 at the pack's NORTH edge
// (images are uploaded as decoded, top row first, flipY off). Colours are display (sRGB) values end to end.

export const DECODE_FRAG = /* glsl */`
precision highp float;
uniform sampler2D tRelief;
uniform vec2 uSize;          // texels
uniform vec4 uBounds;        // x0,y0,x1,y1 world units
uniform float uScale, uOffset, uWrapX;       // uWrapX = 1 for the whole-world pack (x wraps at the antimeridian)
out vec4 fragOut;
const float EARTH_C = 40075016.686;
float E(ivec2 p, bool clampLand){
  if (uWrapX > 0.) p.x = (p.x + int(uSize.x)) % int(uSize.x);
  p = clamp(p, ivec2(0), ivec2(uSize) - 1);
  vec4 c = texelFetch(tRelief, p, 0);
  float e = (floor(c.r * 255. + .5) * 256. + floor(c.g * 255. + .5)) * uScale + uOffset;
  return clampLand ? max(e, 0.) : e;
}
void main(){
  ivec2 p = ivec2(gl_FragCoord.xy);
  vec4 c0 = texelFetch(tRelief, p, 0);
  bool land = c0.a > 0.5;
  float e = E(p, false);
  float Y = uBounds.w - (float(p.y) + .5) / uSize.y * (uBounds.w - uBounds.y);
  float secLat = cosh((Y / 1000. - .5) * 6.283185307);          // Mercator: 1/cos(lat) = cosh(psi)
  float dxm = (uBounds.z - uBounds.x) / uSize.x * (EARTH_C / 1000.) / secLat;   // metres per texel (x and y: conformal)
  float ex = (E(p + ivec2(1, 0), land) - E(p - ivec2(1, 0), land)) / (2. * dxm);
  float ey = (E(p - ivec2(0, 1), land) - E(p + ivec2(0, 1), land)) / (2. * dxm);  // row-1 = north
  float ec = land ? max(e, 0.) : e;
  float s = 0.;
  for (int i = 0; i < 8; i++) {
    float a = float(i) * .785398;
    s += E(p + ivec2(round(vec2(cos(a), sin(a)) * 2.5)), land);
  }
  float curv = ec - s / 8.;                                       // + on ridges, - in valleys (m)
  fragOut = land ? vec4(e, ex, ey, curv) : vec4(e, 0., 0., 0.);      // water: flat (no sea-floor slopes in the land shading)
}`;

export const QUAD_VERT = /* glsl */`
out vec2 vUv;
void main(){ vUv = uv; gl_Position = vec4(position.xy * 2., 0., 1.); }`;

// ---- shared pack sampling ----
const PACKS = /* glsl */`
uniform sampler2D tWTerrain, tWRelief, tWColor, tWIds;
uniform sampler2D tSTerrain, tSRelief, tSColor, tSIds;
uniform sampler2D tDTerrain, tDRelief, tDColor, tDIds;   // optional high-res DETAIL pack (3D close-ups)
uniform vec4 uWBounds, uSBounds, uDBounds;     // x0,y0,x1,y1
uniform vec2 uWSize, uSSize, uDSize;           // texel sizes (ids)
uniform float uWCoastKm, uSCoastKm, uDCoastKm;
uniform float uStageOn, uDetailOn;             // 0..1 presence of the stage / detail packs
uniform float uFeather;               // stage edge feather (fraction of the stage size)
const float EARTH_C = 40075016.686;
uniform vec2 uWTex, uSTex, uDTex;      // terrain texture sizes (texels)
// cubic B-spline filtering with 4 bilinear taps (GPU Gems 2, ch. 20): no bilinear 'pyramids' on magnified DEMs
vec4 bsW(float v){ vec4 n = vec4(1., 2., 3., 4.) - v; vec4 s = n * n * n; float x = s.x, y = s.y - 4. * s.x, z = s.z - 4. * s.y + 6. * s.x;
  return vec4(x, y, z, 6. - x - y - z) / 6.; }
vec4 bicubicLod(sampler2D t, vec2 uv, vec2 size, float lod){
  vec2 sz = max(size * exp2(-floor(lod)), vec2(1.));
  vec2 p = uv * sz - .5; vec2 f = fract(p); p -= f;
  vec4 xc = bsW(f.x), yc = bsW(f.y);
  vec4 c = p.xxyy + vec2(-.5, 1.5).xyxy;
  vec4 s = vec4(xc.xz + xc.yw, yc.xz + yc.yw);
  vec4 o = (c + vec4(xc.yw, yc.yw) / s) / sz.xxyy;
  vec4 a = textureLod(t, o.xz, lod), b = textureLod(t, o.yz, lod), cc = textureLod(t, o.xw, lod), d = textureLod(t, o.yw, lod);
  float sx = s.x / (s.x + s.y), sy = s.z / (s.z + s.w);
  return mix(mix(d, cc, sx), mix(b, a, sx), sy);
}
vec4 bicubicGrad(sampler2D t, vec2 uv, vec2 size, vec2 gx, vec2 gy){
  vec2 p = uv * size - .5; vec2 f = fract(p); p -= f;
  vec4 xc = bsW(f.x), yc = bsW(f.y);
  vec4 c = p.xxyy + vec2(-.5, 1.5).xyxy;
  vec4 s = vec4(xc.xz + xc.yw, yc.xz + yc.yw);
  vec4 o = (c + vec4(xc.yw, yc.yw) / s) / size.xxyy;
  vec4 a = textureGrad(t, o.xz, gx, gy), b = textureGrad(t, o.yz, gx, gy), cc = textureGrad(t, o.xw, gx, gy), d = textureGrad(t, o.yw, gx, gy);
  float sx = s.x / (s.x + s.y), sy = s.z / (s.z + s.w);
  return mix(mix(d, cc, sx), mix(b, a, sx), sy);
}
vec2 packUv(vec2 W, vec4 b){ return vec2((W.x - b.x) / (b.z - b.x), (b.w - W.y) / (b.w - b.y)); }
vec2 wrapW(vec2 W){ return vec2(W.x - 1000. * floor(W.x / 1000.), W.y); }
float edgeWeight(vec2 uv, float on){
  if (on <= 0.) return 0.;
  vec2 d = min(uv, 1. - uv);
  return on * smoothstep(0., uFeather, min(d.x, d.y));
}
float stageWeight(vec2 uvS){ return edgeWeight(uvS, uStageOn); }
`;

export const MAP_VERT = /* glsl */`
precision highp float;
${PACKS}
uniform float uExag, uLodW, uLodS, uLodD, uDrop, uDispLod;
uniform vec4 uDropBox;     // world-mesh vertices inside this box sink under the stage mesh
out vec2 vW;
out vec3 vPos;
void main(){
  vec4 wp = modelMatrix * vec4(position, 1.);
  vec2 W = wp.xy;
  vec2 Ww = wrapW(W);
  float z = 0.;
  if (uExag > 0.) {
    vec2 uvW = packUv(Ww, uWBounds);
    // uDispLod: the displaced GEOMETRY uses a smoother DEM than the shading (ref 5.4: broad, tall massifs)
    float e = bicubicLod(tWTerrain, uvW, uWTex, uLodW + uDispLod).x;
    vec2 uvS = packUv(W, uSBounds);
    float ws = stageWeight(uvS);
    if (ws > 0.) {
      e = mix(e, bicubicLod(tSTerrain, uvS, uSTex, uLodS + uDispLod).x, ws);
    }
    vec2 uvD = packUv(W, uDBounds);
    float wd = edgeWeight(uvD, uDetailOn);
    if (wd > 0.) {
      e = mix(e, bicubicLod(tDTerrain, uvD, uDTex, uLodD + uDispLod).x, wd);
    }
    float h = max(e, 0.);                                   // sea surface flat at 0; lakes keep their DEM surface height
    z = h * uExag * (1000. / EARTH_C) * cosh((clamp(W.y, 0., 1000.) / 1000. - .5) * 6.283185307);
  }
  if (uDrop > 0. && W.x > uDropBox.x && W.x < uDropBox.z && W.y > uDropBox.y && W.y < uDropBox.w) z -= uDrop;
  wp.z += z;
  vW = W; vPos = wp.xyz;
  gl_Position = projectionMatrix * viewMatrix * wp;
}`;

export const MAP_FRAG = /* glsl */`
precision highp float;
precision highp int;
${PACKS}
uniform sampler2D tWAux, tSAux;   // R lake mask, G rivers, B land borders (AA); the detail pack borrows the stage's
// LUT 1024 x 28 (NEAREST): rows 0-7 world region table, 8-15 stage, 16-23 detail; 24-27 colour ramps
// (24 colour land by elev, 25 sepia land, 26 colour ocean by sqrt depth, 27 sepia ocean). <= 15 samplers in total.
uniform sampler2D tLUT;
uniform float uExag, uShadeZ, uShadeZBathy, uExagShade, uShadeRefKm, uShadeZoomK;
uniform float uLightAz, uSunAlt, uShadowMin, uHighlight, uSShadowMin, uSHighlight, uCurvK, uCurvScale;
uniform vec3 uShadowTint, uSShadowTint, uShadow3D, uSShadow3D; uniform float uShadow3DAmt, uSShadowMin3DK;
uniform float uLandMaxM, uOceanMaxM, uBathyShade, uBathyBlur, uBathyNoise, uLandSat, uLandBright;
uniform vec3 uBand; uniform float uBandKm, uBandPx, uBandAlpha;
uniform vec3 uSurf; uniform float uSurfKm, uSurfAlpha;
uniform vec3 uSHalo, uSHalo2; uniform float uSHaloKm, uSHaloPx, uSHaloAlpha, uSRim;
uniform vec3 uLake, uSLake, uRiver, uSRiver; uniform float uRiverAlpha, uRiverMaxKmPx;
uniform float uSGrain, uSStain, uSSat;
uniform vec3 uBorder, uSBorder; uniform float uBorderAlpha, uSBorderAlpha, uBorderPx, uBorderShadow;
uniform float uFillOn, uGlowOn, uGlowPx, uFillShade, uTintOn, uDarkOn;
uniform float uSkin, uSkinIn;      // 0 colour .. 1 sepia (outside / inside the wipe circle)
uniform float uSkinGrey;           // 0..1 global desaturated-grey midpoint of a colour->sepia switch (STYLE_BIBLE 2d)
uniform vec4 uWipe;                // cx, cy (logical px, y down), radius px, soft px
uniform vec4 uWipeRing;            // rgb, width px
uniform float uWipeRingAlpha, uPxScale, uViewH;
uniform vec3 uHaze, uSHaze; uniform float uHazeAmt, uHazeStart, uHazeDensity;
// fix-mapdepth 3D: two-scale shading (broad massifs + a share of the fine erosion), heightfield CAST shadows, borders fade
uniform float uRelief3DCoarseKm, uFine3D, uCast3D, uCast3DSoft, uCastStepKm, uBorder3D, uCastDark, uCastTanK;
float gOcc;
uniform float uDebug;
// mapdepth: per-region REVEAL slots (row 6 of the region table: r = slot+1, g = glow px/128) - radial flood from
// 1-2 seeds (mode 1) or a tile wave (mode 2); see map.js setReveal(). Zone mask = one side of a polyline (#135).
uniform float uRevOn, uHideOn, uZoneOn;
uniform vec4 uRevA[4], uRevB[4], uRevC[4], uRevD[4], uRevE[4], uRevU[4];
uniform vec3 uRevRim[4], uRevLine[4];
uniform vec4 uZone; uniform vec3 uZoneGrade; uniform vec2 uZonePts[24];
uniform float uReliefBlur, uLitGain, uSLitGain, uHaloKm, uHaloPow, uHaloShape, uBandW, uSBandAlpha, uLandSatWorld, uLandSatK0, uLandSatK1, uNoiseAmt, uSNoiseAmt, uRiverGain, uRiverPx, uLakeRim, uBandLift, uSurfW, uSLandSatWorld;
uniform vec3 uLandWorldTint, uSLandWorldTint, uBandCol;
uniform float uSWarm;
uniform float uSat3D;   // 3D 'satellite' grade: land saturation in 3D (ref 5.5 s: mid-ground #7E6B60, lit rock #B98A6A)   // 0..1 'warm parchment' sepia variant (ref 14-31 s, the 1700 ledger section): water sat x1.6 then x(.93,.85,.82), land sat x1.2 then x(1.04,1,.95)     // 1 = class map for look tuning: R land mask (lakes = water), G elev/7000 (land) | depth/8000 (sea), B coast km/400
in vec2 vW; in vec3 vPos;
out vec4 fragOut;

float hash12(vec2 p){ vec3 p3 = fract(vec3(p.xyx) * .1031); p3 += dot(p3, p3.yzx + 33.33); return fract((p3.x + p3.y) * p3.z); }
float vnoise(vec2 p){ vec2 i = floor(p), f = fract(p); vec2 u = f * f * (3. - 2. * f);
  return mix(mix(hash12(i), hash12(i + vec2(1, 0)), u.x), mix(hash12(i + vec2(0, 1)), hash12(i + vec2(1, 1)), u.x), u.y); }
float fbm(vec2 p){ float s = 0., a = .5; for (int i = 0; i < 4; i++) { s += a * vnoise(p); p *= 2.03; a *= .5; } return s; }
float fbm2(vec2 p){ return .667 * vnoise(p) + .333 * vnoise(p * 2.03); }
vec3 ramp(float row, float u){
  float x = clamp(u, 0., 1.) * 1023.; int i = int(floor(x)); int r = 24 + int(row);
  return mix(texelFetch(tLUT, ivec2(i, r), 0).rgb, texelFetch(tLUT, ivec2(min(i + 1, 1023), r), 0).rgb, fract(x));
}
float luma(vec3 c){ return dot(c, vec3(.299, .587, .114)); }
vec3 setLum(vec3 c, float l){ return clamp(c + (l - luma(c)), 0., 1.); }

// multi-directional hillshade: key light + two fill directions (+-45 deg az), unit vectors from JS; flat ground = 1
uniform vec3 uL0, uL1, uL2;
uniform float uSlopeGamma;   // < 1 lifts gentle slopes (the reference shades 200-500 m hills strongly) without blowing out cliffs
float hillshade(vec2 slope, float zf){
  vec2 g = zf * slope; float gm = length(g);
  g *= gm > 1e-6 ? pow(gm, uSlopeGamma) / gm : 0.;
  vec3 n = normalize(vec3(-g, 1.));
  return (.6 * max(dot(n, uL0), 0.) + .22 * max(dot(n, uL1), 0.) + .18 * max(dot(n, uL2), 0.)) / uL0.z;
}
// shadow side: base x (shadowMin..1) warmed by a tint; lit side: the tint brightens (x (1 + lit)) — saturated
// 'plasticine' highlights (maplook: lit faces #D9B26A on #BB9453) — and only the strongest lit faces go towards white
uniform vec3 uLitTint3D; float gK3n;   // 3D: lit rock faces go orange (ref 5.5 s #B98A6A) while shade/flats stay grey-brown
vec3 shade(vec3 base, float s, float smin, float lit, float hi, vec3 tint){
  float m = mix(smin, 1., clamp(s, 0., 1.));
  vec3 c = base * m * mix(vec3(1.), tint, 1. - m);
  float k = clamp((s - 1.) / (1. / uL0.z - 1.), 0., 1.);
  c *= 1. + lit * k * mix(vec3(1.), uLitTint3D, gK3n);
  return c + (1. - clamp(c, 0., 1.)) * hi * k * k;
}
// map-anchored value noise whose blobs stay ~px screen pixels at any zoom (two octaves cross-faded by log2 scale)
float zoomNoise(vec2 W, float wpp, float px, float seed){
  float L = log2(max(wpp * px, 1e-6)); float f = fract(L), c0 = exp2(floor(L));
  return mix(fbm2(W / c0 + seed), fbm2(W / (2. * c0) + seed + 17.), f);
}
// pillowy relief: B-spline DEM sample at a mip ~uReliefBlur octaves above the screen footprint (never sharper than the DEM)
uniform float uReliefBlurNear, uReliefNearKm0, uReliefNearKm1, uReliefBlurKm;
float gBlur;   // octaves of extra blur for this pixel (set in main from the map scale)
uniform float uRelief3DKm, uShadowMin3D, uShadeKnee, uShadeZoomK2, uHaloAlpha, uIce;   // 3D: shade from a DEM no finer than this (km) — the reference's 3D terrain is broad and smooth
float gKmPx;
vec4 terrainSm(sampler2D t, vec2 uv, vec2 size, float tp){
  float lod = max(log2(max(tp, 1e-6)) + gBlur, 0.);
  if (gK3n > 0.) lod = max(lod, log2(max(uRelief3DKm * gK3n * tp / max(gKmPx, 1e-5), 1.)));
  return bicubicLod(t, uv, size, lod);
}
// same at a feature size of km (3D broad-massif shading)
vec4 terrainKm(sampler2D t, vec2 uv, vec2 size, float tp, float km){
  float lod = max(log2(max(tp, 1e-6)) + gBlur, 0.);
  lod = max(lod, log2(max(km * tp / max(gKmPx, 1e-5), 1.)));
  return bicubicLod(t, uv, size, lod);
}
// elevation (m, land >= 0) at world point W smoothed to ~km features, world -> stage -> detail like the displacement
float elevKm(vec2 W, float km){
  float kmU = 40.075016686 / cosh((clamp(W.y, 0., 1000.) / 1000. - .5) * 6.283185307);   // km per world unit
  vec2 uvW = packUv(wrapW(W), uWBounds);
  float e = textureLod(tWTerrain, uvW, max(log2(km / ((uWBounds.z - uWBounds.x) / uWTex.x * kmU)), 0.)).x;
  vec2 uvS = packUv(W, uSBounds); float ws = stageWeight(uvS);
  if (ws > 0.) e = mix(e, textureLod(tSTerrain, uvS, max(log2(km / ((uSBounds.z - uSBounds.x) / uSTex.x * kmU)), 0.)).x, ws);
  vec2 uvD = packUv(W, uDBounds); float wd = edgeWeight(uvD, uDetailOn);
  if (wd > 0.) e = mix(e, textureLod(tDTerrain, uvD, max(log2(km / ((uDBounds.z - uDBounds.x) / uDTex.x * kmU)), 0.)).x, wd);
  return max(e, 0.);
}
// heightfield shadow toward the key light (3D only): 12 steps growing x1.45 from uCastStepKm, soft penumbra; the
// displayed relief is elev * uExag (the displacement), the light rises at uSunAlt
float castShadow(vec2 W){
  vec2 L2 = uL0.xy; float lh = length(L2); if (lh < 1e-4) return 0.;
  vec2 dir = L2 / lh; float tanA = uL0.z / lh * uCastTanK;    // uCastTanK < 1: a lower sun for the cast shadows (ref 5.5 long valley shadows)
  float kmU = 40.075016686 / cosh((clamp(W.y, 0., 1000.) / 1000. - .5) * 6.283185307);
  // e0 and every sample at the same smoothing scale per step (no pits/speckles from mixed scales), near steps ignored
  float st = max(uCastStepKm, 3. * gKmPx), occ = 0.;            // screen-aware: no fur of tiny shadows in wide frames
  for (int i = 0; i < 11; i++) {
    float km = max(max(st * .4, 1.), 1.5 * gKmPx);           // never finer than the displaced geometry (~1 km): no pits
    float e = elevKm(W + dir * (st / kmU), km), e0 = elevKm(W, km);
    occ = max(occ, smoothstep(0., uCast3DSoft * st + .1, (e - e0) * uExag * .001 - st * tanA));
    st *= 1.45;
  }
  return occ;
}

// ---- region table: 1024 columns (1..255 = shot regions from ids.R, 256+c = country c from ids.GB) x 8 rows:
// 0 fill rgba, 1 glow rgba, 2 outline rgba, 3 params (r = outline px / 16), 4 tint rgba (colour blend), 5 darken
// (r = desaturate, g = darken, b = exempt from the global land desaturation). A region entry wins over its country.
ivec2 idsAt(sampler2D t, ivec2 p, ivec2 mx){
  p.x = (p.x + mx.x + 1) % (mx.x + 1);                        // wrap x (world pack at the antimeridian; stage edges are feathered out)
  vec3 v = texelFetch(t, clamp(p, ivec2(0), mx), 0).rgb * 255. + .5;
  return ivec2(int(v.r), int(v.g) * 256 + int(v.b));
}
vec4 rowOf(int slot, ivec2 id, int row){
  int y = slot * 8 + row;
  vec4 a = id.x > 0 ? texelFetch(tLUT, ivec2(id.x, y), 0) : vec4(0.);
  if (a.a > 0. || id.y <= 0) return a;
  return texelFetch(tLUT, ivec2(min(256 + id.y, 1023), y), 0);
}
struct FillOut { vec4 fill; vec4 tint; vec4 dark; vec4 outline; float olPx; float border; float bside; float dpx; float glow; vec3 glowCol; vec4 par; vec4 ext; float hide; };
FillOut fills(sampler2D tIds, int tab, vec2 uv, vec2 size, vec2 pt){
  FillOut o; o.fill = vec4(0.); o.tint = vec4(0.); o.dark = vec4(0.); o.outline = vec4(0.); o.olPx = 0.;
  o.border = 0.; o.bside = 0.; o.dpx = 1e3; o.glow = 0.; o.glowCol = vec3(1.); o.par = vec4(0.); o.ext = vec4(0.); o.hide = 0.;
  // sample the ids on a grid no finer than one screen pixel (power-of-two steps) so borders stay continuous
  float st = exp2(ceil(log2(max(1., max(pt.x, pt.y)))));
  vec2 tc = uv * size / st - .5;
  vec2 i0 = floor(tc); vec2 f = fract(tc);
  ivec2 mx = ivec2(size) - 1;
  ivec2 A = idsAt(tIds, ivec2((i0 + .5) * st), mx), B = idsAt(tIds, ivec2((i0 + vec2(1.5, .5)) * st), mx);
  ivec2 C = idsAt(tIds, ivec2((i0 + vec2(.5, 1.5)) * st), mx), D = idsAt(tIds, ivec2((i0 + 1.5) * st), mx);
  vec4 w = vec4((1. - f.x) * (1. - f.y), f.x * (1. - f.y), (1. - f.x) * f.y, f.x * f.y);
  ivec2 cid0 = f.x < .5 ? (f.y < .5 ? A : C) : (f.y < .5 ? B : D);
  o.par = rowOf(tab, cid0, 3);
  if (uRevOn > 0.) o.ext = rowOf(tab, cid0, 6);
  if (uHideOn > 0.) o.hide = min(min(rowOf(tab, A, 3).g, rowOf(tab, B, 3).g), min(rowOf(tab, C, 3).g, rowOf(tab, D, 3).g));
  if (uFillOn > 0.) {
    vec4 a = rowOf(tab, A, 0), b = rowOf(tab, B, 0), c = rowOf(tab, C, 0), d = rowOf(tab, D, 0);
    o.fill = vec4(a.rgb * a.a, a.a) * w.x + vec4(b.rgb * b.a, b.a) * w.y + vec4(c.rgb * c.a, c.a) * w.z + vec4(d.rgb * d.a, d.a) * w.w;
    vec4 oa = rowOf(tab, A, 2), ob = rowOf(tab, B, 2), oc = rowOf(tab, C, 2), od = rowOf(tab, D, 2);
    ivec2 oid = oa.a >= max(ob.a, max(oc.a, od.a)) ? A : ob.a >= max(oc.a, od.a) ? B : oc.a >= od.a ? C : D;
    o.outline = rowOf(tab, oid, 2); o.olPx = rowOf(tab, oid, 3).r * 16.;
  }
  if (uTintOn > 0.) {
    vec4 a = rowOf(tab, A, 4), b = rowOf(tab, B, 4), c = rowOf(tab, C, 4), d = rowOf(tab, D, 4);
    o.tint = vec4(a.rgb * a.a, a.a) * w.x + vec4(b.rgb * b.a, b.a) * w.y + vec4(c.rgb * c.a, c.a) * w.z + vec4(d.rgb * d.a, d.a) * w.w;
  }
  if (uDarkOn > 0.) o.dark = rowOf(tab, A, 5) * w.x + rowOf(tab, B, 5) * w.y + rowOf(tab, C, 5) * w.z + rowOf(tab, D, 5) * w.w;
  // country borders: nearest country id + bilinear indicator (0.5 on the boundary), analytic gradient -> px distance
  int ca = A.y, cb = B.y, cc = C.y, cd = D.y;
  int ctr = f.x < .5 ? (f.y < .5 ? ca : cc) : (f.y < .5 ? cb : cd);
  vec4 ind = vec4(ca == ctr, cb == ctr, cc == ctr, cd == ctr);
  float I = dot(ind, w);
  float gx = (1. - f.y) * (ind.y - ind.x) + f.y * (ind.w - ind.z);
  float gy = (1. - f.x) * (ind.z - ind.x) + f.x * (ind.w - ind.y);
  vec2 fpp = pt / st;
  float dpx = (I - .5) / max(abs(gx) * fpp.x + abs(gy) * fpp.y, 1e-4);
  int other = ca != ctr ? ca : cb != ctr ? cb : cc != ctr ? cc : cd != ctr ? cd : ctr;
  // a HIDDEN country border (setBorderHide: KOR|PRK inside the 1945 N38 region) must not feed the outline distance
  // either, else the region's white outline redraws it (fix-mapdepth: DMZ hairline inside the 1945 North)
  bool coastE = ctr == 0 || other == 0;
  if (other != ctr && (coastE || o.hide < .5)) { o.dpx = abs(dpx); if (!coastE) { o.border = 1.; o.bside = ctr > other ? 1. : -1.; } }
  // region (R) edges also count for outlines - but only where the two sides really differ: the overlap classes of one
  // region (data.py, 10-12) carry the same outline entry, so Eagle Ford inside a filled Texas draws no line
  vec4 qa = rowOf(tab, A, 2), qb = rowOf(tab, B, 2), qc = rowOf(tab, C, 2), qd = rowOf(tab, D, 2);
  vec4 qctr = f.x < .5 ? (f.y < .5 ? qa : qc) : (f.y < .5 ? qb : qd);
  bvec4 rsame = bvec4(all(equal(qa, qctr)), all(equal(qb, qctr)), all(equal(qc, qctr)), all(equal(qd, qctr)));
  if (!all(rsame)) {
    vec4 ri = vec4(rsame);
    float Ir = dot(ri, w);
    float gxr = (1. - f.y) * (ri.y - ri.x) + f.y * (ri.w - ri.z), gyr = (1. - f.x) * (ri.z - ri.x) + f.x * (ri.w - ri.y);
    o.dpx = min(o.dpx, abs((Ir - .5) / max(abs(gxr) * fpp.x + abs(gyr) * fpp.y, 1e-4)));
  }
  if (uGlowOn > 0.) {
    vec2 px = pt / size * uGlowPx * uPxScale;            // radius in logical (1080p) px
    float acc = 0.; vec3 gc = vec3(0.); float gw = 0.;
    for (int k = 0; k < 12; k++) {
      float ang = float(k) * .5235988;
      for (int r = 1; r <= 3; r++) {
        vec2 q = uv + vec2(cos(ang), sin(ang)) * px * float(r) / 3.;
        vec4 g = rowOf(tab, idsAt(tIds, ivec2(q * size), mx), 1);
        acc += g.a; gc += g.rgb * g.a; gw += g.a;
      }
    }
    float frac = acc / 36.;
    ivec2 cid = f.x < .5 ? (f.y < .5 ? A : C) : (f.y < .5 ? B : D);
    vec4 g0 = rowOf(tab, cid, 1);
    // outside: soft bloom falling off over the radius (full at the edge); inside: a band along the edge
    o.glow = max(pow(clamp(frac * 2., 0., 1.), 1.2) * (1. - g0.a), g0.a * clamp((1. - frac) * 2., 0., 1.));
    o.glowCol = gw > 0. ? gc / gw : g0.rgb;
  }
  return o;
}

// terrain sample: cubic B-spline when magnified, one tap when minified (explicit gradients: safe in branches)
vec4 terrainAt(sampler2D t, vec2 uv, vec2 size, vec2 gx, vec2 gy){
  vec2 tp = (abs(gx) + abs(gy)) * size;
  return max(tp.x, tp.y) < 1. ? bicubicGrad(t, uv, size, gx, gy) : textureGrad(t, uv, gx, gy);
}

// reveal field of slot k at world point p: x = coverage (0..1), y = front/rim amount, z = grid-line amount
vec3 revealAt(int k, vec2 p, float wpp){
  vec4 A = uRevA[k], B = uRevB[k], C = uRevC[k], D = uRevD[k], E = uRevE[k];
  if (B.z < 1.5) {                                           // radial flood from 1-2 seeds (radius in world units)
    float d = length(p - A.xy); if (B.w > 1.5) d = min(d, length(p - A.zw));
    float dpx = (B.x - d) / max(wpp, 1e-7);                   // px inside the front
    float m = smoothstep(-1., 1., dpx);
    float rim = exp(-pow(max(dpx, 0.) / max(B.y, 1.), 1.6)) * m * D.z;
    return vec3(m, rim, 0.);
  }
  // tile wave: square cells (C.x world units, rotated C.y) switch on by distance from the seeds / speed + jitter
  vec2 q = p - A.xy; float cs = cos(C.y), sn = sin(C.y);
  vec2 r = vec2(cs * q.x + sn * q.y, -sn * q.x + cs * q.y) / C.x;
  vec2 cell = floor(r), fc = r - cell;
  vec2 cc = (cell + .5) * C.x, ccW = A.xy + vec2(cs * cc.x - sn * cc.y, sn * cc.x + cs * cc.y);
  float d = length(ccW - A.xy); if (B.w > 1.5) d = min(d, length(ccW - A.zw));
  float h = hash12(cell + 17.31), h2 = hash12(cell * 1.73 + 5.17);
  float age = D.x - (d / max(C.z, 1e-6) + C.w * h);
  float on = step(0., age) * step(D.w, h2);
  vec2 e = min(fc, 1. - fc) * C.x / max(wpp, 1e-7);
  float ePx = min(e.x, e.y);
  float inCell = smoothstep(B.y * .5 - .5, B.y * .5 + .5, ePx);
  float grow = smoothstep(0., .06, age);                       // 2-frame pop of each cell
  float m = on * inCell * grow;
  float front = on * (1. - smoothstep(D.y, D.y + .12, age)) * inCell;
  float line = (1. - smoothstep(E.y * .5 - .5, E.y * .5 + .5, ePx)) * E.x;
  return vec3(m, front, line);
}
float zoneSd(vec2 p, float wpp){                             // signed px distance to the zone polyline (+ = inside side)
  int n = int(uZone.x + .5); float best = 1e9, sgn = 1.;
  for (int i = 0; i < 23; i++) {
    if (i >= n - 1) break;
    vec2 a = uZonePts[i], b = uZonePts[i + 1], ab = b - a;
    float t = clamp(dot(p - a, ab) / max(dot(ab, ab), 1e-12), 0., 1.);
    float d = length(p - (a + ab * t));
    if (d < best) { best = d; sgn = sign(ab.x * (p.y - a.y) - ab.y * (p.x - a.x)); }
  }
  return best * sgn * uZone.y / max(wpp, 1e-7);
}

void main(){
  vec2 uvWu = packUv(vW, uWBounds);                       // unwrapped (for derivatives)
  vec2 gxW = dFdx(uvWu), gyW = dFdy(uvWu);
  vec2 uvW = packUv(wrapW(vW), uWBounds);
  vec2 uvS = packUv(vW, uSBounds), gxS = dFdx(uvS), gyS = dFdy(uvS);
  vec2 uvD = packUv(vW, uDBounds), gxD = dFdx(uvD), gyD = dFdy(uvD);
  float ws = stageWeight(uvS), wd = edgeWeight(uvD, uDetailOn);
  float aW = (1. - ws) * (1. - wd), aS = ws * (1. - wd), aD = wd;      // world -> stage -> detail
  // texels per screen pixel of each pack, world units / km per screen pixel (Mercator scale)
  float tpW = max(length(gxW * uWTex), length(gyW * uWTex)), tpS = max(length(gxS * uSTex), length(gyS * uSTex));
  float tpD = max(length(gxD * uDTex), length(gyD * uDTex));
  vec2 dW = fwidth(vW);
  float wpp = max(dW.x, dW.y);
  float kmPx = wpp * (EARTH_C / 1e6) / cosh((clamp(vW.y, 0., 1000.) / 1000. - .5) * 6.283185307);
  // coast halo scale (km): measured e-fold ~28 px at 1.1 km/px, ~15 px at 3.2, ~6 px at 15 km/px  => uHaloKm * kmPx^uHaloPow
  float haloKm = uHaloKm * pow(max(kmPx, 1e-3), uHaloPow);
  float covPx = 4. * haloKm / max(kmPx, 1e-4);         // land-coverage window: tiny islands get a small glint, not a disc
  // relief softness: pillowy at regional/world zoom (~3 px), crisp ridges at close zoom (ref t=200 vs t=10)
  // = a ~10 km 'source relief' (ref: crisp at world zoom 15 km/px, pillowy at 3 km/px) that switches to the
  // pack's own crisp detail at close zoom (ref t=200, 1.1 km/px)
  gBlur = mix(uReliefBlurNear, log2(max(uReliefBlurKm / max(kmPx, 1e-4), 1.)), smoothstep(uReliefNearKm0, uReliefNearKm1, kmPx));
  gKmPx = kmPx; gK3n = clamp(uExag / 3., 0., 1.);
  vec4 T = vec4(0.); float Ra = 0., coastKm = 0., cov = 0.; vec3 LC = vec3(0.), AX = vec3(0.);
  if (aW > 0.) {
    T += aW * terrainSm(tWTerrain, uvW, uWTex, tpW);
    vec4 R = textureGrad(tWRelief, uvW, gxW, gyW); Ra += aW * R.a; coastKm += aW * R.b * uWCoastKm;
    cov += aW * textureLod(tWRelief, uvW, log2(max(tpW * covPx, 1.))).a;
    LC += aW * textureGrad(tWColor, uvW, gxW, gyW).rgb; AX += aW * textureGrad(tWAux, uvW, gxW, gyW).rgb;
  }
  if (aS > 0.) {
    T += aS * terrainSm(tSTerrain, uvS, uSTex, tpS);
    vec4 R = textureGrad(tSRelief, uvS, gxS, gyS); Ra += aS * R.a; coastKm += aS * R.b * uSCoastKm;
    cov += aS * textureLod(tSRelief, uvS, log2(max(tpS * covPx, 1.))).a;
    LC += aS * textureGrad(tSColor, uvS, gxS, gyS).rgb; AX += aS * textureGrad(tSAux, uvS, gxS, gyS).rgb;
  }
  if (aD > 0.) {
    T += aD * terrainSm(tDTerrain, uvD, uDTex, tpD);
    vec4 R = textureGrad(tDRelief, uvD, gxD, gyD); Ra += aD * R.a; coastKm += aD * R.b * uDCoastKm;
    cov += aD * textureLod(tDRelief, uvD, log2(max(tpD * covPx, 1.))).a;
    LC += aD * textureGrad(tDColor, uvD, gxD, gyD).rgb; AX += aD * textureGrad(tSAux, uvS, gxS, gyS).rgb;
  }
  // ids / fills / borders from the dominant pack only
  FillOut F;
  if (aD >= .5) F = fills(tDIds, 2, uvD, uDSize, (abs(gxD) + abs(gyD)) * uDSize);
  else if (aS >= max(aW, aD)) F = fills(tSIds, 1, uvS, uSSize, (abs(gxS) + abs(gyS)) * uSSize);
  else F = fills(tWIds, 0, uvW, uWSize, (abs(gxW) + abs(gyW)) * uWSize);

  float elev = T.x; vec2 slope = T.yz; float curv = T.w;
  if (gK3n > .01 && uFine3D < 1.) {                            // 3D: broad massifs carry the light, fine erosion x uFine3D
    vec4 Tc = vec4(0.);
    if (aW > 0.) Tc += aW * terrainKm(tWTerrain, uvW, uWTex, tpW, uRelief3DCoarseKm);
    if (aS > 0.) Tc += aS * terrainKm(tSTerrain, uvS, uSTex, tpS, uRelief3DCoarseKm);
    if (aD > 0.) Tc += aD * terrainKm(tDTerrain, uvD, uDTex, tpD, uRelief3DCoarseKm);
    slope = mix(slope, mix(Tc.yz, T.yz, uFine3D), gK3n);
    curv = mix(curv, Tc.w, gK3n);
  }
  float fwA = max(fwidth(Ra), 1e-3);
  float mask = smoothstep(.5 - fwA, .5 + fwA, Ra);            // crisp, anti-aliased coastline at any zoom
  float lake = smoothstep(.35, .65, AX.r) * (1. - mask);
  // ocean colour from a blurrier mip (soft, watercolour shelf edges) — water pixels only
  float deepE = 0.;
  if (mask < 1.) {
    float bb = uBathyBlur;
    if (aW > 0.) deepE += aW * textureGrad(tWTerrain, uvW, gxW * bb, gyW * bb).x;
    if (aS > 0.) deepE += aS * textureGrad(tSTerrain, uvS, gxS * bb, gyS * bb).x;
    if (aD > 0.) deepE += aD * textureGrad(tDTerrain, uvD, gxD * bb, gyD * bb).x;
  }
  // ---- relief (shared): zoom-aware z-factor so low hills still read at continent zoom ----
  // z-factor follows the map scale both ways (continent: strong; close-up: gentle, the DEM is already magnified);
  // in 3D the geometry carries the relief, so shading never needs more than the physical exaggeration
  float zf2 = max(uShadeZ * pow(clamp(kmPx, 1e-4, uShadeKnee) / uShadeRefKm, uShadeZoomK) * pow(max(kmPx / uShadeKnee, 1.), uShadeZoomK2), 1.5);
  float zf = mix(zf2, max(uExag * uExagShade, 1.5), smoothstep(0., 1., uExag));
  float s = hillshade(slope, zf) * (1. + uCurvK * clamp(curv / uCurvScale, -1., 1.));
  gOcc = (uCast3D > 0. && gK3n > .01 && Ra > .02) ? castShadow(vW) * uCast3D * gK3n : 0.;
  s = mix(s, min(s, .22), gOcc);
  float u = max(elev, 0.) / uLandMaxM;
  float nzB = mask < 1. ? zoomNoise(vW, wpp, 90., 3.) - .5 : 0.;       // bathymetry edge noise, ~90 px blobs
  float depth = max(-deepE, 0.) * (1. + uBathyNoise * nzB);
  float nzO = zoomNoise(vW, wpp, 260., 11.) - .5;                         // ocean swirls, 150-400 px, +-3 %
  float k3 = clamp(uExag / 3., 0., 1.) * uShadow3DAmt;          // 3D: blue-grey valleys
  gK3n = clamp(uExag / 3., 0., 1.);
  // coast components (sea side): waterline band (constant px) + halo (shelf/fog, scale haloKm), both damped
  // around tiny islands by the land coverage around them
  float dpx = coastKm / max(kmPx, 1e-4);
  float isl = smoothstep(.015, .2, cov);
  float halo = exp(-pow(coastKm / haloKm, uHaloShape)) * isl;
  float band = (1. - smoothstep(uBandW * .45, uBandW, dpx)) * mix(.15, 1., isl);
  float surfN = smoothstep(.2, .7, zoomNoise(vW, wpp, 70., 7.));
  float surf = exp(-pow((coastKm / haloKm - 2.1) / uSurfW, 2.)) * surfN * isl;
  // world-zoom land grade (map scale, equatorial km/px): unfilled land at world zoom is olive in every colour frame
  // (#707646 / #8c8855 at 15 km/px vs #6c9348 / #819448 at 3-5 km/px): sat x uLandSatWorld, then x uLandWorldTint
  float wz = smoothstep(uLandSatK0, uLandSatK1, wpp * EARTH_C / 1e6);

  // ice sheets (Greenland, Antarctica, Ellesmere): NE2 albedo is blue-white (#e6edf5, #f2f5fa), deserts warm (#ecdcc6)
  float ice = smoothstep(.86, .93, LC.b) * smoothstep(-.005, .03, LC.b - LC.r) * uIce;
  // ---- COLOUR skin ----
  vec3 colC = vec3(0.), colS = vec3(0.);
  if (min(uSkin, uSkinIn) < 1.) {
  vec3 baseC = ramp(0., u);
  float sat = mix(uLandSat, 1., F.dark.b) * mix(1., uLandSatWorld, wz) * mix(1., uSat3D, gK3n);
  baseC = mix(vec3(luma(baseC)), baseC, sat) * mix(uLandBright, 1., F.dark.b) * mix(vec3(1.), uLandWorldTint, wz);
  baseC = mix(baseC, ramp(0., 1.), ice);
  vec3 landC = shade(baseC, s, mix(uShadowMin, uShadowMin3D, gK3n), uLitGain, uHighlight, mix(uShadowTint, uShadow3D, k3));
  vec3 ocC = ramp(2., sqrt(depth / uOceanMaxM)) * (1. + uNoiseAmt * nzO);
  ocC = mix(ocC, uBand, halo * uHaloAlpha);
  ocC = mix(ocC, uSurf, surf * uSurfAlpha);
  ocC = mix(ocC, mix(uBandCol, vec3(1.), uBandLift), band * uBandAlpha * .8);   // waterline: a touch cyan (ref #a7d7e3)
  ocC = mix(ocC, uLake, lake);
  colC = mix(ocC, landC, mask);
  float rv = clamp(AX.g * max(tpW * aW + tpS * aS + tpD * aD, 1.) * uRiverPx, 0., 1.) * uRiverGain;
  colC = mix(colC, uRiver, rv * uRiverAlpha * mask * smoothstep(uRiverMaxKmPx, uRiverMaxKmPx * .5, kmPx));
  }
  // ---- SEPIA skin ----
  if (max(uSkin, uSkinIn) > 0. || uSkinGrey > 0.) {
  vec3 baseS = mix(ramp(1., u), ramp(1., 1.), ice);
  baseS = mix(vec3(luma(baseS)), baseS, mix(uLandSat, 1., F.dark.b) * mix(1., uSLandSatWorld, wz)) * mix(uLandBright, 1., F.dark.b) * mix(vec3(1.), uSLandWorldTint, wz);
  vec3 landS = shade(baseS, s, mix(uSShadowMin, uShadowMin3D * uSShadowMin3DK, gK3n), uSLitGain, uSHighlight, mix(uSShadowTint, uSShadow3D, k3));   // sepia 3D: warm chocolate shade
  vec3 ocS = ramp(3., sqrt(depth / uOceanMaxM)) * (1. + uSNoiseAmt * nzO);
  ocS = mix(ocS, mix(uSHalo2, uSHalo, smoothstep(.5, 1., halo)), halo * uSHaloAlpha);   // cream, brightest at the waterline
  ocS = mix(ocS, uSHalo, surf * uSurfAlpha * 1.2);
  ocS = mix(ocS, uSHalo, band * uSBandAlpha);
  ocS = mix(ocS, uSLake, lake);
  colS = mix(ocS, landS, mask);
  colS = mix(colS, colS * .78, uSRim * mask * (1. - smoothstep(.0, 1.6, dpx)));   // thin darker rim inside the coast
  float rvS = clamp(AX.g * max(tpW * aW + tpS * aS + tpD * aD, 1.) * uRiverPx, 0., 1.) * uRiverGain;
  colS = mix(colS, uSRiver, rvS * uRiverAlpha * .7 * mask * smoothstep(uRiverMaxKmPx, uRiverMaxKmPx * .5, kmPx));
  float stain = zoomNoise(vW, wpp, 300., 5.) - .5;
  colS *= 1. + uSStain * stain + uSGrain * (hash12(floor(gl_FragCoord.xy)) - .5);
  colS = mix(vec3(luma(colS)), colS, uSSat);
  if (uSWarm > 0.) {
    float wl = mask;                                     // land 1, sea and lakes 0
    vec3 wc = mix(vec3(luma(colS)), colS, mix(1.6, 1.2, wl)) * mix(vec3(.93, .85, .82), vec3(1.04, 1., .95), wl);
    colS = mix(colS, wc, uSWarm);
  }
  }

  // ---- skin blend + radial wipe ----
  vec2 frag = vec2(gl_FragCoord.x, uViewH - gl_FragCoord.y) / uPxScale;
  float dw = length(frag - uWipe.xy);
  float inside = uWipe.z > 0. ? 1. - smoothstep(uWipe.z - uWipe.w, uWipe.z + uWipe.w, dw) : 0.;
  float skin = clamp(mix(uSkin, uSkinIn, inside), 0., 1.);
  if (uSkinGrey > 0.) colC = mix(colC, vec3(luma(mix(colC, colS, .5))) * vec3(.97, 1.01, 1.), uSkinGrey * mix(1., .55, mask));   // water greys most (ref 14.0: ocean #8a9ba7, land still green)
  vec3 col = mix(colC, colS, skin);

  // ---- region effects: darken (desaturate x multiply), tint (colour blend), fill (relief kept), outline, glow ----
  if (uDarkOn > 0.) { col = mix(col, vec3(luma(col)), F.dark.r); col *= 1. - F.dark.g; }
  if (uTintOn > 0. && F.tint.a > 1e-4) col = mix(col, setLum(F.tint.rgb / F.tint.a, luma(col)), clamp(F.tint.a, 0., 1.));
  vec3 rv = vec3(1., 0., 0.); int rk = -1;
  if (uRevOn > 0. && F.ext.a > 0. && F.ext.r > 0.) { rk = clamp(int(F.ext.r * 255. + .5) - 1, 0, 3); rv = revealAt(rk, vW, wpp); }
  if ((uFillOn > 0. && F.fill.a > 1e-4) || rk >= 0) {
    vec3 fc = F.fill.a > 1e-4 ? F.fill.rgb / F.fill.a : vec3(1.);
    float fa = clamp(F.fill.a, 0., 1.);
    if (rk >= 0) {                                           // reveal: under colour where not yet covered, white front
      vec4 U = uRevU[rk];
      fc = mix(mix(U.rgb, fc, rv.x), uRevRim[rk], clamp(rv.y, 0., 1.));
      fa = max(mix(U.a, fa, rv.x), clamp(rv.y, 0., 1.) * max(fa, .95 * rv.x));
    }
    float fl = uFillShade * (1. - F.par.b);                   // params.b = flat (no relief: fills before an extrusion)
    vec3 filled = mix(fc, shade(fc, s, mix(uShadowMin, uSShadowMin, skin), .15, mix(uHighlight, uSHighlight, skin) * .6, vec3(1.)), fl);
    col = mix(col, filled, fa);
    if (rk >= 0 && rv.z > 0.) col = mix(col, uRevLine[rk], clamp(rv.z, 0., 1.));
  }
  // country borders: width grows mildly with zoom (1 px world .. 3 px regional), faint dark line on one side
  // width by MAP scale (equatorial km/px), so Europe and the tropics match in one frame: 3 px @1.5, 2.5 @3.4, ~1.2 @15
  float fa = uFillOn > 0. ? clamp(F.fill.a, 0., 1.) : 0.;
  float bw = clamp(uBorderPx + .2 - .6 * log2(max(wpp * EARTH_C / 1e6, 1e-3) / 1.5), 1., uBorderPx) + .4 * fa;
  float line = F.border * (1. - smoothstep(bw * .5 - .5, bw * .5 + .5, F.dpx)) * (1. - F.hide) * (1. - (1. - uBorder3D) * gK3n);
  line *= mix(1., .85 / max(mix(uBorderAlpha, uSBorderAlpha, skin), .01), fa);      // white internal borders stay crisp inside fills
  float shadowL = F.border * step(0., F.bside) * (1. - smoothstep(.5, 1.2, abs(F.dpx - bw * .5 - .6))) * (1. - F.hide) * (1. - (1. - uBorder3D) * gK3n);
  col = mix(col, col * .7, shadowL * uBorderShadow);
  col = mix(col, mix(uBorder, uSBorder, skin), line * mix(uBorderAlpha, uSBorderAlpha, skin));
  if (F.outline.a > 0. && F.olPx > 0.) {
    float ol = 1. - smoothstep(F.olPx * .5 - .5, F.olPx * .5 + .5, F.dpx);
    col = mix(col, F.outline.rgb, ol * F.outline.a);
  }
  if (uGlowOn > 0.) col = mix(col, F.glowCol, clamp(F.glow, 0., 1.));
  if (uZoneOn > 0.) {                                        // #135: one side of a polyline goes dull (sat x, lum x)
    float zm = smoothstep(-uZone.z * .5, uZone.z * .5, zoneSd(vW, wpp)) * uZone.w * mix(uZoneGrade.z, 1., mask * (1. - lake));
    vec3 dull = mix(vec3(luma(col)), col, uZoneGrade.x) * uZoneGrade.y;
    col = mix(col, dull, zm);
  }
  if (uWipe.z > 0. && uWipeRingAlpha > 0.) {
    float rd = abs(dw - uWipe.z), hw = max(uWipeRing.w * .5, .5);
    float core = 1. - smoothstep(hw - .75, hw + .75, rd), glow = exp(-pow(max(rd - hw, 0.) / (hw * 1.6), 2.)) * .3;
    col = mix(col, uWipeRing.rgb, clamp(core + glow * (1. - core), 0., 1.) * uWipeRingAlpha);
  }
  col *= mix(1., uCastDark, gOcc * mask);                     // cast shadows go deeper than the slope shading floor
  // ---- aerial haze (3D) ----
  if (uHazeAmt > 0. && k3 > 0.) {                             // only in 3D (grows with the exaggeration)
    float dist = length(vPos - cameraPosition);
    float hf = 1. - exp(-max(dist - uHazeStart, 0.) * uHazeDensity);
    col = mix(col, mix(uHaze, uSHaze, skin), clamp(hf, 0., 1.) * uHazeAmt * clamp(uExag / 3., 0., 1.));
  }
  if (uDebug > 1.5) { fragOut = uDebug < 2.5 ? vec4(LC, 1.) : vec4(vec3(clamp(s * .5, 0., 1.)), 1.); return; }
  if (uDebug > .5) { float lm = mask * (1. - lake); fragOut = vec4(lm, lm > .5 ? clamp(elev / 7000., 0., 1.) : clamp(depth / 8000., 0., 1.), clamp(coastKm / 400., 0., 1.), 1.); return; }
  fragOut = vec4(clamp(col, 0., 1.), 1.);
}`;
