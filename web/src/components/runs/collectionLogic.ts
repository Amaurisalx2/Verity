import type { Relation } from "../../api/types";

export type TextPart = { text: string } | { locator: string };

/** `P01/paper.pdf#p1/abstract/para1`: paper id, slash, path, hash, anchor. Stops at whitespace, `;`, `,` and brackets. */
const LOCATOR_RE = /(?<![\w/#.-])[A-Za-z0-9][\w.-]*\/[^\s;,()[\]]*#[^\s;,()[\]]+/g;

/** Split free text into plain text and canonical locators (trailing sentence punctuation stays outside the locator). */
export function splitLocators(text: string): TextPart[] {
  const parts: TextPart[] = [];
  let last = 0;
  for (const m of text.matchAll(LOCATOR_RE)) {
    const raw = m[0];
    const locator = raw.replace(/[.:!?]+$/, "");
    const start = m.index ?? 0;
    if (start > last) parts.push({ text: text.slice(last, start) });
    parts.push({ locator });
    last = start + locator.length;
  }
  if (last < text.length) parts.push({ text: text.slice(last) });
  return parts;
}

export const paperIdOfLocator = (locator: string) => locator.split("/")[0];

/** Paper page route that opens the Evidence Explorer on `locator`. */
export function paperLocatorPath(runId: string, locator: string, paperId = paperIdOfLocator(locator)): string {
  return `/run/${encodeURIComponent(runId)}/paper/${encodeURIComponent(paperId)}?locator=${encodeURIComponent(locator)}`;
}

/** The sentence part describing what `claimId` reports, from "X reports <direction>; Y reports …". */
export function directionFor(explanation: string, claimId: string): string | null {
  const key = `${claimId} reports `;
  const i = explanation.indexOf(key);
  if (i < 0) return null;
  const rest = explanation.slice(i + key.length);
  const end = rest.search(/;|\.(\s|$)/);
  return (end < 0 ? rest : rest.slice(0, end)).trim() || null;
}

export const CONFLICT_TYPES: Relation["type"][] = ["conflict", "subgroup_difference"];
export const SHARED_TYPES: Relation["type"][] = ["identical_data", "overlapping_data", "same_source_cited"];

export interface ConflictSide {
  paper_id: string;
  claim_ids: string[];
  /** Canonical locators this relation cites in that paper, in citation order, without duplicates. */
  locators: string[];
  /** Direction text per claim id (the relation's explanation sentence about it). */
  directions: Array<{ claim_id: string; text: string }>;
}
export interface ConflictGroup { relation: Relation; sides: ConflictSide[] }

export function conflictGroups(relations: Relation[]): ConflictGroup[] {
  return relations
    .filter((r) => CONFLICT_TYPES.includes(r.type))
    .map((relation) => ({
      relation,
      sides: relation.paper_ids.map((pid) => {
        const claim_ids = relation.claim_ids.filter((c) => c.startsWith(`${pid}:`));
        const locators = [...new Set(relation.citations.filter((c) => c.locator.paper_id === pid).map((c) => c.locator.canonical))];
        const directions = claim_ids.flatMap((claim_id) => {
          const text = directionFor(relation.explanation, claim_id);
          return text ? [{ claim_id, text }] : [];
        });
        return { paper_id: pid, claim_ids, locators, directions };
      }),
    }));
}

/** Claim ids in relations are "P02:C03"; the claims endpoint may return either that or the bare "C03". */
export const claimMatches = (claimId: string, relationClaimId: string, paperId: string) =>
  claimId === relationClaimId || `${paperId}:${claimId}` === relationClaimId;

export interface ClusterEdge { a: string; b: string; types: Relation["type"][]; relation_ids: string[]; confidence: Relation["confidence"][] }
export interface ClusterNode { id: string; x: number; y: number; cluster: number }
export interface ClusterLayout {
  nodes: ClusterNode[];
  edges: Array<ClusterEdge & { ax: number; ay: number; bx: number; by: number }>;
  clusters: string[][];
  width: number;
  height: number;
}

/** Edges between papers from shared-data relations; a pair with several relations is one edge listing all types. */
export function sharedEdges(relations: Relation[]): ClusterEdge[] {
  const map = new Map<string, ClusterEdge>();
  for (const r of relations) {
    if (!SHARED_TYPES.includes(r.type)) continue;
    const ids = [...new Set(r.paper_ids)].sort();
    for (let i = 0; i < ids.length; i++) {
      for (let j = i + 1; j < ids.length; j++) {
        const key = `${ids[i]}\u0000${ids[j]}`;
        const e = map.get(key) ?? { a: ids[i], b: ids[j], types: [], relation_ids: [], confidence: [] };
        if (!e.types.includes(r.type)) e.types.push(r.type);
        e.relation_ids.push(r.relation_id);
        e.confidence.push(r.confidence);
        map.set(key, e);
      }
    }
  }
  return [...map.values()];
}

/** Connected components of the shared-data graph (singletons dropped), each sorted, biggest first. */
export function connectedClusters(edges: ClusterEdge[]): string[][] {
  const parent = new Map<string, string>();
  const find = (x: string): string => {
    let r = x;
    while ((parent.get(r) ?? r) !== r) r = parent.get(r) as string;
    parent.set(x, r);
    return r;
  };
  for (const e of edges) {
    for (const x of [e.a, e.b]) if (!parent.has(x)) parent.set(x, x);
    parent.set(find(e.a), find(e.b));
  }
  const groups = new Map<string, string[]>();
  for (const x of parent.keys()) {
    const r = find(x);
    groups.set(r, [...(groups.get(r) ?? []), x]);
  }
  return [...groups.values()].map((g) => g.sort()).sort((a, b) => b.length - a.length || a[0].localeCompare(b[0]));
}

/** Place each cluster on its own circle, clusters left to right. Coordinates are SVG user units. */
export function layoutClusters(relations: Relation[], nodeHalfWidth = 50): ClusterLayout {
  const edges = sharedEdges(relations);
  const clusters = connectedClusters(edges);
  const nodes: ClusterNode[] = [];
  let x0 = 20;
  let height = 120;
  clusters.forEach((members, k) => {
    const r = members.length <= 2 ? 50 : Math.max(80, 30 * members.length);
    const cx = x0 + r + nodeHalfWidth;
    const cy = r + 50;
    members.forEach((id, i) => {
      const ang = -Math.PI / 2 + (2 * Math.PI * i) / members.length;
      nodes.push({ id, cluster: k, x: Math.round(cx + r * Math.cos(ang)), y: Math.round(cy + r * Math.sin(ang)) });
    });
    x0 = cx + r + nodeHalfWidth + 30;
    height = Math.max(height, 2 * r + 100);
  });
  const at = new Map(nodes.map((n) => [n.id, n]));
  return {
    nodes, clusters, width: Math.max(x0, 200), height,
    edges: edges.map((e) => ({ ...e, ax: at.get(e.a)!.x, ay: at.get(e.a)!.y, bx: at.get(e.b)!.x, by: at.get(e.b)!.y })),
  };
}

export const typeLabel = (t: string) => t.replace(/_/g, " ");
