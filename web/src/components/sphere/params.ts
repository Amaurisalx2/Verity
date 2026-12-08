/**
 * Pure logic behind the particle sphere: which visual parameters each state asks for, how they are eased, how audio is
 * smoothed, how many particles to draw, and the words that describe the sphere to assistive technology.
 * Nothing in here touches WebGL, React or the clock, so all of it is unit-tested.
 */
import { AGENT_ORDER, AGENTS, type AgentKey, type AgentStatus, type SphereState } from "@/state/investigation";

// ---- state -> parameters -------------------------------------------------------------------------------------------

/** Every number the shader and the scene animate. All of them are eased, so a state change never jumps. */
export interface SphereParams {
  /** Radians per second of the slow turn of the whole sphere. */
  rotSpeed: number;
  /** Amplitude of the slow, organic surface displacement (fraction of the radius). */
  noiseAmp: number;
  /** Speed of that displacement field. */
  noiseSpeed: number;
  /** Per-particle drift (units). */
  jitter: number;
  /** Radius multiplier (compression). */
  compress: number;
  /** 0..1: particles stream inward along their radius. */
  inflow: number;
  /** Seconds-per-cycle speed of the inflow. */
  flowSpeed: number;
  /** 0..1: particles gather onto latitude rings (a temporary structure). */
  structure: number;
  /** 0..1: turbulent swirl of the particles. */
  energy: number;
  /** Amplitude of the ambient travelling wave (not audio). */
  wave: number;
  /** Seconds-per-radian speed of the ambient wave. */
  waveSpeed: number;
  /** 0..1: audio drives the surface (listening). */
  audio: number;
  /** Gain on amplitude-driven expansion. */
  breath: number;
  /** Gain on amplitude-driven ripples. */
  ripple: number;
  /** Gain on frequency-band deformation. */
  deform: number;
  /** 0..1: agent nodes and their spokes are shown. */
  nodes: number;
  brightness: number;
  /** 1 = full colour, 0 = grey. */
  saturation: number;
  /** Colour of the particle field, 0..1 per channel. */
  tintR: number;
  tintG: number;
  tintB: number;
}

export const PARAM_KEYS = [
  "rotSpeed", "noiseAmp", "noiseSpeed", "jitter", "compress", "inflow", "flowSpeed", "structure", "energy", "wave",
  "waveSpeed", "audio", "breath", "ripple", "deform", "nodes", "brightness", "saturation", "tintR", "tintG", "tintB",
] as const satisfies readonly (keyof SphereParams)[];

export type Rgb = [number, number, number];

export function hexToRgb(hex: string): Rgb {
  const h = hex.replace("#", "");
  const n = parseInt(h.length === 3 ? h.replace(/./g, (c) => c + c) : h, 16);
  return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
}

export const rgbToCss = ([r, g, b]: Rgb): string => `rgb(${Math.round(r * 255)}, ${Math.round(g * 255)}, ${Math.round(b * 255)})`;

/** Core colour of the field per state (cool blue-white; error is dimmed, desaturated and warm). */
export const STATE_TINT: Record<SphereState, string> = {
  idle: "#6aa9ff",
  listening: "#78c6ff",
  thinking: "#8ca4ff",
  deploying: "#6aa9ff",
  investigating: "#7fb6ff",
  complete: "#9fcbff",
  error: "#d99a68",
};

export const STATE_LABEL: Record<SphereState, string> = {
  idle: "Idle",
  listening: "Listening",
  thinking: "Thinking",
  deploying: "Deploying agents",
  investigating: "Investigating",
  complete: "Complete",
  error: "Error",
};

const BASE: Omit<SphereParams, "tintR" | "tintG" | "tintB"> = {
  rotSpeed: 0.1, noiseAmp: 0.026, noiseSpeed: 0.18, jitter: 0.01, compress: 1, inflow: 0, flowSpeed: 0.2, structure: 0,
  energy: 0, wave: 0, waveSpeed: 1.4, audio: 0, breath: 1, ripple: 1, deform: 1, nodes: 0, brightness: 0.9, saturation: 1,
};

