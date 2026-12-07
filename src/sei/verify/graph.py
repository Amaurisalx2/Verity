"""Evidence graph assembly and impact analysis (plan 5.5)."""

from __future__ import annotations

from sei.models import Claim, EvidenceEdge, EvidenceGraph, Finding, GraphNode, SourceIndex
from sei.models.graph import NodeType

_NODE_TYPE: dict[str, NodeType] = {
    "paragraph": "section", "caption": "section", "heading": "section", "table": "table", "table_cell": "table",
    "figure": "figure", "code_block": "code_file", "data_cell": "dataset",
}


def build_graph(paper_id: str, claims: list[Claim], edges: list[EvidenceEdge], findings: list[Finding],
                index: SourceIndex) -> EvidenceGraph:
    """Claims plus the edges that carry at least one verified finding; dropped and unverified edges stay out."""
    verified = {(cid, c.locator.canonical) for f in findings if f.status == "verified"
                for cid in f.claim_ids for c in f.citations}
    kept = [e for e in edges if (e.src, e.dst) in verified]
    nodes = [GraphNode(node_id=c.claim_id, node_type="claim", label=c.text[:80]) for c in claims]
    seen = {n.node_id for n in nodes}
    for e in kept:
        if e.dst not in seen:
            unit = index.get_unit(e.dst)
            nodes.append(GraphNode(node_id=e.dst, node_type=_NODE_TYPE.get(unit.kind if unit else "", "section"),
                                   label=(unit.text[:80] if unit else e.dst)))
            seen.add(e.dst)
    return EvidenceGraph(paper_id=paper_id, nodes=nodes, edges=kept)


def impacted_claims(graph: EvidenceGraph, node_id: str) -> set[str]:
    """Claims reachable by walking edges toward claims, i.e. every claim that depends on `node_id`."""
    claim_ids = {n.node_id for n in graph.nodes if n.node_type == "claim"}
    found: set[str] = set()
    todo, seen = [node_id], set()
    while todo:
        cur = todo.pop()
        if cur in seen:
            continue
        seen.add(cur)
        if cur in claim_ids:
            found.add(cur)
        todo.extend(e.src for e in graph.edges if e.dst == cur)
    return found
