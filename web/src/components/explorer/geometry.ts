import type { BBox } from "../../api/types";

export interface CssRect {
  left: number;
  top: number;
  width: number;
  height: number;
}

/**
 * Convert a box in PDF points (top-left origin) to CSS pixels on a page rendered
 * `renderedWidth` CSS pixels wide, where the page is `pageWidth` points wide.
 */
export function bboxToCss(box: Pick<BBox, "x0" | "y0" | "x1" | "y1">, pageWidth: number, renderedWidth: number): CssRect {
  const k = renderedWidth / pageWidth;
  const x0 = Math.min(box.x0, box.x1);
  const x1 = Math.max(box.x0, box.x1);
  const y0 = Math.min(box.y0, box.y1);
  const y1 = Math.max(box.y0, box.y1);
  return { left: x0 * k, top: y0 * k, width: (x1 - x0) * k, height: (y1 - y0) * k };
}

/** Boxes on one page, in order, with their index in the original list. */
export function boxesOnPage(boxes: readonly BBox[], page: number): { box: BBox; index: number }[] {
  const out: { box: BBox; index: number }[] = [];
  boxes.forEach((box, index) => {
    if (box.page === page) out.push({ box, index });
  });
  return out;
}

/** Distinct pages of the boxes, ascending; `fallback` when there are no boxes. */
export function pagesOfBoxes(boxes: readonly BBox[], fallback: number | null | undefined): number[] {
  const pages = [...new Set(boxes.map((b) => b.page))].sort((a, b) => a - b);
  if (pages.length) return pages;
  return [fallback ?? 1];
}

export const MIN_ZOOM = 0.25;
export const MAX_ZOOM = 4;

export function clampZoom(z: number): number {
  return Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Math.round(z * 100) / 100));
}

/** Scale (CSS px per point) that fits a page into the available width. */
export function fitScale(availableWidth: number, pageWidth: number): number {
  if (!(availableWidth > 0) || !(pageWidth > 0)) return 1;
  return clampZoom(availableWidth / pageWidth);
}
