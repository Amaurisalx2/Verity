"""Language-model stages S2, S3, S5 and the S6 prose writers for one paper (plan 3.1).

Failure policy (plan failure matrix, invariant 10): an LLM error degrades the affected item to
`Cannot be assessed` with a note; an exhausted budget stops further model calls and keeps what exists.
"""

from __future__ import annotations

import time
from pathlib import Path

from sei.agents.claims import extract_claims
from sei.agents.evidence import CandidateFinding, map_evidence
from sei.agents.writers import write_questions, write_summary
from sei.config import Config
from sei.dossier.build import PaperAnalysis
from sei.ingest.index import BM25Index
from sei.llm.client import BudgetExceeded, LLMClient, LLMError
from sei.models import SourceIndex
from sei.verify.graph import build_graph
from sei.verify.verdicts import claim_verdict
from sei.verify.verification import verify_candidates


def _timed(log: list[dict], stage: str, started: float, **extra) -> None:
    log.append({"stage": stage, "seconds": round(time.monotonic() - started, 3), **extra})


def run_llm_stages(index: SourceIndex, paper_id: str, paper_root: Path, cfg: Config, llm: LLMClient,
                   analysis: PaperAnalysis) -> PaperAnalysis:
    """Fill `analysis` with claims, evidence edges, findings, verdicts, graph, questions and summary."""
    notes, log = analysis.notes, analysis.stage_log

    t = time.monotonic()
    try:
        cr = extract_claims(index, llm, cfg, paper_id)
    except BudgetExceeded as exc:
        notes.append(f"Claim extraction stopped: {exc}.")
        _timed(log, "S2", t, status="budget_exceeded")
        return analysis
    except LLMError as exc:
        notes.append(f"Claim extraction failed, so no claim could be assessed: {exc}")
        _timed(log, "S2", t, status="error", error=str(exc)[:300])
        return analysis
    analysis.claims = cr.claims
    _timed(log, "S2", t, status="done", claims=len(cr.claims), dropped=cr.dropped)
    if not cr.claims:
        notes.append("No claims could be extracted from the paper text.")
        return analysis

    t = time.monotonic()
    bm25 = BM25Index(index.units)
    candidates: list[CandidateFinding] = []
    evidence_dropped: list[str] = []
    stopped = False
    for claim in cr.claims:
        if stopped:
            break
        try:
            er = map_evidence(index, claim, llm, cfg, bm25)
        except BudgetExceeded as exc:
            notes.append(f"Evidence mapping stopped before claim {claim.claim_id}: {exc}.")
            stopped = True
            continue
        except LLMError as exc:
            notes.append(f"Evidence mapping failed for claim {claim.claim_id}: {exc}")
            continue
        analysis.edges += er.edges
        candidates += er.candidates
        evidence_dropped += er.dropped
    _timed(log, "S3", t, status="done", candidates=len(candidates), dropped=evidence_dropped)

    t = time.monotonic()
    vr = verify_candidates(candidates, cr.claims, index, paper_root, llm, cfg)
    analysis.findings = vr.findings
    notes += vr.notes
    _timed(log, "S5", t, status="done", verified=sum(f.status == "verified" for f in vr.findings),
           dropped=[f.dropped_reason for f in vr.findings if f.status == "dropped"])

    analysis.claim_verdicts = [claim_verdict(c, vr.findings) for c in cr.claims]
    analysis.graph = build_graph(paper_id, cr.claims, analysis.edges, vr.findings, index)

    t = time.monotonic()
    analysis.author_questions = write_questions(vr.findings, llm, cfg, paper_id)
    try:
        sr = write_summary(cr.claims, index, llm, cfg, paper_id)
        analysis.summary_text, analysis.summary_locators = sr.text or None, sr.locators
        notes += sr.notes
    except LLMError as exc:
        notes.append(f"The summary could not be generated: {exc}")
    _timed(log, "S6", t, status="done")
    return analysis
