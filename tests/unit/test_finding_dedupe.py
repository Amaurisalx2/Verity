from sei.models import Finding, Validation
from sei.verify.verification import dedupe_findings


def _finding(fid, claim):
    return Finding(finding_id=fid, paper_id="P01", class_="confirmation", section="evidence_check",
                   claim_ids=[claim], title="same result", statement="The same result agrees.",
                   severity="info", verification_method="llm_entailed", validation=Validation(
                       citation_valid=True, entailment="entailed", skeptic="not_run"),
                   confidence="medium", status="verified")


def test_exact_duplicate_findings_merge_and_keep_both_claims():
    out = dedupe_findings([_finding("F-001", "C01"), _finding("F-002", "C02")])
    assert len(out) == 1 and out[0].claim_ids == ["C01", "C02"]
