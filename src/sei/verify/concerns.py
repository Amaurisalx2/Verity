"""S4d concerns to findings (plan S4d, S5): a concern becomes a `methodological_concern` candidate only if its
citations exist among the units the model saw, its quote validates, its wording is neutral, and the cited text
entails it. Severity is at most medium. Concerns are potential limitations, never verified errors."""

from __future__ import annotations

import re
from pathlib import Path

from sei.agents.entailment import check_entailment
from sei.config import Config
from sei.llm.client import BudgetExceeded, LLMClient, LLMError
from sei.llm.schemas import MethodConcern
from sei.models import Citation, Claim, Finding, SourceIndex, SourceUnit, Validation
from sei.verify.refs import stamp_ref
from sei.verify.confidence import ConfidenceInputs, derive_confidence
from sei.verify.validator import validate_citation

_TITLES = {
    "sample_size_justification": "sample size justification", "control_group": "control group",
    "inclusion_exclusion": "inclusion and exclusion criteria", "assignment_randomization": "assignment to groups",
    "selection_bias": "selection bias", "statistical_test_appropriateness": "choice of statistical test",
    "causal_wording": "causal wording", "multiple_comparisons": "multiple comparisons",
    "missing_data": "missing data", "limitations_coverage": "coverage of limitations",
}
_ACCUSATORY = re.compile(r"\b(fraud\w*|fabricat\w*|falsif\w*|misconduct|deliberate\w*|intentional\w*|"
                         r"manipulat\w*|mislead\w*|dishonest\w*|cheat\w*|lied?|lying)\b", re.IGNORECASE)


def concern_findings(concerns: list[MethodConcern], shown: list[SourceUnit], claims: list[Claim],
                     index: SourceIndex, paper_root: Path, llm: LLMClient, cfg: Config, paper_id: str
                     ) -> tuple[list[Finding], list[str]]:
    """Unnumbered findings (verified or dropped) and notes about stopped or failed verification."""
    shown_ids = {u.unit_id for u in shown}
    claim_ids = {c.claim_id for c in claims}
    out: list[Finding] = []
    notes: list[str] = []
    llm_down = False

    for c in concerns:
        def make(status: str, entailment: str, cites: list[Citation], severity: str, reason: str | None = None,
                 statement: str | None = None) -> Finding:
            conf = derive_confidence(ConfidenceInputs(method="llm_entailed", severity=severity,  # type: ignore[arg-type]
                                                      skeptic="not_run")) if status == "verified" else None
            return Finding(
                finding_id="", paper_id=paper_id, class_="methodological_concern", section="reporting_gap_documented",
                claim_ids=[i for i in c.claim_ids if i in claim_ids],
                title=f"Potential limitation: {_TITLES[c.item]}", statement=statement or c.statement.strip(),
                severity=severity, citations=cites, verification_method="llm_entailed", check_ids=[],  # type: ignore[arg-type]
                validation=Validation(citation_valid=bool(cites), entailment=entailment, skeptic="not_run"),  # type: ignore[arg-type]
                confidence=conf or "low", status=status, dropped_reason=reason)  # type: ignore[arg-type]

        units = [index.get_unit(i) for i in c.unit_ids]
        if not units or any(u is None or u.unit_id not in shown_ids for u in units):
            out.append(make("dropped", "skipped", [], "low", "citation_invalid: unit_not_shown"))
            continue
        if _ACCUSATORY.search(c.statement) or _ACCUSATORY.search(c.question):
            out.append(make("dropped", "skipped", [], "low", "wording_not_neutral"))
            continue
        cites: list[Citation] = []
        bad: str | None = None
        for i, u in enumerate(units):
            res = validate_citation(Citation(locator=u.locator, quote=c.quote if i == 0 else None, role="context"),
                                    index, paper_root, cfg)
            if not res.valid:
                bad = f"citation_invalid: {res.reason}"
                break
            cites.append(res.citation)
        if bad:
            out.append(make("dropped", "skipped", [], "low", bad))
            continue
        if llm_down:
            out.append(make("unverified", "skipped", cites, c.severity, "entailment_unavailable"))
            continue
        try:
            verdict = check_entailment(c.statement, units, llm, paper_id).verdict  # type: ignore[arg-type]
        except BudgetExceeded as exc:
            llm_down = True
            notes.append(f"Methodology concerns could not be verified: {exc}.")
            out.append(make("unverified", "skipped", cites, c.severity, "entailment_unavailable"))
            continue
        except LLMError:
            out.append(make("unverified", "skipped", cites, c.severity, "entailment_unavailable"))
            continue
        if verdict == "not_entailed":
            out.append(make("dropped", "not_entailed", cites, c.severity, "not_entailed"))
            continue
        severity = c.severity
        statement = c.statement.strip()
        if verdict == "partial" and severity == "medium":
            severity = "low"
            statement += " The cited text supports only part of this statement."
        out.append(make("verified", verdict, cites, severity, statement=statement))
    for f in out:
        stamp_ref(f)
    return out, notes
