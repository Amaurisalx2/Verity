import pytest

from sei.config import load_config
from sei.dossier.recommend import recommend
from sei.models import (
    Citation, Claim, ClaimVerdict, Coverage, Finding, Locator, Validation,
)
from sei.verify.confidence import ConfidenceInputs, derive_confidence
from sei.verify.verdicts import claim_verdict

CFG = load_config()
LOC = Locator(paper_id="P01", kind="text", file="paper.pdf", page=1, section="s3", para=1)


def finding(fid="F-001", cls="confirmation", severity="info", entail="entailed", method="llm_entailed",
            claims=("C01",), role="supports", confidence="medium", status="verified", section="evidence_check",
            skeptic="not_run", title="a finding"):
    return Finding(
        finding_id=fid, paper_id="P01", class_=cls, section=section, claim_ids=list(claims), title=title,
        statement="neutral statement", severity=severity,
        citations=[Citation(locator=LOC, quote="q", role=role)], verification_method=method, check_ids=[],
        validation=Validation(citation_valid=True, entailment=entail, skeptic=skeptic),
        confidence=confidence, status=status)


def claim(cid="C01", kind="primary"):
    return Claim(claim_id=cid, paper_id="P01", text="t", locators=[LOC], kind=kind, quantitative=False)


# ---- 8.2 confidence ----------------------------------------------------------------------------

def C(**kw):
    base = dict(method="llm_entailed", severity="medium")
    base.update(kw)
    return ConfidenceInputs(**base)


@pytest.mark.parametrize("inp,expected", [
    (C(method="code_recompute", inputs_from="text"), "high"),
    (C(method="code_recompute", inputs_from="table_agreed"), "high"),
    (C(method="code_recompute", inputs_from="table_single"), "medium"),
    (C(method="code_recompute", inputs_from="vision"), "low"),
    (C(method="code_run", code_run_reproduced=True), "high"),
    (C(method="code_run", code_run_reproduced=False), "medium"),
    (C(method="code_run", code_run_reproduced=False, pinned_and_seeded=True), "high"),
    (C(method="text_comparison", text_sides="two_text_quotes"), "high"),
    (C(method="text_comparison", text_sides="one_table_side"), "medium"),
    (C(method="llm_entailed", severity="low"), "medium"),
    (C(method="llm_entailed", severity="medium"), "medium"),
    (C(method="llm_entailed", severity="high"), "low"),
    (C(method="llm_entailed", severity="critical"), "low"),
    (C(method="llm_entailed", severity="high", skeptic="upheld"), "medium"),
    (C(method="llm_only"), "low"),
    (C(method="none"), None),
])
def test_base_confidence_table(inp, expected):
    assert derive_confidence(inp) == expected


@pytest.mark.parametrize("modifier", [
    {"low_extraction": True}, {"skeptic": "weakened"}, {"unstated_assumption": True}])
def test_each_modifier_lowers_one_level(modifier):
    assert derive_confidence(C(method="code_recompute", inputs_from="text", **modifier)) == "medium"


def test_modifiers_stack_and_floor_at_low():
    inp = C(method="code_recompute", inputs_from="text", low_extraction=True, skeptic="weakened",
            unstated_assumption=True)
    assert derive_confidence(inp) == "low"
    assert derive_confidence(C(method="llm_only", low_extraction=True)) == "low"


def test_confidence_is_never_raised_above_the_base():
    assert derive_confidence(C(method="llm_entailed", severity="high", skeptic="weakened")) == "low"


# ---- 8.3 claim verdicts ------------------------------------------------------------------------

def verdict(findings, c=None):
    return claim_verdict(c or claim(), findings)


def test_no_findings_is_cannot_be_assessed_with_low_confidence():
    v = verdict([])
    assert (v.verdict, v.confidence, v.finding_ids) == ("Cannot be assessed", "low", [])


def test_only_not_run_findings_is_cannot_be_assessed():
    v = verdict([finding(cls="not_run", severity="info", entail="skipped", method="none")])
    assert v.detail == "Cannot be assessed" and v.finding_ids == ["F-001"]


def test_entailed_support_alone_is_supported_and_capped_at_medium():
    v = verdict([finding(confidence="high")])
    assert (v.detail, v.finding_ids, v.confidence) == ("Supported", ["F-001"], "medium")


