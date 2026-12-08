import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import { CoverageByPaperChart, RecommendationChart, VerdictsByPaperChart } from "../components/charts";
import { ClusterView } from "../components/runs/ClusterView";
import { ConflictCards } from "../components/runs/ConflictCards";
import { LocatorText } from "../components/runs/LocatorText";
import "../components/runs/runs.css";

function TextList({ runId, items }: { runId: string; items: string[] }) {
  if (items.length === 0) return <p>None reported.</p>;
  return <ul className="summary-list">{items.map((t, i) => <li key={i}><LocatorText runId={runId} text={t} /></li>)}</ul>;
}

export function CollectionPage() {
  const { id = "" } = useParams();
  const coll = useQuery({ queryKey: ["collection", id], queryFn: () => api.collection(id) });
  const papers = useQuery({ queryKey: ["papers", id, "paper_id"], queryFn: () => api.papers(id, "paper_id") });
  const back = <Link to={`/run/${encodeURIComponent(id)}`}>Back to run {id}</Link>;

  if (coll.isPending) return <p role="status">Loading collection summary…</p>;
  if (coll.isError) return <p className="error-banner" role="alert">Could not load the collection summary: {coll.error.message}. {back}</p>;
  const { summary, relations } = coll.data;

  return (
    <>
      <p>{back}</p>
      <h1>Collection of {summary.paper_count} papers</h1>
      <p className="muted">Locators in the text are links: each opens the paper page on that source.</p>
      {summary.notes.length > 0 ? (
        <ul className="summary-list">{summary.notes.map((n, i) => <li key={i}><LocatorText runId={id} text={n} /></li>)}</ul>
      ) : null}

      <section aria-labelledby="s-conflicts">
        <h2 id="s-conflicts">Conflicting findings</h2>
        <TextList runId={id} items={summary.conflicting_findings} />
        <h3>Conflicts side by side</h3>
        <ConflictCards runId={id} relations={relations} />
      </section>

      <section aria-labelledby="s-shared">
        <h2 id="s-shared">Shared data and independence</h2>
        <TextList runId={id} items={summary.shared_data} />
        <h3>Clusters of papers that share data</h3>
        <ClusterView runId={id} relations={relations} />
      </section>

      <section aria-labelledby="s-needed">
        <h2 id="s-needed">Evidence still needed</h2>
        <TextList runId={id} items={summary.evidence_needed} />
      </section>

      <section aria-labelledby="s-cross">
        <h2 id="s-cross">Cross-cutting reporting issues</h2>
        <TextList runId={id} items={summary.cross_cutting_issues} />
      </section>

      <section aria-labelledby="s-charts">
        <h2 id="s-charts">Charts</h2>
        <RecommendationChart counts={summary.recommendation_counts} />
        {papers.isPending ? <p role="status">Loading per-paper figures…</p> : null}
        {papers.isError ? <p className="error-banner" role="alert">Could not load per-paper figures: {papers.error.message}</p> : null}
        {papers.data && papers.data.length > 0 ? (
          <>
            <CoverageByPaperChart rows={papers.data} />
            <VerdictsByPaperChart rows={papers.data} />
          </>
        ) : null}
      </section>
    </>
  );
}
