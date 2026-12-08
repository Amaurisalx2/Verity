import { describe, expect, it, vi } from "vitest";
import { webglSupported } from "./webgl";

const canvasWith = (getContext: (id: string) => unknown) => () => ({ getContext }) as unknown as HTMLCanvasElement;

describe("webglSupported", () => {
  it("is true when a WebGL 2 context can be created, and releases it", () => {
    const loseContext = vi.fn();
    const gl = { getExtension: (n: string) => (n === "WEBGL_lose_context" ? { loseContext } : null) };
    expect(webglSupported(canvasWith((id) => (id === "webgl2" ? gl : null)))).toBe(true);
    expect(loseContext).toHaveBeenCalledOnce();
  });

  it("is false when the browser returns no context", () => {
    expect(webglSupported(canvasWith(() => null))).toBe(false);
  });

  it("is false (three.js needs WebGL 2) when only WebGL 1 exists", () => {
    expect(webglSupported(canvasWith((id) => (id === "webgl" ? {} : null)))).toBe(false);
  });

  it("is false when creating the context throws or there is no canvas", () => {
    expect(webglSupported(canvasWith(() => { throw new Error("blocked"); }))).toBe(false);
    expect(webglSupported(() => { throw new Error("no dom"); })).toBe(false);
  });

  it("is false in jsdom, which has no WebGL", () => {
    expect(webglSupported()).toBe(false);
  });
});
