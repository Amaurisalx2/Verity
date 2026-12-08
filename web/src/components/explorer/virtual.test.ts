import { describe, expect, it } from "vitest";
import { missingChunkOffsets, scrollTopForRow, visibleRange } from "./virtual";

describe("visibleRange", () => {
  it("windows rows with overscan", () => {
    expect(visibleRange(300, 200, 20, 1000, 2)).toEqual({ start: 13, end: 27 });
  });
  it("clamps at both ends", () => {
    expect(visibleRange(0, 100, 20, 1000, 5)).toEqual({ start: 0, end: 10 });
    expect(visibleRange(19900, 200, 20, 1000, 5)).toEqual({ start: 990, end: 1000 });
  });
  it("is empty without rows", () => expect(visibleRange(0, 100, 20, 0)).toEqual({ start: 0, end: 0 }));
});

describe("scrollTopForRow", () => {
  it("centres a row", () => expect(scrollTopForRow(100, 200, 20, 1000)).toBe(1910));
  it("clamps", () => {
    expect(scrollTopForRow(0, 200, 20, 1000)).toBe(0);
    expect(scrollTopForRow(999, 200, 20, 1000)).toBe(19800);
  });
});

describe("missingChunkOffsets", () => {
  const known = (a: number, b: number) => (i: number) => i >= a && i < b;
  it("requests only chunks with unknown rows", () => {
    expect(missingChunkOffsets({ start: 150, end: 450 }, 200, known(0, 200), new Set())).toEqual([200, 400]);
  });
  it("skips chunks already requested", () => {
    expect(missingChunkOffsets({ start: 150, end: 450 }, 200, known(0, 200), new Set([200]))).toEqual([400]);
  });
  it("requests a chunk once per call", () => {
    expect(missingChunkOffsets({ start: 200, end: 260 }, 200, () => false, new Set())).toEqual([200]);
  });
  it("needs nothing when everything is loaded", () => {
    expect(missingChunkOffsets({ start: 0, end: 50 }, 200, known(0, 200), new Set())).toEqual([]);
  });
});
