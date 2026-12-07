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
