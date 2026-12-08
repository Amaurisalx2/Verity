"""Rule-derived confidence (plan 8.2) and verification coverage (plan 8.4). No LLM is ever asked for a
probability: confidence comes from the verification method and the evidence available, lowered by modifiers
and never raised above the base."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from sei.models import CheckResult, Claim, ClaimVerdict, Coverage, Finding, SourceIndex
from sei.models.finding import Level

_ORDER: list[Level] = ["low", "medium", "high"]
Method = Literal["code_recompute", "text_comparison", "code_run", "llm_entailed", "llm_only", "none"]


class ConfidenceInputs(BaseModel):
    method: Method
    severity: Literal["critical", "high", "medium", "low", "info"]
    # code_recompute: where the recomputed inputs came from
    inputs_from: Literal["text", "table_agreed", "table_single", "vision"] | None = None
    # code_run
    code_run_reproduced: bool | None = None
    pinned_and_seeded: bool = False
    # text_comparison
    text_sides: Literal["two_text_quotes", "one_table_side"] | None = None
    skeptic: Literal["upheld", "weakened", "overturned", "not_run"] = "not_run"
    # modifiers
    low_extraction: bool = False  # any cited unit has extraction confidence below the threshold
    unstated_assumption: bool = False  # the finding rests on an assumption the paper does not state


def _base(i: ConfidenceInputs) -> Level | None:
    m = i.method
    if m == "none":
        return None
    if m == "code_recompute":
        return {"text": "high", "table_agreed": "high", "table_single": "medium", "vision": "low"}[
            i.inputs_from or "text"]
    if m == "code_run":
        if i.code_run_reproduced:
            return "high"
        return "high" if i.pinned_and_seeded else "medium"
    if m == "text_comparison":
        return "high" if i.text_sides == "two_text_quotes" else "medium"
    if m == "llm_entailed":
        return "medium" if (i.skeptic == "upheld" or i.severity in ("low", "medium", "info")) else "low"
    return "low"  # llm_only


def derive_confidence(i: ConfidenceInputs) -> Level | None:
    """High / medium / low, or None for findings that are not independently verified."""
    base = _base(i)
    if base is None:
        return None
    lowered = sum([i.low_extraction, i.skeptic == "weakened", i.unstated_assumption])
    return _ORDER[max(0, _ORDER.index(base) - lowered)]


def min_level(levels: list[Level]) -> Level:
    return min(levels, key=_ORDER.index) if levels else "low"


_STAT_LABELS = {"t", "F", "chi2", "z", "r"}


def compute_coverage(claims: list[Claim], verdicts: list[ClaimVerdict], findings: list[Finding],
                     checks: list[CheckResult], index: SourceIndex | None, code_files: int) -> Coverage:
    """Coverage counts with the definitions of plan 8.4."""
    verdict_of = {v.claim_id: v.detail for v in verdicts}  # a partly supported claim is still checked in part
    passed = {c.check_id for c in checks if c.outcome == "pass"}
    verified_claims = {
        cid for f in findings if f.status == "verified" and f.class_ == "confirmation"
        and f.verification_method in ("code_recompute", "code_run") and passed & set(f.check_ids)
        for cid in f.claim_ids
    }
    not_assessable = sum(1 for c in claims if verdict_of.get(c.claim_id, "Cannot be assessed") == "Cannot be assessed")
    verified = len([c for c in claims if c.claim_id in verified_claims])
    stat_parsed = 0
    if index is not None:
        stat_parsed = sum(1 for u in index.units if u.locator.kind != "code"
                          for n in u.numbers if n.label in _STAT_LABELS)
    stat_checks = [c for c in checks if c.check_id == "K-S01"]  # one per recomputed test statistic
    data_checks = [c for c in checks if c.check_type == "data_recompute"]
    code_checks = [c for c in checks if c.check_type == "code_run"]
    return Coverage(
        claims_total=len(claims), claims_independently_verified=verified,
        claims_text_only=len(claims) - verified - not_assessable, claims_not_assessable=not_assessable,
        stat_reports_parsed=stat_parsed,
        stat_reports_checked=sum(1 for c in stat_checks if c.outcome in ("pass", "fail")),
        data_targets_planned=len(data_checks),
        data_targets_recomputed=sum(1 for c in data_checks if c.outcome in ("pass", "fail")),
        scripts_total=code_files,
        scripts_run=sum(1 for c in code_checks if c.outcome in ("pass", "fail")),
        scripts_failed_to_run=sum(1 for c in code_checks if c.outcome in ("not_run", "error")),
    )
