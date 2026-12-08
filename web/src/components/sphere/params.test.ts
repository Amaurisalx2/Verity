import { describe, expect, it } from "vitest";
import { AGENT_ORDER, type SphereState } from "@/state/investigation";
import {
  AGENT_LEVEL, FrameWindow, NETWORK_SPHERE_RADIUS, NUM_BANDS, PARAM_KEYS, PARTICLE_LEVELS, PULSE_LIFE_S, QUALITY, SPHERE_TARGETS, buildParticleData,
  decideQuality, describeSphere, frameloopFor, glowEnvelope, newAudioSmooth, newQuality, nodePosition, nodePresenceTarget,
  pointMetrics, pulseSlot, resampleBands, smoothAudio, statusPulses, stepParams, targetParams, TRANSITION_TAU_S,
} from "./params";

const STATES = Object.keys(SPHERE_TARGETS) as SphereState[];

describe("state to parameters", () => {
  it("defines every parameter, finite, for every state", () => {
    for (const s of STATES) for (const k of PARAM_KEYS) expect(Number.isFinite(SPHERE_TARGETS[s][k])).toBe(true);
  });

  it("only network states show nodes; only listening lets audio drive the surface", () => {
    for (const s of STATES) {
      expect(SPHERE_TARGETS[s].nodes).toBe(s === "deploying" || s === "investigating" ? 1 : 0);
      expect(SPHERE_TARGETS[s].audio).toBe(s === "listening" ? 1 : 0);
    }
  });

  it("states differ the way the spec describes", () => {
    const { idle, thinking, investigating, error, complete } = SPHERE_TARGETS;
    expect(thinking.compress).toBeLessThan(idle.compress);
    expect(thinking.inflow).toBeGreaterThan(0);
    expect(investigating.energy).toBeGreaterThan(idle.energy);
    expect(investigating.wave).toBeGreaterThan(0);
    expect(error.brightness).toBeLessThan(idle.brightness);
    expect(error.saturation).toBeLessThan(idle.saturation);
    expect(complete.rotSpeed).toBeLessThan(idle.rotSpeed);
    expect(complete.energy).toBe(0);
  });

  it("reduced motion removes travelling and flowing motion but keeps the shape", () => {
    for (const s of STATES) {
      const full = targetParams(s, false);
      const calm = targetParams(s, true);
      expect(calm.wave).toBe(0);
      expect(calm.ripple).toBe(0);
      expect(calm.energy).toBe(0);
      expect(calm.inflow).toBe(0);
      expect(calm.jitter).toBe(0);
      expect(calm.rotSpeed).toBeLessThan(0.03);
      expect(calm.compress).toBe(full.compress);
      expect(calm.structure).toBe(full.structure);
      expect(calm.tintR).toBe(full.tintR);
    }
  });

  it("does not hand out the shared table (callers mutate their copy)", () => {
    const t = targetParams("idle", false);
    t.rotSpeed = 99;
    expect(SPHERE_TARGETS.idle.rotSpeed).not.toBe(99);
  });
});

describe("easing between states", () => {
  it("is about 95 % done after 0.6 s and never overshoots", () => {
    const cur = { ...SPHERE_TARGETS.idle };
    const target = SPHERE_TARGETS.thinking;
    const start = cur.compress;
    const total = start - target.compress;
    for (let i = 0; i < 36; i++) {
      stepParams(cur, target, 1 / 60, TRANSITION_TAU_S);
      expect(cur.compress).toBeGreaterThanOrEqual(target.compress - 1e-9);
    }
    const done = (start - cur.compress) / total;
    expect(done).toBeGreaterThan(0.93);
    expect(done).toBeLessThan(0.97);
  });

  it("gives the same result at 30 and 120 frames per second", () => {
    const a = { ...SPHERE_TARGETS.idle };
    const b = { ...SPHERE_TARGETS.idle };
    for (let i = 0; i < 30; i++) stepParams(a, SPHERE_TARGETS.error, 1 / 60, 0.2);
    for (let i = 0; i < 60; i++) stepParams(b, SPHERE_TARGETS.error, 1 / 120, 0.2);
    expect(a.brightness).toBeCloseTo(b.brightness, 6);
  });

  it("does nothing for dt = 0 and converges for a huge dt without NaN", () => {
    const cur = { ...SPHERE_TARGETS.idle };
    expect(stepParams(cur, SPHERE_TARGETS.error, 0, 0.2)).toBeGreaterThan(0);
    expect(cur.brightness).toBe(SPHERE_TARGETS.idle.brightness);
    expect(stepParams(cur, SPHERE_TARGETS.error, 1e6, 0.2)).toBeLessThan(1e-12);
    expect(cur.brightness).toBeCloseTo(SPHERE_TARGETS.error.brightness, 9);
  });
});