def test_high_severity_discrepancy_is_not_supported_even_with_support_present():
    d = finding("F-002", cls="verified_discrepancy", severity="high", role="contradicts", method="code_recompute",
                entail="skipped", confidence="high")
    numbers = claim().model_copy(update={"quantitative": True})  # a claim with numbers of its own: the number is contradicted
    v = verdict([finding(), d], numbers)
    assert v.detail == "Not supported" and "F-002" in v.finding_ids and v.confidence == "high"
    assert verdict([finding(), d]).detail == "Partially supported"  # a claim without numbers is only linked through its paragraph


def test_entailed_contradiction_is_not_supported_even_at_medium_severity():
    d = finding("F-002", cls="verified_discrepancy", severity="medium", role="contradicts", entail="entailed")
    assert verdict([finding(), d]).detail == "Not supported"


def test_medium_discrepancy_without_contradiction_makes_support_partial():
    d = finding("F-002", cls="verified_discrepancy", severity="medium", role="context", method="code_recompute",
                entail="skipped", confidence="high")
    v = verdict([finding(), d])
    assert v.detail == "Partially supported"


def test_partial_entailment_is_partially_supported():
    assert verdict([finding(entail="partial")]).detail == "Partially supported"


def test_medium_methodological_concern_undercutting_the_claim_is_partial():
    m = finding("F-002", cls="methodological_concern", severity="medium", entail="entailed", role="context")
    assert verdict([finding(), m]).detail == "Partially supported"


def test_low_severity_discrepancy_does_not_prevent_supported():
    d = finding("F-002", cls="verified_discrepancy", severity="low", role="context", method="code_recompute",
                entail="skipped", confidence="high")
    assert verdict([finding(), d]).detail == "Supported"


def test_dropped_findings_and_findings_of_other_claims_are_ignored():
    dropped = finding("F-002", cls="verified_discrepancy", severity="critical", role="contradicts",
                      status="dropped")
    other = finding("F-003", claims=("C02",), cls="verified_discrepancy", severity="critical", role="contradicts")
    assert verdict([finding(), dropped, other]).detail == "Supported"


def test_verdict_confidence_is_the_lowest_among_driving_findings():
    d = finding("F-002", cls="verified_discrepancy", severity="high", role="contradicts", entail="skipped",
                method="llm_only", confidence="low")
    assert verdict([finding(), d]).confidence == "low"


def test_rationale_is_rendered_from_findings_within_80_words():
    v = verdict([finding(title="Results table matches the abstract")])
    assert "F-001" in v.rationale and len(v.rationale.split()) <= 80


# ---- 8.5 recommendation ------------------------------------------------------------------------

def cov(total=2, verified=2):
    return Coverage(claims_total=total, claims_independently_verified=verified)


def rec(claims, verdicts, findings=(), coverage=None, data=True, code=True, severe=False):
    vs = [ClaimVerdict(claim_id=c, verdict=v, finding_ids=[], confidence="high", rationale="r")
          for c, v in verdicts]
    return recommend(list(claims), vs, list(findings), coverage or cov(len(claims), len(claims)), CFG,
                     has_data=data, has_code=code, ingest_severe=severe)


P1, P2, S1 = claim("C01"), claim("C02"), claim("C03", "secondary")


def test_no_claims_or_nothing_assessed_gives_a_flagged_placeholder_label():
    r = rec([], [])
    assert (r.label, r.confidence, r.assessed) == ("Major revision", "low", False) and "placeholder" in r.reason
    r2 = rec([P1], [("C01", "Cannot be assessed")])
    assert r2.label == "Major revision" and not r2.assessed


def test_reject_on_critical_high_confidence_finding_on_primary_claim():
    f = finding("F-009", cls="verified_discrepancy", severity="critical", confidence="high", role="contradicts")
    r = rec([P1, P2], [("C01", "Not supported"), ("C02", "Supported")], [f])
    assert r.label == "Reject" and "F-009" in r.drivers


def test_reject_when_at_least_half_of_primary_claims_not_supported():
    r = rec([P1, P2], [("C01", "Not supported"), ("C02", "Supported")])
    assert r.label == "Reject"


def test_major_when_any_primary_not_supported_but_fewer_than_half():
    r = rec([P1, P2, claim("C04")], [("C01", "Not supported"), ("C02", "Supported"), ("C04", "Supported")])
    assert r.label == "Major revision"


def test_major_on_high_severity_verified_discrepancy():
    f = finding("F-002", cls="verified_discrepancy", severity="high", confidence="medium", role="context")
    r = rec([P1], [("C01", "Supported")], [f])
    assert r.label == "Major revision" and r.drivers == ["F-002"]


