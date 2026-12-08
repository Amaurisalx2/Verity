import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useReducedMotion } from "./useReducedMotion";

function mockMedia(initial: boolean) {
  let matches = initial;
  const listeners = new Set<() => void>();
  vi.stubGlobal("matchMedia", () => ({
    get matches() { return matches; },
    addEventListener: (_: string, l: () => void) => listeners.add(l),
    removeEventListener: (_: string, l: () => void) => listeners.delete(l),
  }));
  return { set(v: boolean) { matches = v; listeners.forEach((l) => l()); }, count: () => listeners.size };
}

afterEach(() => vi.unstubAllGlobals());

describe("useReducedMotion", () => {
  it("follows the media query live and unsubscribes on unmount", () => {
    const mq = mockMedia(false);
    const { result, unmount } = renderHook(() => useReducedMotion());
    expect(result.current).toBe(false);
    act(() => mq.set(true));
    expect(result.current).toBe(true);
    unmount();
    expect(mq.count()).toBe(0);
  });

  it("lets an explicit override win in both directions", () => {
    mockMedia(true);
    expect(renderHook(() => useReducedMotion(false)).result.current).toBe(false);
    mockMedia(false);
    expect(renderHook(() => useReducedMotion(true)).result.current).toBe(true);
  });

  it("is false where matchMedia does not exist", () => {
    vi.stubGlobal("matchMedia", undefined);
    expect(renderHook(() => useReducedMotion()).result.current).toBe(false);
  });
});
