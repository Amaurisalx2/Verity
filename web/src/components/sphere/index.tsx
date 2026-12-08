import type { AgentKey, AgentStatus, SphereState } from "@/state/investigation";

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

/** Placeholder until the WebGL sphere replaces this file. */
export function ParticleSphere({ state, className }: ParticleSphereProps) {
  return (
    <div role="img" aria-label={`Verity status: ${state}`} className={className}
      style={{ width: "100%", aspectRatio: "1", borderRadius: "50%", background: "radial-gradient(circle at 35% 30%, #6aa9ff, #0f1626 70%)" }} />
  );
}