def test_major_when_half_of_primary_claims_are_partial():
    r = rec([P1, P2], [("C01", "Partially supported"), ("C02", "Supported")])
    assert r.label == "Major revision"


def test_major_on_three_medium_concerns_affecting_primary_claims():
    fs = [finding(f"F-00{i}", cls="methodological_concern", severity="medium", section="reporting_gap_documented")
          for i in range(1, 4)]
    r = rec([P1, P2, claim("C04"), claim("C05")], [(c, "Supported") for c in ("C01", "C02", "C04", "C05")], fs)
    assert r.label == "Major revision"


def test_minor_on_any_partially_supported_claim():
    r = rec([P1, P2, claim("C04")], [("C01", "Partially supported"), ("C02", "Supported"), ("C04", "Supported")])
    assert r.label == "Minor revision"


def test_minor_on_medium_discrepancy_or_documented_gap():
    f = finding("F-002", cls="verified_discrepancy", severity="medium", role="context")
    assert rec([P1], [("C01", "Supported")], [f]).label == "Minor revision"
    g = finding("F-003", cls="methodological_concern", severity="low", section="reporting_gap_documented")
    assert rec([P1], [("C01", "Supported")], [g]).label == "Minor revision"


def test_accept_when_all_primary_supported_and_nothing_above_low():
    r = rec([P1, S1], [("C01", "Supported"), ("C03", "Partially supported")])
    assert r.label == "Minor revision"  # a partially supported secondary claim still triggers the Minor rule
    assert rec([P1], [("C01", "Supported")]).label == "Accept"


def test_mixed_supported_and_unassessable_primary_claims_is_minor_with_reason():
    r = rec([P1, P2], [("C01", "Supported"), ("C02", "Cannot be assessed")])
    assert r.label == "Minor revision" and "could not be assessed" in r.reason


@pytest.mark.parametrize("coverage,data,code,severe,verdicts,expected", [
    (cov(4, 3), True, True, False, [("C01", "Supported")], "high"),          # coverage 0.75, high-confidence drivers
    (cov(4, 1), True, True, False, [("C01", "Supported")], "medium"),        # 0.25 is not below 0.25
    (cov(4, 0), True, True, False, [("C01", "Supported")], "low"),           # coverage below 0.25
    (cov(4, 3), True, True, True, [("C01", "Supported")], "low"),            # severe ingest warnings
    (cov(4, 3), False, False, False, [("C01", "Supported")], "medium"),      # no data and no code: capped
])
def test_recommendation_confidence_rules(coverage, data, code, severe, verdicts, expected):
    f = finding("F-002", severity="info", confidence="high")
    vs = [ClaimVerdict(claim_id=c, verdict=v, finding_ids=["F-002"], confidence="high", rationale="r")
          for c, v in verdicts]
    r = recommend([P1], vs, [f], coverage, CFG, has_data=data, has_code=code, ingest_severe=severe)
    assert r.confidence == expected


def test_accept_is_capped_at_medium_below_the_high_coverage_threshold():
    f = finding("F-002", severity="info", confidence="high")
    vs = [ClaimVerdict(claim_id="C01", verdict="Supported", finding_ids=["F-002"], confidence="high", rationale="r")]
    r = recommend([P1], vs, [f], cov(10, 3), CFG, has_data=True, has_code=True, ingest_severe=False)
    assert r.label == "Accept" and r.confidence == "medium"


def test_half_of_claims_cannot_be_assessed_makes_confidence_low():
    r = rec([P1, P2], [("C01", "Supported"), ("C02", "Cannot be assessed")], coverage=cov(2, 2))
    assert r.confidence == "low"


def test_all_supported_but_nothing_independently_verified_is_not_an_endorsement():
    r = rec([P1], [("C01", "Supported")], coverage=cov(1, 0))
    assert r.label == "Minor revision" and r.assessed and "independently verified" in r.reason
    assert rec([P1], [("C01", "Supported")], coverage=cov(1, 1)).label == "Accept"


def test_zero_coverage_does_not_hide_a_contradiction():
    assert rec([P1, P2], [("C01", "Not supported"), ("C02", "Supported")], coverage=cov(2, 0)).label == "Reject"


def test_a_partial_model_reading_does_not_demote_a_claim_that_code_recomputed():
    code = finding("F-001", method="code_recompute", entail="skipped", confidence="high")
    partial = finding("F-002", method="llm_entailed", entail="partial", confidence="low")
    v = verdict([code, partial])
    assert v.detail == "Supported" and v.finding_ids == ["F-001"] and v.confidence == "high"
    assert verdict([partial]).detail == "Partially supported"
