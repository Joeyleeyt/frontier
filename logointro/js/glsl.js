// logointro/js/glsl.js — shared GLSL: hashes, noises, fbm, curl, easing, and the logo field lookups.
// Logo space: centred on the logo, y up, 1.0 = the logo's height. The field texture covers uFieldBox around it.
"use strict";
window.GLSL_COMMON = `
uniform vec2 uRes; uniform float uSeed; uniform vec2 uFieldBox; uniform float uAspectLogo;
uniform sampler2D uField, uField2, uLogo, uComps, uNoise;
#define PI 3.14159265359
#define TAU 6.28318530718
float hash11(float p){ p=fract(p*.1031+uSeed*0.0137); p*=p+33.33; p*=p+p; return fract(p); }
float hash12(vec2 p){ vec3 p3=fract(vec3(p.xyx)*.1031+uSeed*0.0119); p3+=dot(p3,p3.yzx+33.33); return fract((p3.x+p3.y)*p3.z); }
vec2 hash22(vec2 p){ vec3 p3=fract(vec3(p.xyx)*vec3(.1031,.1030,.0973)+uSeed*0.0131); p3+=dot(p3,p3.yzx+33.33); return fract((p3.xx+p3.yz)*p3.zy); }
vec3 hash32(vec2 p){ vec3 p3=fract(vec3(p.xyx)*vec3(.1031,.1030,.0973)+uSeed*0.0127); p3+=dot(p3,p3.yxz+33.33); return fract((p3.xxy+p3.yzz)*p3.zyx); }
float hash13(vec3 p3){ p3=fract(p3*.1031+uSeed*0.0113); p3+=dot(p3,p3.zyx+31.32); return fract((p3.x+p3.y)*p3.z); }
// value noise
float vnoise(vec2 p){ vec2 i=floor(p),f=fract(p); vec2 u=f*f*(3.-2.*f);
  return mix(mix(hash12(i),hash12(i+vec2(1,0)),u.x),mix(hash12(i+vec2(0,1)),hash12(i+vec2(1,1)),u.x),u.y); }
float vnoise3(vec3 p){ vec3 i=floor(p),f=fract(p); vec3 u=f*f*(3.-2.*f);
  float a=hash13(i),b=hash13(i+vec3(1,0,0)),c=hash13(i+vec3(0,1,0)),d=hash13(i+vec3(1,1,0));
  float e=hash13(i+vec3(0,0,1)),f1=hash13(i+vec3(1,0,1)),g=hash13(i+vec3(0,1,1)),h=hash13(i+vec3(1,1,1));
  return mix(mix(mix(a,b,u.x),mix(c,d,u.x),u.y),mix(mix(e,f1,u.x),mix(g,h,u.x),u.y),u.z); }
// gradient noise 2D (-1..1)
vec2 grad2(vec2 i){ float a=hash12(i)*TAU; return vec2(cos(a),sin(a)); }
float gnoise(vec2 p){ vec2 i=floor(p),f=fract(p); vec2 u=f*f*f*(f*(f*6.-15.)+10.);
  float a=dot(grad2(i),f),b=dot(grad2(i+vec2(1,0)),f-vec2(1,0)),c=dot(grad2(i+vec2(0,1)),f-vec2(0,1)),d=dot(grad2(i+vec2(1,1)),f-vec2(1,1));
  return 1.4*mix(mix(a,b,u.x),mix(c,d,u.x),u.y); }
// simplex 3D (Ashima, MIT)
vec3 mod289(vec3 x){return x-floor(x*(1./289.))*289.;} vec4 mod289(vec4 x){return x-floor(x*(1./289.))*289.;}
vec4 permute(vec4 x){return mod289(((x*34.)+1.)*x);} vec4 taylorInvSqrt(vec4 r){return 1.79284291400159-0.85373472095314*r;}
float snoise(vec3 v){ const vec2 C=vec2(1./6.,1./3.); const vec4 D=vec4(0.,.5,1.,2.);
  vec3 i=floor(v+dot(v,C.yyy)); vec3 x0=v-i+dot(i,C.xxx); vec3 g=step(x0.yzx,x0.xyz); vec3 l=1.-g;
  vec3 i1=min(g.xyz,l.zxy); vec3 i2=max(g.xyz,l.zxy); vec3 x1=x0-i1+C.xxx; vec3 x2=x0-i2+C.yyy; vec3 x3=x0-D.yyy;
  i=mod289(i+uSeed*0.37); vec4 p=permute(permute(permute(i.z+vec4(0.,i1.z,i2.z,1.))+i.y+vec4(0.,i1.y,i2.y,1.))+i.x+vec4(0.,i1.x,i2.x,1.));
  float n_=0.142857142857; vec3 ns=n_*D.wyz-D.xzx; vec4 j=p-49.*floor(p*ns.z*ns.z); vec4 x_=floor(j*ns.z); vec4 y_=floor(j-7.*x_);
  vec4 x=x_*ns.x+ns.yyyy; vec4 y=y_*ns.x+ns.yyyy; vec4 h=1.-abs(x)-abs(y); vec4 b0=vec4(x.xy,y.xy); vec4 b1=vec4(x.zw,y.zw);
  vec4 s0=floor(b0)*2.+1.; vec4 s1=floor(b1)*2.+1.; vec4 sh=-step(h,vec4(0.)); vec4 a0=b0.xzyw+s0.xzyw*sh.xxyy; vec4 a1=b1.xzyw+s1.xzyw*sh.zzww;
  vec3 p0=vec3(a0.xy,h.x); vec3 p1=vec3(a0.zw,h.y); vec3 p2=vec3(a1.xy,h.z); vec3 p3=vec3(a1.zw,h.w);
  vec4 norm=taylorInvSqrt(vec4(dot(p0,p0),dot(p1,p1),dot(p2,p2),dot(p3,p3))); p0*=norm.x; p1*=norm.y; p2*=norm.z; p3*=norm.w;
  vec4 m=max(.6-vec4(dot(x0,x0),dot(x1,x1),dot(x2,x2),dot(x3,x3)),0.); m=m*m;
  return 42.*dot(m*m,vec4(dot(p0,x0),dot(p1,x1),dot(p2,x2),dot(p3,x3))); }
float fbm2(vec2 p,int oct){ float s=0.,a=.5; for(int i=0;i<10;i++){ if(i>=oct) break; s+=a*gnoise(p); p=mat2(1.6,1.2,-1.2,1.6)*p+vec2(3.1,1.7); a*=.5; } return s; }
float fbm3(vec3 p,int oct){ float s=0.,a=.5; for(int i=0;i<10;i++){ if(i>=oct) break; s+=a*snoise(p); p=p*2.02+vec3(3.1,1.7,2.3); a*=.5; } return s; }
float ridge3(vec3 p,int oct){ float s=0.,a=.5; for(int i=0;i<10;i++){ if(i>=oct) break; s+=a*(1.-abs(snoise(p))); p=p*2.03+vec3(1.3,2.7,0.9); a*=.5; } return s; }
vec2 curl2(vec2 p,float z){ const float e=0.01; float n1=snoise(vec3(p+vec2(0,e),z)),n2=snoise(vec3(p-vec2(0,e),z)),n3=snoise(vec3(p+vec2(e,0),z)),n4=snoise(vec3(p-vec2(e,0),z));
  return vec2(n1-n2,-(n3-n4))/(2.*e); }
// easing
float sat(float x){ return clamp(x,0.,1.); }
float lin(float a,float b,float t){ return sat((t-a)/(b-a)); }
float eOut3(float x){ x=sat(x); return 1.-pow(1.-x,3.); }
float eOut5(float x){ x=sat(x); return 1.-pow(1.-x,5.); }
float eIn3(float x){ x=sat(x); return x*x*x; }
float eIO3(float x){ x=sat(x); return x<.5?4.*x*x*x:1.-pow(-2.*x+2.,3.)/2.; }
float eOutBack(float x,float k){ x=sat(x); float c3=k+1.; return 1.+c3*pow(x-1.,3.)+k*pow(x-1.,2.); }
float eOutExpo(float x){ x=sat(x); return x>=1.?1.:1.-pow(2.,-10.*x); }
float pulse(float c,float w,float x){ x=abs(x-c)/w; return x>1.?0.:1.-x*x*(3.-2.*x); }
mat2 rot(float a){ float c=cos(a),s=sin(a); return mat2(c,-s,s,c); }
float luma(vec3 c){ return dot(c,vec3(0.2126,0.7152,0.0722)); }
// ── logo field ──
vec2 fieldUV(vec2 p){ return vec2(p.x/uFieldBox.x+0.5, p.y/uFieldBox.y+0.5); }
vec2 logoUV(vec2 p){ return vec2(p.x/uAspectLogo+0.5, p.y+0.5); }
// signed distance to the logo ink (logo heights), extended outside the field box
float sdLogo(vec2 p){
  vec2 h=uFieldBox*0.5; vec2 q=clamp(p,-h+0.002,h-0.002);
  float d=texture(uField,fieldUV(q)).r;
  return d+length(p-q);
}
vec4 fieldAt(vec2 p){ vec2 h=uFieldBox*0.5; vec2 q=clamp(p,-h+0.002,h-0.002); return texture(uField,fieldUV(q)); }
vec4 field2At(vec2 p){ vec2 h=uFieldBox*0.5; vec2 q=clamp(p,-h+0.002,h-0.002); return texture(uField2,fieldUV(q)); }
// the logo's own colour (straight alpha), 0 outside
// texture() is called OUTSIDE any branch: implicit derivatives inside divergent control flow pick a tiny mip level
// at the logo's box edge (a 1-px semi-transparent rectangle around every logo)
float inBox(vec2 uv){ return step(0.,uv.x)*step(uv.x,1.)*step(0.,uv.y)*step(uv.y,1.); }
vec4 logoTex(vec2 p){ vec2 uv=logoUV(p); vec4 c=texture(uLogo,clamp(uv,0.,1.)); return c*inBox(uv); }
vec4 logoTexLod(vec2 p,float lod){ vec2 uv=logoUV(p); vec4 c=textureLod(uLogo,clamp(uv,0.,1.),lod); return c*inBox(uv); }
float compAt(vec2 p){ vec2 uv=logoUV(p); float c=floor(texture(uComps,clamp(uv,0.,1.)).r*255.+0.5); return c*inBox(uv); }
vec3 toLin(vec3 c){ return pow(c,vec3(2.2)); }
`;