describe("audio smoothing", () => {
  it("resamples any number of bands to eight, with silence for missing input", () => {
    expect(resampleBands(undefined)).toEqual(new Array(NUM_BANDS).fill(0));
    expect(resampleBands([])).toEqual(new Array(NUM_BANDS).fill(0));
    const pooled = resampleBands(Array.from({ length: 64 }, (_, i) => (i < 32 ? 1 : 0)));
    expect(pooled.slice(0, 4)).toEqual([1, 1, 1, 1]);
    expect(pooled.slice(4)).toEqual([0, 0, 0, 0]);
    expect(resampleBands([0.5])).toEqual(new Array(NUM_BANDS).fill(0.5));
    const up = resampleBands([0, 1]);
    expect(up[0]).toBe(0);
    expect(up[NUM_BANDS - 1]).toBe(1);
    expect(up.every((v, i) => i === 0 || v >= up[i - 1])).toBe(true);
  });

  it("clamps out-of-range and non-finite values", () => {
    const out = resampleBands([5, -2, NaN, Infinity]);
    for (const v of out) { expect(v).toBeGreaterThanOrEqual(0); expect(v).toBeLessThanOrEqual(1); }
  });

  it("rises faster than it falls", () => {
    const up = smoothAudio(newAudioSmooth(), 1, undefined, 0.05).level;
    const s = newAudioSmooth();
    s.level = 1;
    const down = 1 - smoothAudio(s, 0, undefined, 0.05).level;
    expect(up).toBeGreaterThan(0.5);
    expect(down).toBeLessThan(0.25);
    expect(up).toBeGreaterThan(down * 3);
  });

  it("settles on the input and decays to silence, smoothing each band", () => {
    const s = newAudioSmooth();
    for (let i = 0; i < 120; i++) smoothAudio(s, 0.8, [1, 0, 0, 0, 0, 0, 0, 0], 1 / 60);
    expect(s.level).toBeCloseTo(0.8, 2);
    expect(s.bands[0]).toBeCloseTo(1, 2);
    expect(s.bands[7]).toBeCloseTo(0, 2);
    for (let i = 0; i < 600; i++) smoothAudio(s, 0, undefined, 1 / 60);
    expect(s.level).toBeLessThan(0.001);
    expect(s.bands[0]).toBeLessThan(0.001);
  });

  it("one spike frame cannot jump the sphere to full expansion", () => {
    const s = newAudioSmooth();
    smoothAudio(s, 1, undefined, 1 / 120);
    expect(s.level).toBeLessThan(0.3);
  });
});