function make(state: SphereState, over: Partial<SphereParams>): SphereParams {
  const [tintR, tintG, tintB] = hexToRgb(STATE_TINT[state]);
  return { ...BASE, tintR, tintG, tintB, ...over };
}

export const SPHERE_TARGETS: Record<SphereState, SphereParams> = {
  idle: make("idle", {}),
  listening: make("listening", { compress: 0.92, rotSpeed: 0.14, noiseAmp: 0.05, noiseSpeed: 0.3, jitter: 0.014, audio: 1, brightness: 1 }),
  thinking: make("thinking", {
    rotSpeed: 0.22, noiseAmp: 0.04, noiseSpeed: 0.12, jitter: 0.008, compress: 0.86, inflow: 0.9, flowSpeed: 0.2, structure: 0.55,
    energy: 0.1, brightness: 1,
  }),
  deploying: make("deploying", {
    rotSpeed: 0.07, noiseAmp: 0.06, noiseSpeed: 0.22, compress: 0.8, energy: 0.25, nodes: 1, brightness: 0.95,
  }),
  investigating: make("investigating", {
    rotSpeed: 0.16, noiseAmp: 0.1, noiseSpeed: 0.45, jitter: 0.02, compress: 0.8, energy: 0.8, wave: 0.9, waveSpeed: 1.6, nodes: 1,
    brightness: 1.05,
  }),
  complete: make("complete", { rotSpeed: 0.05, noiseAmp: 0.035, noiseSpeed: 0.1, jitter: 0.006, brightness: 1, saturation: 0.92 }),
  error: make("error", {
    rotSpeed: 0.03, noiseAmp: 0.03, noiseSpeed: 0.08, jitter: 0.004, compress: 0.97, brightness: 0.55, saturation: 0.75,
  }),
};

/** Reduced motion: nothing travels, nothing flows, the sphere barely turns; shape and colour still tell the state. */
function calmed(p: SphereParams): SphereParams {
  return {
    ...p,
    rotSpeed: Math.min(p.rotSpeed, 0.5) * 0.1,
    noiseSpeed: p.noiseSpeed * 0.15,
    jitter: 0,
    inflow: 0,
    energy: 0,
    wave: 0,
    ripple: 0,
    breath: p.breath * 0.3,
    deform: p.deform * 0.3,
  };
}

export function targetParams(state: SphereState, reducedMotion: boolean): SphereParams {
  const base = SPHERE_TARGETS[state];
  return reducedMotion ? calmed(base) : { ...base };
}

/** Time constant of the exponential ease: 95 % of a change is done after 3 * tau, i.e. about 0.6 s. */
export const TRANSITION_TAU_S = 0.2;
/** Reduced motion fades more slowly (about 2.4 s to 95 %). */
export const REDUCED_TAU_S = 0.8;

/** Move `current` toward `target` in place, frame-rate independently. Returns the largest remaining difference. */
export function stepParams(current: SphereParams, target: SphereParams, dtSeconds: number, tau: number): number {
  const k = 1 - Math.exp(-Math.max(0, dtSeconds) / tau);
  let maxDiff = 0;
  for (const key of PARAM_KEYS) {
    const d = target[key] - current[key];
    current[key] += d * k;
    maxDiff = Math.max(maxDiff, Math.abs(target[key] - current[key]));
  }
  return maxDiff;
}

// ---- audio ---------------------------------------------------------------------------------------------------------

export const NUM_BANDS = 8;

export interface AudioSmooth {
  level: number;
  bands: number[];
}

export const newAudioSmooth = (): AudioSmooth => ({ level: 0, bands: new Array(NUM_BANDS).fill(0) });

