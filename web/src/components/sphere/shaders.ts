/** GLSL for the particle field, the agent nodes and their spokes. Premultiplied additive output; the page shows through. */

/** 3-D simplex noise, after Ian McEwan / Ashima Arts (MIT). */
const NOISE = /* glsl */ `
vec3 mod289(vec3 x){return x-floor(x*(1.0/289.0))*289.0;}
vec4 mod289(vec4 x){return x-floor(x*(1.0/289.0))*289.0;}
vec4 permute(vec4 x){return mod289(((x*34.0)+1.0)*x);}
vec4 taylorInvSqrt(vec4 r){return 1.79284291400159-0.85373472095314*r;}
float snoise(vec3 v){
  const vec2 C=vec2(1.0/6.0,1.0/3.0);
  const vec4 D=vec4(0.0,0.5,1.0,2.0);
  vec3 i=floor(v+dot(v,C.yyy));
  vec3 x0=v-i+dot(i,C.xxx);
  vec3 g=step(x0.yzx,x0.xyz);
  vec3 l=1.0-g;
  vec3 i1=min(g.xyz,l.zxy);
  vec3 i2=max(g.xyz,l.zxy);
  vec3 x1=x0-i1+C.xxx;
  vec3 x2=x0-i2+C.yyy;
  vec3 x3=x0-D.yyy;
  i=mod289(i);
  vec4 p=permute(permute(permute(i.z+vec4(0.0,i1.z,i2.z,1.0))+i.y+vec4(0.0,i1.y,i2.y,1.0))+i.x+vec4(0.0,i1.x,i2.x,1.0));
  float n_=0.142857142857;
  vec3 ns=n_*D.wyz-D.xzx;
  vec4 j=p-49.0*floor(p*ns.z*ns.z);
  vec4 x_=floor(j*ns.z);
  vec4 y_=floor(j-7.0*x_);
  vec4 x=x_*ns.x+ns.yyyy;
  vec4 y=y_*ns.x+ns.yyyy;
  vec4 h=1.0-abs(x)-abs(y);
  vec4 b0=vec4(x.xy,y.xy);
  vec4 b1=vec4(x.zw,y.zw);
  vec4 s0=floor(b0)*2.0+1.0;
  vec4 s1=floor(b1)*2.0+1.0;
  vec4 sh=-step(h,vec4(0.0));
  vec4 a0=b0.xzyw+s0.xzyw*sh.xxyy;
  vec4 a1=b1.xzyw+s1.xzyw*sh.zzww;
  vec3 p0=vec3(a0.xy,h.x);
  vec3 p1=vec3(a0.zw,h.y);
  vec3 p2=vec3(a1.xy,h.z);
  vec3 p3=vec3(a1.zw,h.w);
  vec4 norm=taylorInvSqrt(vec4(dot(p0,p0),dot(p1,p1),dot(p2,p2),dot(p3,p3)));
  p0*=norm.x;p1*=norm.y;p2*=norm.z;p3*=norm.w;
  vec4 m=max(0.6-vec4(dot(x0,x0),dot(x1,x1),dot(x2,x2),dot(x3,x3)),0.0);
  m=m*m;
  return 42.0*dot(m*m,vec4(dot(p0,x0),dot(p1,x1),dot(p2,x2),dot(p3,x3)));
}
`;

