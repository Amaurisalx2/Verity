from pathlib import Path

import pytest

from sei.agents.evidence import candidate_units, map_evidence
from sei.config import load_config
from sei.ingest.index import BM25Index, build_index
from sei.ingest.intake import intake_paper
from sei.llm.client import MockLLMClient
from sei.models import Claim, SourceIndex

PAPER = Path(__file__).resolve().parents[1] / "fixtures" / "papers" / "P01"
CFG = load_config()


@pytest.fixture(scope="module")
def index() -> SourceIndex:
    return build_index(intake_paper(PAPER, CFG), CFG, isolated=False)


@pytest.fixture(scope="module")
def bm25(index):
    return BM25Index(index.units)


def _claim(index, section="abstract", text=None, cid="C01"):
    u = next(x for x in index.units if x.kind == "paragraph" and x.locator.section == section)
    return Claim(claim_id=cid, paper_id="P01", text=text or u.text.split(". ")[1], locators=[u.locator],
                 kind="primary", quantitative=True)


def test_candidates_include_cross_referenced_tables_and_exclude_the_claims_own_unit(index, bm25):
    claim = _claim(index, "s3", text="Mean well-being was higher with coaching (Table 1).")
    cands = candidate_units(index, claim, bm25)
    ids = [u.unit_id for u in cands]
    assert "P01/paper.pdf#p1/table1" in ids
    assert claim.locators[0].canonical not in ids
    assert ids.index("P01/paper.pdf#p1/table1") < 5  # explicit cross-references come first


def test_candidates_are_capped_deduplicated_and_never_headings(index, bm25):
    cands = candidate_units(index, _claim(index), bm25)
    assert len(cands) <= 15 and len({u.unit_id for u in cands}) == len(cands)
    assert all(u.kind != "heading" for u in cands)


def test_candidates_include_methods_units_about_the_analysis(index, bm25):
    claim = _claim(index, text="Well-being was higher with coaching than with usual care.")
    secs = {u.locator.section for u in candidate_units(index, claim, bm25)}
    assert secs & {"s2.1", "s2.2", "s2.3"}


def _edge(unit_id, relation="supported_by", quote=None, values=(), title="t", statement="s"):
    return {"relation": relation, "unit_id": unit_id, "quote": quote,
            "values": [{"name": n, "value": v} for n, v in values], "title": title, "statement": statement}


def test_edges_become_graph_edges_and_candidate_findings(index, bm25):
    claim = _claim(index, "s3", text="Mean well-being was higher with coaching (Table 1).")
    llm = MockLLMClient()
    llm.on("evidence", lambda req: {"reasoning": "r", "edges": [
        _edge("P01/paper.pdf#p1/table1", quote="Group | n | Mean (SD)", title="Table 1 reports group means",
              statement="The paper reports group means in Table 1, which supports the claim."),
        _edge("P01/paper.pdf#p1/table2", "contradicted_by", values=[("n", 30)]),
        _edge("P01/paper.pdf#p9/s9/para9"),                       # not a candidate: dropped
        _edge("P01/paper.pdf#p1/table1", "supported_by"),          # same claim/unit/relation: merged
    ]})
    res = map_evidence(index, claim, llm, CFG, bm25)
    assert [e.relation for e in res.edges] == ["supported_by", "contradicted_by"]
    assert all(e.origin == "llm" and e.src == "C01" for e in res.edges)
    assert res.edges[0].dst == "P01/paper.pdf#p1/table1" and res.edges[0].locators[0].canonical == res.edges[0].dst
    c0, c1 = res.candidates
    assert (c0.claim_id, c0.relation, c0.unit.unit_id) == ("C01", "supported_by", "P01/paper.pdf#p1/table1")
    assert c1.values == {"n": 30.0}
    assert len(res.dropped) == 2


def test_request_goes_to_the_strong_tier_with_only_candidate_units(index, bm25):
    claim = _claim(index)
    llm = MockLLMClient()
    llm.on("evidence", lambda req: {"reasoning": "", "edges": []})
    res = map_evidence(index, claim, llm, CFG, bm25)
    req = llm.requests[0]
    assert req.tier == "strong" and req.paper_id == "P01" and claim.text in req.user
    assert res.edges == [] and res.candidates == []
    import re
    sent = set(re.findall(r'<unit id="([^"]+)"', req.user))
    assert sent and all(index.get_unit(i) is not None for i in sent)
    assert len(sent) <= 15


