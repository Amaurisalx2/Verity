"""Findings from deterministic checks (plan S5 step 1): failed checks become `verified_discrepancy` candidates
with template statements, passed checks tied to a claim's numbers become `confirmation` candidates, and
attribution doubts become questions for the authors.

Nothing here calls a model. Every citation goes through the citation validator; a finding whose citation does
not validate is kept as `dropped` for the log and never reaches a dossier.
"""

from __future__ import annotations

from pathlib import Path

from sei.config import Config
from sei.models import (
    Citation, CheckResult, Claim, Finding, SourceIndex, SourceUnit, Validation, parse_locator,
)
from sei.verify.refs import stamp_ref
from sei.verify.confidence import ConfidenceInputs, derive_confidence
from sei.verify.validator import validate_citation

_TITLES = {
    "K-S01": "Reported p-value does not match its test statistic",
    "K-S02": "Estimate and confidence interval are inconsistent",
    "K-S03": "Reported mean is impossible for the sample size",
    "K-S04": "Percentage does not match its count",
    "K-S05": "Degrees of freedom do not match the sample size",
    "K-S06": "Test statistic does not match the group summaries",
    "K-S07": "Effect size does not match the group summaries",
    "K-S08": "Mean or SD is implausible for the stated range",
    "K-A01": "Sample sizes differ between mentions",
    "K-A02": "Table total does not match its components",
    "K-A03": "Abstract number differs from the results",
    "K-A04": "Figure number differs from the table",
    "K-D01": "Reported value does not match the supplied data",
    "K-D02": "Supplied data file has an integrity problem",
    "K-C01": "Code reads a file that was not supplied",
    "K-C02": "Code uses an absolute file path",
    "K-C03": "Code uses randomness without a seed",
    "K-C04": "Package versions are not stated",
    "K-C05": "Code constant differs from the paper",
    "K-R01": "Supplied code could not be executed",
    "K-I01": "A table or figure could not be extracted",
    "K-R02": "Code output differs from the reported value",
}
_STATIC_NOTES = {"K-C01", "K-C02", "K-C03", "K-C04"}  # facts about the files, not discrepancies with the paper
_BASE_SEVERITY = {"K-S01": "medium", "K-S02": "medium", "K-S03": "medium", "K-S04": "medium", "K-S05": "medium",
                  "K-S06": "medium", "K-S07": "low", "K-S08": "medium", "K-A01": "high", "K-A02": "medium",
                  "K-A03": "high", "K-A04": "medium", "K-D01": "medium", "K-D02": "low",
                  "K-C05": "medium", "K-R02": "medium"}
_TEXT_COMPARISON = {"K-A01", "K-A03", "K-A04", "K-C01", "K-C02", "K-C03", "K-C04", "K-C05"}
_QUESTION_CHECKS = {"K-A01", "K-A03", "K-D01"}  # attribution doubts that deserve a question to the authors
_TEXT_KINDS = {"paragraph", "caption", "heading"}


def severity_of(check: CheckResult) -> str:
    """Plan 7.2 default severity, raised for a significance decision error (K-S01) and for a headline
    number in the abstract (plan 8.1, K-A03)."""
    sev = _BASE_SEVERITY.get(check.check_id, "low")
    if check.check_id == "K-S01" and (check.recomputed or {}).get("decision_error"):
        return "high"
    if check.check_id == "K-A03" and check.reported.get("location") == "abstract":
        return "critical"
    return sev


def _flat_values(check: CheckResult) -> list[float]:
    return [v for e in check.reported.get("evidence", []) for v in (e.get("values") or {}).values()]


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))


def linked_claims(check: CheckResult, claims: list[Claim], *, by_location: bool) -> list[str]:
    """Claims a check bears on: their central numeric assertion equals a value the check used, or (for
    discrepancies) a claim with no numbers of its own is stated in a unit the check cites. A claim that has numbers is linked
    only through them: several claims often sit in one results paragraph, and a p-value problem says nothing about the means."""
    cited = {loc.canonical for loc in check.targets}
    values = _flat_values(check)
    out = []
    for c in claims:
        by_value = c.quantitative and any(_close(a.value, v) for a in c.numeric_assertions for v in values)
        in_unit = by_location and not c.quantitative and any(loc.canonical in cited for loc in c.locators)
        if by_value or in_unit:
            out.append(c.claim_id)
    return out


