import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import type { DataWindow } from "../../api/types";
import { missingChunkOffsets, scrollTopForRow, visibleRange } from "./virtual";

const ROW_H = 26;
const COL_W = 150;
const RN_W = 72;
const CHUNK = 200;

interface Props {
  runId: string;
  paperId: string;
  file: string;
  initial: DataWindow;
  /** 1-based record number to highlight */
  row: number | null | undefined;
  col: string | null | undefined;
}

/** Windowed CSV table: only visible rows are in the DOM; further windows are fetched while scrolling. */
export function DataView({ runId, paperId, file, initial, row, col }: Props) {
  const scroller = useRef<HTMLDivElement>(null);
  const rows = useRef(new Map<number, string[]>());
  const requested = useRef(new Set<number>());
  const [, bump] = useState(0);
  const [range, setRange] = useState({ start: 0, end: 0 });
  const [error, setError] = useState<string | null>(null);
  const total = initial.total_rows;
  const columns = initial.columns;
  const colIdx = col ? columns.indexOf(col) : -1;

  // (re)seed the cache for a new file / window
  useLayoutEffect(() => {
    rows.current = new Map();
    requested.current = new Set();
    initial.rows.forEach((r, i) => rows.current.set(initial.start_row + i, r));
    setError(null);
    bump((n) => n + 1);
  }, [initial, file]);

  const update = useCallback(() => {
    const el = scroller.current;
    if (!el) return;
    const r = visibleRange(el.scrollTop, el.clientHeight - ROW_H, ROW_H, total);
    setRange((old) => (old.start === r.start && old.end === r.end ? old : r));
  }, [total]);

  // initial scroll to the highlighted row/column
  useLayoutEffect(() => {
    const el = scroller.current;
    if (!el) return;
    if (row) el.scrollTop = scrollTopForRow(row - 1, el.clientHeight - ROW_H, ROW_H, total);
    if (colIdx >= 0) el.scrollLeft = Math.max(0, RN_W + colIdx * COL_W - (el.clientWidth - COL_W) / 2);
    update();
  }, [row, colIdx, total, initial, update]);

  // fetch missing windows
  useEffect(() => {
    const offsets = missingChunkOffsets(range, CHUNK, (i) => rows.current.has(i + 1), requested.current);
    for (const off of offsets) {
      requested.current.add(off);
      api.dataRows(runId, paperId, file, off, CHUNK).then(
        (w) => {
          w.rows.forEach((r, i) => rows.current.set(w.start_row + i, r));
          bump((n) => n + 1);
        },
        (e: unknown) => {
          requested.current.delete(off);
          setError(e instanceof Error ? e.message : String(e));
        },
      );
    }
  }, [range, runId, paperId, file]);

  const width = RN_W + columns.length * COL_W;
  const out: React.ReactNode[] = [];
  for (let i = range.start; i < range.end; i++) {
    const n = i + 1;
    const data = rows.current.get(n);
    const isRow = n === row;
    out.push(
      <div key={n} role="row" aria-rowindex={n + 1} className={`vt-row${isRow ? " hl-row" : ""}`} style={{ top: i * ROW_H, height: ROW_H, width }}>
        <div role="rowheader" className="vt-cell vt-rn" style={{ width: RN_W, lineHeight: `${ROW_H - 1}px` }}>{isRow ? "\u25B6 " : ""}r{n}</div>
        {columns.map((c, ci) => (
          <div
            key={ci}
            role="cell"
            className={`vt-cell${ci === colIdx ? " hl-col" : ""}${isRow && ci === colIdx ? " hl-cell" : ""}`}
            style={{ width: COL_W, lineHeight: `${ROW_H - 1}px` }}
            title={data ? data[ci] : undefined}
            aria-label={isRow && ci === colIdx ? `cited cell, row ${n}, column ${c}: ${data?.[ci] ?? ""}` : undefined}
          >
            {data ? data[ci] : "\u2026"}
          </div>
        ))}
      </div>,
    );
  }

  return (
    <div>
      <p className="muted">
        {file} &mdash; {total} rows, {columns.length} columns
        {row ? <> &mdash; cited: row {row}{col ? <>, column &ldquo;{col}&rdquo;{colIdx < 0 ? " (column not found)" : ""}</> : null} (marked {"\u25B6"} and highlighted)</> : null}
      </p>
      {error ? <p className="state error" role="alert"><span className="err-title">Could not load more rows.</span> {error}</p> : null}
      <div className="vt" ref={scroller} onScroll={update} tabIndex={0} role="table" aria-rowcount={total + 1} aria-colcount={columns.length + 1} aria-label={`Data file ${file}`}>
        <div role="row" className="vt-header" style={{ width }}>
          <div role="columnheader" className="vt-cell vt-rn" style={{ width: RN_W, lineHeight: `${ROW_H}px` }}>row</div>
          {columns.map((c, ci) => (
            <div key={ci} role="columnheader" className={`vt-cell${ci === colIdx ? " hl-col" : ""}`} style={{ width: COL_W, lineHeight: `${ROW_H}px` }} title={c}>
              {ci === colIdx ? "\u25BC " : ""}{c}
            </div>
          ))}
        </div>
        <div className="vt-body" style={{ height: total * ROW_H, width }}>{out}</div>
      </div>
    </div>
  );
}