describe("adaptive particle count", () => {
  const steady = (s: ReturnType<typeof newQuality>, ms: number, windows: number) => {
    let q = s;
    for (let i = 0; i < windows; i++) q = decideQuality(q, ms);
    return q;
  };

  it("starts at the top level and offers a few steps down from ~14000", () => {
    expect(PARTICLE_LEVELS[0]).toBe(14000);
    expect(PARTICLE_LEVELS.length).toBeGreaterThanOrEqual(3);
    expect([...PARTICLE_LEVELS].sort((a, b) => b - a)).toEqual([...PARTICLE_LEVELS]);
    expect(newQuality().level).toBe(0);
  });

  it("steps down one level per slow window and stops at the lowest", () => {
    let q = newQuality();
    q = decideQuality(q, 40);
    expect(q.level).toBe(1);
    q = steady(q, 40, 10);
    expect(q.level).toBe(PARTICLE_LEVELS.length - 1);
  });

  it("keeps the level while frame time is in the middle band", () => {
    const q = steady(newQuality(1), 20, 20);
    expect(q.level).toBe(1);
  });

  it("steps up only after several consecutive good windows, and a middling window resets the streak", () => {
    let q = newQuality(2);
    q = steady(q, 16.6, QUALITY.upWindows - 1);
    expect(q.level).toBe(2);
    q = decideQuality(q, 20);
    q = steady(q, 16.6, QUALITY.upWindows - 1);
    expect(q.level).toBe(2);
    q = decideQuality(q, 16.6);
    expect(q.level).toBe(1);
  });

  it("does not climb back to a level that already failed twice", () => {
    let q = newQuality(0);
    q = decideQuality(q, 40); // level 0 fails once -> 1
    q = steady(q, 16.6, QUALITY.upWindows); // back to 0
    expect(q.level).toBe(0);
    q = decideQuality(q, 40); // fails twice -> 1
    q = steady(q, 16.6, 20);
    expect(q.level).toBe(1);
  });

  it("does not mutate the previous state", () => {
    const q = newQuality();
    const before = JSON.stringify(q);
    decideQuality(q, 50);
    expect(JSON.stringify(q)).toBe(before);
  });

  it("FrameWindow reports once per full window after warm-up and ignores tab-switch gaps", () => {
    const w = new FrameWindow({ ...QUALITY, window: 5, warmup: 2 });
    const out: (number | null)[] = [];
    for (let i = 0; i < 7; i++) out.push(w.add(10));
    expect(out.slice(0, 6).every((v) => v === null)).toBe(true);
    expect(out[6]).toBe(10);
    expect(w.add(5000)).toBeNull();
    expect(w.add(0)).toBeNull();
    expect(w.add(NaN)).toBeNull();
    for (let i = 0; i < 2; i++) expect(w.add(10)).toBeNull(); // warm-up again
    for (let i = 0; i < 4; i++) expect(w.add(30)).toBeNull();
    expect(w.add(30)).toBe(30);
  });
});

describe("rendering policy", () => {
  it("renders nothing while hidden, on demand under reduced motion, otherwise continuously", () => {
    expect(frameloopFor(false, false)).toBe("never");
    expect(frameloopFor(false, true)).toBe("never");
    expect(frameloopFor(true, true)).toBe("demand");
    expect(frameloopFor(true, false)).toBe("always");
  });

  it("scales points with the container and the pixel ratio", () => {
    const small = pointMetrics(300, 1);
    const large = pointMetrics(700, 1);
    expect(large.px).toBeGreaterThan(small.px);
    expect(large.alpha).toBeLessThan(small.alpha);
    expect(pointMetrics(300, 2).px).toBeCloseTo(small.px * 2);
    expect(pointMetrics(10, 1).px).toBeGreaterThan(0);
    expect(pointMetrics(5000, 1).px).toBe(pointMetrics(800, 1).px);
  });
});

