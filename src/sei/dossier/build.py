"""Assemble a Dossier from a paper's analysis state. M0 builds the degraded form that every later
failure path also uses (plan invariant 10): it is always complete, never empty."""

from __future__ import annotations

from dataclasses import dataclass, field

from sei.config import Config
from sei.models import (
    CheckResult, Claim, ClaimVerdict, Coverage, DataCodeCheck, Dossier, EvidenceGraph, Finding, NotRunItem,
    PaperManifest, Recommendation, SourceIndex,
)


@dataclass
class PaperAnalysis:
    """Everything the stages produced for one paper. Empty lists mean the stage produced nothing."""

    index: SourceIndex | None = None
    claims: list[Claim] = field(default_factory=list)
    claim_verdicts: list[ClaimVerdict] = field(default_factory=list)
    graph: EvidenceGraph | None = None
    checks: list[CheckResult] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # why the analysis is partial or absent


def build_dossier(pm: PaperManifest, analysis: PaperAnalysis, cfg: Config, generated_at: str,
                  summary: str | None = None) -> Dossier:
    notes = list(analysis.notes)
    code_files = [f.path for f in pm.files if f.cls == "code"]
    not_run = [NotRunItem(what=p, reason="code execution and static review are not part of this build (M5)")
               for p in code_files]
    if pm.main_pdf is None:
        notes.append("No main PDF was found in the paper folder.")
    if summary is None:  # no S6 summary writer output; reasons are listed in assessment_notes
        summary = ("No claims could be extracted or assessed for this paper. "
                   "The reasons are listed under assessment notes in the Evidence check section.")
    cov = Coverage(claims_total=len(analysis.claims), claims_not_assessable=len(analysis.claims),
                   scripts_total=len(code_files))
    return Dossier(
        paper_id=pm.paper_id,
        summary=summary.strip(),
        claims=analysis.claims,
        claim_verdicts=analysis.claim_verdicts,
        data_code_check=DataCodeCheck(not_run=not_run),
        recommendation=Recommendation(
            label="Cannot be determined", confidence="low",
            reason="No claim could be assessed, so no recommendation can be derived."),
        coverage=cov,
        generated_at=generated_at,
        model_versions={"cheap": cfg.models.cheap, "strong": cfg.models.strong},
        assessment_notes=notes,
    )
