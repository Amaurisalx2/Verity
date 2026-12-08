/**
 * Dev-only gallery of the particle sphere: every state, a simulated microphone, agent statuses, reduced motion and the
 * non-3D fallback side by side, plus a frame-time readout. Not routed; the audio and statuses here are manual test inputs.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { AGENT_ORDER, type AgentStatus, type SphereState } from "@/state/investigation";
import { ParticleSphere, SphereFallback } from "./index";
import { NUM_BANDS, STATE_LABEL, type SphereAgent } from "./params";

const STATES = Object.keys(STATE_LABEL) as SphereState[];
const PRESETS: Record<string, (i: number) => AgentStatus> = {
  "all queued": () => "queued",
  "mixed": (i) => (["completed", "working", "working", "queued", "needs_review", "queued", "queued", "idle"] as AgentStatus[])[i],
  "all working": () => "working",
  "all completed": () => "completed",
  "one failed": (i) => (i === 3 ? "failed" : "completed"),
};

function useFrameStats() {
  const [stats, setStats] = useState({ mean: 0, p95: 0, fps: 0, particles: "-", quality: "-" });
  useEffect(() => {
    const times: number[] = [];
    let last = performance.now();
    let raf = 0;
    let lastShown = last;
    const tick = (t: number) => {
      const dt = t - last;
      last = t;
      if (dt < 250) times.push(dt);
      if (times.length > 180) times.shift();
      if (t - lastShown > 500 && times.length > 10) {
        lastShown = t;
        const sorted = [...times].sort((a, b) => a - b);
        const mean = times.reduce((a, b) => a + b, 0) / times.length;
        const canvas = document.querySelector<HTMLCanvasElement>("canvas[data-particles]");
        setStats({
          mean, p95: sorted[Math.floor(sorted.length * 0.95)], fps: 1000 / mean,
          particles: canvas?.dataset.particles ?? "-", quality: canvas?.dataset.quality ?? "-",
        });
      }
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, []);
  return stats;
}

export function SphereGallery() {
  const [state, setState] = useState<SphereState>("idle");
  const [level, setLevel] = useState(0);
  const [wiggle, setWiggle] = useState(false);
  const [phase, setPhase] = useState(0);
  const [preset, setPreset] = useState("mixed");
  const [size, setSize] = useState(500);
  const [motion, setMotion] = useState<"system" | "reduced" | "full">("system");
  const [fallback, setFallback] = useState(false);
  const stats = useFrameStats();
  const raf = useRef(0);

  useEffect(() => {
    if (!wiggle) return;
    const tick = (t: number) => { setPhase(t / 1000); raf.current = requestAnimationFrame(tick); };
    raf.current = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf.current);
  }, [wiggle]);

  const bands = useMemo(
    () => Array.from({ length: NUM_BANDS }, (_, i) => Math.max(0, level * (0.55 + 0.45 * Math.sin(i * 1.3 + (wiggle ? phase * 7 : 0))) * (1 - i * 0.07))),
    [level, wiggle, phase],
  );
  const agents: SphereAgent[] = useMemo(() => AGENT_ORDER.map((key, i) => ({ key, status: PRESETS[preset](i) })), [preset]);
  const reducedMotion = motion === "system" ? undefined : motion === "reduced";

  const btn = (active: boolean) =>
    `rounded border px-3 py-1 text-sm ${active ? "border-primary bg-primary text-primary-foreground" : "border-border bg-card"}`;

  return (
    <div className="verity" style={{ padding: 24 }}>
      <h1 className="text-lg font-semibold">Particle sphere gallery (dev)</h1>
      <div className="mt-3 flex flex-wrap gap-2" role="group" aria-label="State">
        {STATES.map((s) => (
          <button key={s} type="button" aria-pressed={state === s} className={btn(state === s)} onClick={() => setState(s)}>{STATE_LABEL[s]}</button>
        ))}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-4 text-sm">
        <label className="flex items-center gap-2">Microphone level (simulated)
          <input type="range" min={0} max={1} step={0.01} value={level} onChange={(e) => setLevel(Number(e.target.value))} />
          <span>{level.toFixed(2)}</span>
        </label>
        <label className="flex items-center gap-2"><input type="checkbox" checked={wiggle} onChange={(e) => setWiggle(e.target.checked)} /> animate bands</label>
        <label className="flex items-center gap-2">Agents
          <select className="rounded border border-border bg-card px-2 py-1" value={preset} onChange={(e) => setPreset(e.target.value)}>
            {Object.keys(PRESETS).map((p) => <option key={p}>{p}</option>)}
          </select>
        </label>
        <label className="flex items-center gap-2">Size
          <select className="rounded border border-border bg-card px-2 py-1" value={size} onChange={(e) => setSize(Number(e.target.value))}>
            {[300, 500, 700].map((s) => <option key={s} value={s}>{s}px</option>)}
          </select>
        </label>
        <label className="flex items-center gap-2">Motion
          <select className="rounded border border-border bg-card px-2 py-1" value={motion} onChange={(e) => setMotion(e.target.value as typeof motion)}>
            <option value="system">system</option><option value="reduced">reduced</option><option value="full">full</option>
          </select>
        </label>
        <label className="flex items-center gap-2"><input type="checkbox" checked={fallback} onChange={(e) => setFallback(e.target.checked)} /> show non-3D fallback</label>
      </div>
      <p className="mt-3 text-sm text-muted-foreground" data-testid="stats">
        frame {stats.mean.toFixed(1)} ms mean, {stats.p95.toFixed(1)} ms p95 ({stats.fps.toFixed(0)} fps) · particles {stats.particles} (level {stats.quality})
      </p>
      <div className="mt-4 flex flex-wrap items-start gap-8">
        <div style={{ width: size }} data-testid="sphere">
          <ParticleSphere state={state} audioLevel={level} audioBands={bands} agents={agents} reducedMotion={reducedMotion} />
        </div>
        {fallback && (
          <div style={{ width: size }} role="img" aria-label={`Fallback: ${STATE_LABEL[state]}`}>
            <div style={{ aspectRatio: "1" }}>
              <SphereFallback state={state} agents={agents} audioLevel={level} reducedMotion={reducedMotion} showLabel />
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
