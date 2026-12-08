export interface LineRange {
  first: number;
  last: number;
}

/** Clamp a 1-based inclusive line range to a document of `totalLines`; null when nothing is addressed. */
export function clampLineRange(totalLines: number, start: number | null | undefined, end: number | null | undefined): LineRange | null {
  if (start == null || totalLines < 1) return null;
  const lo = Math.min(start, end ?? start);
  const hi = Math.max(start, end ?? start);
  if (hi < 1 || lo > totalLines) return null;
  return { first: Math.max(1, lo), last: Math.min(totalLines, hi) };
}

/** 1-based line numbers covered by the range. */
export function highlightedLines(range: LineRange | null): number[] {
  if (!range) return [];
  const out: number[] = [];
  for (let n = range.first; n <= range.last; n++) out.push(n);
  return out;
}

export function isPythonFile(file: string): boolean {
  return /\.pyw?$/i.test(file);
}

export function countLines(text: string): number {
  if (text === "") return 1;
  let n = 1;
  for (let i = 0; i < text.length; i++) if (text.charCodeAt(i) === 10) n++;
  return n;
}