# --- the investigator is an agent: it takes steps, sees results, and may only cite what it was shown --------------------


def test_an_investigator_searches_and_reads_before_it_cites_and_may_cite_what_it_found(index, bm25):
    from sei.agents.runtime import Reporter

    claim = _claim(index, "abstract")
    shown = {c.unit_id for c in candidate_units(index, claim, bm25)} | {claim.locators[0].canonical}
    target = next(u for u in index.units if u.kind == "paragraph" and u.unit_id not in shown)
    steps = iter([
        {"thought": "look it up", "action": "search", "query": " ".join(target.text.split()[:4]), "edges": []},
        {"thought": "read the results", "action": "read", "unit_id": target.unit_id, "edges": []},
        {"thought": "enough", "action": "finish", "edges": [_edge(target.unit_id, quote=target.text[:40])]}])
    users = []

    def respond(req):
        users.append(req.user)
        return next(steps)

    class Sink:
        def __init__(self): self.events = []
        def emit(self, type_, **data): self.events.append((type_, data))

    sink = Sink()
    llm = MockLLMClient()
    llm.on("evidence", respond)
    res = map_evidence(index, claim, llm, CFG, bm25, report=Reporter(sink, "P01"))
    assert [e.dst for e in res.edges] == [target.unit_id] and len(users) == 3 and len(res.trace) == 3
    assert "Result:" in users[1] and "Result:" in users[2] and target.unit_id in users[2]
    kinds = [t for t, _ in sink.events]
    assert kinds[0] == "agent.spawned" and kinds[-1] == "agent.finished" and kinds.count("agent.step") == 3
    assert sink.events[0][1]["instance"] == claim.claim_id and sink.events[-1][1]["outcome"] == "evidence"


def test_an_edge_to_a_unit_the_investigator_was_never_shown_is_dropped(index, bm25):
    claim = _claim(index, "abstract")
    shown = {u.unit_id for u in candidate_units(index, claim, bm25)}
    never = next(u for u in index.units if u.kind == "paragraph" and u.unit_id not in shown and u.unit_id != claim.locators[0].canonical)
    llm = MockLLMClient()
    llm.on("evidence", lambda req: {"thought": "", "action": "finish", "edges": [_edge(never.unit_id)]})
    res = map_evidence(index, claim, llm, CFG, bm25)
    assert res.edges == [] and any("was not shown" in d for d in res.dropped)


def test_an_investigator_that_runs_out_of_steps_is_told_to_finish_and_the_loop_ends(index, bm25):
    claim = _claim(index, "abstract")
    users = []

    def respond(req):
        users.append(req.user)
        return {"thought": "more", "action": "search", "query": "coaching", "edges": []}

    llm = MockLLMClient()
    llm.on("evidence", respond)
    res = map_evidence(index, claim, llm, CFG, bm25)
    assert len(users) == CFG.agents.investigator_steps and "last step" in users[-1] and res.edges == []


def test_the_checks_tool_returns_only_checks_that_bear_on_the_claim(index, bm25):
    from sei.models import CheckResult

    claim = _claim(index, "abstract").model_copy(update={"quantitative": False})  # linked through the unit it is stated in
    related = CheckResult(check_id="K-S01", paper_id="P01", check_type="pvalue_recompute", targets=[claim.locators[0]],
                          reported={}, outcome="fail", reason="The two-tailed p for t(58) = 2.25 is .028.")
    unrelated = CheckResult(check_id="K-S09", paper_id="P01", check_type="grim", targets=[], reported={}, outcome="pass", reason="x")
    seen = []
    steps = iter([{"action": "checks", "edges": []}, {"action": "finish", "edges": []}])

    def respond(req):
        seen.append(req.user)
        return next(steps)

    llm = MockLLMClient()
    llm.on("evidence", respond)
    map_evidence(index, claim, llm, CFG, bm25, checks=lambda: [related, unrelated])
    assert "K-S01" in seen[1] and "K-S09" not in seen[1]