export const FIELD_VERT = /* glsl */ `
${NOISE}
uniform float uNoiseT;     // accumulated organic-noise time
uniform float uFlow;       // accumulated inflow phase
uniform float uRipplePhase;// accumulated travelling-wave phase
uniform float uPx;         // base point size, device px
uniform float uCamDist;
uniform float uCompress;
uniform float uInflow;
uniform float uStructure;
uniform float uNoiseAmp;
uniform float uJitter;
uniform float uEnergy;
uniform float uWave;
uniform float uAudio;
uniform float uLevel;
uniform float uBreath;
uniform float uRippleGain;
uniform float uDeform;
uniform float uGlow;
uniform float uBright;
uniform float uSat;
uniform float uAlpha;
uniform vec3 uTint;
uniform float uBands[8];
uniform vec4 uPulse[4];     // xyz: origin direction (object space), w: age in seconds (<0 = off)
uniform vec3 uPulseCol[4];
uniform float uPulseAmp[4];

attribute vec4 aSeed;       // x flow offset, y size, z twinkle phase, w radius factor

varying vec3 vCol;
varying float vA;

const float PI = 3.14159265359;

void main(){
  vec3 dir = normalize(position);
  float theta = acos(clamp(dir.y, -1.0, 1.0));
  float phi = atan(dir.z, dir.x);

  // temporary structure: particles gather onto latitude rings
  float K = 11.0;
  float snapped = floor(theta * K / PI + 0.5) * PI / K;
  theta = mix(theta, snapped, uStructure * (0.55 + 0.45 * aSeed.x));
  dir = vec3(sin(theta) * cos(phi), cos(theta), sin(theta) * sin(phi));

  float r = aSeed.w;

  // inflow: each particle cycles from the skin toward the core
  float ph = fract(aSeed.x + uFlow);
  r = mix(r, r * (1.22 - 0.82 * ph), uInflow);
  float flowFade = mix(1.0, smoothstep(0.0, 0.14, ph) * (1.0 - smoothstep(0.8, 1.0, ph)), uInflow);

  // slow organic breathing of the surface
  float n = snoise(dir * 1.25 + vec3(0.0, uNoiseT * 0.6, uNoiseT * 0.3) + aSeed.w * 1.7);
  r *= 1.0 + uNoiseAmp * n;
  float cloud = snoise(dir * 2.3 + vec3(uNoiseT * 0.9, 0.0, -uNoiseT * 0.5) + 11.0);

  // audio: amplitude expands, ripples travel from the top pole, bands deform by latitude
  float b = (dir.y * 0.5 + 0.5) * 7.0;
  int i0 = int(floor(b));
  int i1 = int(min(float(i0) + 1.0, 7.0));
  float bv = mix(uBands[i0], uBands[i1], fract(b)) * (0.8 + 0.2 * sin(phi * 3.0 + uRipplePhase * 0.4));
  float ripple = sin(theta * 7.0 - uRipplePhase);
  r *= 1.0 + uAudio * (uBreath * uLevel * 0.15 + uDeform * bv * 0.12 + uRippleGain * (0.01 + uLevel * 0.05) * ripple);
  // ambient wave (investigating)
  r *= 1.0 + uWave * 0.03 * ripple;

  // events: waves leaving an agent node
  float pulseW = 0.0;
  vec3 pulseC = vec3(0.0);
  for (int k = 0; k < 4; k++) {
    vec4 pu = uPulse[k];
    if (pu.w >= 0.0) {
      float ang = acos(clamp(dot(dir, pu.xyz), -1.0, 1.0));
      float d = ang - pu.w * 1.35;
      float w = exp(-d * d * 8.0) * exp(-pu.w * 0.85) * uPulseAmp[k];
      r += w * 0.05;
      pulseW += w;
      pulseC += uPulseCol[k] * w;
    }
  }

  r *= uCompress * (1.0 + uGlow * 0.025);

  vec3 p = dir * r;

  // turbulence (investigating / deploying)
  if (uEnergy > 0.001) {
    vec3 q = dir * 2.1 + aSeed.w * 3.0 + vec3(uNoiseT * 1.6);
    p += vec3(snoise(q), snoise(q + 17.3), snoise(q + 31.7)) * uEnergy * 0.075;
  }
  // per-particle drift
  p += vec3(sin(uNoiseT * 3.1 + aSeed.z * 6.2831), cos(uNoiseT * 2.3 + aSeed.x * 6.2831), sin(uNoiseT * 2.7 + aSeed.y * 6.2831)) * uJitter;

  vec4 mv = modelViewMatrix * vec4(p, 1.0);
  gl_Position = projectionMatrix * mv;

  float depth = clamp((-mv.z - (uCamDist - 1.2)) / 2.4, 0.0, 1.0); // 0 near, 1 far
  float facing = (modelViewMatrix * vec4(dir, 0.0)).z;               // +1 toward the viewer
  float rim = pow(1.0 - abs(facing), 2.0);
  float twinkle = 0.78 + 0.22 * sin(uNoiseT * 5.0 + aSeed.z * 40.0);
  float skin = smoothstep(0.55, 1.02, aSeed.w);

  vec3 deep = uTint * 0.72;
  vec3 hi = mix(uTint, vec3(1.0), 0.28);
  vec3 col = mix(deep, hi, clamp(0.1 + 0.34 * skin + 0.5 * rim * skin + 0.22 * twinkle * aSeed.y + uGlow * 0.3, 0.0, 1.0));
  float gray = dot(col, vec3(0.299, 0.587, 0.114));
  col = mix(vec3(gray), col, uSat);
  col = mix(col, normalize(pulseC + 0.0001) * 1.1, clamp(pulseW, 0.0, 1.0) * 0.7);

  float shade = mix(1.0, 0.16, depth) * (0.32 + 0.68 * smoothstep(-0.75, 0.5, facing));
  float a = shade * uBright * uAlpha * (0.5 + 0.5 * twinkle) * (0.35 + 0.65 * skin) * flowFade * (0.5 + 0.75 * smoothstep(-0.6, 0.7, cloud)) * (1.0 + 1.1 * rim * skin);
  a *= 1.0 + uAudio * uLevel * 0.55 + min(pulseW, 1.2) * 1.0 + uGlow * 0.6;

  float size = uPx * (0.5 + 1.1 * aSeed.y * aSeed.y * aSeed.y) * (uCamDist / -mv.z) * (1.0 + min(pulseW, 1.0) * 0.6 + uGlow * 0.25);
  gl_PointSize = size;
  vCol = col;
  vA = a;
}
`;

