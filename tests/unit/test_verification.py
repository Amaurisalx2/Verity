from pathlib import Path

import pytest

from sei.agents.evidence import CandidateFinding
from sei.config import load_config
from sei.ingest.index import build_index
from sei.ingest.intake import intake_paper
from sei.llm.client import BudgetExceeded, LLMError, MockLLMClient
from sei.models import Claim, SourceIndex
from sei.verify.graph import build_graph, impacted_claims
from sei.verify.verification import verify_candidates

PAPER = Path(__file__).resolve().parents[1] / "fixtures" / "papers" / "P01"
CFG = load_config()


@pytest.fixture(scope="module")
def index() -> SourceIndex:
    return build_index(intake_paper(PAPER, CFG), CFG, isolated=False)


def _claims(index):
    u = next(x for x in index.units if x.kind == "paragraph" and x.locator.section == "abstract")
    return [Claim(claim_id="C01", paper_id="P01", text="Coaching improved well-being.", locators=[u.locator],
                  kind="primary", quantitative=False),
            Claim(claim_id="C02", paper_id="P01", text="A secondary claim.", locators=[u.locator],
                  kind="secondary", quantitative=False)]


def _cand(index, relation="supported_by", claim_id="C01", section="s3", quote=None, values=None, title="A title",
          statement="The paper reports a result."):
    unit = next(x for x in index.units if x.kind == "paragraph" and x.locator.section == section)
    q = unit.text[:40] if quote == "good" else quote
    return CandidateFinding(claim_id=claim_id, relation=relation, unit=unit, quote=q, values=values or {},
                            title=title, statement=statement)


def _llm(entail="entailed", repair=None):
    llm = MockLLMClient()
    llm.on("entailment", lambda req: {"verdict": entail, "reason": "because"})
    llm.on("quote_repair", lambda req: {"quote": repair})
    return llm


def _verify(index, cands, llm):
    return verify_candidates(cands, _claims(index), index, PAPER, llm, CFG)


def test_valid_entailed_support_becomes_a_verified_confirmation(index):
    res = _verify(index, [_cand(index, quote="good")], _llm())
    (f,) = res.findings
    assert (f.finding_id, f.class_, f.section, f.status) == ("F-001", "confirmation", "evidence_check", "verified")
    assert (f.severity, f.verification_method, f.confidence) == ("info", "llm_entailed", "medium")
    assert f.validation.citation_valid and f.validation.entailment == "entailed" and f.validation.skeptic == "not_run"
    assert f.citations[0].role == "supports" and f.citations[0].locator.bboxes
    assert f.claim_ids == ["C01"]


def test_entailment_sees_only_the_cited_unit_and_the_statement(index):
    llm = _llm()
    _verify(index, [_cand(index, quote="good", statement="STATEMENT-X")], llm)
    req = next(r for r in llm.requests if r.prompt_name == "entailment")
    assert req.tier == "strong" and "STATEMENT-X" in req.user
    import re
    assert len(re.findall(r"<unit id=", req.user)) == 1


def test_failed_quote_gets_one_repair_and_is_then_accepted(index):
    unit_text = next(x for x in index.units if x.kind == "paragraph" and x.locator.section == "s3").text
    llm = _llm(repair=unit_text[:30])
    res = _verify(index, [_cand(index, quote="a quote the unit does not contain")], llm)
    (f,) = res.findings
    assert f.status == "verified" and f.citations[0].quote == unit_text[:30]
    assert [r.prompt_name for r in llm.requests].count("quote_repair") == 1


@pytest.mark.parametrize("repair", [None, "still not in the unit at all"])
def test_citation_that_cannot_be_repaired_is_dropped_and_never_numbered_as_a_finding(index, repair):
    res = _verify(index, [_cand(index, quote="bad quote")], _llm(repair=repair))
    (f,) = res.findings
    assert f.status == "dropped" and f.dropped_reason.startswith("citation_invalid") and f.finding_id.startswith("D-")
    assert f.validation.citation_valid is False


def test_cited_number_that_is_not_in_the_unit_is_dropped_without_repair(index):
    llm = _llm()
    res = _verify(index, [_cand(index, values={"p": 0.987654})], llm)
    assert res.findings[0].dropped_reason == "citation_invalid: number_not_found"
    assert "quote_repair" not in [r.prompt_name for r in llm.requests]


def test_not_entailed_findings_are_dropped(index):
    res = _verify(index, [_cand(index, quote="good")], _llm(entail="not_entailed"))
    f = res.findings[0]
    assert f.status == "dropped" and f.dropped_reason == "not_entailed" and f.validation.entailment == "not_entailed"


