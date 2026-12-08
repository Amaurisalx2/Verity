import { useSyncExternalStore } from "react";

const QUERY = "(prefers-reduced-motion: reduce)";

function subscribe(onChange: () => void): () => void {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return () => {};
  const mq = window.matchMedia(QUERY);
  mq.addEventListener("change", onChange);
  return () => mq.removeEventListener("change", onChange);
}

const snapshot = (): boolean =>
  typeof window !== "undefined" && typeof window.matchMedia === "function" ? window.matchMedia(QUERY).matches : false;

/** The user's `prefers-reduced-motion` setting, live. A boolean `override` wins when given. */
export function useReducedMotion(override?: boolean): boolean {
  const system = useSyncExternalStore(subscribe, snapshot, () => false);
  return override ?? system;
}
