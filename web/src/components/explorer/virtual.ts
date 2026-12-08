export interface RowRange {
  /** first row index (0-based) to render */
  start: number;
  /** one past the last row index to render */
  end: number;
}

/** Rows to render for a scroll position: fixed row height, `overscan` extra rows each side. */
export function visibleRange(scrollTop: number, viewportHeight: number, rowHeight: number, total: number, overscan = 5): RowRange {
  if (total <= 0 || rowHeight <= 0) return { start: 0, end: 0 };
  const first = Math.floor(Math.max(0, scrollTop) / rowHeight);
  const last = Math.ceil((Math.max(0, scrollTop) + Math.max(0, viewportHeight)) / rowHeight);
  return { start: Math.max(0, first - overscan), end: Math.min(total, last + overscan) };
}

/** Scroll offset that centres row `index` in the viewport, never negative or past the end. */
export function scrollTopForRow(index: number, viewportHeight: number, rowHeight: number, total: number): number {
  const max = Math.max(0, total * rowHeight - viewportHeight);
  return Math.min(max, Math.max(0, index * rowHeight - (viewportHeight - rowHeight) / 2));
}

/**
 * Fetch windows (0-based offsets of `chunkSize`-aligned chunks) needed to fill the rows
 * [range.start, range.end) that `have` does not know yet, skipping chunks already requested.
 */
export function missingChunkOffsets(range: RowRange, chunkSize: number, have: (rowIndex: number) => boolean, requested: ReadonlySet<number>): number[] {
  const out: number[] = [];
  let lastChunk = -1;
  for (let i = range.start; i < range.end; i++) {
    const chunk = Math.floor(i / chunkSize);
    if (chunk === lastChunk) continue;
    if (!have(i) && !requested.has(chunk * chunkSize)) {
      out.push(chunk * chunkSize);
      lastChunk = chunk;
    } else if (!have(i)) lastChunk = chunk;
  }
  return out;
}
