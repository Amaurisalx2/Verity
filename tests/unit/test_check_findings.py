"""Findings built from S4a checks: severity, claim linking, citation validation, and what stays out."""

from sei.checks import run_stat_checks
from sei.models import Claim, Locator, NumericAssertion
from sei.verify.check_findings import findings_from_checks
from sei.verify.confidence import compute_coverage
from sei.verify.verdicts import claim_verdict
from sei.verify.verification import number_findings
from tests.helpers_checks import CFG, index_of

BAD = "The test gave t(58) = 1.00, p = .03."
GOOD = "The test gave t(58) = 2.25, p = .028."


def build(text, tmp_path, claims=()):
    idx = index_of(sections=[("s3", "results", [text])])
    checks = run_stat_checks(idx, CFG)
    return idx, checks, findings_from_checks(checks, list(claims), idx, tmp_path, CFG)


def claim_on(idx, value):
    unit = next(u for u in idx.units if u.kind == "paragraph")
    return Claim(claim_id="C01", paper_id="T01", text=unit.text, locators=[unit.locator], kind="primary",
                 quantitative=True, numeric_assertions=[NumericAssertion(value=value)])


def test_failed_check_becomes_a_verified_discrepancy_with_validated_citation(tmp_path):
    _, _, (f,) = build(BAD, tmp_path)
    assert (f.class_, f.status, f.check_ids, f.verification_method) == (
        "verified_discrepancy", "verified", ["K-S01"], "code_recompute")
    assert f.severity == "high"  # significance decision error is raised one level
    assert f.confidence == "high" and f.validation.entailment == "skipped"
    (c,) = f.citations
    assert c.role == "contradicts" and "t(58) = 1.00" in c.quote and c.values == {"stat": 1.0, "p": 0.03, "df": 58.0}
    assert "two-tailed p for t(58) = 1.00 is .321" in f.statement


def test_passing_check_without_a_matching_claim_stays_out_of_the_findings(tmp_path):
    _, checks, findings = build(GOOD, tmp_path)
    assert [c.outcome for c in checks if c.check_id == "K-S01"] == ["pass"] and findings == []


def test_passing_check_confirms_the_claim_whose_numeric_assertion_it_recomputed(tmp_path):
    idx = index_of(sections=[("s3", "results", [GOOD])])
    claim = claim_on(idx, 0.028)
    _, checks, (f,) = build(GOOD, tmp_path, [claim])
    assert (f.class_, f.claim_ids, f.severity, f.verification_method) == ("confirmation", ["C01"], "info", "code_recompute")
    number_findings([f])
    verdict = claim_verdict(claim, [f])
    assert verdict.detail == "Supported" and verdict.confidence == "high"
    cov = compute_coverage([claim], [verdict], [f], checks, idx, 0)
    assert cov.claims_independently_verified == 1 and cov.stat_reports_checked == 1


def test_discrepancy_on_the_claims_own_number_makes_it_not_supported(tmp_path):
    idx = index_of(sections=[("s3", "results", [BAD])])
    claim = claim_on(idx, 0.03)  # the p value the discrepancy is about
    _, _, (f,) = build(BAD, tmp_path, [claim])
    number_findings([f])
    assert f.claim_ids == ["C01"]
    assert claim_verdict(claim, [f]).detail == "Not supported"


def test_a_claim_with_other_numbers_in_the_same_paragraph_is_not_blamed_for_the_discrepancy(tmp_path):
    idx = index_of(sections=[("s3", "results", [BAD])])
    other = claim_on(idx, 99.0)  # quantitative, but not about the numbers the check used
    _, _, (f,) = build(BAD, tmp_path, [other])
    assert f.claim_ids == []


def test_a_claim_without_numbers_is_linked_by_location_and_is_at_most_partly_supported(tmp_path):
    idx = index_of(sections=[("s3", "results", [BAD])])
    unit = next(u for u in idx.units if u.kind == "paragraph")
    claim = Claim(claim_id="C01", paper_id="T01", text="Coaching improved well-being.", locators=[unit.locator], kind="primary", quantitative=False)
    _, _, (f,) = build(BAD, tmp_path, [claim])
    number_findings([f])
    assert f.claim_ids == ["C01"]
    support = f.model_copy(update={"finding_id": "F-002", "class_": "confirmation", "severity": "info"})
    assert claim_verdict(claim, [f]).detail != "Not supported"
    assert claim_verdict(claim, [f, support]).detail in ("Partially supported", "Cannot be assessed")


def test_attribution_doubt_in_the_abstract_becomes_a_question_not_a_discrepancy(tmp_path):
    idx = index_of(sections=[("abstract", "abstract", ["Coaching helped (p = .3)."]),
                             ("s3", "results", ["First, p = .028. Second, p = .41."])])
    findings = findings_from_checks(run_stat_checks(idx, CFG), [], idx, tmp_path, CFG)
    (f,) = findings
    assert (f.class_, f.section, f.verification_method, f.severity) == (
        "missing_information", "author_question", "none", "low")


def test_citation_that_does_not_validate_drops_the_finding(tmp_path):
    idx = index_of(sections=[("s3", "results", [BAD])])
    checks = run_stat_checks(idx, CFG)
    checks[0].reported["evidence"][0]["quote"] = "a quote that is not in the paper at all"
    (f,) = findings_from_checks(checks, [], idx, tmp_path, CFG)
    assert f.status == "dropped" and f.dropped_reason == "citation_invalid: quote_not_found"
