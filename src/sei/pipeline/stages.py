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
from sei.agents.methodology import audit_methodology
from sei.agents.planner import plan_recompute
from sei.checks import run_stat_checks
from sei.checks.code_check import run_code_stage
from sei.checks.data_recompute import run_integrity, run_plan
from sei.config import Config
from sei.dossier.build import PaperAnalysis
from sei.ingest.index import BM25Index
from sei.llm.client import BudgetExceeded, LLMClient, LLMError
from sei.models import Claim, EvidenceEdge, Finding, PaperManifest, SourceIndex
from sei.verify.check_findings import findings_from_checks
from sei.verify.concerns import concern_findings
from sei.verify.guardian import apply_dispositions
from sei.verify.guard import PageBudget, parser_guard
from sei.verify.skeptic import run_skeptic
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


def run_code_checks(pm: PaperManifest, index: SourceIndex, cfg: Config, llm: LLMClient | None, logs_dir: Path,
                    options: dict, analysis: PaperAnalysis) -> None:
    """S4c: static code review always; sandbox execution unless disabled or unavailable."""
    if not any(f.cls == "code" for f in pm.files):
        return
    t = time.monotonic()
    try:
        stage = run_code_stage(pm, index, cfg, llm, logs_dir, options)
    except Exception as exc:  # noqa: BLE001 - invariant 10: degrade, never abort the paper
        analysis.notes.append(f"Code checks failed: {type(exc).__name__}: {exc}")
        _timed(analysis.stage_log, "S4c", t, status="error", error=f"{type(exc).__name__}: {exc}"[:300])
        return
    analysis.checks += stage.results
    analysis.notes += stage.notes
    c = stage.results
    _timed(analysis.stage_log, "S4c", t, status="done", checks=len(c), passed=sum(x.outcome == "pass" for x in c),
           failed=sum(x.outcome == "fail" for x in c), not_run=sum(x.outcome == "not_run" for x in c), **stage.detail)


def combine_findings(index: SourceIndex, paper_root: Path, cfg: Config, analysis: PaperAnalysis,
                     claims: list[Claim], llm_findings: list[Finding], llm: LLMClient | None = None,
                     logs_dir: Path | None = None) -> None:
    """Merge check-derived findings (S5 step 1) with the model-derived ones, apply the parser-agreement guard and
    the skeptic pass (S5 steps 4 and 5), number them once, and record the code-derived evidence edges. Check
    findings come first: they are the independently verified ones."""
    check_findings = findings_from_checks(analysis.checks, claims, index, paper_root, cfg)
    merged = check_findings + llm_findings
    budget = PageBudget(cfg.budgets.max_vision_pages_per_paper)
    t = time.monotonic()
    before = sum(f.class_ == "verified_discrepancy" and f.status == "verified" for f in merged)
    parser_guard(merged, index, paper_root, llm, budget, logs_dir, analysis.notes)
    after_guard = sum(f.class_ == "verified_discrepancy" and f.status == "verified" for f in merged)
    run_skeptic(merged, index, paper_root, llm, cfg, budget, logs_dir, analysis.notes)
    outcomes = [f.validation.skeptic for f in merged]
    _timed(analysis.stage_log, "S5-guard-skeptic", t, status="done", demoted_by_guard=before - after_guard,
           skeptic={o: outcomes.count(o) for o in ("upheld", "weakened", "overturned")})
    number_findings(merged)
    analysis.findings = merged
    n = 0
    for f in check_findings:
        if f.status != "verified" or f.class_ not in ("confirmation", "verified_discrepancy"):
            continue
        for claim_id in f.claim_ids:
            for cite in f.citations:
                n += 1
                analysis.edges.append(EvidenceEdge(
                    edge_id=f"E-K-{n:03d}", paper_id=f.paper_id, src=claim_id, dst=cite.locator.canonical,
                    relation="verified_by" if f.class_ == "confirmation" else "contradicted_by",
                    locators=[cite.locator], origin="code"))


def stage_claims(index: SourceIndex, paper_id: str, cfg: Config, llm: LLMClient, analysis: PaperAnalysis):
    """S2: claim extraction. Returns the extraction result, or None after recording why no claim exists."""
    notes, log = analysis.notes, analysis.stage_log
    if analysis.expired():
        notes.append("The time budget for this paper was used up before the model stages started, so no claim was "
                     "extracted or assessed.")
        _timed(log, "S2", time.monotonic(), status="time_budget_exceeded")
        return None
    t = time.monotonic()
    try:
        cr = extract_claims(index, llm, cfg, paper_id)
    except BudgetExceeded as exc:
        notes.append(f"Claim extraction stopped: {exc}.")
        _timed(log, "S2", t, status="budget_exceeded")
        return None
    except LLMError as exc:
        notes.append(f"Claim extraction failed, so no claim could be assessed: {exc}")
        _timed(log, "S2", t, status="error", error=str(exc)[:300])
        return None
    _timed(log, "S2", t, status="done", claims=len(cr.claims), dropped=cr.dropped)
    if not cr.claims:
        notes.append("No claims could be extracted from the paper text.")
        return None
    return cr


