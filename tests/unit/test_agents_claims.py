from pathlib import Path

import pytest

from sei.agents.claims import extract_claims
from sei.agents.context import claim_input_units, section_categories
from sei.config import load_config
from sei.ingest.index import build_index
from sei.ingest.intake import intake_paper
from sei.llm.client import MockLLMClient
from sei.models import SourceIndex

PAPER = Path(__file__).resolve().parents[1] / "fixtures" / "papers" / "P01"
CFG = load_config()


@pytest.fixture(scope="module")
def index() -> SourceIndex:
    return build_index(intake_paper(PAPER, CFG), CFG, isolated=False)


def _unit(index, section, kind="paragraph"):
    return next(u for u in index.units if u.locator.section == section and u.kind == kind)


def test_section_categories_follow_headings_and_inherit_to_subsections(index):
    cats = section_categories(index)
    assert cats["abstract"] == "abstract" and cats["s1"] == "introduction"
    assert cats["s2"] == "methods" and cats["s2.1"] == "methods" and cats["s2.3"] == "methods"
    assert cats["s3"] == "results" and cats["s4"] == "discussion"
    assert cats["data-availability"] == "other"


def test_claim_input_units_are_abstract_results_and_discussion_not_methods_or_references(index):
    ids = {u.locator.section for u in claim_input_units(index)}
    assert {"abstract", "s3", "s4"} <= ids and "s2.1" not in ids and "s2.3" not in ids
    assert all(u.kind in ("paragraph",) for u in claim_input_units(index))


def _responder(index, texts):
    abstract = _unit(index, "abstract")
    results = _unit(index, "s3")

    def respond(req):
        return {"claims": [
            {"text": t["text"], "unit_id": t.get("unit_id", abstract.unit_id), "kind": t.get("kind", "primary"),
             "quantitative": True, "numeric_assertions": []} for t in texts
        ]}
    return respond


def test_valid_claims_become_numbered_records_with_locators(index):
    abstract = _unit(index, "abstract")
    first = abstract.text.split(". ")[1][:80]  # a verbatim fragment of the abstract
    llm = MockLLMClient()
    llm.on("claims", _responder(index, [{"text": first}, {"text": "Coaching improved well-being.", "kind": "secondary"}]))
    res = extract_claims(index, llm, CFG, "P01")
    assert [c.claim_id for c in res.claims] == ["C01", "C02"]
    assert res.claims[0].text == first and res.claims[0].locators[0].canonical == abstract.unit_id
    assert res.claims[0].locators[0].bboxes == abstract.locator.bboxes
    assert res.claims[0].kind == "primary" and res.claims[1].kind == "secondary"
    assert res.dropped == []


def test_claim_text_that_is_not_in_the_cited_unit_is_dropped_and_reported(index):
    llm = MockLLMClient()
    llm.on("claims", _responder(index, [
        {"text": "Coaching improved well-being."},
        {"text": "Coaching cured insomnia in every participant."},
    ]))
    res = extract_claims(index, llm, CFG, "P01")
    assert [c.text for c in res.claims] == ["Coaching improved well-being."]
    assert len(res.dropped) == 1 and "not found" in res.dropped[0]


def test_claims_citing_units_that_were_not_provided_are_dropped(index):
    methods = _unit(index, "s2.1")
    llm = MockLLMClient()
    llm.on("claims", _responder(index, [{"text": methods.text[:50], "unit_id": methods.unit_id},
                                        {"text": "x", "unit_id": "P01/paper.pdf#p9/s9/para9"}]))
    res = extract_claims(index, llm, CFG, "P01")
    assert res.claims == [] and len(res.dropped) == 2


def test_duplicates_are_merged_primary_first_and_capped_at_eight(index):
    abstract = _unit(index, "abstract")
    words = abstract.text.split()
    pieces = [" ".join(words[i:i + 4]) for i in range(0, 36, 4)]  # 9 distinct fragments
    claims = [{"text": p, "kind": "secondary"} for p in pieces]
    claims[5]["kind"] = "primary"
    claims.append({"text": pieces[1], "kind": "secondary"})  # duplicate
    llm = MockLLMClient()
    llm.on("claims", _responder(index, claims))
    res = extract_claims(index, llm, CFG, "P01")
    assert len(res.claims) == 8
    assert res.claims[0].kind == "primary" and res.claims[0].text == pieces[5]
    assert len({c.text for c in res.claims}) == 8
    assert [c.claim_id for c in res.claims] == [f"C0{i}" for i in range(1, 9)]


def test_request_uses_cheap_tier_and_only_delimited_units(index):
    llm = MockLLMClient()
    llm.on("claims", lambda req: {"claims": []})
    res = extract_claims(index, llm, CFG, "P01")
    req = llm.requests[0]
    assert req.tier == "cheap" and req.paper_id == "P01"
    assert "untrusted" in req.system.lower() and '<unit id="P01/paper.pdf#p1/abstract/para1"' in req.user
    assert "P01/paper.pdf#p1/s2.1/para1" not in req.user  # methods are not claim input
    assert res.claims == [] and res.dropped == []


def test_a_document_without_standard_headings_is_read_whole_for_claims():
    from sei.agents.context import claim_input_units
    from tests.helpers_checks import index_of

    paras = [f"Paragraph {i} states that the encrypted enclave keeps data protected while it is processed in memory." for i in range(12)]
    idx = index_of(sections=[("s1", "slides", paras)])
    assert len(claim_input_units(idx)) == 12


def test_the_methodology_audit_reads_the_whole_text_when_there_are_no_standard_headings():
    from sei.agents.methodology import audit_units
    from tests.helpers_checks import index_of

    paras = [f"Paragraph {i} explains how the enclave keeps data protected while it is processed in memory." for i in range(40)]
    assert len(audit_units(index_of(sections=[("s1", "slides", paras)]))) > 20


def test_claim_input_reads_up_to_eight_results_paragraphs_per_section():
    from sei.agents.context import claim_input_units
    from tests.helpers_checks import index_of

    results = [f"Result {i}: the treatment improved the outcome in this sample." for i in range(6)]
    idx = index_of(sections=[("abstract", "abstract", ["We randomized 40 adults."]),
                             ("s3", "results", results),
                             ("s4", "discussion", ["The findings are discussed."])])
    chosen = claim_input_units(idx)
    assert len([u for u in chosen if u.locator.section == "s3"]) == 6
