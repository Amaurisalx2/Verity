"""S5 verification gate (plan S5): candidate findings in, verified findings out.

Order for every candidate: citation validator (with one LLM repair of the quote), entailment check, severity
downgrade for partial entailment, rule-derived confidence, final numbering (F- verified, U- unverified,
D- dropped, each in input order). Dropped findings are kept in the result for the log but never reach a dossier. Skeptic pass, parser-agreement guard and the code-derived
candidates arrive in later milestones.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from sei.agents.entailment import check_entailment
from sei.agents.evidence import CandidateFinding
from sei.agents.repair import repair_quote
from sei.config import Config
from sei.llm.client import BudgetExceeded, LLMClient, LLMError
from sei.models import Citation, Claim, Finding, SourceIndex, Validation
from sei.verify.refs import stamp_ref
from sei.verify.confidence import ConfidenceInputs, derive_confidence
from sei.verify.validator import validate_citation

_SEVERITIES = ["info", "low", "medium", "high", "critical"]
_PARTIAL_NOTE = " The cited text supports only part of this statement."


@dataclass
class VerificationResult:
    findings: list[Finding] = field(default_factory=list)  # kept (F-001..), then unverified, dropped (D-001..)
    notes: list[str] = field(default_factory=list)


def _downgrade(severity: str) -> str:
    return _SEVERITIES[max(0, _SEVERITIES.index(severity) - 1)]


def _initial_severity(relation: str, claim: Claim) -> str:
    if relation == "contradicted_by":
        return "high" if claim.kind == "primary" else "medium"
    return "info" if relation == "supported_by" else "low"


def dedupe_findings(findings: list[Finding]) -> list[Finding]:
    """Drop exact duplicates from different agents, merging their claim ids; never merge a verified with a dropped one."""
    out: dict[tuple, Finding] = {}
    for f in findings:
        key = (f.class_, " ".join(f.statement.lower().split()),
               tuple(sorted(c.locator.canonical for c in f.citations)))
        prev = out.get(key)
        if prev is None:
            out[key] = f
        else:
            prev.claim_ids = list(dict.fromkeys(prev.claim_ids + f.claim_ids))
    return list(out.values())


def number_findings(findings: list[Finding]) -> dict[str, int]:
    """Assign final ids in list order: F- verified, U- unverified, D- dropped, each counted separately."""
    prefix = {"verified": "F", "unverified": "U", "dropped": "D"}
    counts = {"F": 0, "U": 0, "D": 0}
    for f in findings:
        p_ = prefix[f.status]
        counts[p_] += 1
        f.finding_id = f"{p_}-{counts[p_]:03d}"
    return counts


def verify_candidates(candidates: list[CandidateFinding], claims: list[Claim], index: SourceIndex,
                      paper_root: Path, llm: LLMClient, cfg: Config) -> VerificationResult:
    claim_by_id = {c.claim_id: c for c in claims}
    result = VerificationResult()
    state = {"down": False}  # a budget failure stops further model calls, exactly as the sequential path did
    lock = threading.Lock()

    def verify_one(cand: CandidateFinding) -> Finding:
        claim = claim_by_id[cand.claim_id]
        role = "contradicts" if cand.relation == "contradicted_by" else "supports"
        cls = "verified_discrepancy" if cand.relation == "contradicted_by" else "confirmation"
        severity = _initial_severity(cand.relation, claim)
        citation = Citation(locator=cand.unit.locator, quote=cand.quote, values=cand.values or None, role=role)

        def make(status: str, entailment: str, method: str, cit: Citation = citation, reason: str | None = None,
                 statement: str | None = None, sev: str | None = None, confidence: str = "low",
                 valid: bool = True, fid: str = "") -> Finding:
            return stamp_ref(Finding(
                finding_id=fid, paper_id=claim.paper_id, class_=cls, section="evidence_check",
                claim_ids=[claim.claim_id], title=cand.title or "Evidence relates to the claim",
                statement=statement or cand.statement, severity=sev or severity, citations=[cit],
                verification_method=method, check_ids=[],
                validation=Validation(citation_valid=valid, entailment=entailment, skeptic="not_run"),
                confidence=confidence, status=status, dropped_reason=reason))

        # 1. citation validator, with one repair attempt for a quote that does not match
        check = validate_citation(citation, index, paper_root, cfg)
        down = state["down"]
        if not check.valid and check.reason in ("quote_not_found", "quote_too_long") and cand.quote and not down:
            try:
                fixed = repair_quote(cand.unit, cand.quote, llm, claim.paper_id)
            except BudgetExceeded:
                with lock:
                    state["down"] = True
                fixed = None
            except LLMError:
                fixed = None
            if fixed:
                check = validate_citation(citation.model_copy(update={"quote": fixed}), index, paper_root, cfg)
        if not check.valid:
            return make("dropped", "skipped", "none", reason=f"citation_invalid: {check.reason}", valid=False)
        citation = check.citation

        # 2. entailment: do the cited units support the statement as written?
        entailment = "skipped"
        if not state["down"]:
            try:
                entailment = check_entailment(cand.statement, [cand.unit], llm, claim.paper_id).verdict
            except BudgetExceeded:
                with lock:
                    state["down"] = True
            except LLMError:
                pass
        if entailment == "skipped":
            return make("unverified", "skipped", "llm_only", cit=citation, reason="entailment_unavailable")
        if entailment == "not_entailed":
            return make("dropped", "not_entailed", "llm_entailed", cit=citation, reason="not_entailed")

        statement, sev, final_ent = cand.statement, severity, entailment
        if cand.relation == "qualified_by":
            final_ent = "partial"  # qualified evidence is partial support by construction
        elif entailment == "partial":
            sev = _downgrade(severity)
            statement = cand.statement + _PARTIAL_NOTE
        conf = derive_confidence(ConfidenceInputs(
            method="llm_entailed", severity=sev, skeptic="not_run",
            low_extraction=cand.unit.extraction_confidence < cfg.ingest.extraction_confidence_threshold))
        return make("verified", final_ent, "llm_entailed", cit=citation, statement=statement, sev=sev,
                    confidence=conf or "low")

    if len(candidates) >= 4:  # the guardian used to spend ~4 s per candidate on one strong-model call
        with ThreadPoolExecutor(max_workers=min(cfg.budgets.max_concurrent_llm_calls, len(candidates))) as pool:
            ordered = list(pool.map(verify_one, candidates))
    else:
        ordered = [verify_one(c) for c in candidates]

    counts = number_findings(ordered)
    if counts["U"]:
        result.notes.append(f"{counts['U']} finding(s) could not be verified because the language model was "
                            f"unavailable; they are not used in verdicts.")
    result.findings = ordered
    return result
