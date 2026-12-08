"""eval/collection.py fixtures and eval/score.py collection scoring on hand-built run directories."""

import json
from pathlib import Path

import pymupdf
import pytest

from eval.collection import build_collection_fixtures
from eval.score import aggregate_collection, format_report, score_collection
from eval.synth import build_values, write_paper
from sei.collection.summary import SECTIONS


@pytest.fixture(scope="module")
def scenarios(tmp_path_factory):
    out = tmp_path_factory.mktemp("coll")
    build_collection_fixtures(out)
    return out


def _gt(root: Path) -> dict:
    return json.loads((root / "ground_truth" / "collection.json").read_text(encoding="utf-8"))


def _pdf_text(root: Path, pid: str) -> str:
    with pymupdf.open(root / "papers" / pid / "paper.pdf") as doc:
        return " ".join(" ".join(page.get_text().split()) for page in doc)


def test_scenario_folders_and_ground_truth(scenarios):
    assert sorted(p.name for p in scenarios.iterdir()) == ["S00", "S12", "S13"]
    for name, papers in (("S00", ["S00a", "S00b"]), ("S12", ["S12a", "S12b", "S12c"]), ("S13", ["S13a", "S13b"])):
        assert sorted(p.name for p in (scenarios / name / "papers").iterdir()) == papers
        for pid in papers:
            for rel in ("paper.pdf", "data/results.csv", "code/analysis.py"):
                assert (scenarios / name / "papers" / pid / rel).is_file()
    s00, s12, s13 = (_gt(scenarios / n) for n in ("S00", "S12", "S13"))
    assert s00["expected_relations"] == [] and s00["requires_llm"] is False
    assert s12["expected_relations"] == [{"type": "identical_data", "paper_ids": ["S12a", "S12b"],
                                          "must_cite_each_paper": True}]
    assert s13["expected_relations"] == [{"type": "conflict", "paper_ids": ["S13a", "S13b"],
                                          "must_cite_each_paper": True}]
    assert s13["requires_llm"] is True and s12["requires_llm"] is False
    assert s12["forbidden"][0]["paper_ids"] == ["S12c"]


def test_s12_reuses_the_data_with_a_different_paper_and_s12c_is_independent(scenarios):
    p = scenarios / "S12" / "papers"
    csv = lambda pid: (p / pid / "data" / "results.csv").read_bytes()  # noqa: E731
    assert csv("S12a") == csv("S12b") and csv("S12a") != csv("S12c")
    assert (p / "S12a" / "paper.pdf").read_bytes() != (p / "S12b" / "paper.pdf").read_bytes()
    assert "Cohort Study" in _pdf_text(scenarios / "S12", "S12b")
    s00 = scenarios / "S00" / "papers"
    assert (s00 / "S00a" / "data" / "results.csv").read_bytes() != (s00 / "S00b" / "data" / "results.csv").read_bytes()


def test_s13b_prints_the_opposite_direction(scenarios):
    v = build_values(21, "negative")[1]
    assert v["diff"] < 0 and v["t"] < 0 and v["p"] < 0.05
    pos, neg = _pdf_text(scenarios / "S13", "S13a"), _pdf_text(scenarios / "S13", "S13b")
    assert "points higher with coaching" in pos and "Coaching improved well-being." in pos
    assert f"was {v['diff']:.1f} points" in neg and "Coaching reduced well-being." in neg
    assert "higher with coaching" not in neg and f"t(58) = {v['t']:.2f}" in neg
    assert v["score_mean"]["Treatment"] < v["score_mean"]["Control"]


def test_default_paper_is_unchanged_by_the_direction_option(tmp_path):
    write_paper(tmp_path / "a", "P", 7)
    write_paper(tmp_path / "b", "P", 7, style={"direction": "positive"})
    for rel in ("data/results.csv", "code/analysis.py"):
        assert (tmp_path / "a/papers/P" / rel).read_bytes() == (tmp_path / "b/papers/P" / rel).read_bytes()
    assert "direction" not in build_values(7)[1]


def test_negative_direction_paper_yields_no_finding_above_info(tmp_path):
    from sei.pipeline.runner import run_pipeline

    write_paper(tmp_path / "fx", "N1", 21, style={"direction": "negative"})
    run = run_pipeline(tmp_path / "fx" / "papers", tmp_path / "run", {"no_llm": True, "no_code": True}, run_id="r")
    findings = json.loads((run / "papers" / "N1" / "findings.json").read_text(encoding="utf-8"))
    bad = [(f["class_"], f["check_ids"]) for f in findings
           if f["status"] == "verified" and f["class_"] != "not_run" and f["severity"] != "info"]
    assert bad == []


# --- score_collection --------------------------------------------------------------------------

def _rel(rid, type_, papers, cited=None, **kw) -> dict:
    cited = papers if cited is None else cited
    return {"relation_id": rid, "type": type_, "paper_ids": papers,
            "citations": [{"locator": {"paper_id": p, "canonical": f"{p}/paper.pdf#p1/s3/para1"},
                           "quote": None, "values": {}, "role": "supports"} for p in cited],
            "method": "x", "confidence": "high", "explanation": "e", **kw}


def _words(n: int) -> str:
    return " ".join(["word"] * n)


def _run(tmp_path: Path, relations, no_llm=True, summary_words=100, sections=SECTIONS) -> Path:
    run = tmp_path / "run"
    (run / "collection").mkdir(parents=True)
    (run / "manifest.json").write_text(json.dumps({"options": {"no_llm": no_llm}, "papers": []}), encoding="utf-8")
    (run / "collection" / "relations.json").write_text(json.dumps(relations), encoding="utf-8")
    (run / "collection" / "summary.json").write_text("{}", encoding="utf-8")
    md = "# Collection summary\n\n" + "\n".join(f"## {i}. {n}" for i, n in enumerate(sections, 1)) + "\n" + _words(
        summary_words)
    (run / "collection" / "summary.md").write_text(md, encoding="utf-8")
    return run


