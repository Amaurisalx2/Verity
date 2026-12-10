from pathlib import Path

import pytest

from sei.agents.writers import template_summary, write_questions, write_summary
from sei.config import load_config
from sei.ingest.index import build_index
from sei.ingest.intake import intake_paper
from sei.llm.client import LLMError, MockLLMClient
from sei.models import Citation, Claim, Finding, Locator, SourceIndex, Validation, count_words

PAPER = Path(__file__).resolve().parents[1] / "fixtures" / "papers" / "P01"
CFG = load_config()


@pytest.fixture(scope="module")
def index() -> SourceIndex:
    return build_index(intake_paper(PAPER, CFG), CFG, isolated=False)


def _claims(index):
    u = next(x for x in index.units if x.kind == "paragraph" and x.locator.section == "abstract")
    return [Claim(claim_id="C01", paper_id="P01", text="Coaching improved well-being.", locators=[u.locator],
                  kind="primary", quantitative=False)], u


def _sentences(unit_id, words_each, n):
    return {"sentences": [{"text": " ".join(["word"] * words_each) + ".", "unit_id": unit_id} for _ in range(n)]}


def test_summary_puts_a_locator_after_each_sentence_and_counts_words_without_locators(index):
    claims, unit = _claims(index)
    llm = MockLLMClient()
    llm.on("summary", lambda req: {"sentences": [
        {"text": "The paper reports a trial of sleep coaching.", "unit_id": unit.unit_id},
        {"text": "It claims higher well-being.", "unit_id": unit.unit_id}]})
    res = write_summary(claims, index, llm, CFG, "P01")
    assert res.text == (f"The paper reports a trial of sleep coaching. {unit.unit_id} "
                        f"It claims higher well-being. {unit.unit_id}")
    assert res.locators == {unit.unit_id} and res.notes == []
    assert count_words(res.text) == 12


def test_summary_request_is_cheap_tier_and_only_contains_abstract_units(index):
    claims, unit = _claims(index)
    llm = MockLLMClient()
    llm.on("summary", lambda req: _sentences(unit.unit_id, 5, 1))
    write_summary(claims, index, llm, CFG, "P01")
    req = llm.requests[0]
    assert req.tier == "cheap" and "at most 150 words" in req.user and unit.unit_id in req.user
    assert "P01/paper.pdf#p1/s3/" not in req.user


def test_over_long_summary_is_regenerated_with_a_tighter_limit_then_truncated_at_a_sentence(index):
    claims, unit = _claims(index)
    llm = MockLLMClient()
    llm.on("summary", lambda req: _sentences(unit.unit_id, 40, 6))  # 240 words every time
    res = write_summary(claims, index, llm, CFG, "P01")
    assert [r.prompt_name for r in llm.requests] == ["summary"] * 3
    assert "at most 125 words" in llm.requests[1].user
    assert count_words(res.text) == 120 and res.text.count(unit.unit_id) == 3  # three whole sentences fit
    assert res.text.rstrip().endswith(unit.unit_id)
    assert any("shortened" in n for n in res.notes)


def test_summary_sentence_with_invented_number_is_dropped(index):
    claims, unit = _claims(index)
    llm = MockLLMClient()
    llm.on("summary", lambda req: {"sentences": [
        {"text": "The trial enrolled 9999 adults.", "unit_id": unit.unit_id}]})
    res = write_summary(claims, index, llm, CFG, "P01")
    assert res.text == "" and "9999" not in res.text
    assert any("numbers absent" in n for n in res.notes)


def test_summary_sentence_keeps_a_number_present_in_the_cited_unit(index):
    claims, unit = _claims(index)
    llm = MockLLMClient()
    llm.on("summary", lambda req: {"sentences": [
        {"text": "The trial enrolled 60 adults.", "unit_id": unit.unit_id}]})
    res = write_summary(claims, index, llm, CFG, "P01")
    assert res.text.startswith("The trial enrolled 60 adults.") and res.locators == {unit.unit_id}


def test_a_leading_dot_p_value_matches_the_same_value_written_with_a_zero(index):
    claims, unit = _claims(index)
    llm = MockLLMClient()
    llm.on("summary", lambda req: {"sentences": [
        {"text": "The reported effect had p = 0.028.", "unit_id": unit.unit_id}]})
    res = write_summary(claims, index, llm, CFG, "P01")
    assert "p = 0.028" in res.text and res.notes == []


def test_question_with_invented_number_falls_back_to_the_finding_statement():
    llm = MockLLMClient()
    llm.on("question", lambda req: {"question": "Why did 9999 participants drop out?"})
    (q,) = write_questions([_finding("F-001", "high")], llm, CFG, "P01")
    assert "9999" not in q.question and "Statement of F-001." in q.question


def test_sentences_citing_units_outside_the_input_are_discarded(index):
    claims, unit = _claims(index)
    llm = MockLLMClient()
    llm.on("summary", lambda req: {"sentences": [
        {"text": "Kept sentence.", "unit_id": unit.unit_id},
        {"text": "Invented source.", "unit_id": "P01/paper.pdf#p9/s9/para9"}]})
    res = write_summary(claims, index, llm, CFG, "P01")
    assert "Invented" not in res.text and "Kept sentence." in res.text


def _finding(fid, severity, cls="verified_discrepancy"):
    loc = Locator(paper_id="P01", kind="text", file="paper.pdf", page=1, section="s3", para=1)
    return Finding(finding_id=fid, paper_id="P01", class_=cls, section="evidence_check", claim_ids=["C01"],
                   title="t", statement=f"Statement of {fid}.", severity=severity,
                   citations=[Citation(locator=loc, quote="q", role="contradicts")],
                   verification_method="llm_entailed", check_ids=[],
                   validation=Validation(citation_valid=True, entailment="entailed", skeptic="not_run"),
                   confidence="medium", status="verified")


def test_one_question_per_issue_finding_ranked_by_severity_with_finding_ids():
    fs = [_finding("F-001", "low"), _finding("F-002", "high"), _finding("F-003", "info", cls="confirmation"),
          _finding("F-004", "medium")]
    llm = MockLLMClient()
    llm.on("question", lambda req: {"question": "Could you clarify? " + req.user.split("Finding: ")[1].split("\n")[0]})
    qs = write_questions(fs, llm, CFG, "P01")
    assert [q.finding_ids for q in qs] == [["F-002"], ["F-004"], ["F-001"]]  # confirmations never get a question
    assert qs[0].question.startswith("Could you clarify?") and "Statement of F-002." in qs[0].question


def test_questions_are_capped_at_ten():
    fs = [_finding(f"F-{i:03d}", "medium") for i in range(1, 15)]
    llm = MockLLMClient()
    llm.on("question", lambda req: {"question": "Q?"})
    assert len(write_questions(fs, llm, CFG, "P01")) == 10


def test_question_falls_back_to_a_neutral_template_when_the_model_fails():
    llm = MockLLMClient()
    llm.on("question", lambda req: (_ for _ in ()).throw(LLMError("down")))
    (q,) = write_questions([_finding("F-001", "high")], llm, CFG, "P01")
    assert q.finding_ids == ["F-001"] and "Statement of F-001." in q.question and q.question.endswith("?")


def test_template_summary_is_cited_and_respects_the_word_limit(index):
    claims, unit = _claims(index)
    res = template_summary(claims, 40)
    assert unit.unit_id in res.text
    assert count_words(res.text) <= 40
    assert "unavailable" in " ".join(res.notes)
