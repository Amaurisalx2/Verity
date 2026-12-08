"""X5 acceptance (product spec 10.3): Ask the Auditor answers only from the stored review, cites only records and
locators that exist, and says so when the review cannot answer."""

import json

import pytest
from fastapi.testclient import TestClient

from eval.inject import build_fixture_set
from sei.agents.ask import ask, load_review, retrieve
from sei.api.app import create_app
from sei.config import load_config
from sei.ingest.index import build_index
from sei.ingest.intake import intake_paper
from sei.llm.client import MockLLMClient
from sei.pipeline import runner
from tests.integration.test_m2_acceptance import scripted

CFG = load_config()


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("x5")
    fx = tmp / "fx"
    build_fixture_set(fx, seeds=(7,), include_llm_only=True)
    index = build_index(intake_paper(fx / "papers" / "I01-1", CFG), CFG, isolated=False)
    llm = scripted(index)
    llm.on("skeptic", lambda req: {"outcome": "upheld", "reason": "r"})
    llm.on("methodology", lambda req: {"concerns": []})
    llm.on("recompute_plan", lambda req: {"targets": []})
    llm.on("code_review", lambda req: {"comparisons": []})
    runs = tmp / "runs"
    run_dir = runner.run_pipeline(fx / "papers", runs, {"papers": ["I01-1"], "no_code": True, "isolated_ingest": False,
                                                        "instruction": "Quick look but skip the data checks"}, run_id="r", llm=llm)
    review = load_review(run_dir)
    finding = next(r for r in review.records if r.kind == "finding" and "verified discrepancy" in r.text)
    return tmp, run_dir, runs, review, finding


def test_the_review_is_turned_into_records_with_validated_locators(env):
    _, _, _, review, finding = env
    kinds = {r.kind for r in review.records}
    assert {"claim", "finding", "data_code", "recommendation", "coverage", "scope", "task"} <= kinds
    assert finding.id.startswith("I01-1:F-") and finding.locators and set(finding.locators) <= review.locators
    assert finding.id in review.finding_ids


def test_a_question_about_a_finding_retrieves_that_finding(env):
    _, _, _, review, finding = env
    fid = finding.id.split(":")[-1]
    assert finding.id in {r.id for r in retrieve(f"Why did you flag {fid}?", review.records)}
    top = retrieve("Why was the sample size flagged as a discrepancy?", review.records)
    assert any(r.kind == "finding" for r in top[:3])


def test_questions_about_reproduction_scope_and_uncertainty_pull_the_review_statuses(env):
    _, _, _, review, _ = env
    ids = lambda q: {r.id.split(":", 1)[-1] for r in retrieve(q, review.records)}
    assert "data_code" in ids("Did you actually reproduce the main result?")
    assert {"scope"} <= ids("Which steps did you skip?")
    assert "coverage" in ids("Which findings are still uncertain?")
    assert "recommendation" in ids("What is the overall recommendation?")


def test_without_a_model_the_answer_is_assembled_from_the_records(env):
    _, run_dir, _, _, finding = env
    a = ask(f"Why did you flag {finding.id.split(':')[-1]}?", run_dir, None, None)
    assert a.mode == "records" and a.can_answer and finding.id in a.record_ids and a.finding_ids == [finding.id]
    assert set(a.locators) == set(finding.locators) and "verified discrepancy" in a.answer


def test_a_grounded_model_answer_is_used_and_its_sources_are_returned(env):
    _, run_dir, _, _, finding = env
    llm = MockLLMClient()
    seen = {}

    def responder(req):
        seen["user"] = req.user
        return {"can_answer": True, "answer": f"It was flagged because of {finding.id}: the abstract and the table disagree.",
                "record_ids": [finding.id], "missing": None}

    llm.on("ask", responder)
    a = ask(f"Why did you flag {finding.id.split(':')[-1]}?", run_dir, None, llm)
    assert a.mode == "model" and a.note is None and a.finding_ids == [finding.id]
    assert f'<record id="{finding.id}"' in seen["user"] and "Question:" in seen["user"]


@pytest.mark.parametrize("bad", [
    {"can_answer": True, "answer": "See I01-1:F-999.", "record_ids": ["I01-1:F-999"]},
    {"can_answer": True, "answer": "It was F-777 that mattered.", "record_ids": []},
    {"can_answer": True, "answer": "Because of something.", "record_ids": []},
    {"can_answer": True, "answer": "Look at I01-1/paper.pdf#p9/s1/para1 for it.", "record_ids": ["x"]},
    {"can_answer": True, "answer": " ".join(["word"] * 250), "record_ids": ["x"]},
])
def test_an_answer_that_cites_something_the_review_does_not_contain_is_replaced(env, bad):
    _, run_dir, _, _, finding = env
    llm = MockLLMClient()
    llm.on("ask", lambda req: {**bad, "record_ids": [finding.id if r == "x" else r for r in bad["record_ids"]], "missing": None})
    a = ask(f"Why did you flag {finding.id.split(':')[-1]}?", run_dir, None, llm)
    assert a.mode == "records" and a.note and "not used" in a.note and finding.id in a.record_ids


def test_a_model_failure_falls_back_to_the_records_with_a_note(env):
    _, run_dir, _, _, finding = env
    a = ask("Why was the sample size flagged?", run_dir, None, MockLLMClient())  # no recording: the call fails
    assert a.mode == "records" and "unavailable" in a.note


def test_a_question_the_review_cannot_answer_says_so_and_names_what_is_missing(env):
    _, run_dir, _, _, _ = env
    a = ask("Zebra quantum telescope zzzz?", run_dir, None, None)
    assert a.can_answer is False and "does not contain" in a.answer and a.missing
    llm = MockLLMClient()
    llm.on("ask", lambda req: {"can_answer": False, "answer": "The review has no data on this.", "record_ids": [],
                                "missing": "A supplied dataset"})
    b = ask("What is the effect size in the unpublished replication?", run_dir, None, llm)
    assert b.mode == "model" and b.can_answer is False and b.missing == "A supplied dataset"


def test_the_endpoint_validates_logs_and_answers(env):
    _, run_dir, runs, _, finding = env
    c = TestClient(create_app(runs, llm_factory=lambda options, d: None))
    r = c.post("/api/runs/r/ask", json={"question": f"Why did you flag {finding.id.split(':')[-1]}?"})
    assert r.status_code == 200 and r.json()["finding_ids"] == [finding.id]
    assert c.post("/api/runs/r/ask", json={"question": "  "}).status_code == 400
    assert c.post("/api/runs/r/ask", json={"question": "x", "paper_id": "NOPE"}).status_code == 404
    assert c.post("/api/runs/nope/ask", json={"question": "x"}).status_code == 404
    logged = [json.loads(x) for x in (run_dir / "ask.jsonl").read_text().splitlines()]
    assert logged[0]["question"].startswith("Why did you flag") and "sources" not in logged[0]
