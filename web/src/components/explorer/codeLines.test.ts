import { describe, expect, it } from "vitest";
import { clampLineRange, countLines, highlightedLines, isPythonFile } from "./codeLines";

describe("clampLineRange", () => {
  it("keeps a valid range", () => expect(clampLineRange(50, 10, 12)).toEqual({ first: 10, last: 12 }));
  it("clamps to the document", () => expect(clampLineRange(20, 18, 30)).toEqual({ first: 18, last: 20 }));
  it("treats a missing end as a single line", () => expect(clampLineRange(20, 4, null)).toEqual({ first: 4, last: 4 }));
  it("orders reversed ranges", () => expect(clampLineRange(20, 9, 7)).toEqual({ first: 7, last: 9 }));
  it("returns null when outside or unset", () => {
    expect(clampLineRange(20, 25, 30)).toBeNull();
    expect(clampLineRange(20, null, null)).toBeNull();
  });
});

describe("helpers", () => {
  it("lists lines", () => expect(highlightedLines({ first: 3, last: 5 })).toEqual([3, 4, 5]));
  it("counts lines incl. a final unterminated one", () => {
    expect(countLines("a\nb\nc")).toBe(3);
    expect(countLines("a\n")).toBe(2);
    expect(countLines("")).toBe(1);
  });
  it("detects python", () => {
    expect(isPythonFile("code/run.PY")).toBe(true);
    expect(isPythonFile("code/run.R")).toBe(false);
  });
});
