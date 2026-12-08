"""M4 acceptance (plan 15.1): injection 3 is detected with a correct locator, and a low-confidence mapping
yields a question, never a failure. The recompute planner is scripted (offline); the interpreter, comparison,
findings and dossier are the real ones."""

import json
import re

import pytest

from eval.inject import build_fixture_set
from eval.score import score_run
from sei.llm.client import MockLLMClient
from sei.models import Dossier, Finding
from sei.pipeline import runner


def planner(low_confidence_on_table2: bool = True):
    llm = MockLLMClient()

    def respond(req):
        table1 = re.search(r'<unit id="([^"]+#p\d+/table1)"', req.user).group(1)
        table2 = re.search(r'<unit id="([^"]+#p\d+/table2)"', req.user).group(1)
        targets = []
        for row, group in ((2, "Control"), (3, "Treatment")):
            for label, stat in (("mean", "mean"), ("sd", "sd")):
                targets.append({
                    "target_unit_id": f"{table1}/r{row}c3", "reported_label": label, "file": "data/results.csv",
                    "filters": [{"column": "group", "op": "==", "value": group}], "statistic": stat,
                    "output": "value", "columns": ["score"], "group_column": None, "group_levels": [],
                    "formula": None, "coef": None, "expected_label_context": f"{group} {label} well-being",
                    "spec_stated_in_paper": True, "mapping_confidence": 0.95})
        if low_confidence_on_table2:
            targets.append({
                "target_unit_id": f"{table2}/r2c2", "reported_label": "mean", "file": "data/results.csv",
                "filters": [{"column": "group", "op": "==", "value": "Control"}], "statistic": "mean",
                "output": "value", "columns": ["symptom_count"], "group_column": None, "group_levels": [],
                "formula": None, "coef": None, "expected_label_context": "Control symptom mean",
                "spec_stated_in_paper": True, "mapping_confidence": 0.4})
        return {"targets": targets}

    llm.on("recompute_plan", respond)
    return llm


@pytest.fixture(scope="module")
def evaluated(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("m4")
    fx = tmp / "fx"
    records = {r["paper_id"]: r for r in build_fixture_set(fx, seeds=(7,), include_llm_only=True)}
    run_dir = runner.run_pipeline(fx / "papers", tmp / "runs", {"papers": ["C01", "I03-1"], "isolated_ingest": False, "no_code": True},
                                  run_id="m4", llm=planner())
    return run_dir, records, score_run(run_dir, fx)


def _load(run_dir, pid):
    paper = run_dir / "papers" / pid
    findings = [Finding.model_validate(f) for f in json.loads((paper / "findings.json").read_text(encoding="utf-8"))]
    dossier = Dossier.model_validate_json((paper / "dossier.json").read_text(encoding="utf-8"))
    return findings, dossier


def test_injection_3_is_detected_at_the_injected_table_cell(evaluated):
    run_dir, records, report = evaluated
    findings, dossier = _load(run_dir, "I03-1")
    hits = [f for f in findings if f.check_ids == ["K-D01"] and f.class_ == "verified_discrepancy"]
    assert len(hits) == 1 and hits[0].status == "verified"
    expected = records["I03-1"]["expected_locators"]
    assert [c.locator.canonical for c in hits[0].citations] == expected
    assert hits[0].finding_id in dossier.data_code_check.failed
    assert hits[0].verification_method == "code_recompute" and hits[0].confidence == "high"
    assert "computed from data/results.csv" in hits[0].statement
    row = report["recall"]["by_type"]["3"] if "3" in report["recall"]["by_type"] else report["recall"]["by_type"][3]
    assert row["detected"] == row["expected"] == 1


def test_clean_paper_recomputes_every_mapped_value_without_a_discrepancy(evaluated):
    run_dir, _, _ = evaluated
    findings, dossier = _load(run_dir, "C01")
    assert not [f for f in findings if f.check_ids == ["K-D01"] and f.class_ == "verified_discrepancy"]
    assert dossier.coverage.data_targets_planned == 5 and dossier.coverage.data_targets_recomputed == 4
    checks = json.loads((run_dir / "papers" / "C01" / "checks.json").read_text(encoding="utf-8"))
    assert sorted(c["outcome"] for c in checks if c["check_type"] == "data_recompute") == [
        "not_applicable", "pass", "pass", "pass", "pass"]


def test_low_confidence_mapping_yields_a_question_and_no_failure(evaluated):
    run_dir, _, _ = evaluated
    findings, _ = _load(run_dir, "C01")
    q = [f for f in findings if f.check_ids == ["K-D01"] and f.class_ == "missing_information"]
    assert len(q) == 1 and "low confidence" in q[0].statement
    assert q[0].section == "author_question" and q[0].verification_method == "none"


def test_without_a_model_only_integrity_checks_run_and_the_dossier_says_so(tmp_path):
    fx = tmp_path / "fx"
    build_fixture_set(fx, seeds=(7,), include_llm_only=False)
    rd = runner.run_pipeline(fx / "papers", tmp_path / "runs", {"papers": ["C01"], "no_llm": True,
                                                                 "isolated_ingest": False, "no_code": True}, run_id="n")
    dossier = Dossier.model_validate_json((rd / "papers" / "C01" / "dossier.json").read_text(encoding="utf-8"))
    assert any("Data recomputation was skipped" in n for n in dossier.assessment_notes)
    checks = json.loads((rd / "papers" / "C01" / "checks.json").read_text(encoding="utf-8"))
    assert [c["check_id"] for c in checks if c["check_id"].startswith("K-D")] == ["K-D02"]


def test_a_data_failure_reaches_both_the_data_section_and_the_documented_reporting_gaps(evaluated):
    run_dir, _, _ = evaluated
    findings, dossier = _load(run_dir, "I03-1")
    fid = next(f.finding_id for f in findings if f.check_ids == ["K-D01"] and f.class_ == "verified_discrepancy")
    assert fid in dossier.data_code_check.failed and fid in dossier.reporting_gaps_documented


def test_a_low_severity_data_failure_alone_gives_minor_revision():
    from sei.config import load_config
    from sei.dossier.recommend import recommend
    from sei.models import Citation, Claim, ClaimVerdict, Coverage, Locator, Validation

    loc = Locator(paper_id="T01", kind="text", file="paper.pdf", page=1, section="s3", para=1)
    claim = Claim(claim_id="C01", paper_id="T01", text="x", locators=[loc], kind="primary", quantitative=False)
    verdict = ClaimVerdict(claim_id="C01", verdict="Supported", finding_ids=["F-001"], confidence="high", rationale="r")
    base = dict(paper_id="T01", claim_ids=[], title="t", statement="s", citations=[Citation(locator=loc, role="context")],
                verification_method="code_recompute", validation=Validation(citation_valid=True, entailment="skipped",
                                                                           skeptic="not_run"),
                confidence="high", status="verified")
    support = Finding(finding_id="F-001", class_="confirmation", section="evidence_check", severity="info",
                      **{**base, "claim_ids": ["C01"]})
    failure = Finding(finding_id="F-002", class_="verified_discrepancy", section="data_code", severity="low", **base)
    cov = Coverage(claims_total=1, claims_independently_verified=1)
    rec = recommend([claim], [verdict], [support, failure], cov, load_config(), has_data=True, has_code=False,
                    ingest_severe=False)
    assert rec.label == "Minor revision" and rec.drivers == ["F-002"]
