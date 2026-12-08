import { Link } from "react-router-dom";
import type { Relation } from "../../api/types";
import { layoutClusters, typeLabel } from "./collectionLogic";
import "./runs.css";

const DASH: Record<string, string | undefined> = { identical_data: undefined, overlapping_data: "10 5", same_source_cited: "2 5" };
const W = 100;
const H = 32;

/** Papers joined by shared-data relations. Line style (solid, dashed, dotted) and the list below carry the relation type. */
export function ClusterView({ runId, relations }: { runId: string; relations: Relation[] }) {
  const layout = layoutClusters(relations, W / 2);
  if (layout.nodes.length === 0) return <p>No papers share data, so there are no clusters.</p>;
  return (
    <div>
      <div style={{ overflowX: "auto" }}>
        <svg className="cluster-svg" width={layout.width} height={layout.height} viewBox={`0 0 ${layout.width} ${layout.height}`} role="group" aria-label="Shared-data clusters">
          {layout.clusters.map((members, k) => {
            const ns = layout.nodes.filter((n) => n.cluster === k);
            const minX = Math.min(...ns.map((n) => n.x)) - W / 2 - 14;
            const maxX = Math.max(...ns.map((n) => n.x)) + W / 2 + 14;
            const minY = Math.min(...ns.map((n) => n.y)) - H / 2 - 22;
            const maxY = Math.max(...ns.map((n) => n.y)) + H / 2 + 12;
            return (
              <g key={k}>
                <rect x={minX} y={minY} width={maxX - minX} height={maxY - minY} rx={12} fill="none" stroke="#8a93a6" strokeDasharray="1 4" />
                <text x={minX + 8} y={minY + 15} fontSize={12} fill="currentColor">Cluster {k + 1}: {members.length} papers, one source of evidence</text>
              </g>
            );
          })}
          {layout.edges.map((e) => (
            <line key={`${e.a}-${e.b}`} x1={e.ax} y1={e.ay} x2={e.bx} y2={e.by} stroke="currentColor" strokeWidth={2}
              strokeDasharray={DASH[e.types[0]]}>
              <title>{`${e.a} and ${e.b}: ${e.types.map(typeLabel).join(", ")}`}</title>
            </line>
          ))}
          {layout.nodes.map((n) => (
            <Link key={n.id} to={`/run/${encodeURIComponent(runId)}/paper/${encodeURIComponent(n.id)}`} aria-label={`Open paper ${n.id}`}>
              <rect className="node" x={n.x - W / 2} y={n.y - H / 2} width={W} height={H} rx={6} fill="var(--surface)" stroke="currentColor" strokeWidth={2} />
              <text x={n.x} y={n.y + 5} textAnchor="middle" fontSize={14} fontWeight={700} fill="currentColor">{n.id}</text>
            </Link>
          ))}
        </svg>
      </div>
      <p className="muted">Line style: solid = identical data, dashed = overlapping data, dotted = same source cited. Each line is also listed below.</p>
      <ul className="summary-list">
        {layout.edges.map((e) => (
          <li key={`${e.a}-${e.b}`}>
            <strong>{e.a}</strong> &harr; <strong>{e.b}</strong>: {e.types.map(typeLabel).join(", ")}
            {" "}<span className="muted">({e.relation_ids.join(", ")}; confidence {[...new Set(e.confidence)].join("/")})</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
