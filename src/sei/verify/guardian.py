"""Evidence Guardian dispositions (product spec 6.2.7, 7.7). Runs after the guard and skeptic steps and records, for
every finding, what the challenges found: accepted, revised (the statement was narrowed), downgraded (kept at a lower
standing: lower severity, unverified or demoted to a question) or rejected (not reported). Pure bookkeeping over what
the validators already decided; it never changes a verdict."""

from __future__ import annotations

from sei.models import Finding, Guardian

_STAT = ("K-S", "K-A")


def contributors_of(f: Finding) -> list[str]:
    out: list[str] = []
    for cid in f.check_ids:
        agent = ("statistical" if cid.startswith(_STAT) else "data" if cid.startswith("K-D")
                 else "reproducibility" if cid.startswith(("K-C", "K-R")) else "research" if cid.startswith("K-I") else None)
        if agent and agent not in out:
            out.append(agent)
    if not f.check_ids:
        out.append("methodology" if f.class_ == "methodological_concern" else "research")
    out.append("evidence_guardian")
    return out


def dispose(f: Finding) -> Guardian:
    v = f.validation
    checks = ["citation validated" if v.citation_valid else "citation did not resolve"]
    if v.entailment != "skipped":
        checks.append(f"entailment: {v.entailment.replace('_', ' ')}")
    if f.demoted_reason or any(c.locator.kind == "table_cell" for c in f.citations):
        checks.append("parser agreement")
    if v.skeptic != "not_run":
        checks.append(f"skeptic pass: {v.skeptic}")
    reasons: list[str] = []
    if f.status == "dropped":
        reasons.append(f.dropped_reason or "failed validation")
        return Guardian(disposition="rejected", reasons=reasons, checks=checks)
    if f.demoted_reason:
        reasons.append("the table extractors disagreed about a cited value, so the finding was demoted to a question")
        return Guardian(disposition="downgraded", reasons=reasons, checks=checks)
    if f.status == "unverified":
        reasons.append("it could not be independently verified: " + (f.dropped_reason or "verification unavailable"))
        return Guardian(disposition="downgraded", reasons=reasons, checks=checks)
    if v.skeptic == "weakened":
        reasons.append("a second review found it less certain than first reported; severity and confidence were lowered")
        return Guardian(disposition="downgraded", reasons=reasons, checks=checks)
    if v.entailment == "partial" and f.verification_method == "llm_entailed":
        reasons.append("the cited text supports it only in part, so the statement was narrowed")
        return Guardian(disposition="revised", reasons=reasons, checks=checks)
    if v.skeptic == "upheld":
        reasons.append("a deliberate attempt to show it wrong found nothing that undermines it")
    return Guardian(disposition="accepted", reasons=reasons, checks=checks)


def apply_dispositions(findings: list[Finding]) -> None:
    for f in findings:
        f.contributors = contributors_of(f)
        f.guardian = dispose(f)
