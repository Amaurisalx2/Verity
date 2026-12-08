import pytest
from pydantic import ValidationError

from sei.config import load_config
from sei.models import (
    AuthorQuestion, BBox, CheckResult, Citation, Claim, ClaimVerdict, CollectionSummary, Coverage,
    DataCodeCheck, Dossier, EvidenceEdge, EvidenceGraph, Finding, GraphNode, Locator, ManifestFile,
    NotRunItem, NumericAssertion, PaperManifest, ParsedNumber, Recommendation, Relation, RunManifest,
    SourceUnit, Validation, count_words,
)

LOC = Locator(paper_id="P01", kind="table_cell", file="paper.pdf", page=3, table_id="1", row=2, col=3,
              bboxes=[BBox(page=3, x0=1.0, y0=2.0, x1=3.0, y1=4.0)])


def _finding(**over):
    base = dict(
        finding_id="F-001", paper_id="P01", class_="verified_discrepancy", section="evidence_check",
        claim_ids=["C01"], title="p-value inconsistent with statistic", statement="The reported p ...",
        severity="medium", citations=[Citation(locator=LOC, quote="74.2 (6.1)", values={"mean": 74.2},
                                               role="contradicts")],
        verification_method="code_recompute", check_ids=["K-S01"],
        validation=Validation(citation_valid=True, entailment="skipped", skeptic="not_run"),
        confidence="high", status="verified",
    )
    base.update(over)
    return Finding(**base)


def _dossier(**over):
    base = dict(
        paper_id="P01", summary="A short summary.", data_code_check=DataCodeCheck(
            not_run=[NotRunItem(what="code", reason="sandbox_unavailable")]),
        recommendation=Recommendation(label="Major revision", confidence="low", assessed=False),
        coverage=Coverage(), generated_at="2026-12-07T00:00:00+00:00", model_versions={},
    )
    base.update(over)
    return Dossier(**base)


ALL_RECORDS = [
    LOC,
    SourceUnit(unit_id=LOC.canonical, locator=LOC, kind="table_cell", text="Treatment | Mean (SD) | 74.2 (6.1)",
               numbers=[ParsedNumber(value=74.2, raw="74.2", span=(24, 28))], parent_id="P01/paper.pdf#p3/table1",
               structured={"row": 2}, content_hash="abc", extraction_confidence=0.9),
    Claim(claim_id="C01", paper_id="P01", text="Treatment improved scores.", locators=[LOC], kind="primary",
          quantitative=True, numeric_assertions=[NumericAssertion(value=3.1, comparator="approx", unit="points")]),
    EvidenceEdge(edge_id="E1", paper_id="P01", src="C01", dst="table1", relation="supported_by",
                 locators=[LOC], origin="llm"),
    CheckResult(check_id="K-S01", paper_id="P01", check_type="pvalue_recompute", targets=[LOC],
                reported={"p": 0.002}, recomputed={"p": 0.028}, tolerance={"rule": "7.1"}, outcome="fail",
                reason="mismatch"),
    _finding(),
    ClaimVerdict(claim_id="C01", verdict="Not supported", finding_ids=["F-001"], confidence="high",
                 rationale="See F-001."),
    EvidenceGraph(paper_id="P01", nodes=[GraphNode(node_id="C01", node_type="claim", label="C01")],
                  edges=[EvidenceEdge(edge_id="E1", paper_id="P01", src="C01", dst="t1", relation="verified_by",
                                      origin="code")]),
    _dossier(author_questions=[AuthorQuestion(question="Could you clarify ...?", finding_ids=["F-001"])]),
    Relation(relation_id="R-001", type="identical_data", paper_ids=["P01", "P02"], claim_ids=["P01:C01", "P02:C01"],
             citations=[Citation(locator=LOC, role="context")], method="hash", confidence="high",
             explanation="Same SHA-256."),
    CollectionSummary(paper_count=2, recommendation_counts={"Minor revision": 2}, mean_coverage=0.5),
    ManifestFile(path="paper.pdf", cls="paper_pdf", size=10, sha256="00"),
    PaperManifest(paper_id="P01", root="/x/P01", main_pdf="paper.pdf",
                  files=[ManifestFile(path="paper.pdf", cls="paper_pdf", size=10, sha256="00")]),
    RunManifest(run_id="r1", created_at="2026-12-07T00:00:00+00:00", input_dir="/x", options={"cheap": True},
                papers=[]),
]


@pytest.mark.parametrize("record", ALL_RECORDS, ids=lambda r: type(r).__name__)
def test_every_record_round_trips_through_json(record):
    clone = type(record).model_validate_json(record.model_dump_json())
    assert clone == record


def test_finding_serializes_class_underscore_field_name():
    assert '"class_"' in _finding().model_dump_json()


def test_unit_id_must_equal_locator_canonical():
    with pytest.raises(ValidationError):
        SourceUnit(unit_id="other", locator=LOC, kind="table_cell", text="x", content_hash="h",
                   extraction_confidence=1.0)


def test_summary_over_150_words_is_rejected():
    with pytest.raises(ValidationError, match="151 words"):
        _dossier(summary=" ".join(["word"] * 151))


def test_summary_of_exactly_150_words_is_accepted():
    _dossier(summary=" ".join(["word"] * 150))


def test_locator_tokens_do_not_count_toward_summary_words():
    text = "Treatment helped. P07/paper.pdf#p4/s3.2/para2 " + " ".join(["w"] * 148)
    assert count_words(text) == 150
    _dossier(summary=text)


def test_coverage_ratio_is_zero_without_claims():
    assert Coverage().ratio == 0.0
    assert Coverage(claims_total=4, claims_independently_verified=1).ratio == 0.25


def test_default_config_loads_and_matches_plan_constants():
    cfg = load_config()
    assert cfg.dossier.summary_max_words == 150
    assert cfg.validator.max_quote_chars == 200
    assert cfg.validator.fuzzy_min_similarity == 0.95
    assert cfg.confidence.coverage_high == 0.6 and cfg.confidence.coverage_low == 0.25
    assert cfg.sandbox.network == "none" and cfg.sandbox.wall_seconds_per_script == 300


def test_older_runs_still_load_with_the_new_labels():
    from sei.models import ClaimVerdict, Recommendation

    r = Recommendation.model_validate({"label": "Cannot be determined", "confidence": "low"})
    assert (r.label, r.assessed) == ("Major revision", False)
    v = ClaimVerdict.model_validate({"claim_id": "C01", "verdict": "Partially supported", "confidence": "low", "rationale": "r"})
    assert (v.verdict, v.detail, v.partial) == ("Cannot be assessed", "Partially supported", True)
    assert ClaimVerdict(claim_id="C02", verdict="Contradicted", confidence="low", rationale="r").detail == "Not supported"