def test_partial_entailment_lowers_severity_one_level_and_narrows_the_wording(index):
    res = _verify(index, [_cand(index, "contradicted_by", quote="good")], _llm(entail="partial"))
    f = res.findings[0]
    assert (f.class_, f.severity) == ("verified_discrepancy", "medium")  # primary claim: high, minus one
    assert f.validation.entailment == "partial" and "only part" in f.statement
    assert f.citations[0].role == "contradicts"


def test_contradiction_severity_follows_claim_kind_and_confidence_is_low_without_a_skeptic(index):
    res = _verify(index, [_cand(index, "contradicted_by", "C01", quote="good"),
                          _cand(index, "contradicted_by", "C02", section="s2.1", quote="good")], _llm())
    a, b = res.findings
    assert (a.severity, a.confidence) == ("high", "low")
    assert b.severity == "medium" and b.confidence == "medium"


def test_qualified_by_is_recorded_as_partial_support_not_full_support(index):
    res = _verify(index, [_cand(index, "qualified_by", quote="good")], _llm(entail="entailed"))
    f = res.findings[0]
    assert (f.class_, f.severity) == ("confirmation", "low") and f.validation.entailment == "partial"


def test_low_extraction_confidence_lowers_confidence_one_level(index):
    fig = next(x for x in index.units if x.kind == "figure")
    cand = CandidateFinding(claim_id="C01", relation="supported_by", unit=fig, quote=None, values={},
                            title="Figure shows means", statement="The figure reports the means.")
    res = _verify(index, [cand], _llm())
    assert res.findings[0].confidence == "low"  # base medium, extraction 0.6 below the 0.8 threshold


def test_llm_failure_during_entailment_leaves_the_finding_unverified_with_a_note(index):
    llm = MockLLMClient()
    llm.on("entailment", lambda req: (_ for _ in ()).throw(LLMError("boom")))
    res = _verify(index, [_cand(index, quote="good")], llm)
    f = res.findings[0]
    assert f.status == "unverified" and f.validation.entailment == "skipped" and f.verification_method == "llm_only"
    assert any("could not be verified" in n for n in res.notes)


def test_budget_exhaustion_stops_calling_the_model_for_the_remaining_candidates(index):
    llm = MockLLMClient()
    calls = []

    def boom(req):
        calls.append(1)
        raise BudgetExceeded("budget")

    llm.on("entailment", boom)
    res = _verify(index, [_cand(index, quote="good"), _cand(index, section="s2.1", quote="good")], llm)
    assert len(calls) == 1 and [f.status for f in res.findings] == ["unverified", "unverified"]


def test_kept_findings_are_numbered_in_order_and_dropped_ones_do_not_consume_numbers(index):
    cands = [_cand(index, quote="bad quote"), _cand(index, quote="good"), _cand(index, section="s2.1", quote="good")]
    res = _verify(index, cands, _llm(repair=None))
    assert [f.finding_id for f in res.findings] == ["D-001", "F-001", "F-002"]


def test_large_batches_call_entailment_concurrently_and_keep_input_order(index):
    import threading
    import time

    state = {"active": 0, "peak": 0}
    lock = threading.Lock()
    llm = MockLLMClient()

    def slow(req):
        with lock:
            state["active"] += 1
            state["peak"] = max(state["peak"], state["active"])
        time.sleep(0.08)
        with lock:
            state["active"] -= 1
        return {"verdict": "entailed", "reason": "because"}

    llm.on("entailment", slow)
    cands = [_cand(index, quote="good") for _ in range(6)]
    res = _verify(index, cands, llm)
    assert state["peak"] > 1
    assert [f.status for f in res.findings] == ["verified"] * 6
    assert [f.finding_id for f in res.findings] == [f"F-{i:03d}" for i in range(1, 7)]


def test_graph_holds_claims_and_validated_edges_and_impact_walks_toward_claims(index):
    claims = _claims(index)
    cands = [_cand(index, quote="good"), _cand(index, "contradicted_by", "C02", section="s2.1", quote="good")]
    from sei.models import EvidenceEdge
    edges = [EvidenceEdge(edge_id=f"E{i}", paper_id="P01", src=c.claim_id, dst=c.unit.unit_id,
                          relation=c.relation, locators=[c.unit.locator], origin="llm") for i, c in enumerate(cands)]
    res = _verify(index, cands, _llm())
    g = build_graph("P01", claims, edges, res.findings, index)
    assert {n.node_id for n in g.nodes} >= {"C01", "C02", cands[0].unit.unit_id, cands[1].unit.unit_id}
    assert {n.node_type for n in g.nodes if n.node_id == "C01"} == {"claim"}
    assert impacted_claims(g, cands[0].unit.unit_id) == {"C01"}
    assert impacted_claims(g, "C02") == {"C02"}
    dropped_graph = build_graph("P01", claims, edges, [f.model_copy(update={"status": "dropped"}) for f in res.findings], index)
    assert dropped_graph.edges == []
