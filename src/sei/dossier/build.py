"""Assemble a Dossier from a paper's analysis state (plan S6). The degraded form (no claims, nothing
assessed) is also what every failure path produces (invariant 10): always complete, never empty."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from sei.config import Config
from sei.dossier.recommend import recommend
from sei.models import (
    AuthorQuestion, CheckResult, Claim, ClaimVerdict, DataCodeCheck, Dossier, EvidenceEdge, EvidenceGraph, Finding,
    Material, NotRunItem, PaperInfo, PaperManifest, ReviewIntent, ReviewPlan, SourceIndex,
)
from sei.models.orchestration import AGENTS
from sei.dossier.status import code_status, data_status, limitations, reproduction
from sei.verify.confidence import compute_coverage

_SEVERE_INGEST = {"pdf_parse_failed", "no_main_pdf"}


@dataclass
class PaperAnalysis:
    """Everything the stages produced for one paper. Empty lists mean the stage produced nothing."""

    index: SourceIndex | None = None
    claims: list[Claim] = field(default_factory=list)
    claim_verdicts: list[ClaimVerdict] = field(default_factory=list)
    edges: list[EvidenceEdge] = field(default_factory=list)
    graph: EvidenceGraph | None = None
    checks: list[CheckResult] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)  # every finding, including dropped and unverified
    author_questions: list[AuthorQuestion] = field(default_factory=list)
    summary_text: str | None = None
    summary_locators: set[str] = field(default_factory=set)
    notes: list[str] = field(default_factory=list)  # why the analysis is partial or absent
    stage_log: list[dict] = field(default_factory=list)  # per-step detail for logs/stages.json
    plan: ReviewPlan | None = None  # the Lead Investigator's plan, when one was made
    replans: list[str] = field(default_factory=list)  # plan revisions: what failed or came back empty, and what was done instead
    agent_traces: dict[str, list[dict]] = field(default_factory=dict)  # per agent instance: the steps it took
    deadline: float | None = None  # time.monotonic() value after which no new model stage starts (budgets.paper_wall_seconds)

    def expired(self) -> bool:
        return self.deadline is not None and time.monotonic() > self.deadline


def _ingest_severe(index: SourceIndex | None) -> bool:
    if index is None:
        return True
    if any(w.code in _SEVERE_INGEST for w in index.ingest_warnings):
        return True
    pages = sum(index.page_counts.values())
    low = sum(1 for w in index.ingest_warnings if w.code == "low_text_page")
    return bool(pages and 2 * low >= pages)


def _paper_info(pm: PaperManifest, analysis: PaperAnalysis, intent: ReviewIntent | None, generated_at: str) -> PaperInfo:
    idx = analysis.index
    title = next((u.text for u in idx.units if u.kind == "heading" and (u.structured or {}).get("title")), None) if idx else None
    skipped = [NotRunItem(what=AGENTS[p.agent]["name"] + f" ({p.key})", reason=p.reason or p.action)
               for p in (analysis.plan.tasks if analysis.plan else []) if p.action != "run"]
    intent = intent or ReviewIntent()
    return PaperInfo(
        title=title, materials=[Material(path=f.path, cls=f.cls, size=f.size, status=f.status) for f in pm.files],
        review_date=generated_at[:10], instruction=intent.instruction, instruction_source=intent.source,
        depth=intent.depth, focus=list(intent.focus), tasks_not_run=skipped,
        replans=list(analysis.replans))


def build_dossier(pm: PaperManifest, analysis: PaperAnalysis, cfg: Config, generated_at: str,
                  intent: ReviewIntent | None = None) -> Dossier:
    notes = list(analysis.notes)
    code_files = [f.path for f in pm.files if f.cls == "code"]
    code_runs = {r.reported.get("script"): r for r in analysis.checks if r.check_id == "K-R01"}
    not_run = [NotRunItem(what=p, reason=code_runs[p].reason) for p in code_files
               if p in code_runs and code_runs[p].outcome == "not_run"]
    not_run += [NotRunItem(what=p, reason="code was not analysed (code stage did not complete)")
                for p in code_files if p not in code_runs]
    not_run += [NotRunItem(what=str(r.reported.get("what", "a table or figure")), reason=r.reason)
                for r in analysis.checks if r.check_id == "K-I01" and r.outcome == "not_run"]
    if pm.main_pdf is None:
        notes.append("No main PDF was found in the paper folder.")
    shown = [f for f in analysis.findings if f.status == "verified"]
    n_dropped = sum(1 for f in analysis.findings if f.status == "dropped")
    if n_dropped:
        notes.append(f"{n_dropped} candidate finding(s) were dropped by citation validation or entailment checks "
                     f"and are listed only in findings.json.")

    if analysis.summary_text:
        summary = analysis.summary_text
    elif analysis.claims:
        summary = "A summary could not be generated; the claims and findings are listed below."
    else:
        summary = ("No claims could be extracted or assessed for this paper. "
                   "The reasons are listed under assessment notes in the Evidence check section.")

    coverage = compute_coverage(analysis.claims, analysis.claim_verdicts, shown, analysis.checks, analysis.index,
                                len(code_files))
    rec = recommend(
        analysis.claims, analysis.claim_verdicts, shown, coverage, cfg,
        has_data=any(f.cls == "data" for f in pm.files), has_code=bool(code_files),
        ingest_severe=_ingest_severe(analysis.index))
    has_data, has_code = any(f.cls == "data" for f in pm.files), bool(code_files)
    return Dossier(
        paper_id=pm.paper_id,
        paper_info=_paper_info(pm, analysis, intent, generated_at),
        summary=summary.strip(),
        claims=analysis.claims,
        claim_verdicts=analysis.claim_verdicts,
        data_code_check=DataCodeCheck(
            verified=[f.finding_id for f in shown if f.section == "data_code" and f.class_ == "confirmation"],
            failed=[f.finding_id for f in shown if f.section == "data_code" and f.class_ == "verified_discrepancy"],
            not_run=not_run, data_status=data_status(analysis.checks, has_data),
            code_status=code_status(analysis.checks, has_code), reproduction=reproduction(analysis.checks, has_code),
            limitations=limitations(analysis.checks), files_reviewed=code_files),
        reporting_gaps_documented=[f.finding_id for f in shown if f.section == "reporting_gap_documented"
                                   or (f.section == "data_code" and f.class_ == "verified_discrepancy")],
        reporting_gaps_missing=[f.finding_id for f in shown if f.section == "reporting_gap_missing"],
        author_questions=analysis.author_questions,
        recommendation=rec,
        coverage=coverage,
        generated_at=generated_at,
        model_versions={"cheap": cfg.models.cheap.name, "strong": cfg.models.strong.name},
        assessment_notes=notes,
    )
