"""The fleet: investigators run in parallel, an empty investigation is re-planned, and so is an empty claim reading."""

import threading
from pathlib import Path

import pytest

from sei.agents.runtime import Reporter
from sei.config import load_config
from sei.dossier.build import PaperAnalysis
from sei.ingest.index import build_index
from sei.ingest.intake import intake_paper
from sei.llm.client import MockLLMClient
from sei.models import Claim
from sei.pipeline.stages import stage_claims, stage_evidence

PAPER = Path(__file__).resolve().parents[1] / "fixtures" / "papers" / "P01"
CFG = load_config()


@pytest.fixture(scope="module")
def index():
    return build_index(intake_paper(PAPER, CFG), CFG, isolated=False)


class Sink:
    def __init__(self):
        self.events, self._lock = [], threading.Lock()

    def emit(self, type_, **data):
        with self._lock:
            self.events.append((type_, data))


def _claims(index, n):
    abstract = next(u for u in index.units if u.kind == "paragraph" and u.locator.section == "abstract")
    return [Claim(claim_id=f"C{i:02d}", paper_id="P01", text=abstract.text.split(". ")[1], locators=[abstract.locator],
                  kind="primary", quantitative=False) for i in range(1, n + 1)], abstract


def _edge(u):
    return {"relation": "supported_by", "unit_id": u.unit_id, "quote": None, "values": [], "title": "t", "statement": "s"}


def test_one_investigator_per_claim_runs_at_the_same_time(index):
    claims, abstract = _claims(index, 3)
    results = next(u for u in index.units if u.kind == "paragraph" and u.locator.section == "s3")
    barrier = threading.Barrier(3, timeout=10)  # passes only when all three investigators are inside a model call together

    def respond(req):
        barrier.wait()
        return {"action": "finish", "edges": [_edge(results)]}

    llm = MockLLMClient()
    llm.on("evidence", respond)
    sink = Sink()
    analysis = PaperAnalysis(index=index)
    cands, _ = stage_evidence(index, claims, CFG, llm, analysis, report=Reporter(sink, "P01"))
    assert len(cands) == 3 and [c.claim_id for c in cands] == ["C01", "C02", "C03"]  # reported in claim order
    spawned = [d["instance"] for t, d in sink.events if t == "agent.spawned"]
    assert sorted(spawned) == ["C01", "C02", "C03"] and sorted(analysis.agent_traces) == [f"investigator:C0{i}" for i in (1, 2, 3)]


def test_an_investigator_that_finds_nothing_is_re_planned_with_a_second_investigator(index):
    claims, abstract = _claims(index, 1)
    results = next(u for u in index.units if u.kind == "paragraph" and u.locator.section == "s3")
    efforts = []

    def respond(req):
        efforts.append(req.effort)
        return {"action": "finish", "edges": [_edge(results)] if req.effort == "high" else []}

    llm = MockLLMClient()
    llm.on("evidence", respond)
    sink = Sink()
    analysis = PaperAnalysis(index=index)
    cands, _ = stage_evidence(index, claims, CFG, llm, analysis, report=Reporter(sink, "P01"))
    assert efforts == ["low", "high"] and len(cands) == 1
    assert any("first investigator found no evidence" in r and "second investigator" in r for r in analysis.replans)
    assert [t for t, _ in sink.events].count("plan.revised") == 1


def test_a_claim_reading_that_finds_nothing_is_re_planned_as_a_sweep_by_the_strong_model(index):
    abstract = next(u for u in index.units if u.kind == "paragraph" and u.locator.section == "abstract")
    sentence = abstract.text.split(". ")[1].rstrip(".") + "."
    tiers = []

    def respond(req):
        tiers.append(req.tier)
        if req.tier == "cheap":
            return {"claims": []}
        return {"claims": [{"text": sentence, "unit_id": abstract.unit_id, "kind": "primary", "quantitative": False,
                            "numeric_assertions": []}]}

    llm = MockLLMClient()
    llm.on("claims", respond)
    sink = Sink()
    analysis = PaperAnalysis(index=index)
    cr = stage_claims(index, "P01", CFG, llm, analysis, Reporter(sink, "P01"))
    assert cr is not None and len(cr.claims) == 1 and tiers[0] == "cheap" and "strong" in tiers[1:]
    assert analysis.replans and "re-planned" in analysis.replans[0]
    assert [t for t, _ in sink.events] == ["plan.revised"]


def test_a_failed_methodology_audit_is_repeated_with_low_effort(index):
    from sei.llm.client import LLMResponseError
    from sei.pipeline.stages import stage_methodology

    claims, _ = _claims(index, 1)
    efforts = []

    def respond(req):
        efforts.append(req.effort)
        if req.effort is None:
            raise LLMResponseError("output was truncated at the token limit")
        return {"concerns": []}

    llm = MockLLMClient()
    llm.on("methodology", respond)
    analysis = PaperAnalysis(index=index)
    stage_methodology(index, claims, "P01", PAPER, CFG, llm, analysis, Reporter(Sink(), "P01"))
    assert efforts == [None, "low"] and any("Methodology audit" in r for r in analysis.replans)
    assert not any("failed" in n for n in analysis.notes)


def test_an_investigator_whose_loop_breaks_is_replaced_by_a_fresh_one(index):
    from sei.llm.client import LLMResponseError

    claims, _ = _claims(index, 1)
    results = next(u for u in index.units if u.kind == "paragraph" and u.locator.section == "s3")
    calls = []

    def respond(req):
        calls.append(req.effort)
        if len(calls) == 1:
            raise LLMResponseError("malformed answer")
        return {"action": "finish", "edges": [_edge(results)]}

    llm = MockLLMClient()
    llm.on("evidence", respond)
    analysis = PaperAnalysis(index=index)
    cands, _ = stage_evidence(index, claims, CFG, llm, analysis, report=Reporter(Sink(), "P01"))
    assert len(cands) == 1 and calls == ["low", "high"] and any("failed" in r and "fresh investigator" in r for r in analysis.replans)
    assert not analysis.notes
