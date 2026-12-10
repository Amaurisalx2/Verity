"""S3 evidence mapping: one claim investigator agent per claim. Code picks the starting candidates; the agent may search, read
more units and consult the deterministic checks before it proposes edges. Edges to units the agent was never shown are dropped.
The provisional reasoning is logged by the client and never used as a verdict (that is S5's rubric)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable

from sei.agents.context import cap_units, section_categories
from sei.agents.runtime import Reporter, Workspace, run_agent
from sei.config import Config
from sei.ingest.index import BM25Index
from sei.llm.client import LLMClient, LLMError
from sei.llm.prompts import evidence as prompt
from sei.llm.schemas import InvestigatorStep
from sei.models import CheckResult, Claim, EvidenceEdge, SourceIndex, SourceUnit
from sei.verify.check_findings import linked_claims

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
    trace: list[dict] = field(default_factory=list)  # the investigator's steps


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


SECOND_OPINION_NOTE = (
    "A first investigator found no usable evidence for this claim. Look harder before you give up: search for the numbers and key "
    "terms of the claim, read the tables and figure captions, check the methods and the discussion, and consult the checks. If the "
    "paper really holds nothing that bears on the claim, finish with no edges.")


def map_evidence(index: SourceIndex, claim: Claim, llm: LLMClient, cfg: Config, bm25: BM25Index, *,
                 checks: Callable[[], list[CheckResult]] | None = None, report: Reporter | None = None,
                 second_opinion: bool = False) -> EvidenceResult:
    """One claim investigator. It starts from the candidate units, may search, read units and consult the deterministic checks,
    and finishes with edges. Every edge must cite a unit the agent was shown. Raises LLMError subclasses; the caller marks this
    claim `Cannot be assessed`."""
    cands = cap_units(candidate_units(index, claim, bm25))
    res = EvidenceResult()
    if not cands and second_opinion is False and not bm25.search(claim.text, k=1):
        res.dropped.append(f"no candidate units for claim {claim.claim_id}")
        return res
    ws = Workspace(index=index, bm25=bm25, checks=checks or (lambda: []))
    ws.show(cands)

    def related(c: CheckResult) -> bool:
        return claim.claim_id in linked_claims(c, [claim], by_location=True)

    tools = {"search": lambda st: ws.search(st.query, _EVIDENCE_KINDS), "read": lambda st: ws.read(st.unit_id),
             "checks": lambda st: ws.related_checks(related)}
    name = f"{'second-opinion ' if second_opinion else ''}investigator {claim.claim_id}"
    if report:
        report.spawned("investigator", claim.claim_id, ("Second opinion on " if second_opinion else "Investigating ") + claim.text[:90])
    request = prompt.build(claim, cands, note=SECOND_OPINION_NOTE if second_opinion else "",
                           effort="high" if second_opinion else "low")
    try:
        final, trace = run_agent(llm, request, InvestigatorStep, tools, max_steps=cfg.agents.investigator_steps,
                                 agent="investigator", instance=claim.claim_id,
                                 on_step=(lambda n, st: report.step("investigator", claim.claim_id, n, st.action,
                                                                    st.query or st.unit_id or st.thought[:80])) if report else None)
    except LLMError as exc:
        if report:
            report.finished("investigator", claim.claim_id, "failed", str(exc)[:120], 0)
        raise
    seen: set[tuple[str, str]] = set()
    for e in final.edges:
        unit = index.get_unit(e.unit_id) if e.unit_id in ws.seen else None
        if unit is None:
            res.dropped.append(f"edge cites {e.unit_id!r}, which {name} was not shown")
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
    res.trace = trace
    if report:
        report.finished("investigator", claim.claim_id, "evidence" if res.edges else "nothing found",
                        f"{len(res.edges)} edge(s) after {len(trace)} step(s)", len(trace))
    return res
