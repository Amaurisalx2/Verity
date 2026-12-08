import { Link } from "react-router-dom";
import { api } from "../../api/client";
import type { Dossier, PaperRow } from "../../api/types";
import { useViewMode } from "../../state/ViewMode";
import { confidenceLabel, coverageHeadline, coverageRows, verdictRows } from "./logic";
import { Bars, RecommendationBadge } from "./ui";

export function PaperHeader({
  runId, paperId, row, dossier: d, findingHref,
}: { runId: string; paperId: string; row: PaperRow | undefined; dossier: Dossier; findingHref: (id: string) => string }) {
  const { mode, setMode } = useViewMode();
  const rec = d.recommendation;
  const notes = [...new Set([...d.assessment_notes, ...(row?.assessment_notes ?? [])])];
  return (
    <header className="paper-header card">
      <p className="muted"><Link to={`/run/${encodeURIComponent(runId)}`}>← Run {runId}</Link></p>
      <div className="title-row">
        <h1><span className="fid">{paperId}</span> {row?.title ?? "Untitled paper"}</h1>
        <div role="group" aria-label="View mode" className="mode-toggle">
          {(["reviewer", "auditor"] as const).map((m) => (
            <button key={m} type="button" aria-pressed={mode === m} className={mode === m ? "primary" : ""} onClick={() => setMode(m)}>
              {m === "reviewer" ? "Reviewer view" : "Auditor view"}
            </button>
          ))}
        </div>
      </div>
      <p>
        <RecommendationBadge label={rec.label} /> <span>Confidence: {confidenceLabel(rec.confidence)}</span>
        {" · "}Driven by:{" "}
        {rec.drivers.length === 0 ? <span className="muted">no findings</span> : rec.drivers.map((id) => <Link key={id} className="chip" to={findingHref(id)}>{id}</Link>)}
      </p>
      {rec.reason ? <p>{rec.reason}</p> : null}
      {notes.length > 0 ? (
        <div className="notes" role="note">
          <strong>Assessment notes</strong>
          <ul>{notes.map((n) => <li key={n}>{n}</li>)}</ul>
        </div>
      ) : null}
      <h2>Verification coverage</h2>
      <p><strong>{coverageHeadline(d.coverage)}</strong></p>
      <div className="bars-grid">
        <Bars title="Claim verdicts" rows={verdictRows(row?.verdicts ?? Object.fromEntries(d.claim_verdicts.map((v) => [v.verdict, d.claim_verdicts.filter((x) => x.verdict === v.verdict).length])))} />
        <Bars title="Coverage" rows={coverageRows(d.coverage)} />
      </div>
      <p className="downloads">
        Export this dossier: <a href={api.dossierPdfUrl(runId, paperId)} download>PDF report</a>{" · "}
        <a href={api.dossierDocxUrl(runId, paperId)} download>Word document</a>{" · "}
        <a href={api.dossierMdUrl(runId, paperId)} download>Markdown</a>{" · "}
        <a href={api.dossierHtmlUrl(runId, paperId)} download>HTML</a>
      </p>
    </header>
  );
}
