import { Link } from "react-router-dom";
import {
  COLLECTION_STAGE, PAPER_STAGES, STATE_ICON, STATE_TEXT, formatSeconds, type Cell, type RunProgress,
} from "../../hooks/runProgress";
import "./runs.css";

function StageCell({ cell, stage, who }: { cell: Cell; stage: string; who: string }) {
  const secs = formatSeconds(cell.seconds);
  return (
    <span className={`stage-cell ${cell.state}`} aria-label={`${who} ${stage}: ${STATE_TEXT[cell.state]}${secs ? `, ${secs}` : ""}`}>
      <span><span className="icon" aria-hidden="true">{STATE_ICON[cell.state]}</span> {STATE_TEXT[cell.state]}</span>
      <span className="sec">{secs || "\u00a0"}</span>
    </span>
  );
}

/** Rows are papers, columns are stages; every cell says its state in words and shows its duration. */
export function StageMatrix({ progress, runId }: { progress: RunProgress; runId: string }) {
  if (progress.papers.length === 0) return <p role="status">Waiting for the first paper to start…</p>;
  return (
    <div style={{ overflowX: "auto" }}>
      <table className="stage-matrix">
        <caption className="sr-only">Pipeline stage state for each paper</caption>
        <thead>
          <tr>
            <th scope="col">Paper</th>
            {PAPER_STAGES.map((s) => <th scope="col" key={s}>{s}</th>)}
            <th scope="col">{COLLECTION_STAGE} (collection)</th>
          </tr>
        </thead>
        <tbody>
          {progress.papers.map((p, i) => (
            <tr key={p.paper_id}>
              <th scope="row">
                {p.state === "done" ? <Link to={`/run/${encodeURIComponent(runId)}/paper/${encodeURIComponent(p.paper_id)}`}>{p.paper_id}</Link> : p.paper_id}
              </th>
              {PAPER_STAGES.map((s) => <td key={s}><StageCell cell={p.stages[s]} stage={s} who={p.paper_id} /></td>)}
              {i === 0 ? (
                <td rowSpan={progress.papers.length}><StageCell cell={progress.collection} stage={COLLECTION_STAGE} who="Collection" /></td>
              ) : null}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
