import type { EvidenceEdge, EvidenceGraph, GraphNode } from "../../api/types";
import type { CitationRef } from "../../state/ActiveLocator";

export type NodeType = GraphNode["node_type"];
export type Relation = EvidenceEdge["relation"];

type EdgeLike = Pick<EvidenceEdge, "src" | "dst" | "relation">;
type GraphLike = { nodes: Pick<GraphNode, "node_id" | "node_type">[]; edges: EdgeLike[] };

/** Claims that depend on `nodeId`: walk edges toward claims (edge.src is the claim, edge.dst the evidence). Mirrors impacted_claims in sei/verify/graph.py. */
export function impactedClaims(graph: GraphLike, nodeId: string): Set<string> {
  const claimIds = new Set(graph.nodes.filter((n) => n.node_type === "claim").map((n) => n.node_id));
  const bySrcOf = new Map<string, string[]>();
  for (const e of graph.edges) {
    const list = bySrcOf.get(e.dst);
    if (list) list.push(e.src);
    else bySrcOf.set(e.dst, [e.src]);
  }
  const found = new Set<string>();
  const seen = new Set<string>();
  const todo = [nodeId];
  while (todo.length) {
    const cur = todo.pop() as string;
    if (seen.has(cur)) continue;
    seen.add(cur);
    if (claimIds.has(cur)) found.add(cur);
    todo.push(...(bySrcOf.get(cur) ?? []));
  }
  return found;
}

/** True for canonical locator strings such as `P1/paper.pdf#p3/...`. */
export function looksLikeLocator(id: string): boolean {
  return /^[^/#\s]+\/[^#\s][^#]*#\S+$/.test(id);
}

export const COL_X = { claim: 0, evidence: 420 } as const;
export const ROW_GAP = 96;

export interface Placed {
  node_id: string;
  x: number;
  y: number;
}

/** Deterministic two-column layout. Claims keep their order; evidence nodes sort by the mean row of the claims they serve. */
export function layoutGraph(graph: Pick<EvidenceGraph, "nodes"> & { edges: EdgeLike[] }): Placed[] {
  const claims = graph.nodes.filter((n) => n.node_type === "claim");
  const evidence = graph.nodes.filter((n) => n.node_type !== "claim");
  const claimRow = new Map(claims.map((c, i) => [c.node_id, i]));
  const key = (id: string, original: number) => {
    const rows = graph.edges.filter((e) => e.dst === id && claimRow.has(e.src)).map((e) => claimRow.get(e.src) as number);
    return { mean: rows.length ? rows.reduce((a, b) => a + b, 0) / rows.length : Number.POSITIVE_INFINITY, original };
  };
  const ordered = evidence
    .map((n, i) => ({ n, k: key(n.node_id, i) }))
    .sort((a, b) => a.k.mean - b.k.mean || a.k.original - b.k.original)
    .map((x) => x.n);
  return [
    ...claims.map((n, i) => ({ node_id: n.node_id, x: COL_X.claim, y: i * ROW_GAP })),
    ...ordered.map((n, i) => ({ node_id: n.node_id, x: COL_X.evidence, y: i * ROW_GAP })),
  ];
}

export type NodeStatus = "contradicted" | "qualified" | "supported" | "linked" | "isolated";

/** Status of a node from the edges it takes part in: a contradicting edge wins over a qualifying one over supporting. */
export function nodeStatus(graph: GraphLike, nodeId: string): NodeStatus {
  const rels = graph.edges.filter((e) => e.src === nodeId || e.dst === nodeId).map((e) => e.relation);
  if (!rels.length) return "isolated";
  if (rels.includes("contradicted_by")) return "contradicted";
  if (rels.includes("qualified_by")) return "qualified";
  if (rels.includes("supported_by")) return "supported";
  return "linked";
}

const ROLE: Record<Relation, CitationRef["role"]> = {
  supported_by: "supports",
  contradicted_by: "contradicts",
  qualified_by: "context",
  depends_on: "context",
  computed_from: "computation",
  verified_by: "context",
};

export function relationRole(r: Relation): CitationRef["role"] {
  return ROLE[r];
}

/** Citation to activate for a clicked graph node, or null when the node id is not a canonical locator. */
export function citationForNode(graph: GraphLike, node: Pick<GraphNode, "node_id" | "label">): CitationRef | null {
  if (!looksLikeLocator(node.node_id)) return null;
  const edge = graph.edges.find((e) => e.dst === node.node_id);
  return { locator: node.node_id, role: edge ? relationRole(edge.relation) : undefined, label: node.label };
}
