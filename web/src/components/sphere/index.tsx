import { Component, Suspense, lazy, useMemo, useRef, useState, type ReactNode } from "react";
import { cn } from "@/lib/utils";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import type { AgentKey, AgentStatus, SphereState } from "@/state/investigation";
import { SphereFallback } from "./Fallback";
import { describeAgent, describeSphere } from "./params";
import { useVisible } from "./useVisible";
import { webglSupported } from "./webgl";

export { SphereFallback } from "./Fallback";

export interface ParticleSphereProps {
  /** Driven by the real investigation lifecycle (`sphereState(...)`), never by a timer. */
  state: SphereState;
  /** Live microphone amplitude 0..1 while listening. */
  audioLevel?: number;
  /** Frequency bands 0..1 (low to high) while listening. */
  audioBands?: number[];
  /** Agents deployed around the sphere; shown as nodes when state is "deploying" or "investigating". */
  agents?: { key: AgentKey; status: AgentStatus }[];
  /** Force the calm fallback regardless of the OS setting. */
  reducedMotion?: boolean;
  className?: string;
}

// three.js is only fetched when a sphere is actually shown.
const SphereCanvas = lazy(() => import("./SphereCanvas"));

class RenderBoundary extends Component<{ onError: () => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch() { this.props.onError(); }
  render() { return this.state.failed ? null : this.props.children; }
}

/**
 * The particle sphere: a WebGL field when the browser has WebGL 2, a flat dot-field otherwise (or after a GPU failure).
 * It fills its container as a square. `role="img"` names the state; the agent list follows as visually hidden text.
 */
export function ParticleSphere({ state, audioLevel, audioBands, agents, reducedMotion, className }: ParticleSphereProps) {
  const reduced = useReducedMotion(reducedMotion);
  const rootRef = useRef<HTMLDivElement>(null);
  const visible = useVisible(rootRef);
  const supported = useMemo(() => webglSupported(), []);
  const [failed, setFailed] = useState(false);
  const [lost, setLost] = useState(false);
  const list = agents ?? [];
  const useGl = supported && !failed;

  return (
    <div ref={rootRef} className={cn("relative", className)} style={{ width: "100%", aspectRatio: "1 / 1" }}>
      <div role="img" aria-label={describeSphere(state, list)} style={{ position: "absolute", inset: 0 }}>
        {useGl ? (
          <RenderBoundary onError={() => setFailed(true)}>
            <Suspense fallback={<SphereFallback state={state} agents={list} audioLevel={audioLevel} reducedMotion={reduced} />}>
              <SphereCanvas
                state={state}
                audioLevel={audioLevel}
                audioBands={audioBands}
                agents={agents}
                reducedMotion={reduced}
                visible={visible}
                onContextLost={() => setLost(true)}
                onContextRestored={() => setLost(false)}
              />
            </Suspense>
          </RenderBoundary>
        ) : (
          <SphereFallback state={state} agents={list} audioLevel={audioLevel} reducedMotion={reduced} showLabel />
        )}
        {useGl && lost && (
          <div style={{ position: "absolute", inset: 0 }}>
            <SphereFallback state={state} agents={list} audioLevel={audioLevel} reducedMotion={reduced} showLabel />
          </div>
        )}
      </div>
      {list.length > 0 && (
        <ul className="sr-only">
          {list.map((a) => <li key={a.key}>{describeAgent(a)}</li>)}
        </ul>
      )}
    </div>
  );
}
