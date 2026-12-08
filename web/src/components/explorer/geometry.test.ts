import { describe, expect, it } from "vitest";
import { bboxToCss, boxesOnPage, clampZoom, fitScale, pagesOfBoxes } from "./geometry";

describe("bboxToCss", () => {
  it("scales points to CSS pixels keeping the top-left origin", () => {
    const r = bboxToCss({ x0: 72, y0: 100, x1: 172, y1: 130 }, 612, 1224);
    expect(r).toEqual({ left: 144, top: 200, width: 200, height: 60 });
  });
  it("normalises swapped corners", () => {
    const r = bboxToCss({ x0: 172, y0: 130, x1: 72, y1: 100 }, 600, 600);
    expect(r).toEqual({ left: 72, top: 100, width: 100, height: 30 });
  });
  it("shrinks when the page renders narrower than its point width", () => {
    expect(bboxToCss({ x0: 0, y0: 0, x1: 600, y1: 800 }, 600, 300)).toEqual({ left: 0, top: 0, width: 300, height: 400 });
  });
});

describe("pages and boxes", () => {
  const boxes = [
    { page: 3, x0: 0, y0: 0, x1: 1, y1: 1 },
    { page: 2, x0: 0, y0: 0, x1: 1, y1: 1 },
    { page: 3, x0: 5, y0: 5, x1: 6, y1: 6 },
  ];
  it("lists distinct pages ascending", () => expect(pagesOfBoxes(boxes, 9)).toEqual([2, 3]));
  it("falls back to the locator page, then 1", () => {
    expect(pagesOfBoxes([], 7)).toEqual([7]);
    expect(pagesOfBoxes([], null)).toEqual([1]);
  });
  it("keeps original indexes per page", () => expect(boxesOnPage(boxes, 3).map((b) => b.index)).toEqual([0, 2]));
});

describe("zoom", () => {
  it("clamps", () => {
    expect(clampZoom(10)).toBe(4);
    expect(clampZoom(0.01)).toBe(0.25);
  });
  it("fits width", () => {
    expect(fitScale(306, 612)).toBe(0.5);
    expect(fitScale(0, 612)).toBe(1);
  });
});