/** Pool or interpolate arbitrary-length bands (low to high, 0..1) into exactly `n` bands. Missing input is silence. */
export function resampleBands(bands: readonly number[] | undefined, n = NUM_BANDS): number[] {
  const out = new Array<number>(n).fill(0);
  if (!bands || bands.length === 0) return out;
  const len = bands.length;
  for (let i = 0; i < n; i++) {
    const a = (i / n) * len;
    const b = ((i + 1) / n) * len;
    if (len >= n) {
      let sum = 0;
      let w = 0;
      for (let j = Math.floor(a); j < Math.ceil(b); j++) {
        const overlap = Math.min(b, j + 1) - Math.max(a, j);
        if (overlap > 0) { sum += clamp01(bands[j]) * overlap; w += overlap; }
      }
      out[i] = w > 0 ? sum / w : 0;
    } else {
      const x = len === 1 ? 0 : (i / (n - 1)) * (len - 1);
      const lo = Math.floor(x);
      const hi = Math.min(len - 1, lo + 1);
      out[i] = clamp01(bands[lo]) * (1 - (x - lo)) + clamp01(bands[hi]) * (x - lo);
    }
  }
  return out;
}

export const clamp01 = (v: number): number => (Number.isFinite(v) ? Math.min(1, Math.max(0, v)) : 0);

const AUDIO_ATTACK_S = 0.04;
const AUDIO_RELEASE_S = 0.28;

/** Fast attack, slow release, so speech reads as movement and not as flicker. Mutates `s`. */
export function smoothAudio(s: AudioSmooth, level: number, bands: readonly number[] | undefined, dtSeconds: number): AudioSmooth {
  const dt = Math.max(0, dtSeconds);
  const follow = (current: number, target: number) => {
    const tau = target > current ? AUDIO_ATTACK_S : AUDIO_RELEASE_S;
    return current + (target - current) * (1 - Math.exp(-dt / tau));
  };
  s.level = follow(s.level, clamp01(level));
  const target = resampleBands(bands);
  for (let i = 0; i < NUM_BANDS; i++) s.bands[i] = follow(s.bands[i], target[i]);
  return s;
}

// ---- agents --------------------------------------------------------------------------------------------------------

/** Resting brightness of an agent node by status; `working` additionally pulses in the scene. */
export const AGENT_LEVEL: Record<AgentStatus, number> = {
  working: 1, needs_review: 0.85, completed: 0.75, failed: 0.65, waiting: 0.6, blocked: 0.5, queued: 0.45, idle: 0.3, not_applicable: 0.18,
};

export const STATUS_LABEL: Record<AgentStatus, string> = {
  idle: "idle", queued: "queued", working: "working", waiting: "waiting", completed: "completed", needs_review: "needs review",
  failed: "failed", blocked: "blocked", not_applicable: "not applicable",
};

export interface SphereAgent { key: AgentKey; status: AgentStatus }

export const NODE_RING_RADIUS = 1.25;
/** Radius of the sphere while the agents are deployed (it contracts to leave room for the ring). */
export const NETWORK_SPHERE_RADIUS = 0.8;

/**
 * Fixed place of an agent in the ring around the sphere (scene units; y up; the Lead Investigator at the top, the rest
 * clockwise, alternately a little in front of and behind the sphere's centre plane). A node never moves when other agents
 * come and go.
 */
export function nodePosition(key: AgentKey): Rgb {
  const total = AGENT_ORDER.length;
  const i = Math.max(0, AGENT_ORDER.indexOf(key));
  const ang = Math.PI / 2 - (i * 2 * Math.PI) / total;
  return [Math.cos(ang) * NODE_RING_RADIUS, Math.sin(ang) * NODE_RING_RADIUS * 0.96, i % 2 === 0 ? 0.3 : -0.3];
}

/** Nodes appear one after another after the sphere enters a network state, and leave together. */
export function nodePresenceTarget(active: boolean, secondsSinceEnter: number, index: number, stagger = 0.09): 0 | 1 {
  return active && secondsSinceEnter >= index * stagger ? 1 : 0;
}

export const isNetworkState = (state: SphereState): boolean => state === "deploying" || state === "investigating";

export type PulseKind = "start" | "finish" | "fail";
export interface AgentPulse { key: AgentKey; kind: PulseKind; amp: number }

const FINISHED: AgentStatus[] = ["completed", "needs_review"];
const FAILED: AgentStatus[] = ["failed", "blocked"];