def _scenario(tmp_path: Path, name: str) -> Path:
    build_collection_fixtures(tmp_path / "fx")
    return tmp_path / "fx" / name


def test_expected_relation_needs_type_and_exact_paper_set(tmp_path):
    sc = _scenario(tmp_path, "S12")
    ok = score_collection(_run(tmp_path / "a", [_rel("R1", "identical_data", ["S12b", "S12a"])]), sc)
    assert (ok["expected"], ok["found"], ok["recall"], ok["spurious"]) == (1, 1, 1.0, 0)
    for i, rel in enumerate([_rel("R1", "overlapping_data", ["S12a", "S12b"]),
                             _rel("R1", "identical_data", ["S12a", "S12b", "S12c"]),
                             _rel("R1", "identical_data", ["S12a", "S12c"])]):
        r = score_collection(_run(tmp_path / f"m{i}", [rel]), sc)
        assert (r["found"], r["recall"]) == (0, 0.0), rel
        assert r["missed"] == [{"type": "identical_data", "paper_ids": ["S12a", "S12b"]}]


def test_spurious_relations_are_forbidden_matches_and_unexpected_data_reuse(tmp_path):
    sc = _scenario(tmp_path, "S12")
    rels = [_rel("R1", "identical_data", ["S12a", "S12b"]),            # expected
            _rel("R2", "identical_data", ["S12a", "S12c"]),            # forbidden (involves S12c)
            _rel("R3", "same_source_cited", ["S12a", "S12b"]),         # data-reuse type, not expected
            _rel("R4", "agreement", ["S12a", "S12b"]),                 # allowed type
            _rel("R5", "conflict", ["S12b", "S12c"])]                  # conflict is not forbidden in S12
    r = score_collection(_run(tmp_path / "r", rels), sc)
    assert r["spurious"] == 2 and sorted(r["spurious_ids"]) == ["R2", "R3"]
    s00 = _scenario(tmp_path / "x", "S00")
    r0 = score_collection(_run(tmp_path / "r0", [_rel("R1", "conflict", ["S00a", "S00b"]),
                                                 _rel("R2", "agreement", ["S00a", "S00b"])]), s00)
    assert r0["spurious"] == 1 and r0["recall"] is None and r0["spurious_ids"] == ["R1"]


def test_citation_coverage_needs_a_citation_per_paper(tmp_path):
    sc = _scenario(tmp_path, "S12")
    rels = [_rel("R1", "identical_data", ["S12a", "S12b"]),
            _rel("R2", "agreement", ["S12a", "S12b"], cited=["S12a"]),
            _rel("R3", "agreement", ["S12a", "S12c"], cited=[])]
    r = score_collection(_run(tmp_path / "r", rels), sc)
    assert r["relations"] == 3 and r["citation_covered"] == 1
    assert r["citation_uncovered"] == ["R2", "R3"]
    agg = aggregate_collection([r])
    assert agg["citation_coverage"] == pytest.approx(1 / 3)


def test_summary_limit_and_sections(tmp_path):
    sc = _scenario(tmp_path, "S12")
    assert score_collection(_run(tmp_path / "a", []), sc)["summary_ok"] is True
    long = score_collection(_run(tmp_path / "b", [], summary_words=700), sc)
    assert long["summary_ok"] is False and long["summary_words"] > 600
    short = score_collection(_run(tmp_path / "c", [], sections=SECTIONS[:3]), sc)
    assert short["summary_ok"] is False and short["missing_sections"] == [SECTIONS[3]]


def test_llm_scenario_is_skipped_in_a_no_llm_run_and_left_out_of_the_aggregate(tmp_path):
    s13 = _scenario(tmp_path, "S13")
    skipped = score_collection(_run(tmp_path / "a", [], no_llm=True), s13)
    assert skipped["skipped"] and "language model" in skipped["skipped"]
    ran = score_collection(_run(tmp_path / "b", [_rel("R1", "conflict", ["S13a", "S13b"])], no_llm=False), s13)
    assert ran["skipped"] is None and ran["recall"] == 1.0
    s12 = score_collection(_run(tmp_path / "c", [_rel("R1", "identical_data", ["S12a", "S12b"])]),
                           tmp_path / "fx" / "S12")
    agg = aggregate_collection([skipped, s12])
    assert agg["skipped"] == [{"scenario": "S13", "reason": skipped["skipped"]}]
    assert (agg["expected"], agg["found"], agg["recall"], agg["spurious"], agg["summaries"]) == (1, 1, 1.0, 0, 1)


def test_report_prints_the_collection_rows(tmp_path):
    sc = _scenario(tmp_path, "S12")
    res = score_collection(_run(tmp_path / "r", [_rel("R1", "identical_data", ["S12a", "S12b"])]), sc)
    from eval.score import score_run  # a minimal main report to attach the collection block to

    fx = tmp_path / "main"
    (fx / "ground_truth").mkdir(parents=True)
    (tmp_path / "mainrun" / "papers").mkdir(parents=True)
    report = score_run(tmp_path / "mainrun", fx)
    report["collection"] = aggregate_collection([res])
    text = format_report(report)
    for row in ("Collection relation recall", "Spurious relations (target 0)",
                "Relation citation coverage (target 100%)", "Collection summary within limit"):
        assert row in text
    json.dumps(report)
