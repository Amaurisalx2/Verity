"""Stages S4a (deterministic checks), S2, S3, S5 and the S6 prose writers for one paper (plan 3.1).

Failure policy (plan failure matrix, invariant 10): an LLM error degrades the affected item to
`Cannot be assessed` with a note; an exhausted budget stops further model calls and keeps what exists.
"""

from __future__ import annotations

import time
from pathlib import Path

from sei.agents.claims import extract_claims
from sei.agents.evidence import CandidateFinding, map_evidence
from sei.agents.writers import write_questions, write_summary
from sei.agents.planner import plan_recompute
from sei.checks import run_stat_checks
from sei.checks.data_recompute import run_integrity, run_plan
from sei.config import Config
from sei.dossier.build import PaperAnalysis
from sei.ingest.index import BM25Index
from sei.llm.client import BudgetExceeded, LLMClient, LLMError
from sei.models import Claim, EvidenceEdge, Finding, SourceIndex
from sei.verify.check_findings import findings_from_checks
from sei.verify.graph import build_graph
from sei.verify.verdicts import claim_verdict
from sei.verify.verification import number_findings, verify_candidates


def _timed(log: list[dict], stage: str, started: float, **extra) -> None:
    log.append({"stage": stage, "seconds": round(time.monotonic() - started, 3), **extra})


def run_check_stage(index: SourceIndex, cfg: Config, analysis: PaperAnalysis) -> None:
    """S4a: statistical and arithmetic checks. Needs no model, so it also runs with `--no-llm`."""
    t = time.monotonic()
    try:
        analysis.checks = run_stat_checks(index, cfg)
    except Exception as exc:  # noqa: BLE001 - invariant 10: degrade, never abort the paper
        analysis.notes.append(f"Statistical and arithmetic checks failed: {type(exc).__name__}: {exc}")
        _timed(analysis.stage_log, "S4a", t, status="error", error=f"{type(exc).__name__}: {exc}"[:300])
        return
    c = analysis.checks
    _timed(analysis.stage_log, "S4a", t, status="done", checks=len(c),
           passed=sum(x.outcome == "pass" for x in c), failed=sum(x.outcome == "fail" for x in c),
           not_applicable=sum(x.outcome == "not_applicable" for x in c), errors=sum(x.outcome == "error" for x in c))


def run_data_stage(index: SourceIndex, paper_root: Path, cfg: Config, llm: LLMClient | None,
                   analysis: PaperAnalysis) -> None:
    """S4b: integrity checks always (no model); recomputation of reported values when a model can write the plan."""
    if not any(p.error is None for p in index.data_profiles):
        return
    t = time.monotonic()
    before = len(analysis.checks)
    extra: dict = {}
    try:
        analysis.checks += run_integrity(index, paper_root, cfg)
        if llm is None:
            analysis.notes.append("Data recomputation was skipped (--no-llm): no plan mapping reported values to "
                                  "the data could be written. Only data integrity checks ran.")
        else:
            targets, dropped = plan_recompute(index, paper_root, llm, index.paper_id)
            extra = {"targets": len(targets), "dropped": dropped}
            analysis.checks += run_plan(targets, index, paper_root, cfg)
    except BudgetExceeded as exc:
        analysis.notes.append(f"Data recomputation stopped: {exc}.")
        extra = {"status_detail": "budget_exceeded"}
    except LLMError as exc:
        analysis.notes.append(f"Data recomputation could not be planned: {exc}")
        extra = {"status_detail": "planner_error", "error": str(exc)[:300]}
    except Exception as exc:  # noqa: BLE001 - invariant 10: degrade, never abort the paper
        analysis.notes.append(f"Data checks failed: {type(exc).__name__}: {exc}")
        extra = {"status_detail": "error", "error": f"{type(exc).__name__}: {exc}"[:300]}
    new = analysis.checks[before:]
    _timed(analysis.stage_log, "S4b", t, status="done", checks=len(new), passed=sum(c.outcome == "pass" for c in new),
           failed=sum(c.outcome == "fail" for c in new),
           not_applicable=sum(c.outcome == "not_applicable" for c in new), **extra)


def combine_findings(index: SourceIndex, paper_root: Path, cfg: Config, analysis: PaperAnalysis,
                     claims: list[Claim], llm_findings: list[Finding]) -> None:
    """Merge check-derived findings (S5 step 1) with the model-derived ones, number them once, and record the
    code-derived evidence edges. Check findings come first: they are the independently verified ones."""
    check_findings = findings_from_checks(analysis.checks, claims, index, paper_root, cfg)
    merged = check_findings + llm_findings
    number_findings(merged)
    analysis.findings = merged
    n = 0
    for f in check_findings:
        if f.status != "verified":
            continue
        for claim_id in f.claim_ids:
            for cite in f.citations:
                n += 1
                analysis.edges.append(EvidenceEdge(
                    edge_id=f"E-K-{n:03d}", paper_id=f.paper_id, src=claim_id, dst=cite.locator.canonical,
                    relation="verified_by" if f.class_ == "confirmation" else "contradicted_by",
                    locators=[cite.locator], origin="code"))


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
        combine_findings(index, paper_root, cfg, analysis, [], [])
        return analysis
    except LLMError as exc:
        notes.append(f"Claim extraction failed, so no claim could be assessed: {exc}")
        _timed(log, "S2", t, status="error", error=str(exc)[:300])
        combine_findings(index, paper_root, cfg, analysis, [], [])
        return analysis
    analysis.claims = cr.claims
    _timed(log, "S2", t, status="done", claims=len(cr.claims), dropped=cr.dropped)
    if not cr.claims:
        notes.append("No claims could be extracted from the paper text.")
        combine_findings(index, paper_root, cfg, analysis, [], [])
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
    combine_findings(index, paper_root, cfg, analysis, cr.claims, vr.findings)
    notes += vr.notes
    _timed(log, "S5", t, status="done", verified=sum(f.status == "verified" for f in analysis.findings),
           dropped=[f.dropped_reason for f in analysis.findings if f.status == "dropped"])

    analysis.claim_verdicts = [claim_verdict(c, analysis.findings) for c in cr.claims]
    analysis.graph = build_graph(paper_id, cr.claims, analysis.edges, analysis.findings, index)

    t = time.monotonic()
    analysis.author_questions = write_questions(analysis.findings, llm, cfg, paper_id)
    try:
        sr = write_summary(cr.claims, index, llm, cfg, paper_id)
        analysis.summary_text, analysis.summary_locators = sr.text or None, sr.locators
        notes += sr.notes
    except LLMError as exc:
        notes.append(f"The summary could not be generated: {exc}")
    _timed(log, "S6", t, status="done")
    return analysis