/** A wave leaves an agent's node when its reported status actually changes. Unknown previous status gives no pulse. */
export function statusPulses(prev: Partial<Record<AgentKey, AgentStatus>>, next: readonly SphereAgent[]): AgentPulse[] {
  const out: AgentPulse[] = [];
  for (const { key, status } of next) {
    const before = prev[key];
    if (before === undefined || before === status) continue;
    if (status === "working") out.push({ key, kind: "start", amp: 1 });
    else if (FINISHED.includes(status)) out.push({ key, kind: "finish", amp: 0.8 });
    else if (FAILED.includes(status)) out.push({ key, kind: "fail", amp: 0.5 });
  }
  return out;
}

export const PULSE_SLOTS = 4;
export const PULSE_LIFE_S = 3.2;

/** Slot for a new pulse: a free one (age < 0 or expired), otherwise the oldest. `ages` is -1 for free. */
export function pulseSlot(ages: readonly number[]): number {
  let oldest = 0;
  for (let i = 0; i < ages.length; i++) {
    if (ages[i] < 0 || ages[i] > PULSE_LIFE_S) return i;
    if (ages[i] > ages[oldest]) oldest = i;
  }
  return oldest;
}

/** Envelope (0..~1) of the single glow pulse when the sphere reaches complete. `age` in seconds; negative = off. */
export function glowEnvelope(age: number): number {
  if (age < 0) return 0;
  const e = (1 - Math.exp(-age * 5)) * Math.exp(-age * 1.1) * 1.6;
  return age > 6 ? 0 : e;
}

export function countWorking(agents: readonly SphereAgent[]): number {
  return agents.filter((a) => a.status === "working").length;
}

// ---- words for assistive technology --------------------------------------------------------------------------------

export function describeSphere(state: SphereState, agents: readonly SphereAgent[] = []): string {
  const n = agents.length;
  switch (state) {
    case "idle": return "Verity is idle and ready.";
    case "listening": return "Verity is listening.";
    case "thinking": return "Verity is reading the request and planning the review.";
    case "deploying":
      return n > 0 ? `Verity is assigning work to ${n} specialist ${n === 1 ? "agent" : "agents"}.` : "Verity is assigning work to specialist agents.";
    case "investigating": {
      const working = countWorking(agents);
      const done = agents.filter((a) => FINISHED.includes(a.status)).length;
      return n > 0 ? `Verity is investigating: ${working} ${working === 1 ? "agent" : "agents"} working, ${done} finished.` : "Verity is investigating.";
    }
    case "complete": return "The investigation is complete.";
    case "error": return "The investigation stopped because of an error.";
  }
}

export const describeAgent = ({ key, status }: SphereAgent): string => `${AGENTS[key].name}: ${STATUS_LABEL[status]}`;

// ---- quality -------------------------------------------------------------------------------------------------------

/** Particle counts, best first. The scene draws the first `n` of one fixed buffer, so a step costs no allocation. */
export const PARTICLE_LEVELS = [14000, 9000, 5500, 3200] as const;
export const REDUCED_MOTION_LEVEL = 1;

export interface QualityConfig {
  /** Frames averaged per decision. */
  window: number;
  /** Frames ignored after every change (shader upload, layout). */
  warmup: number;
  /** Step down when the mean frame time exceeds this. */
  downMs: number;
  /** Count a window as good when the mean frame time is at or below this (about a full 60 Hz). */
  upMs: number;
  /** Consecutive good windows needed to step up. */
  upWindows: number;
  /** A level that made us step down this often is not tried again. */
  maxFailures: number;
  /** Longer frames are tab switches or hiccups, not load: ignored. */
  maxSampleMs: number;
}

export const QUALITY: QualityConfig = { window: 45, warmup: 12, downMs: 24, upMs: 17.9, upWindows: 3, maxFailures: 2, maxSampleMs: 200 };

export interface QualityState { level: number; goodWindows: number; failures: number[] }

export const newQuality = (level = 0): QualityState => ({ level, goodWindows: 0, failures: PARTICLE_LEVELS.map(() => 0) });

