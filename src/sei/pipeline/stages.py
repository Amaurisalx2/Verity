"""Stages S4a (deterministic checks), S2, S3, S5 and the S6 prose writers for one paper (plan 3.1).

Failure policy (plan failure matrix, invariant 10): an LLM error degrades the affected item to
`Cannot be assessed` with a note; an exhausted budget stops further model calls and keeps what exists.
"""

from __future__ import annotations

import time
from pathlib import Path

from concurrent.futures import ThreadPoolExecutor

from sei.agents.claims import extract_claims
from sei.agents.runtime import Reporter
from sei.agents.evidence import CandidateFinding, map_evidence
from sei.agents.writers import template_summary, write_questions, write_summary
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
from sei.verify.verification import dedupe_findings, number_findings, verify_candidates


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
                     logs_dir: Path | None = None, report: Reporter | None = None) -> None:
    """Merge check-derived findings (S5 step 1) with the model-derived ones, apply the parser-agreement guard and
    the skeptic pass (S5 steps 4 and 5), number them once, and record the code-derived evidence edges. Check
    findings come first: they are the independently verified ones."""
    check_findings = findings_from_checks(analysis.checks, claims, index, paper_root, cfg)
    merged = dedupe_findings(check_findings + llm_findings)
    budget = PageBudget(cfg.budgets.max_vision_pages_per_paper)
    t = time.monotonic()
    before = sum(f.class_ == "verified_discrepancy" and f.status == "verified" for f in merged)
    parser_guard(merged, index, paper_root, llm, budget, logs_dir, analysis.notes)
    after_guard = sum(f.class_ == "verified_discrepancy" and f.status == "verified" for f in merged)
    run_skeptic(merged, index, paper_root, llm, cfg, budget, logs_dir, analysis.notes, checks=analysis.checks, report=report)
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


def stage_claims(index: SourceIndex, paper_id: str, cfg: Config, llm: LLMClient, analysis: PaperAnalysis,
                 report: Reporter | None = None):
    """S2: claim extraction. Returns the extraction result, or None after recording why no claim exists. When the first reading
    fails or finds nothing, the Lead re-plans once: the strong model reads the whole document."""
    notes, log = analysis.notes, analysis.stage_log
    if analysis.expired():
        notes.append("The time budget for this paper was used up before the model stages started, so no claim was "
                     "extracted or assessed.")
        _timed(log, "S2", time.monotonic(), status="time_budget_exceeded")
        return None
    t = time.monotonic()
    why: str | None = None
    cr = None
    try:
        cr = extract_claims(index, llm, cfg, paper_id)
        if not cr.claims:
            why = "the first reading found no claim"
    except BudgetExceeded as exc:
        notes.append(f"Claim extraction stopped: {exc}.")
        _timed(log, "S2", t, status="budget_exceeded")
        return None
    except LLMError as exc:
        why = f"the first reading failed ({str(exc)[:120]})"
    if why:
        action = "the strong model reads the whole document in windows"
        analysis.replans.append(f"Claim extraction: {why}; re-planned: {action}.")
        if report:
            report.revised(why, action)
        try:
            cr = extract_claims(index, llm, cfg, paper_id, sweep=True)
        except BudgetExceeded as exc:
            notes.append(f"Claim extraction stopped: {exc}.")
            _timed(log, "S2", t, status="budget_exceeded")
            return None
        except LLMError as exc:
            notes.append(f"Claim extraction failed, so no claim could be assessed: {exc}")
            _timed(log, "S2", t, status="error", error=str(exc)[:300])
            return None
    _timed(log, "S2", t, status="done", claims=len(cr.claims), dropped=cr.dropped, replanned=bool(why))
    if not cr.claims:
        notes.append("No claims could be extracted from the paper text.")
        return None
    return cr