def _confidence(check: CheckResult, units: list[SourceUnit], severity: str, cfg: Config):
    threshold = cfg.ingest.extraction_confidence_threshold
    method = ("text_comparison" if check.check_id in _TEXT_COMPARISON else "code_run"
              if check.check_id == "K-R02" else "code_recompute")
    cells = [u for u in units if u.kind == "table_cell"]
    if any((u.structured or {}).get("vision_transcribed") for u in cells):
        inputs_from = "vision"
    elif any(not (u.structured or {}).get("extractors_agree", False) for u in cells):
        inputs_from = "table_single"
    else:
        inputs_from = "table_agreed" if cells else "text"
    text_sides = "two_text_quotes" if all(u.kind in _TEXT_KINDS for u in units) else "one_table_side"
    return derive_confidence(ConfidenceInputs(
        method=method, severity=severity, inputs_from=inputs_from if method == "code_recompute" else None,
        code_run_reproduced=check.outcome == "pass" if method == "code_run" else None,
        pinned_and_seeded=bool(check.reported.get("pinned_and_seeded")),
        text_sides=text_sides if method == "text_comparison" else None,
        low_extraction=any(u.extraction_confidence < threshold for u in units))) or "low"


def _citations(check: CheckResult, role: str, index: SourceIndex, paper_root: Path, cfg: Config
               ) -> tuple[list[Citation], list[SourceUnit], str | None]:
    cites: list[Citation] = []
    units: list[SourceUnit] = []
    for e in check.reported.get("evidence", []):
        unit = index.get_unit(e["locator"])
        try:  # data cells are not indexed units; the validator resolves them from the file
            locator = unit.locator if unit is not None else parse_locator(e["locator"])
        except ValueError:
            return [], [], f"citation_invalid: locator_not_found {e['locator']}"
        res = validate_citation(Citation(locator=locator, quote=e.get("quote"), values=e.get("values") or None,
                                         role=e.get("role", role)), index, paper_root, cfg)  # type: ignore[arg-type]
        if not res.valid:
            return [], [], f"citation_invalid: {res.reason}"
        cites.append(res.citation)
        if unit is not None:
            units.append(unit)
    return cites, units, None


def findings_from_checks(checks: list[CheckResult], claims: list[Claim], index: SourceIndex, paper_root: Path,
                         cfg: Config) -> list[Finding]:
    """Unnumbered findings (ids are assigned later by `number_findings`), in check order."""
    out: list[Finding] = []
    for check in checks:
        cid = check.check_id
        if cid not in _TITLES:
            continue
        if check.outcome == "fail" and cid in _STATIC_NOTES:
            cls, section, role = "missing_information", "reporting_gap_missing", "context"
        elif check.outcome == "fail":
            cls, section, role = "verified_discrepancy", "reporting_gap_documented", "contradicts"
        elif check.outcome == "pass":
            cls, section, role = "confirmation", "evidence_check", "supports"
        elif check.outcome == "not_run" and cid in ("K-R01", "K-I01"):
            cls, section, role = "not_run", "data_code", "context"
        elif check.outcome == "not_applicable" and cid in _QUESTION_CHECKS:
            cls, section, role = "missing_information", "author_question", "context"
        else:
            continue
        if cid.startswith(("K-D", "K-R")) and cls in ("verified_discrepancy", "confirmation"):
            section = "data_code"  # results from supplied data and code belong to the data and code check
        claim_ids = linked_claims(check, claims, by_location=cls == "verified_discrepancy")
        if cls == "confirmation" and not claim_ids:
            continue  # a passing check that no claim rests on stays in checks.json only
        cites, units, bad = _citations(check, role, index, paper_root, cfg)
        method = ("text_comparison" if cid in _TEXT_COMPARISON else "code_run" if cid == "K-R02"
                  else "none" if cls == "not_run" else "code_recompute")
        severity = severity_of(check) if cls == "verified_discrepancy" else ("low" if cls == "missing_information"
                                                                              else "info")
        primary = {c.claim_id for c in claims if c.kind == "primary"}
        if cid in ("K-D01", "K-R02") and cls == "verified_discrepancy" and primary & set(claim_ids):
            severity = "high"  # a reported result that a primary claim rests on cannot be reproduced (plan 8.1)
        derived = (cls not in ("missing_information", "not_run") or cid in _STATIC_NOTES) and not bad
        confidence = _confidence(check, units, severity, cfg) if derived else "low"
        status = "dropped" if bad else "verified"
        out.append(Finding(
            finding_id="", paper_id=check.paper_id, class_=cls, section=section, claim_ids=claim_ids,
            title=(_TITLES[cid] if cls != "confirmation" else
                   "Code output reproduces the reported value" if cid == "K-R02" else
                   "Computed value agrees with the reported value" if method == "code_recompute" else
                   "Reported values agree in the paper"),
            statement=check.reason, severity=severity, citations=cites,
            verification_method="none" if (cls == "missing_information" and cid not in _STATIC_NOTES) else method,
            check_ids=[cid], validation=Validation(citation_valid=not bad, entailment="skipped", skeptic="not_run"),
            confidence=confidence, status=status, dropped_reason=bad))  # type: ignore[arg-type]
    for f in out:
        stamp_ref(f)
    return out
