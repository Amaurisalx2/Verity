import type { PaperStatus, RunStatus, StageState } from "../api/types";

/** Columns of the live stage matrix: per-paper stages in display order, then the collection stage. */
export const PAPER_STAGES = ["S1", "S4a", "S4b", "S4c", "S2", "S4d", "S3", "S5", "S6"] as const;
export const COLLECTION_STAGE = "S7";

export type CellState = StageState["state"];
export interface Cell { state: CellState; seconds: number | null }
export type PaperState = PaperStatus["state"];

export interface PaperProgress {
  paper_id: string;
  state: PaperState;
  stages: Record<string, Cell>;
  recommendation: string | null;
  confidence: string | null;
  verified_findings: number | null;
  discrepancies: number | null;
}

export interface RunProgress {
  status: RunStatus["run"]["status"];
  papers: PaperProgress[];
  collection: Cell;
  error: string | null;
}

/** One progress event of `/api/runs/{id}/events`. Unknown fields are ignored. */
export interface RunEvent {
  type: string;
  paper_id?: string | null;
  stage?: string;
  status?: string;
  seconds?: number;
  error?: unknown;
  recommendation?: string;
  confidence?: string;
  verified_findings?: number;
  discrepancies?: number;
}

const pending = (): Cell => ({ state: "pending", seconds: null });

export const emptyPaper = (paper_id: string): PaperProgress => ({
  paper_id, state: "pending", recommendation: null, confidence: null, verified_findings: null, discrepancies: null,
  stages: Object.fromEntries(PAPER_STAGES.map((s) => [s, pending()])),
});

export const initialProgress = (): RunProgress => ({ status: "queued", papers: [], collection: pending(), error: null });

export function fromStatus(s: RunStatus): RunProgress {
  return {
    status: s.run.status,
    error: s.error ?? null,
    collection: { state: s.collection_state, seconds: null },
    papers: s.papers.map((p) => {
      const base = emptyPaper(p.paper_id);
      for (const st of p.stages) if (st.stage in base.stages) base.stages[st.stage] = { state: st.state, seconds: st.seconds ?? null };
      return {
        ...base, state: p.state, recommendation: p.recommendation ?? null, confidence: p.confidence ?? null,
        verified_findings: p.verified_findings ?? null, discrepancies: p.discrepancies ?? null,
      };
    }),
  };
}

export function parseEvent(data: string): RunEvent | null {
  try {
    const v: unknown = JSON.parse(data);
    if (v && typeof v === "object" && typeof (v as { type?: unknown }).type === "string") return v as RunEvent;
  } catch {
    /* not JSON: ignore */
  }
  return null;
}

function withPaper(state: RunProgress, id: string, f: (p: PaperProgress) => PaperProgress): RunProgress {
  const i = state.papers.findIndex((p) => p.paper_id === id);
  const papers = state.papers.slice();
  if (i < 0) papers.push(f(emptyPaper(id)));
  else papers[i] = f(papers[i]);
  return { ...state, papers };
}

const isTerminal = (c: Cell) => c.state === "done" || c.state === "failed";

function withStage(state: RunProgress, ev: RunEvent, cell: (old: Cell) => Cell): RunProgress {
  const stage = ev.stage ?? "";
  if (stage === COLLECTION_STAGE) return { ...state, collection: cell(state.collection) };
  if (!ev.paper_id || !(PAPER_STAGES as readonly string[]).includes(stage)) return state;
  return withPaper(state, ev.paper_id, (p) => ({
    ...p,
    state: p.state === "pending" ? "running" : p.state,
    stages: { ...p.stages, [stage]: cell(p.stages[stage] ?? pending()) },
  }));
}

/** Pure reduction of one event into the progress state (replaying events over a status snapshot is safe). */
export function reduceEvent(state: RunProgress, ev: RunEvent): RunProgress {
  switch (ev.type) {
    case "investigation.created":
      return { ...state, status: "running" };
    case "paper.started":
      return ev.paper_id ? withPaper(state, ev.paper_id, (p) => (p.state === "pending" ? { ...p, state: "running" } : p)) : state;
    case "agent.started":
      return withStage(state, ev, (c) => (isTerminal(c) ? c : { state: "running", seconds: null }));
    case "agent.completed":
      return withStage(state, ev, () => ({ state: "done", seconds: typeof ev.seconds === "number" ? ev.seconds : null }));
    case "agent.failed":
      return withStage(state, ev, () => ({ state: "failed", seconds: typeof ev.seconds === "number" ? ev.seconds : null }));
    case "agent.skipped":
      return withStage(state, ev, () => ({ state: "skipped", seconds: null }));
    case "collection.started":
      return { ...state, collection: { state: "running", seconds: null } };
    case "collection.completed":
      return { ...state, collection: { state: "done", seconds: null } };
    case "dossier.generated":
      return ev.paper_id
        ? withPaper(state, ev.paper_id, (p) => ({
            ...p,
            recommendation: ev.recommendation ?? p.recommendation,
            confidence: ev.confidence ?? p.confidence,
            verified_findings: ev.verified_findings ?? p.verified_findings,
            discrepancies: ev.discrepancies ?? p.discrepancies,
          }))
        : state;
    case "paper.finished":
      return ev.paper_id
        ? withPaper(state, ev.paper_id, (p) => ({
            ...p,
            state: "done",
            stages: Object.fromEntries(
              Object.entries(p.stages).map(([k, c]) => [k, c.state === "pending" || c.state === "running" ? { ...c, state: "skipped" as const } : c]),
            ),
          }))
        : state;
    case "investigation.completed":
    case "investigation.failed":
      return {
        ...state,
        status: ev.type === "investigation.failed" || ev.status === "failed" ? "failed" : "done",
        collection: state.collection.state === "running" ? { ...state.collection, state: ev.type === "investigation.failed" ? "failed" : "done" } : state.collection,
      };
    default:
      return state;
  }
}

export const isActive = (status: RunProgress["status"]) => status === "queued" || status === "running";

export const STATE_TEXT: Record<CellState, string> = {
  pending: "Pending", running: "Running", done: "Done", failed: "Failed", skipped: "Skipped",
};
export const STATE_ICON: Record<CellState, string> = { pending: "○", running: "◔", done: "✔", failed: "✖", skipped: "–" };

export function formatSeconds(s: number | null): string {
  if (s === null) return "";
  return s < 10 ? `${s.toFixed(1)} s` : `${Math.round(s)} s`;
}