def stage_methodology(index: SourceIndex, claims: list[Claim], paper_id: str, paper_root: Path, cfg: Config,
                      llm: LLMClient, analysis: PaperAnalysis, report: Reporter | None = None) -> list[Finding]:
    """S4d: methodology audit; every proposed concern is verified before it becomes a finding. If the audit fails (for example
    its answer was cut off), it is re-planned once with less reasoning effort."""
    notes, log = analysis.notes, analysis.stage_log
    t = time.monotonic()
    concern_list: list[Finding] = []
    try:
        if analysis.expired():
            raise BudgetExceeded("the time budget for this paper is used up")
        try:
            shown, concerns = audit_methodology(index, claims, llm, paper_id)
        except BudgetExceeded:
            raise
        except LLMError as exc:
            action = "the audit is repeated with low reasoning effort"
            analysis.replans.append(f"Methodology audit: it failed ({str(exc)[:120]}); re-planned: {action}.")
            if report:
                report.revised(f"the audit failed ({str(exc)[:120]})", action)
            shown, concerns = audit_methodology(index, claims, llm, paper_id, effort="low")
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
                   on_claim=None, *, checks=None, report: Reporter | None = None
                   ) -> tuple[list[CandidateFinding], list[EvidenceEdge]]:
    """S3: one claim investigator per claim, all working in parallel. An investigator that finds nothing is re-planned: a
    second investigator, with more reasoning effort, takes the claim. `on_claim(claim, evidence_result)` is called after each
    claim that was mapped."""
    notes, log = analysis.notes, analysis.stage_log
    t = time.monotonic()
    bm25 = BM25Index(index.units)
    candidates: list[CandidateFinding] = []
    edges: list[EvidenceEdge] = []
    evidence_dropped: list[str] = []

    def investigate(claim: Claim):
        if analysis.expired():
            return claim, None, "time"
        try:
            er = map_evidence(index, claim, llm, cfg, bm25, checks=checks, report=report)
            if not er.candidates:
                action = "a second investigator takes the claim with more reasoning effort"
                analysis.replans.append(f"Claim {claim.claim_id}: the first investigator found no evidence; re-planned: {action}.")
                if report:
                    report.revised(f"the first investigator found no evidence for {claim.claim_id}", action)
                second = map_evidence(index, claim, llm, cfg, bm25, checks=checks, report=report, second_opinion=True)
                second.dropped = er.dropped + second.dropped
                second.trace = er.trace + second.trace
                er = second
            return claim, er, None
        except BudgetExceeded as exc:
            return claim, None, f"stopped: {exc}"
        except LLMError as exc:
            # the loop broke (a malformed answer, a provider error): re-plan once with a fresh investigator at higher effort
            action = "a fresh investigator takes the claim after the first one failed"
            analysis.replans.append(f"Claim {claim.claim_id}: the first investigator failed ({str(exc)[:100]}); re-planned: {action}.")
            if report:
                report.revised(f"the first investigator for {claim.claim_id} failed", action)
            try:
                return claim, map_evidence(index, claim, llm, cfg, bm25, checks=checks, report=report, second_opinion=True), None
            except BudgetExceeded as exc2:
                return claim, None, f"stopped: {exc2}"
            except LLMError as exc2:
                return claim, None, f"failed: {exc2}"

    with ThreadPoolExecutor(max_workers=max(1, min(len(claims), cfg.agents.workers))) as pool:
        results = list(pool.map(investigate, claims))
    for claim, er, problem in results:  # in claim order, so the files do not depend on which agent finished first
        if er is None:
            notes.append(f"Evidence mapping for claim {claim.claim_id} " + (
                "was skipped: the time budget for this paper is used up." if problem == "time" else f"{problem}"))
            continue
        edges += er.edges
        candidates += er.candidates
        evidence_dropped += er.dropped
        analysis.agent_traces[f"investigator:{claim.claim_id}"] = er.trace
        if on_claim is not None:
            on_claim(claim, er)
    _timed(log, "S3", t, status="done", candidates=len(candidates), dropped=evidence_dropped)
    return candidates, edges


def stage_guardian(index: SourceIndex, paper_id: str, paper_root: Path, cfg: Config, llm: LLMClient | None,
                   logs_dir: Path | None, analysis: PaperAnalysis, claims: list[Claim],
                   candidates: list[CandidateFinding], concern_list: list[Finding], report: Reporter | None = None) -> None:
    """S5: validate the candidates, merge with the check findings, run the guard and skeptic, then the claim verdicts
    and the evidence graph. With no claims only the check findings exist."""
    if not claims:
        combine_findings(index, paper_root, cfg, analysis, [], [], llm, logs_dir, report)
        apply_dispositions(analysis.findings)
        return
    t = time.monotonic()
    vr = verify_candidates(candidates, claims, index, paper_root, llm, cfg)
    combine_findings(index, paper_root, cfg, analysis, claims, vr.findings + concern_list, llm, logs_dir, report)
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
        analysis.notes += sr.notes
        if not sr.text:  # every model sentence was ungrounded or empty: use the cited template
            sr = template_summary(claims, cfg.dossier.summary_max_words)
            analysis.notes += sr.notes
        analysis.summary_text, analysis.summary_locators = sr.text or None, sr.locators
    except LLMError as exc:
        sr = template_summary(claims, cfg.dossier.summary_max_words)
        analysis.summary_text, analysis.summary_locators = sr.text or None, sr.locators
        analysis.notes += sr.notes
        analysis.notes.append(f"The model summary could not be generated: {exc}")
    _timed(analysis.stage_log, "S6", t, status="done")
