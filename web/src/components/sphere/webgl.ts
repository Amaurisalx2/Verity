/** Whether this browser can create a WebGL 2 context (what three.js needs) (the sphere falls back to a flat dot-field when it cannot). */
export function webglSupported(createCanvas: () => HTMLCanvasElement = () => document.createElement("canvas")): boolean {
  try {
    const canvas = createCanvas();
    const gl = canvas.getContext("webgl2");
    if (!gl) return false;
    gl.getExtension?.("WEBGL_lose_context")?.loseContext();
    return true;
  } catch {
    return false;
  }
}
