"""M7 acceptance (plan 15.1): injections 12 and 13 are detected as relations with citations in each paper, and
the collection summary is within the word limit and validated. Papers run through the real pipeline; the model is
scripted where needed (offline, no Docker)."""

import json
import re

import pytest

from eval.collection import build_collection_fixtures
from eval.score import score_collection
from sei.config import load_config
from sei.ingest.index import build_index
from sei.ingest.intake import intake_paper
from sei.llm.client import MockLLMClient
from sei.models import CollectionSummary, Relation, count_words
from sei.pipeline import runner
from tests.integration.test_m2_acceptance import scripted

CFG = load_config()
OPTS = {"isolated_ingest": False, "no_code": True}


@pytest.fixture(scope="module")
def scenarios(tmp_path_factory):
    root = tmp_path_factory.mktemp("m7")
    build_collection_fixtures(root / "fx")
    return root


def _read(run_dir):
    rels = [Relation.model_validate(r) for r in json.loads((run_dir / "collection" / "relations.json").read_text(encoding="utf-8"))]
    summary = CollectionSummary.model_validate_json((run_dir / "collection" / "summary.json").read_text(encoding="utf-8"))
    return rels, summary, (run_dir / "collection" / "summary.md").read_text(encoding="utf-8")


def test_injection_12_reused_data_is_detected_without_a_model_and_the_independent_paper_stays_out(scenarios):
    fx = scenarios / "fx" / "S12"
    run_dir = runner.run_pipeline(fx / "papers", scenarios / "runs", {**OPTS, "no_llm": True}, run_id="s12")
    rels, summary, md = _read(run_dir)
    (ident,) = [r for r in rels if r.type == "identical_data"]
    assert ident.paper_ids == ["S12a", "S12b"] and ident.method == "hash" and ident.confidence == "high"
    assert {c.locator.paper_id for c in ident.citations} == {"S12a", "S12b"}
    assert not [r for r in rels if "S12c" in r.paper_ids and r.type != "agreement"]
    assert summary.clusters == [["S12a", "S12b"]]
    assert "Papers S12a, S12b are treated as one source of evidence" in md
    assert "Not evaluated: comparing claims across papers needs a language model" in md
    assert count_words(md) <= 600
    assert not [n for n in summary.notes if "validation reported" in n]  # every locator in the text is backed
    result = score_collection(run_dir, fx)
    assert result["found"] == result["expected"] == 1 and result["spurious"] == 0


def test_independent_papers_produce_no_data_relation(scenarios):
    fx = scenarios / "fx" / "S00"
    run_dir = runner.run_pipeline(fx / "papers", scenarios / "runs", {**OPTS, "no_llm": True}, run_id="s00")
    rels, summary, md = _read(run_dir)
    assert not [r for r in rels if r.type in ("identical_data", "overlapping_data", "same_source_cited", "conflict")]
    assert summary.clusters == [] and "No shared data were detected" in md
    assert score_collection(run_dir, fx)["spurious"] == 0


class Routed:
    """Per-paper scripted models for paper-specific prompts; collection-level prompts go to the default."""

    def __init__(self, per_paper: dict[str, MockLLMClient], default: MockLLMClient):
        self.per_paper, self.default = per_paper, default

    def complete(self, request, schema):
        return self.per_paper.get(request.paper_id or "", self.default).complete(request, schema)


def _routed(root, directions):
    per = {}
    for pid, direction in directions.items():
        index = build_index(intake_paper(root / "papers" / pid, CFG), CFG, isolated=False)
        llm = scripted(index)
        llm.on("collection_tag", lambda req, d=direction: {"claims": [
            {"claim_id": cid, "population": "adults", "exposure": "sleep coaching", "outcome": "well-being",
             "subgroup": None, "direction": d, "significant": True, "effect_measure": None} for cid in ("C01", "C02")],
            "cohorts": []})
        llm.on("methodology", lambda req: {"concerns": []})
        llm.on("recompute_plan", lambda req: {"targets": []})
        llm.on("code_review", lambda req: {"comparisons": []})
        llm.on("skeptic", lambda req: {"outcome": "upheld", "reason": "r"})
        per[pid] = llm
    default = MockLLMClient()
    n_pairs = lambda req: [int(m) for m in re.findall(r"^(\d+)\. ", req.user, flags=re.M)]  # noqa: E731
    default.on("collection_hypothesis", lambda req: {"pairs": [{"pair": i, "same_hypothesis": True} for i in n_pairs(req)]})
    default.on("collection_conflict", lambda req: {"items": [{"pair": i, "kind": "direct", "differences": []} for i in n_pairs(req)]})
    return Routed(per, default)


def test_injection_13_opposing_directions_give_a_conflict_citing_a_claim_in_each_paper(scenarios):
    fx = scenarios / "fx" / "S13"
    llm = _routed(fx, {"S13a": "positive", "S13b": "negative"})
    run_dir = runner.run_pipeline(fx / "papers", scenarios / "runs", OPTS, run_id="s13", llm=llm)
    rels, summary, md = _read(run_dir)
    conflicts = [r for r in rels if r.type == "conflict"]
    assert conflicts and all(r.paper_ids == ["S13a", "S13b"] for r in conflicts)
    c = conflicts[0]
    assert {x.locator.paper_id for x in c.citations} == {"S13a", "S13b"} and len(c.claim_ids) == 2
    assert "different directions" in c.explanation and "No documented difference" in c.explanation
    assert any(c.relation_id in line for line in summary.conflicting_findings)
    assert not [r for r in rels if r.type in ("identical_data", "overlapping_data")]
    assert count_words(md) <= 600
    assert not [n for n in summary.notes if "validation reported" in n]  # every locator in the text is backed
    result = score_collection(run_dir, fx)
    assert result["found"] == result["expected"] == 1 and result["spurious"] == 0
    assert result["citation_covered"] == result["relations"] and not result["citation_uncovered"]


def test_a_failing_model_still_leaves_a_complete_collection_summary(scenarios):
    fx = scenarios / "fx" / "S13"
    llm = MockLLMClient()  # no recordings: every call fails
    run_dir = runner.run_pipeline(fx / "papers", scenarios / "runs", OPTS, run_id="s13x", llm=llm)
    rels, summary, md = _read(run_dir)
    assert [t for t in re.findall(r"^## \d+\. (.+)$", md, flags=re.M)] == [
        "Conflicting findings", "Shared data and independence", "Evidence still needed", "Cross-cutting reporting issues"]
    assert not [r for r in rels if r.type == "conflict"]
