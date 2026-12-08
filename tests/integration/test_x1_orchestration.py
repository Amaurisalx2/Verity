"""X1 acceptance (product spec 6, 7, 9.6): the Lead Investigator plans, agents run as a persisted task graph in
parallel, and every event describes work that happened. Offline: the model is scripted."""

import json
import re
from collections import Counter

import pytest

from eval.inject import build_fixture_set
from sei.config import load_config
from sei.ingest.index import build_index
from sei.ingest.intake import intake_paper
from sei.models import ReviewIntent
from sei.pipeline import runner, tasks as tasks_mod
from sei.pipeline.lead import build_plan, interpret_instruction, keyword_intent
from tests.integration.test_m2_acceptance import scripted

CFG = load_config()
OPTS = {"isolated_ingest": False, "no_code": True}


@pytest.fixture(scope="module")
def fx(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("x1")
    root = tmp / "fx"
    build_fixture_set(root, seeds=(7,), include_llm_only=True)
    return tmp, root


def _llm(root, pid):
    index = build_index(intake_paper(root / "papers" / pid, CFG), CFG, isolated=False)
    llm = scripted(index)
    llm.on("skeptic", lambda req: {"outcome": "upheld", "reason": "r"})
    llm.on("methodology", lambda req: {"concerns": []})
    llm.on("recompute_plan", lambda req: {"targets": []})
    llm.on("code_review", lambda req: {"comparisons": []})
    return llm


def _events(run_dir):
    return [json.loads(x) for x in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]


def _tasks(run_dir, pid):
    return {t["key"]: t for t in json.loads((run_dir / "papers" / pid / "tasks.json").read_text(encoding="utf-8"))}


def test_a_scripted_run_persists_plan_tasks_and_ordered_events(fx):
    tmp, root = fx
    run_dir = runner.run_pipeline(root / "papers", tmp / "r1", {**OPTS, "papers": ["I15-1"]}, run_id="a", llm=_llm(root, "I15-1"))
    tasks = _tasks(run_dir, "I15-1")
    assert set(tasks) == {"ingest", "claims", "plan", "stat", "data", "code", "method", "evidence", "guardian", "writers"}
    assert tasks["claims"]["status"] == "completed" and tasks["claims"]["outputs"]["claims"] >= 1
    assert tasks["code"]["status"] in ("completed", "partial") and tasks["data"]["status"] in ("completed", "partial")
    assert tasks["guardian"]["depends_on"] and all(t["task_id"].startswith("I15-1:") for t in tasks.values())
    plan = json.loads((run_dir / "papers" / "I15-1" / "plan.json").read_text(encoding="utf-8"))
    assert plan["claims_found"] == tasks["claims"]["outputs"]["claims"]
    ev = _events(run_dir)
    assert [e["seq"] for e in ev] == list(range(1, len(ev) + 1)) and all(e["investigation_id"] == "a" for e in ev)
    types = [e["type"] for e in ev]
    assert types[0] == "investigation.created" and types[-1] == "investigation.completed"
    for t in ("investigation.intent", "phase.investigation.started", "document.parsed", "claim.extracted",
              "investigation.plan.created", "phase.investigation.completed", "phase.verification.started", "evidence.mapped",
              "phase.verification.completed", "phase.dossier.started", "phase.dossier.completed", "dossier.generated",
              "collection.started", "collection.completed"):
        assert t in types, t
    first = {t: types.index(t) for t in set(types)}
    assert first["phase.investigation.started"] < first["claim.extracted"] < first["investigation.plan.created"] < first["phase.verification.started"] < first["phase.dossier.started"] < first["dossier.generated"]


def test_events_are_truthful_every_started_agent_finishes_once_and_nothing_finishes_unstarted(fx):
    tmp, root = fx
    run_dir = runner.run_pipeline(root / "papers", tmp / "r2", {**OPTS, "papers": ["I15-1"]}, run_id="b", llm=_llm(root, "I15-1"))
    ev = _events(run_dir)
    started = Counter(e["task_id"] for e in ev if e["type"] == "agent.started")
    ended = Counter(e["task_id"] for e in ev if e["type"] in ("agent.completed", "agent.failed"))
    skipped = {e["task_id"] for e in ev if e["type"] == "agent.skipped"}
    assert started == ended and all(n == 1 for n in started.values())
    assert not (set(started) & skipped)
    assert set(started) | skipped == set(f"I15-1:{k}" for k in _tasks(run_dir, "I15-1"))
    for e in ev:
        if e["type"] == "agent.completed":
            s = next(x for x in ev if x["type"] == "agent.started" and x["task_id"] == e["task_id"])
            assert s["seq"] < e["seq"]
    for k, t in _tasks(run_dir, "I15-1").items():  # a finished task always has timing, a skipped one never ran
        assert (t["seconds"] is not None) == (t["task_id"] in started)


def test_parallel_execution_gives_the_same_files_as_one_task_at_a_time(fx):
    tmp, root = fx
    out = {}
    for workers in (1, 4):
        run_dir = runner.run_pipeline(root / "papers", tmp / f"r{workers}", {**OPTS, "papers": ["I15-1"], "task_workers": workers},
                                      run_id="c", llm=_llm(root, "I15-1"), clock=lambda: "t")
        p = run_dir / "papers" / "I15-1"
        out[workers] = {n: (p / n).read_text(encoding="utf-8") for n in ("findings.json", "checks.json", "claims.json",
                                                                          "evidence_graph.json", "dossier.json", "dossier.md")}
    assert out[1] == out[4]


def test_a_task_that_raises_is_failed_and_the_paper_still_gets_its_dossier(fx, monkeypatch):
    tmp, root = fx

    def boom(*a, **k):
        raise RuntimeError("stat checks exploded")

    monkeypatch.setattr(tasks_mod, "run_check_stage", boom)
    run_dir = runner.run_pipeline(root / "papers", tmp / "r3", {**OPTS, "papers": ["I15-1"]}, run_id="d", llm=_llm(root, "I15-1"))
    t = _tasks(run_dir, "I15-1")
    assert t["stat"]["status"] == "failed" and "stat checks exploded" in t["stat"]["errors"][0]
    assert t["guardian"]["status"] == "completed" and t["writers"]["status"] == "completed"
    assert any(e["type"] == "agent.failed" and e["key"] == "stat" for e in _events(run_dir))
    assert (run_dir / "papers" / "I15-1" / "dossier.md").is_file()


def test_without_a_model_dependent_tasks_are_blocked_with_the_reason(fx):
    tmp, root = fx
    run_dir = runner.run_pipeline(root / "papers", tmp / "r4", {**OPTS, "papers": ["I15-1"], "no_llm": True}, run_id="e")
    t = _tasks(run_dir, "I15-1")
    for key in ("claims", "method", "evidence", "writers"):
        assert t[key]["status"] == "blocked" and t[key]["reason"], key
    assert t["stat"]["status"] in ("completed", "partial") and t["guardian"]["status"] == "completed"
    assert t["claims"]["started_at"] is None


def test_the_instruction_changes_the_plan_only_where_the_user_said_so(fx):
    tmp, root = fx
    run_dir = runner.run_pipeline(root / "papers", tmp / "r5", {**OPTS, "papers": ["I15-1"], "no_llm": True, "instruction": "Quick look, skip the statistical checks"},
                                  run_id="f")
    pid = next((run_dir / "papers").iterdir()).name
    t = _tasks(run_dir, pid)
    assert t["stat"]["status"] == "not_applicable" and "user's request" in t["stat"]["reason"]
    intent = json.loads((run_dir / "intent.json").read_text(encoding="utf-8"))
    assert intent["depth"] == "quick" and intent["skip"] == ["statistical"] and intent["interpreted_by"] == "keywords"
    assert any(e["type"] == "investigation.intent" and e["skip"] == ["statistical"] for e in _events(run_dir))


def test_keyword_reading_of_a_spoken_request():
    i = keyword_intent("Review this paper thoroughly. Focus on whether the statistical results support the main conclusions, "
                       "check the supplementary dataset for inconsistencies, and try to reproduce the main analysis.")
    assert i.depth == "thorough" and {"statistics", "data", "reproducibility", "claims"} <= set(i.focus) and i.skip == []
    j = keyword_intent("Don't run any scripts, and without the data checks please")
    assert set(j.skip) == {"reproducibility", "data"} and not set(j.focus) & {"reproducibility", "data"}
    assert keyword_intent("").skip == [] and interpret_instruction("  ", "text", None) == ReviewIntent()


def test_the_model_reading_is_used_when_available_and_the_keyword_reading_when_it_fails():
    from sei.llm.client import MockLLMClient
    llm = MockLLMClient()
    llm.on("instruction", lambda req: {"depth": "thorough", "focus": ["data"], "skip": [], "clarification": "Which dataset?"})
    i = interpret_instruction("look at the numbers", "voice", llm)
    assert (i.interpreted_by, i.source, i.clarification, i.focus) == ("model", "voice", "Which dataset?", ["data"])
    j = interpret_instruction("skip the code", "text", MockLLMClient())  # no recording: the call fails
    assert j.interpreted_by == "keywords" and j.skip == ["reproducibility"]


def test_plan_blocks_and_skips_only_with_a_stated_reason(fx):
    tmp, root = fx
    pm = intake_paper(root / "papers" / "I15-1", CFG)
    index = build_index(pm, CFG, isolated=False)
    plan = build_plan(pm, index, ReviewIntent(depth="quick"), 3, {}, True)
    acts = {p.key: p for p in plan.tasks}
    assert acts["method"].action == "skip" and "quick" in acts["method"].reason
    assert all(p.action == "run" for k, p in acts.items() if k not in ("method", "data", "code"))
    assert all(p.reason for p in plan.tasks if p.action != "run")
    none = build_plan(pm, index, ReviewIntent(), 0, {}, True)
    assert {p.key: p.action for p in none.tasks}["evidence"] == "blocked" and {p.key: p.action for p in none.tasks}["writers"] == "blocked"


def test_a_paper_with_only_a_pdf_has_data_and_code_tasks_marked_not_applicable_with_reason(fx, tmp_path):
    import shutil
    _, root = fx
    only = tmp_path / "in" / "P9"
    only.mkdir(parents=True)
    shutil.copy(next((root / "papers" / "I15-1").glob("*.pdf")), only / "paper.pdf")
    run_dir = runner.run_pipeline(tmp_path / "in", tmp_path / "r", {**OPTS, "no_llm": True}, run_id="g")
    t = _tasks(run_dir, "P9")
    assert t["code"]["status"] == "not_applicable" and "no code" in t["code"]["reason"]
    assert t["data"]["status"] == "not_applicable" and "data file" in t["data"]["reason"]
    assert any(e["type"] == "agent.skipped" and e["key"] == "code" for e in _events(run_dir))
