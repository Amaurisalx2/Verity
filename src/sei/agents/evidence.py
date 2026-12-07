"""S3 evidence mapping (plan S3): candidate selection by code, edges proposed by the strong model.

The model only sees at most 15 candidate units per claim. Edges to units outside the candidate set are
dropped. The provisional reasoning is logged by the client and never used as a verdict (that is S5's rubric).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sei.agents.context import section_categories
from sei.config import Config
from sei.ingest.index import BM25Index
from sei.llm.client import LLMClient
from sei.llm.prompts import evidence as prompt
from sei.llm.schemas import EvidenceOutput
from sei.models import Claim, EvidenceEdge, SourceIndex, SourceUnit

MAX_CANDIDATES = 15
_REF = re.compile(r"\b(Table|Figure|Fig\.?)\s+(S?\d+[A-Za-z]?)", re.IGNORECASE)
_EVIDENCE_KINDS = {"paragraph", "caption", "table", "figure"}


@dataclass
class CandidateFinding:
    """An edge the model proposed, before validation, entailment and rubric steps (plan S5)."""

    claim_id: str
    relation: str  # supported_by | contradicted_by | qualified_by
    unit: SourceUnit
    quote: str | None
    values: dict[str, float]
    title: str
    statement: str


@dataclass
class EvidenceResult:
    edges: list[EvidenceEdge] = field(default_factory=list)
    candidates: list[CandidateFinding] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)


def _cross_references(index: SourceIndex, claim: Claim) -> list[SourceUnit]:
    texts = [claim.text]
    for loc in claim.locators:
        u = index.get_unit(loc.canonical)
        if u:
            texts.append(u.text)
    found: list[SourceUnit] = []
    for m in _REF.finditer(" ".join(texts)):
        kind = "figure" if m.group(1).lower().startswith("fig") else "table"
        ident = m.group(2)
        for u in index.units:
            if u.kind == kind and (u.locator.table_id if kind == "table" else u.locator.figure_id) == ident:
                found.append(u)
            elif u.kind == "caption" and (u.structured or {}).get("label") == ident and \
                    (u.structured or {}).get("caption_of", "").startswith(kind[:3]):
                found.append(u)
    return found


def candidate_units(index: SourceIndex, claim: Claim, bm25: BM25Index) -> list[SourceUnit]:
    """Explicit cross-references first, then BM25 hits interleaved with the best methods units."""
    own = {loc.canonical for loc in claim.locators}
    cats = section_categories(index)
    chosen: list[SourceUnit] = []

    def add(u: SourceUnit | None) -> None:
        if u and u.unit_id not in own and u.kind in _EVIDENCE_KINDS and u not in chosen \
                and len(chosen) < MAX_CANDIDATES:
            chosen.append(u)

    for u in _cross_references(index, claim):
        add(u)
    hits = [index.get_unit(i) for i, _ in bm25.search(claim.text, k=MAX_CANDIDATES, kinds=_EVIDENCE_KINDS)]
    methods = [index.get_unit(i) for i, _ in bm25.search(claim.text, k=40, kinds={"paragraph"})
               if cats.get((index.get_unit(i).locator.section or "")) == "methods"][:3]
    for a, b in zip(hits + [None] * len(methods), methods + [None] * len(hits)):
        add(a)
        add(b)
    return chosen


def map_evidence(index: SourceIndex, claim: Claim, llm: LLMClient, cfg: Config, bm25: BM25Index) -> EvidenceResult:
    """Raises LLMError subclasses; the caller marks this claim `Cannot be assessed`."""
    cands = candidate_units(index, claim, bm25)
    res = EvidenceResult()
    if not cands:
        res.dropped.append(f"no candidate units for claim {claim.claim_id}")
        return res
    by_id = {u.unit_id: u for u in cands}
    out = llm.complete(prompt.build(claim, cands), EvidenceOutput)
    seen: set[tuple[str, str]] = set()
    for e in out.edges:
        unit = by_id.get(e.unit_id)
        if unit is None:
            res.dropped.append(f"edge cites {e.unit_id!r}, which was not a candidate for {claim.claim_id}")
            continue
        if (e.unit_id, e.relation) in seen:
            res.dropped.append(f"duplicate {e.relation} edge to {e.unit_id}")
            continue
        seen.add((e.unit_id, e.relation))
        res.edges.append(EvidenceEdge(
            edge_id=f"E-{claim.claim_id}-{len(res.edges) + 1:02d}", paper_id=claim.paper_id, src=claim.claim_id,
            dst=unit.unit_id, relation=e.relation, locators=[unit.locator], origin="llm"))
        res.candidates.append(CandidateFinding(
            claim_id=claim.claim_id, relation=e.relation, unit=unit, quote=e.quote,
            values={v.name: v.value for v in e.values}, title=" ".join(e.title.split()[:cfg.dossier.finding_title_max_words]),
            statement=e.statement.strip()))
    return res
