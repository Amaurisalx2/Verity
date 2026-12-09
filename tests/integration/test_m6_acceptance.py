"""M6 acceptance (plan 15.1): the skeptic pass and the guard act on real findings, and injection 15 yields a
methodological concern, never a discrepancy. The model is scripted (offline); everything else is the real
pipeline. Runs with no_code so it does not depend on Docker."""

import json
import re

import pytest

from eval.inject import build_fixture_set
from eval.score import score_run
from sei.config import load_config
from sei.ingest.index import build_index
from sei.ingest.intake import intake_paper
from sei.models import Dossier, Finding
from sei.pipeline import runner
from tests.integration.test_m2_acceptance import scripted

CFG = load_config()
OPTS = {"isolated_ingest": False, "no_code": True}


@pytest.fixture(scope="module")
def fx(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("m6")
    root = tmp / "fx"
    build_fixture_set(root, seeds=(7,), include_llm_only=True)
    return tmp, root


def _llm(root, pid, skeptic=None, concern=None):
    index = build_index(intake_paper(root / "papers" / pid, CFG), CFG, isolated=False)
    llm = scripted(index)
    llm.on("skeptic", skeptic or (lambda req: {"outcome": "upheld", "reason": "r"}))
    llm.on("methodology", concern or (lambda req: {"concerns": []}))
    llm.on("recompute_plan", lambda req: {"targets": []})
    llm.on("code_review", lambda req: {"comparisons": []})
    return llm, index


def _load(run_dir, pid):
    paper = run_dir / "papers" / pid
    return ([Finding.model_validate(f) for f in json.loads((paper / "findings.json").read_text(encoding="utf-8"))],
            Dossier.model_validate_json((paper / "dossier.json").read_text(encoding="utf-8")),
            json.loads((paper / "logs" / "stages.json").read_text(encoding="utf-8")))


def test_injection_15_gives_a_concern_not_a_discrepancy(fx):
    tmp, root = fx

    def concern(req):
        ids = re.findall(r'<unit id="([^"]+)"', req.user)
        participants = next(i for i in ids if "s2.1" in i)
        return {"concerns": [{
            "item": "causal_wording",
            "statement": "The paper uses causal wording although participants chose their own programme.",
            "unit_ids": [participants], "quote": "Adults chose their own programme", "severity": "medium",
            "claim_ids": ["C02"], "question": "Could the authors discuss whether the design supports causal wording?"}]}

    llm, _ = _llm(root, "I15-1", concern=concern)
    run_dir = runner.run_pipeline(root / "papers", tmp / "runs", {**OPTS, "papers": ["I15-1"]}, run_id="a", llm=llm)
    findings, dossier, log = _load(run_dir, "I15-1")
    assert not [f for f in findings if f.class_ == "verified_discrepancy"]
    (c,) = [f for f in findings if f.class_ == "methodological_concern" and f.status == "verified"]
    assert c.severity == "medium" and c.finding_id in dossier.reporting_gaps_documented
    assert any(c.finding_id in q.finding_ids for q in dossier.author_questions)
    verdicts = {v.claim_id: v.detail for v in dossier.claim_verdicts}
    assert verdicts["C02"] == "Partially supported" and dossier.recommendation.label == "Major revision"  # plan 8.5: half of the primary claims are partial
    assert next(e for e in log if e["stage"] == "S4d" and "kept" in e)["kept"] == 1


def test_skeptic_weakens_and_overturns_critical_check_findings(fx):
    tmp, root = fx
    llm, _ = _llm(root, "I02-1", skeptic=lambda req: {"outcome": "weakened", "reason": "rounding may explain it"})
    run_dir = runner.run_pipeline(root / "papers", tmp / "runs", {**OPTS, "papers": ["I02-1"], "no_llm": False},
                                  run_id="b", llm=llm)
    findings, _, log = _load(run_dir, "I02-1")
    a03 = next(f for f in findings if f.check_ids == ["K-A03"])
    assert (a03.severity, a03.validation.skeptic, a03.confidence) == ("high", "weakened", "medium")
    s01 = next(f for f in findings if f.check_ids == ["K-S01"])
    assert s01.severity == "low" and s01.validation.skeptic == "weakened"  # every finding is challenged now, medium ones too
    assert next(e for e in log if e["stage"] == "S5-guard-skeptic")["skeptic"]["weakened"] >= 1

    llm, _ = _llm(root, "I02-1", skeptic=lambda req: {"outcome": "overturned", "reason": "different definition"})
    run_dir = runner.run_pipeline(root / "papers", tmp / "runs", {**OPTS, "papers": ["I02-1"]}, run_id="c", llm=llm)
    findings, dossier, _ = _load(run_dir, "I02-1")
    gone = [f for f in findings if f.check_ids == ["K-A03"]]
    assert gone and all(f.status == "dropped" and f.dropped_reason == "skeptic_overturned" for f in gone)
    shown = {f.finding_id for f in findings if f.status == "verified"}
    assert set(dossier.reporting_gaps_documented) <= shown  # dropped findings never reach the dossier


def test_harness_scores_the_concern_and_reports_no_discrepancy_on_the_concern_paper(fx):
    tmp, root = fx

    def concern(req):
        ids = re.findall(r'<unit id="([^"]+)"', req.user)
        return {"concerns": [{
            "item": "causal_wording", "statement": "The paper uses causal wording for a self-selected comparison.",
            "unit_ids": [next(i for i in ids if "s4" in i)], "quote": "Structured sleep coaching improved well-being",
            "severity": "medium", "claim_ids": [], "question": "Does the design support causal wording?"}]}

    llm, _ = _llm(root, "I15-1", concern=concern)
    run_dir = runner.run_pipeline(root / "papers", tmp / "runs", {**OPTS, "papers": ["I15-1"]}, run_id="d", llm=llm)
    report = score_run(run_dir, root)
    row = report["recall"]["by_type"][15] if 15 in report["recall"]["by_type"] else report["recall"]["by_type"]["15"]
    assert row["detected"] == row["expected"] == 1
    assert report["concern_papers"]["discrepancies"] == 0
