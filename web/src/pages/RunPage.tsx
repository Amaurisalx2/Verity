import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import { Badge } from "../components/runs/Badge";
import { CollectionHeadline } from "../components/runs/CollectionHeadline";
import { PapersTable, type PaperSort } from "../components/runs/PapersTable";
import { StageMatrix } from "../components/runs/StageMatrix";
import { runStatusBadge } from "../components/runs/labels";
import { isActive } from "../hooks/runProgress";
import { useRunProgress } from "../hooks/useRunProgress";

export function RunPage() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const { progress, loading, error, transport } = useRunProgress(id, () => {
    void qc.invalidateQueries({ queryKey: ["papers", id] });
    void qc.invalidateQueries({ queryKey: ["collection", id] });
  });
  const [sort, setSort] = useState<PaperSort>("paper_id");
  const finished = progress.status === "done";
  const papers = useQuery({ queryKey: ["papers", id, sort], queryFn: () => api.papers(id, sort), enabled: finished });
  const active = isActive(progress.status);

  if (loading) return <p role="status">Loading run {id}…</p>;
  if (error && progress.papers.length === 0) {
    return <p className="error-banner" role="alert">Could not load run {id}: {error}. <Link to="/runs">Back to runs</Link></p>;
  }
  return (
    <>
      <h1>Run {id}</h1>
      <p>
        <Badge spec={runStatusBadge(progress.status)}>{progress.status}</Badge>{" "}
        {active ? <span className="muted">{transport === "polling" ? "Live stream unavailable; checking every 2 seconds." : "Live progress."}</span> : null}{" "}
        {finished ? <a className="btn" href={api.exportUrl(id)} download>Download export.zip</a> : null}{" "}
        <Link to="/runs">All runs</Link>
      </p>
      {error ? <p className="error-banner" role="alert">Status refresh failed: {error}</p> : null}
      {progress.status === "failed" ? (
        <div className="error-banner" role="alert">
          <strong>This run failed.</strong> {progress.error ?? "No error message was recorded."}
        </div>
      ) : null}

      {active ? (
        <section aria-labelledby="matrix-heading">
          <h2 id="matrix-heading">Progress</h2>
          <StageMatrix progress={progress} runId={id} />
        </section>
      ) : progress.papers.length > 0 ? (
        <details>
          <summary>Stage matrix</summary>
          <StageMatrix progress={progress} runId={id} />
        </details>
      ) : null}

      {finished ? (
        <>
          <section aria-labelledby="papers-heading">
            <h2 id="papers-heading">Papers</h2>
            {papers.isPending ? <p role="status">Loading papers…</p> : null}
            {papers.isError ? <p className="error-banner" role="alert">Could not load papers: {papers.error.message}</p> : null}
            {papers.data && papers.data.length === 0 ? <p>This run has no papers.</p> : null}
            {papers.data && papers.data.length > 0 ? <PapersTable runId={id} rows={papers.data} sort={sort} onSort={setSort} /> : null}
          </section>
          <CollectionHeadline runId={id} />
        </>
      ) : null}
    </>
  );
}
