import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import type { Relation } from "../../api/types";
import { recommendationData } from "../charts/chartData";

export function relationCounts(relations: Relation[]): Array<[string, number]> {
  const c = new Map<string, number>();
  for (const r of relations) c.set(r.type, (c.get(r.type) ?? 0) + 1);
  return [...c.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
}

export function CollectionHeadline({ runId }: { runId: string }) {
  const q = useQuery({ queryKey: ["collection", runId], queryFn: () => api.collection(runId) });
  return (
    <section className="card" aria-labelledby="coll-heading">
      <h2 id="coll-heading">Collection headline</h2>
      {q.isPending ? <p role="status">Loading collection summary…</p> : null}
      {q.isError ? <p className="error-banner" role="alert">Collection summary not available (HTTP {"status" in q.error ? String(q.error.status) : "error"}): {q.error.message}</p> : null}
      {q.data ? (
        <>
          <dl className="kv">
            <dt>Papers</dt><dd>{q.data.summary.paper_count}</dd>
            <dt>Recommendations</dt>
            <dd>{recommendationData(q.data.summary.recommendation_counts).filter((d) => d.value > 0).map((d) => `${d.name}: ${d.value}`).join("; ") || "none"}</dd>
            <dt>Mean coverage</dt><dd>{Math.round(q.data.summary.mean_coverage * 100)}% of claims independently verified (mean over papers)</dd>
            <dt>Relations</dt>
            <dd>{relationCounts(q.data.relations).map(([t, n]) => `${t.replace(/_/g, " ")}: ${n}`).join("; ") || "none"}</dd>
            <dt>Shared-data clusters</dt><dd>{q.data.summary.clusters.length}</dd>
          </dl>
          <p><Link to={`/run/${encodeURIComponent(runId)}/collection`}>Open the collection view</Link></p>
        </>
      ) : null}
    </section>
  );
}