def stage_methodology(index: SourceIndex, claims: list[Claim], paper_id: str, paper_root: Path, cfg: Config,
                      llm: LLMClient, analysis: PaperAnalysis) -> list[Finding]:
    """S4d: methodology audit; every proposed concern is verified before it becomes a finding."""
    notes, log = analysis.notes, analysis.stage_log
    t = time.monotonic()
    concern_list: list[Finding] = []
    try:
        if analysis.expired():
            raise BudgetExceeded("the time budget for this paper is used up")
        shown, concerns = audit_methodology(index, claims, llm, paper_id)
        concern_list, concern_notes = concern_findings(concerns, shown, claims, index, paper_root, llm, cfg, paper_id)
        notes += concern_notes
        _timed(log, "S4d", t, status="done", proposed=len(concerns),
               kept=sum(f.status == "verified" for f in concern_list),
               dropped=[f.dropped_reason for f in concern_list if f.status == "dropped"])
    except BudgetExceeded as exc:
        notes.append(f"The methodology audit stopped: {exc}.")
        _timed(log, "S4d", t, status="budget_exceeded")
    except LLMError as exc:
        notes.append(f"The methodology audit failed: {exc}")
        _timed(log, "S4d", t, status="error", error=str(exc)[:300])
    return concern_list


def stage_evidence(index: SourceIndex, claims: list[Claim], cfg: Config, llm: LLMClient, analysis: PaperAnalysis,
                   on_claim=None) -> tuple[list[CandidateFinding], list[EvidenceEdge]]:
    """S3: map each claim to evidence. `on_claim(claim, evidence_result)` is called after each claim that was mapped."""
    notes, log = analysis.notes, analysis.stage_log
    t = time.monotonic()
    bm25 = BM25Index(index.units)
    candidates: list[CandidateFinding] = []
    edges: list[EvidenceEdge] = []
    evidence_dropped: list[str] = []
    for claim in claims:
        if analysis.expired():
            notes.append(f"Evidence mapping stopped before claim {claim.claim_id}: the time budget for this paper is used up.")
            break
        try:
            er = map_evidence(index, claim, llm, cfg, bm25)
        except BudgetExceeded as exc:
            notes.append(f"Evidence mapping stopped before claim {claim.claim_id}: {exc}.")
            break
        except LLMError as exc:
            notes.append(f"Evidence mapping failed for claim {claim.claim_id}: {exc}")
            continue
        edges += er.edges
        candidates += er.candidates
        evidence_dropped += er.dropped
        if on_claim is not None:
            on_claim(claim, er)
    _timed(log, "S3", t, status="done", candidates=len(candidates), dropped=evidence_dropped)
    return candidates, edges


def stage_guardian(index: SourceIndex, paper_id: str, paper_root: Path, cfg: Config, llm: LLMClient | None,
                   logs_dir: Path | None, analysis: PaperAnalysis, claims: list[Claim],
                   candidates: list[CandidateFinding], concern_list: list[Finding]) -> None:
    """S5: validate the candidates, merge with the check findings, run the guard and skeptic, then the claim verdicts
    and the evidence graph. With no claims only the check findings exist."""
    if not claims:
        combine_findings(index, paper_root, cfg, analysis, [], [], llm, logs_dir)
        apply_dispositions(analysis.findings)
        return
    t = time.monotonic()
    vr = verify_candidates(candidates, claims, index, paper_root, llm, cfg)
    combine_findings(index, paper_root, cfg, analysis, claims, vr.findings + concern_list, llm, logs_dir)
    analysis.notes += vr.notes
    apply_dispositions(analysis.findings)
    _timed(analysis.stage_log, "S5", t, status="done", verified=sum(f.status == "verified" for f in analysis.findings),
           dropped=[f.dropped_reason for f in analysis.findings if f.status == "dropped"])
    analysis.claim_verdicts = [claim_verdict(c, analysis.findings) for c in claims]
    analysis.graph = build_graph(paper_id, claims, analysis.edges, analysis.findings, index)


def stage_writers(index: SourceIndex, paper_id: str, cfg: Config, llm: LLMClient, analysis: PaperAnalysis,
                  claims: list[Claim]) -> None:
    """S6: author questions and the summary, written from the validated findings."""
    t = time.monotonic()
    analysis.author_questions = write_questions(analysis.findings, llm, cfg, paper_id)
    try:
        sr = write_summary(claims, index, llm, cfg, paper_id)
        analysis.summary_text, analysis.summary_locators = sr.text or None, sr.locators
        analysis.notes += sr.notes
    except LLMError as exc:
        analysis.notes.append(f"The summary could not be generated: {exc}")
    _timed(analysis.stage_log, "S6", t, status="done")
