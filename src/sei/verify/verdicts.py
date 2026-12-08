"""Claim verdict rubric (plan 8.3). Rules are evaluated in order and the first match wins; every verdict
cites findings and is never free text or taken from an LLM."""

from __future__ import annotations

from sei.models import Claim, ClaimVerdict, Finding
from sei.verify.confidence import min_level


def _is_contradiction(f: Finding) -> bool:
    """A validated contradiction: code-derived ("skipped" entailment) or LLM-derived and entailed."""
    return (f.class_ == "verified_discrepancy" and f.validation.entailment in ("entailed", "skipped")
            and any(c.role == "contradicts" for c in f.citations))


def _rationale(verdict: str, drivers: list[Finding]) -> str:
    if not drivers:
        return "No verified finding supports or contradicts this claim."
    parts = [f"{f.finding_id} ({f.class_.replace('_', ' ')}): {f.title}" for f in drivers]
    text = {"Supported": "Supported by", "Partially supported": "Partly supported; see",
            "Not supported": "Not supported; see", "Cannot be assessed": "Could not be assessed; see"}[verdict]
    out = f"{text} " + "; ".join(parts) + "."
    words = out.split()
    return out if len(words) <= 80 else " ".join(words[:80])


def claim_verdict(claim: Claim, findings: list[Finding]) -> ClaimVerdict:
    linked = [f for f in findings if f.status == "verified" and claim.claim_id in f.claim_ids]
    live = [f for f in linked if f.class_ != "not_run"]

    def make(verdict: str, drivers: list[Finding]) -> ClaimVerdict:
        conf = min_level([f.confidence for f in drivers])
        if drivers and all(f.verification_method in ("llm_entailed", "llm_only") for f in drivers) and conf == "high":
            conf = "medium"  # a verdict driven only by entailment is at most medium
        return ClaimVerdict(claim_id=claim.claim_id, verdict=verdict, finding_ids=[f.finding_id for f in drivers],
                            confidence=conf, rationale=_rationale(verdict, drivers))

    # 1. Not supported
    # A code-derived discrepancy contradicts a claim that has numbers of its own (the number is what is contradicted). For a claim
    # without numbers, linked only through the paragraph it sits in, it makes the claim at most partly supported; a contradiction
    # a model found and the guard validated (entailed) still blocks it.
    serious = lambda f: f.class_ == "verified_discrepancy" and f.severity in ("high", "critical")  # noqa: E731
    blockers = [f for f in live if (_is_contradiction(f) and (claim.quantitative or f.validation.entailment == "entailed"))
                or (serious(f) and claim.quantitative)]
    if blockers:
        return make("Not supported", blockers)

    # 2. Cannot be assessed
    support = [f for f in live if f.class_ == "confirmation" and f.validation.entailment in ("entailed", "partial", "skipped")]
    if not support:
        return make("Cannot be assessed", [f for f in linked if f.class_ == "not_run"])

    # 3. Partially supported
    medium_discrepancy = [f for f in live if f.class_ == "verified_discrepancy"
                          and (f.severity == "medium" or (f not in blockers and (serious(f) or _is_contradiction(f))))]
    medium_concern = [f for f in live if f.class_ == "methodological_concern" and f.severity in ("medium", "high", "critical")]
    # A model's partial reading of one source does not outrank code that recomputed or reproduced the claim's numbers.
    code_verified = any(f.verification_method in ("code_recompute", "code_run") for f in support)
    partial_support = [] if code_verified else [f for f in support if f.validation.entailment == "partial"]
    if partial_support or medium_discrepancy or medium_concern:
        return make("Partially supported", support + medium_discrepancy + medium_concern)

    # 4. Supported
    if code_verified:  # the verdict rests on the code results, so their confidence is the verdict's
        return make("Supported", [f for f in support if f.verification_method in ("code_recompute", "code_run")])
    return make("Supported", support)