/** One decision per full window of frames. Pure: returns the next state. */
export function decideQuality(s: QualityState, meanMs: number, cfg: QualityConfig = QUALITY): QualityState {
  const last = PARTICLE_LEVELS.length - 1;
  if (meanMs > cfg.downMs) {
    const failures = s.failures.slice();
    failures[s.level] += 1;
    return { level: Math.min(last, s.level + 1), goodWindows: 0, failures };
  }
  if (meanMs <= cfg.upMs) {
    const good = s.goodWindows + 1;
    if (good >= cfg.upWindows && s.level > 0 && s.failures[s.level - 1] < cfg.maxFailures) {
      return { level: s.level - 1, goodWindows: 0, failures: s.failures };
    }
    return { ...s, goodWindows: Math.min(good, cfg.upWindows) };
  }
  return { ...s, goodWindows: 0 };
}

/** Rolling mean of recent frame times; `add` returns the mean once per full window (then starts over, with warm-up). */
export class FrameWindow {
  private sum = 0;
  private n = 0;
  private skip: number;
  constructor(private cfg: QualityConfig = QUALITY) {
    this.skip = cfg.warmup;
  }
  add(ms: number): number | null {
    if (!(ms > 0) || ms > this.cfg.maxSampleMs) return null;
    if (this.skip > 0) { this.skip--; return null; }
    this.sum += ms;
    this.n++;
    if (this.n < this.cfg.window) return null;
    const mean = this.sum / this.n;
    this.reset();
    return mean;
  }
  reset(): void {
    this.sum = 0;
    this.n = 0;
    this.skip = this.cfg.warmup;
  }
}

// ---- rendering policy ----------------------------------------------------------------------------------------------

export type FrameLoop = "always" | "demand" | "never";

/** Hidden tab or off-screen canvas: no frames at all. Reduced motion: frames only when something changes. */
export function frameloopFor(visible: boolean, reducedMotion: boolean): FrameLoop {
  if (!visible) return "never";
  return reducedMotion ? "demand" : "always";
}

/** Point size (device px) and alpha gain so the field reads the same at 300 px and at 700 px. */
export function pointMetrics(cssSize: number, dpr: number): { px: number; alpha: number } {
  const t = Math.min(1, Math.max(0, (cssSize - 240) / 560));
  return { px: (2.3 + 1.9 * t) * dpr, alpha: 2.1 - 0.6 * t };
}

// ---- particle data -------------------------------------------------------------------------------------------------

function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export interface ParticleData {
  /** Unit directions, 3 per particle. */
  dir: Float32Array;
  /** x flow offset, y size, z twinkle phase, w radius factor (0.5..1.02). */
  seed: Float32Array;
}

/**
 * Even on every prefix: a low-discrepancy (R2) sequence over the sphere with a little jitter, so drawing only the first
 * `n` particles at a lower quality level still gives a balanced sphere. Radii crowd toward a skin with a soft interior.
 */
export function buildParticleData(count: number, seed = 7): ParticleData {
  const rand = mulberry32(seed);
  const g = 1.32471795724474602596;
  const a1 = 1 / g;
  const a2 = 1 / (g * g);
  const o1 = rand();
  const o2 = rand();
  const dir = new Float32Array(count * 3);
  const sd = new Float32Array(count * 4);
  for (let i = 0; i < count; i++) {
    const u = (o1 + a1 * (i + 1)) % 1;
    const v = (o2 + a2 * (i + 1)) % 1;
    const z = 1 - 2 * u + (rand() - 0.5) * 0.004;
    const rr = Math.sqrt(Math.max(0, 1 - z * z));
    const phi = 2 * Math.PI * v + (rand() - 0.5) * 0.004;
    dir[i * 3] = rr * Math.cos(phi);
    dir[i * 3 + 1] = z;
    dir[i * 3 + 2] = rr * Math.sin(phi);
    sd[i * 4] = rand();
    sd[i * 4 + 1] = rand();
    sd[i * 4 + 2] = rand();
    sd[i * 4 + 3] = 1.02 - 0.52 * Math.pow(rand(), 3);
  }
  return { dir, seed: sd };
}
