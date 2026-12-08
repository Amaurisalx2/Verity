import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import type { PaperRow } from "../../api/types";
import { coverageSentence, VERDICT_ORDER } from "../charts/chartData";
import { PAPER_STAGES } from "../../hooks/runProgress";
import { Badge } from "./Badge";
import { confidenceText, recommendationBadge } from "./labels";
import "./runs.css";

export type PaperSort = "paper_id" | "discrepancies" | "coverage";
export const SORT_LABELS: Record<PaperSort, string> = { paper_id: "Paper id", discrepancies: "Verified discrepancies", coverage: "Coverage" };

function RerunControl({ runId, paperId, onNote }: { runId: string; paperId: string; onNote: (n: string) => void }) {
  const [stage, setStage] = useState("S6");
  const m = useMutation({
    mutationFn: () => api.rerun(runId, paperId, stage),
    onSuccess: (r) => onNote(`${paperId} ${stage}: ${r.note}`),
    onError: (e) => onNote(`${paperId} ${stage}: re-run failed. ${e instanceof Error ? e.message : String(e)}`),
  });
  return (
    <div style={{ display: "flex", gap: ".3rem", alignItems: "center" }}>
      <label className="sr-only" htmlFor={`stage-${paperId}`}>Stage to re-run for {paperId}</label>
      <select id={`stage-${paperId}`} value={stage} onChange={(e) => setStage(e.target.value)}>
        {PAPER_STAGES.map((s) => <option key={s} value={s}>{s}</option>)}
      </select>
      <button type="button" onClick={() => m.mutate()} disabled={m.isPending} aria-label={`Re-run stage ${stage} for ${paperId}`}>
        {m.isPending ? "Re-running…" : "Re-run"}
      </button>
    </div>
  );
}

export function PapersTable({ runId, rows, sort, onSort }: { runId: string; rows: PaperRow[]; sort: PaperSort; onSort: (s: PaperSort) => void }) {
  const [note, setNote] = useState<string | null>(null);
  return (
    <div>
      <div className="sort-bar">
        <label htmlFor="paper-sort">Sort by</label>
        <select id="paper-sort" value={sort} onChange={(e) => onSort(e.target.value as PaperSort)}>
          {(Object.keys(SORT_LABELS) as PaperSort[]).map((k) => <option key={k} value={k}>{SORT_LABELS[k]}</option>)}
        </select>
        <span className="muted">Sorting is done by the server.</span>
      </div>
      <div style={{ overflowX: "auto" }}>
        <table className="papers-table">
          <caption className="sr-only">Papers of this run</caption>
          <thead>
            <tr>
              <th scope="col">Paper</th><th scope="col">Title</th><th scope="col">Recommendation</th>
              <th scope="col">Claim verdicts</th><th scope="col">Verification coverage</th>
              <th scope="col">Verified discrepancies</th><th scope="col">Assessment notes</th><th scope="col">Re-run a stage</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.paper_id}>
                <th scope="row"><Link to={`/run/${encodeURIComponent(runId)}/paper/${encodeURIComponent(r.paper_id)}`}>{r.paper_id}</Link></th>
                <td>{r.title ?? <span className="muted">(no title extracted)</span>}</td>
                <td>
                  <Badge spec={recommendationBadge(r.recommendation)}>{r.recommendation}</Badge>
                  <div className="muted">{confidenceText(r.confidence)}</div>
                </td>
                <td>
                  <div className="verdict-counts">
                    {VERDICT_ORDER.map((v) => <span className="chip" key={v}>{v}: <strong>{r.verdicts[v] ?? 0}</strong></span>)}
                  </div>
                </td>
                <td>
                  {coverageSentence(r.coverage)}
                  <div className="muted">
                    stats {r.coverage.stat_reports_checked}/{r.coverage.stat_reports_parsed}, data {r.coverage.data_targets_recomputed}/{r.coverage.data_targets_planned}, scripts run {r.coverage.scripts_run}/{r.coverage.scripts_total}
                  </div>
                </td>
                <td className="num">{r.discrepancies}</td>
                <td>
                  {r.assessment_notes.length === 0 ? <span className="muted">none</span> : (
                    <ul style={{ margin: 0, paddingLeft: "1rem" }}>{r.assessment_notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
                  )}
                </td>
                <td><RerunControl runId={runId} paperId={r.paper_id} onNote={setNote} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p role="status" aria-live="polite">{note}</p>
    </div>
  );
}
