"""M2 acceptance (plan 15.1): a run on the fixture produces a dossier with numbered claims, verdicts and
citations; 100% of citations validate; the summary is at most 150 words. The model is scripted, so the test is
offline and deterministic; it exercises the whole S2, S3, S5, S6 path including the validator."""

import json
import re
from pathlib import Path

import pytest

from sei.config import load_config
from sei.dossier.render import SECTION_NAMES
from sei.dossier.validate import validate_dossier
from sei.ingest.index import build_index
from sei.ingest.intake import intake_paper
from sei.llm.client import BudgetExceeded, LLMError, MockLLMClient
from sei.llm.provider import OpenAICompatClient, TokenLedger
from sei.models import Dossier, Finding, SourceIndex, count_words
from sei.pipeline import runner
from sei.verify.validator import validate_citation

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "papers"
CFG = load_config()
OPTS = {"isolated_ingest": False, "no_code": True}  # offline: no dependence on a Docker daemon


@pytest.fixture(scope="module")
def fixture_index() -> SourceIndex:
    return build_index(intake_paper(FIXTURES / "P01", CFG), CFG, isolated=False)


def _units(req_user: str) -> list[str]:
    return re.findall(r'<unit id="([^"]+)"', req_user)


def scripted(index: SourceIndex, *, entail="entailed", contradict=False) -> MockLLMClient:
    abstract = next(u for u in index.units if u.kind == "paragraph" and u.locator.section == "abstract")
    results = next(u for u in index.units if u.kind == "paragraph" and u.locator.section == "s3")
    sentences = [s.strip() for s in abstract.text.split(". ") if s.strip()]
    headline, closing = sentences[1].rstrip(".") + ".", "Coaching improved well-being."
    llm = MockLLMClient()
    llm.on("claims", lambda req: {"claims": [
        {"text": headline, "unit_id": abstract.unit_id, "kind": "primary", "quantitative": False,
         "numeric_assertions": []},  # no numeric assertion: the S4a checks never link to these claims
        {"text": closing, "unit_id": abstract.unit_id, "kind": "primary", "quantitative": False,
         "numeric_assertions": []}]})

    def evidence(req):
        ids = _units(req.user)
        assert results.unit_id in ids
        claim_id = re.search(r"Claim (C\d\d)", req.user).group(1)
        relation = "contradicted_by" if (contradict and claim_id == "C02") else "supported_by"
        return {"reasoning": "r", "edges": [{
            "relation": relation, "unit_id": results.unit_id, "quote": results.text[:60],
            "values": [],
            "title": "Results paragraph reports the group comparison",
            "statement": "The paper reports the group comparison in the results paragraph, which "
                         + ("contradicts" if relation == "contradicted_by" else "supports") + " the claim."}]}

    llm.on("evidence", evidence)
    llm.on("entailment", lambda req: {"verdict": entail, "reason": "The unit says so."})
    llm.on("summary", lambda req: {"sentences": [
        {"text": "The paper reports a randomized trial of sleep coaching.", "unit_id": abstract.unit_id},
        {"text": "It claims higher well-being with coaching.", "unit_id": abstract.unit_id}]})
    llm.on("question", lambda req: {"question": "Could you clarify the reported comparison?"})
    llm.on("quote_repair", lambda req: {"quote": None})
    return llm


@pytest.fixture(scope="module")
def run_dir(tmp_path_factory, fixture_index):
    tmp = tmp_path_factory.mktemp("m2")
    return runner.run_pipeline(FIXTURES, tmp / "runs", OPTS, run_id="m2", llm=scripted(fixture_index))


def _paper(run_dir):
    return run_dir / "papers" / "P01"


def _load(run_dir, name, model):
    return model.model_validate_json((_paper(run_dir) / name).read_text(encoding="utf-8"))


def test_dossier_has_numbered_claims_with_verdicts_findings_and_citations(run_dir):
    d = _load(run_dir, "dossier.json", Dossier)
    assert [c.claim_id for c in d.claims] == ["C01", "C02"]
    assert all(c.locators and c.locators[0].bboxes for c in d.claims)
    assert [v.detail for v in d.claim_verdicts] == ["Supported", "Supported"]
    findings = [Finding.model_validate(f) for f in json.loads((_paper(run_dir) / "findings.json").read_text(encoding="utf-8"))]
    verified = {f.finding_id: f for f in findings if f.status == "verified"}
    # F-001 is the not_run finding for the supplied script (the tests run with no_code); F-002 is the two identical
    # model findings merged by dedupe_findings, so it carries both claims.
    assert set(verified) == {"F-001", "F-002"} and verified["F-001"].class_ == "not_run"
    assert verified["F-002"].claim_ids == ["C01", "C02"]
    for v in d.claim_verdicts:
        assert v.finding_ids and all(i in verified for i in v.finding_ids)
    assert d.recommendation.label == "Minor revision" and d.recommendation.assessed and d.recommendation.confidence == "low"
    assert "independently verified" in d.recommendation.reason
    assert d.coverage.claims_total == 2 and d.coverage.claims_independently_verified == 0


def test_every_citation_in_every_output_passes_the_validator(run_dir):
    idx = _load(run_dir, "source_index.json", SourceIndex)
    root = Path(json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))["papers"][0]["root"])
    findings = [Finding.model_validate(f) for f in json.loads((_paper(run_dir) / "findings.json").read_text(encoding="utf-8"))]
    checked = 0
    for f in findings:
        if f.status != "verified":
            continue
        for c in f.citations:
            r = validate_citation(c, idx, root, CFG)
            assert r.valid, (f.finding_id, r.reason)
            checked += 1
    d = _load(run_dir, "dossier.json", Dossier)
    for claim in d.claims:
        for loc in claim.locators:
            assert idx.get_unit(loc.canonical) is not None
            assert claim.text in idx.get_unit(loc.canonical).text
    assert checked >= 1  # the merged confirmation carries both claims but one validated citation