export const FIELD_FRAG = /* glsl */ `
precision highp float;
varying vec3 vCol;
varying float vA;
void main(){
  vec2 c = gl_PointCoord - 0.5;
  float d = length(c) * 2.0;
  if (d > 1.0) discard;
  float f = 1.0 - d;
  float a = f * f * vA;
  gl_FragColor = vec4(vCol * a, a);
}
`;

export const NODE_VERT = /* glsl */ `
uniform float uPx;
uniform float uCamDist;
uniform float uLevel[8];
attribute vec3 aColor;
attribute float aIdx;
varying vec3 vCol;
varying float vA;
void main(){
  float level = pow(uLevel[int(aIdx + 0.5)], 0.6);
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  gl_Position = projectionMatrix * mv;
  gl_PointSize = uPx * (6.0 + 9.0 * level) * (uCamDist / -mv.z);
  float depth = clamp((-mv.z - (uCamDist - 1.4)) / 2.8, 0.0, 1.0);
  vCol = aColor;
  vA = level * mix(1.0, 0.45, depth);
}
`;

export const NODE_FRAG = /* glsl */ `
precision highp float;
varying vec3 vCol;
varying float vA;
void main(){
  vec2 c = gl_PointCoord - 0.5;
  float d = length(c) * 2.0;
  if (d > 1.0) discard;
  float halo = exp(-d * d * 4.0);
  float core = smoothstep(0.34, 0.0, d);
  vec3 col = mix(vCol, vec3(1.0), core * 0.65);
  float a = (halo * 0.55 + core) * vA;
  gl_FragColor = vec4(col * a, a);
}
`;

export const SPOKE_VERT = /* glsl */ `
uniform float uSpokeT;
uniform float uLevel[8];
uniform float uWork[8];
attribute vec3 aSurf;
attribute vec3 aColor;
attribute float aT;
attribute float aIdx;
varying vec3 vCol;
varying float vA;
void main(){
  int idx = int(aIdx + 0.5);
  float level = pow(uLevel[idx], 0.6);
  float work = uWork[idx];
  vec3 p = mix(aSurf, position, aT);
  gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
  float pt = fract(uSpokeT * 0.5 + aIdx * 0.31);
  float packet = exp(-pow((aT - pt) * 7.0, 2.0));
  vCol = aColor;
  vA = level * (0.22 + 0.7 * work * packet) * (0.5 + 0.5 * aT);
}
`;

export const SPOKE_FRAG = /* glsl */ `
precision highp float;
varying vec3 vCol;
varying float vA;
void main(){
  gl_FragColor = vec4(vCol * vA, vA);
}
`;

/** One big soft sprite behind the field: the glow that gives the sphere body and depth. */
export const CORE_VERT = /* glsl */ `
uniform float uSize;
void main(){
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  gl_PointSize = uSize;
}
`;

export const CORE_FRAG = /* glsl */ `
precision highp float;
uniform vec3 uTint;
uniform float uIntensity;
void main(){
  vec2 c = gl_PointCoord - 0.5;
  float d = length(c) * 2.0;
  if (d > 1.0) discard;
  float a = exp(-d * d * 3.2) * (1.0 - d) * uIntensity;
  gl_FragColor = vec4(uTint * a, a);
}
`;
