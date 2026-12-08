import { AGENT_ORDER, AGENTS, type SphereState } from "@/state/investigation";
import {
  AGENT_LEVEL, NETWORK_SPHERE_RADIUS, SPHERE_TARGETS, STATE_LABEL, STATE_TINT, isNetworkState, nodePosition, type SphereAgent,
} from "./params";

const N_DOTS = 340;
const GOLDEN = Math.PI * (3 - Math.sqrt(5));
const R = 62;

/** A fixed orthographic dot-field of a sphere: no WebGL, no per-frame work. */
const DOTS = Array.from({ length: N_DOTS }, (_, i) => {
  const y = 1 - ((i + 0.5) * 2) / N_DOTS;
  const rr = Math.sqrt(1 - y * y);
  const a = i * GOLDEN;
  const x = Math.cos(a) * rr;
  const z = Math.sin(a) * rr; // +z toward the viewer
  const t = (z + 1) / 2;
  return { cx: 100 + R * x, cy: 100 + R * y, r: 0.55 + 0.95 * t, o: 0.12 + 0.78 * t * t };
});

const CSS = `
@keyframes vsf-drift{to{transform:rotate(360deg)}}
@keyframes vsf-work{0%,100%{opacity:1}50%{opacity:.4}}
.vsf-drift{animation:vsf-drift 160s linear infinite}
.vsf-work{animation:vsf-work 1.6s ease-in-out infinite}
@media (prefers-reduced-motion: reduce){.vsf-drift,.vsf-work{animation:none!important}}
`;

export interface SphereFallbackProps {
  state: SphereState;
  agents?: SphereAgent[];
  audioLevel?: number;
  reducedMotion?: boolean;
  /** Print the state in words under the dots (used when WebGL is unavailable). */
  showLabel?: boolean;
  className?: string;
}

/** Non-3D stand-in: the same state colours, the same agent positions, a text label. Decorative; the parent names it. */
export function SphereFallback({ state, agents = [], audioLevel = 0, reducedMotion = false, showLabel = false, className }: SphereFallbackProps) {
  const target = SPHERE_TARGETS[state];
  const tint = STATE_TINT[state];
  const net = isNetworkState(state);
  const level = state === "listening" ? Math.min(1, Math.max(0, audioLevel)) : 0;
  const scale = target.compress * (1 + level * 0.12);
  const fade = reducedMotion ? "1.6s" : "0.6s";
  return (
    <div className={className} style={{ position: "relative", width: "100%", height: "100%" }}>
      <style>{CSS}</style>
      <svg viewBox="0 0 200 200" width="100%" height="100%" aria-hidden="true" focusable="false" style={{ color: tint, transition: `color ${fade}` }}>
        <defs>
          <radialGradient id="vsf-glow" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor="currentColor" stopOpacity="0.22" />
            <stop offset="70%" stopColor="currentColor" stopOpacity="0.05" />
            <stop offset="100%" stopColor="currentColor" stopOpacity="0" />
          </radialGradient>
        </defs>
        <circle cx="100" cy="100" r="82" fill="url(#vsf-glow)" />
        {AGENT_ORDER.map((key) => {
          const status = agents.find((a) => a.key === key)?.status;
          const on = net && status !== undefined;
          const [x, y] = nodePosition(key);
          const lvl = on ? AGENT_LEVEL[status] : 0;
          const accent = AGENTS[key].accent;
          return (
            <g key={key} style={{ opacity: lvl, transition: `opacity ${fade}` }}>
              <line x1={100 + R * NETWORK_SPHERE_RADIUS * x / Math.hypot(x, y)} y1={100 - R * NETWORK_SPHERE_RADIUS * y / Math.hypot(x, y)} x2={100 + R * x} y2={100 - R * y} stroke={accent} strokeWidth="0.8" strokeOpacity="0.7" />
              <circle className={status === "working" ? "vsf-work" : undefined} cx={100 + R * x} cy={100 - R * y} r="3.4" fill={accent} />
            </g>
          );
        })}
        <g style={{ transformOrigin: "100px 100px", transform: `scale(${scale})`, transition: `transform ${level > 0 ? "0.12s" : fade}, opacity ${fade}`, opacity: Math.min(1, target.brightness) }}>
          <g className={reducedMotion ? undefined : "vsf-drift"} style={{ transformOrigin: "100px 100px" }} fill="currentColor">
            {DOTS.map((d, i) => <circle key={i} cx={d.cx} cy={d.cy} r={d.r} opacity={d.o} />)}
          </g>
        </g>
      </svg>
      {showLabel && (
        <div aria-hidden="true" style={{ position: "absolute", left: 0, right: 0, bottom: "2%", textAlign: "center", fontSize: 12, letterSpacing: "0.08em", textTransform: "uppercase", color: "var(--v-muted, #93a1b8)" }}>
          {STATE_LABEL[state]}
        </div>
      )}
    </div>
  );
}