def test_summary_is_within_150_words_and_every_sentence_carries_a_locator(run_dir):
    d = _load(run_dir, "dossier.json", Dossier)
    assert 0 < count_words(d.summary) <= 150
    assert d.summary.count("P01/paper.pdf#p1/abstract/para1") == 2


def test_rendered_markdown_has_all_sections_citations_and_no_unvalidated_locator(run_dir):
    md = (_paper(run_dir) / "dossier.md").read_text(encoding="utf-8")
    assert re.findall(r"^## \d+\. (.+)$", md, flags=re.M) == SECTION_NAMES
    assert "\u21b3 F-002" in md and "P01/paper.pdf#p1/s3/para1" in md
    html_text = (_paper(run_dir) / "dossier.html").read_text(encoding="utf-8")
    assert 'class="cite" data-locator="P01/paper.pdf#p1/s3/para1"' in html_text
    d = _load(run_dir, "dossier.json", Dossier)
    findings = [Finding.model_validate(f) for f in json.loads((_paper(run_dir) / "findings.json").read_text(encoding="utf-8"))]
    assert validate_dossier(d, findings, {"P01/paper.pdf#p1/abstract/para1"}) == []


def test_evidence_graph_links_claims_to_validated_evidence(run_dir):
    g = json.loads((_paper(run_dir) / "evidence_graph.json").read_text(encoding="utf-8"))
    assert {n["node_id"] for n in g["nodes"] if n["node_type"] == "claim"} == {"C01", "C02"}
    assert {(e["src"], e["relation"]) for e in g["edges"]} == {("C01", "supported_by"), ("C02", "supported_by")}


def test_stage_log_records_timings_and_dropped_items(run_dir):
    log = json.loads((_paper(run_dir) / "logs" / "stages.json").read_text(encoding="utf-8"))
    stages = {e["stage"]: e for e in log if "seconds" in e and e["stage"] in ("S2", "S3", "S5", "S6")}
    assert set(stages) == {"S2", "S3", "S5", "S6"} and stages["S2"]["claims"] == 2


def test_entailment_failure_drops_findings_and_the_claim_becomes_cannot_be_assessed(tmp_path, fixture_index):
    rd = runner.run_pipeline(FIXTURES, tmp_path / "runs", OPTS, run_id="n", llm=scripted(fixture_index, entail="not_entailed"))
    d = _load(rd, "dossier.json", Dossier)
    assert [v.detail for v in d.claim_verdicts] == ["Cannot be assessed", "Cannot be assessed"]
    assert not d.recommendation.assessed
    assert any("dropped" in n for n in d.assessment_notes)
    md = (_paper(rd) / "dossier.md").read_text(encoding="utf-8")
    assert re.findall(r"^## \d+\. (.+)$", md, flags=re.M) == SECTION_NAMES


def test_entailed_contradiction_makes_the_claim_not_supported_and_triggers_a_question(tmp_path, fixture_index):
    rd = runner.run_pipeline(FIXTURES, tmp_path / "runs", OPTS, run_id="c", llm=scripted(fixture_index, contradict=True))
    d = _load(rd, "dossier.json", Dossier)
    assert [v.detail for v in d.claim_verdicts] == ["Supported", "Not supported"]
    assert d.recommendation.label == "Reject"  # half of the primary claims are Not supported
    assert d.author_questions and d.author_questions[0].finding_ids == ["F-003"]


def test_model_failure_in_claim_extraction_still_yields_a_complete_dossier(tmp_path):
    llm = MockLLMClient()
    llm.on("claims", lambda req: (_ for _ in ()).throw(LLMError("provider unreachable")))
    rd = runner.run_pipeline(FIXTURES, tmp_path / "runs", OPTS, run_id="f", llm=llm)
    d = _load(rd, "dossier.json", Dossier)
    assert d.claims == [] and not d.recommendation.assessed
    assert any("provider unreachable" in n for n in d.assessment_notes)
    md = (_paper(rd) / "dossier.md").read_text(encoding="utf-8")
    assert re.findall(r"^## \d+\. (.+)$", md, flags=re.M) == SECTION_NAMES


def test_budget_exhaustion_during_evidence_mapping_keeps_claims_and_marks_them_unassessed(tmp_path, fixture_index):
    llm = scripted(fixture_index)
    llm.on("evidence", lambda req: (_ for _ in ()).throw(BudgetExceeded("run token budget exhausted")))
    rd = runner.run_pipeline(FIXTURES, tmp_path / "runs", OPTS, run_id="b", llm=llm)
    d = _load(rd, "dossier.json", Dossier)
    assert len(d.claims) == 2 and all(v.verdict == "Cannot be assessed" for v in d.claim_verdicts)
    assert any("budget" in n for n in d.assessment_notes)


def test_missing_api_keys_degrade_every_paper_and_name_the_variable(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    cfg = load_config()
    cfg.cache.llm_dir = str(tmp_path / "cache")
    rd = runner.run_pipeline(FIXTURES, tmp_path / "runs", OPTS, cfg=cfg, run_id="k")
    d = _load(rd, "dossier.json", Dossier)
    assert d.claims == [] and any("OPENROUTER_API_KEY" in n for n in d.assessment_notes)


def test_cheap_flag_routes_every_call_to_the_cheap_model(tmp_path):
    client = runner.make_llm_client(CFG, {"cheap": True}, tmp_path, TokenLedger(1, 1))
    assert isinstance(client, OpenAICompatClient) and client.force_tier == "cheap"
    assert runner.make_llm_client(CFG, {}, tmp_path, TokenLedger(1, 1)).force_tier is None
