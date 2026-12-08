"""Impact analysis (product spec 8.3): when a source turns out to be unreliable (a table the parser misread, a data
file that was replaced), find everything that depends on it, so affected findings and verdicts are reopened and no stale
conclusion is left in the dossier unmarked."""

from __future__ import annotations

from dataclasses import dataclass, field

from sei.models import Claim, EvidenceGraph, Finding
from sei.verify.graph import impacted_claims


@dataclass
class Impact:
    source: str
    findings: list[str] = field(default_factory=list)  # finding ids
    claims: list[str] = field(default_factory=list)  # claim ids
    nodes: list[str] = field(default_factory=list)  # graph node ids that sit on the source


def depends_on(locator: str, source: str) -> bool:
    """True when `locator` is the source, lies inside it, or contains it (a cell inside a table, a table cell and its table)."""
    if locator == source or locator.startswith(source + "/") or source.startswith(locator + "/"):
        return True
    return "#" not in source and locator.startswith(source + "#")  # a whole file


def impact_of(source: str, findings: list[Finding], claims: list[Claim], graph: EvidenceGraph | None) -> Impact:
    hit = [f for f in findings if f.status != "dropped" and any(depends_on(c.locator.canonical, source) for c in f.citations)]
    nodes = [n.node_id for n in (graph.nodes if graph else []) if depends_on(n.node_id, source)]
    affected = {cid for f in hit for cid in f.claim_ids}
    affected |= {c.claim_id for c in claims if any(depends_on(l.canonical, source) for l in c.locators)}
    if graph:
        for n in nodes:
            affected |= impacted_claims(graph, n)
    order = {c.claim_id: i for i, c in enumerate(claims)}
    return Impact(source=source, findings=[f.finding_id for f in hit], nodes=sorted(nodes),
                  claims=sorted(affected, key=lambda c: order.get(c, 10**6)))