describe("agents", () => {
  it("gives every agent its own fixed spot in a ring clear of the sphere", () => {
    const seen = new Set<string>();
    for (const k of AGENT_ORDER) {
      const [x, y, z] = nodePosition(k);
      expect(Math.hypot(x, y)).toBeGreaterThan(NETWORK_SPHERE_RADIUS + 0.3);
      expect(Math.abs(z)).toBeLessThan(0.5);
      seen.add([x, y, z].map((v) => v.toFixed(3)).join());
    }
    expect(seen.size).toBe(AGENT_ORDER.length);
    expect(nodePosition("research")).toEqual(nodePosition("research"));
    expect(nodePosition("lead_investigator")[1]).toBeGreaterThan(1);
  });

  it("working is the brightest status and not-applicable the dimmest", () => {
    const levels = Object.values(AGENT_LEVEL);
    expect(AGENT_LEVEL.working).toBe(Math.max(...levels));
    expect(AGENT_LEVEL.not_applicable).toBe(Math.min(...levels));
  });

  it("staggers node arrival and removes them all when the state leaves the network", () => {
    expect(nodePresenceTarget(true, 0, 0)).toBe(1);
    expect(nodePresenceTarget(true, 0.05, 1)).toBe(0);
    expect(nodePresenceTarget(true, 0.1, 1)).toBe(1);
    expect(nodePresenceTarget(false, 10, 3)).toBe(0);
  });

  it("pulses only for real status changes of agents whose previous status is known", () => {
    const next = [
      { key: "research", status: "working" },
      { key: "methodology", status: "completed" },
      { key: "statistical", status: "queued" },
      { key: "data", status: "failed" },
      { key: "reproducibility", status: "working" },
    ] as const;
    const prev = { research: "queued", methodology: "working", statistical: "queued", data: "working" } as const;
    const out = statusPulses(prev, next);
    expect(out.map((p) => [p.key, p.kind])).toEqual([["research", "start"], ["methodology", "finish"], ["data", "fail"]]);
    expect(statusPulses({}, next)).toEqual([]);
    expect(statusPulses(prev, [])).toEqual([]);
  });

  it("reuses a free pulse slot, otherwise replaces the oldest", () => {
    expect(pulseSlot([1, -1, 2, 0.5])).toBe(1);
    expect(pulseSlot([PULSE_LIFE_S + 1, 0.2, 0.1, 0.3])).toBe(0);
    expect(pulseSlot([0.5, 2.5, 1, 0.1])).toBe(1);
  });

  it("builds the completion glow once, rising and decaying to nothing", () => {
    expect(glowEnvelope(-1)).toBe(0);
    expect(glowEnvelope(0)).toBe(0);
    const peak = Math.max(...Array.from({ length: 60 }, (_, i) => glowEnvelope(i / 10)));
    expect(peak).toBeGreaterThan(0.3);
    expect(peak).toBeLessThan(1);
    expect(glowEnvelope(6.5)).toBe(0);
  });
});

describe("words for assistive technology", () => {
  it("describes every state", () => {
    for (const s of STATES) expect(describeSphere(s, []).length).toBeGreaterThan(8);
    expect(describeSphere("listening")).toMatch(/listening/i);
    expect(describeSphere("error")).toMatch(/error/i);
  });

  it("reports real agent counts", () => {
    const agents = [
      { key: "research", status: "working" },
      { key: "methodology", status: "completed" },
      { key: "data", status: "queued" },
    ] as const;
    expect(describeSphere("deploying", agents)).toContain("3 specialist agents");
    expect(describeSphere("investigating", agents)).toContain("1 agent working, 1 finished");
  });
});

describe("particle data", () => {
  it("is deterministic and has unit directions with radii in range", () => {
    const a = buildParticleData(500, 3);
    const b = buildParticleData(500, 3);
    expect(Array.from(a.dir.slice(0, 30))).toEqual(Array.from(b.dir.slice(0, 30)));
    for (let i = 0; i < 500; i++) {
      expect(Math.hypot(a.dir[i * 3], a.dir[i * 3 + 1], a.dir[i * 3 + 2])).toBeCloseTo(1, 4);
      expect(a.seed[i * 4 + 3]).toBeGreaterThanOrEqual(0.5);
      expect(a.seed[i * 4 + 3]).toBeLessThanOrEqual(1.02);
    }
  });

  it("stays balanced on every prefix so lower quality levels still look like a sphere", () => {
    const d = buildParticleData(14000);
    for (const n of PARTICLE_LEVELS) {
      let sx = 0, sy = 0, sz = 0, upper = 0;
      for (let i = 0; i < n; i++) {
        sx += d.dir[i * 3]; sy += d.dir[i * 3 + 1]; sz += d.dir[i * 3 + 2];
        if (d.dir[i * 3 + 1] > 0) upper++;
      }
      expect(Math.abs(sx / n)).toBeLessThan(0.02);
      expect(Math.abs(sy / n)).toBeLessThan(0.02);
      expect(Math.abs(sz / n)).toBeLessThan(0.02);
      expect(Math.abs(upper / n - 0.5)).toBeLessThan(0.02);
    }
  });
});
