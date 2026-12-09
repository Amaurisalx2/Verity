"""eval/score.py metric arithmetic on hand-built run directories (no pipeline, no checks needed)."""

import hashlib
import json
from pathlib import Path

import pytest

from eval.score import format_report, locators_overlap, score_run, write_report
from sei.dossier.render import render_markdown
from sei.models import (Citation, ClaimVerdict, Coverage, DataCodeCheck, Dossier, Finding, Recommendation,
                        SourceIndex, SourceUnit, Validation, parse_locator)
from sei.models.claim import Claim

PARA = "{pid}/paper.pdf#p1/s3/para1"
CELL = "{pid}/paper.pdf#p1/table2/r{r}c{c}"
TABLE = "{pid}/paper.pdf#p1/table2"
TEXT = "t(58) = 2.25, p = .008 and some more text"


def _unit(pid: str, canonical: str, kind: str, text: str) -> SourceUnit:
    loc = parse_locator(canonical.format(pid=pid, r=0, c=0) if "{" in canonical else canonical)
    return SourceUnit(unit_id=loc.canonical, locator=loc, kind=kind, text=text,
                      content_hash=hashlib.sha256(text.encode()).hexdigest(), extraction_confidence=1.0)


def _index(pid: str) -> SourceIndex:
    units = [_unit(pid, PARA.format(pid=pid), "paragraph", TEXT)]
    units += [_unit(pid, CELL.format(pid=pid, r=r, c=c), "table_cell", f"cell {r} {c}")
              for r in (2, 3) for c in (2, 3)]
    units.append(_unit(pid, TABLE.format(pid=pid), "table", "table text"))
    return SourceIndex(paper_id=pid, main_pdf="paper.pdf", units=units)


def _finding(pid, fid, locator, check="K-S01", severity="high", confidence="high", status="verified",
             cls="verified_discrepancy", quote=None) -> Finding:
    return Finding(
        finding_id=fid, paper_id=pid, class_=cls, section="evidence_check", title="t", statement="s",
        severity=severity, citations=[Citation(locator=parse_locator(locator), quote=quote, role="contradicts")],
        verification_method="code_recompute", check_ids=[check] if check else [],
        validation=Validation(citation_valid=True, entailment="skipped", skeptic="not_run"),
        confidence=confidence, status=status)


def _dossier(pid, claims=(), verdicts=()) -> Dossier:
    return Dossier(
        paper_id=pid, summary="A short summary.", claims=list(claims), claim_verdicts=list(verdicts),
        data_code_check=DataCodeCheck(),
        recommendation=Recommendation(label="Major revision", confidence="low", assessed=False),
        coverage=Coverage(), generated_at="2026-01-01T00:00:00+00:00", model_versions={})


def _gt(pid, variant="injected", itype=None, check=None, cls="verified_discrepancy", locators=(), **kw) -> dict:
    return {"paper_id": pid, "variant": variant, "injection_type": itype, "injection_name": f"inj{itype}",
            "should_flag": variant == "injected", "expected_class": cls if check else None,
            "expected_check_id": check, "expected_locators": list(locators), "expected_min_severity": None,
            "expected_verdicts": None, "requires_llm": False, "values": {}, "notes": "", **kw}


def _write_paper(run: Path, pid: str, findings=(), dossier=None, index=None, md=True) -> None:
    d = run / "papers" / pid
    (d / "logs").mkdir(parents=True)
    (d / "findings.json").write_text(json.dumps([f.model_dump(mode="json") for f in findings]), encoding="utf-8")
    (d / "source_index.json").write_text((index or _index(pid)).model_dump_json(), encoding="utf-8")
    dossier = dossier or _dossier(pid)
    (d / "dossier.json").write_text(dossier.model_dump_json(), encoding="utf-8")
    if md:
        shown = [f for f in findings if f.status == "verified"]
        (d / "dossier.md").write_text(render_markdown(dossier, shown), encoding="utf-8")


def _build(tmp_path: Path, no_llm=True, drop_md_for: str | None = None):
    run, fx = tmp_path / "run", tmp_path / "fx"
    (fx / "ground_truth").mkdir(parents=True)
    (run / "papers").mkdir(parents=True)
    (run / "manifest.json").write_text(json.dumps({"options": {"no_llm": no_llm}, "papers": []}), encoding="utf-8")
    gts = {
        "I01-1": _gt("I01-1", itype=1, check="K-A01", locators=[PARA.format(pid="I01-1")]),
        "I02-1": _gt("I02-1", itype=2, check="K-S01", locators=[PARA.format(pid="I02-1")]),
        "I05-1": _gt("I05-1", itype=5, check="K-S04", locators=[CELL.format(pid="I05-1", r=3, c=3)]),
        "I08-1": _gt("I08-1", itype=8, check="K-S03", locators=[CELL.format(pid="I08-1", r=2, c=2)]),
        "I11-1": _gt("I11-1", itype=11, requires_llm=True, locators=[PARA.format(pid="I11-1")],
                     expected_verdicts={"any_of": ["Not supported", "Partially supported"]}),
        "C01": _gt("C01", variant="clean"), "D16a-1": _gt("D16a-1", variant="decoy", itype=16),
    }
    for pid, gt in gts.items():
        (fx / "ground_truth" / f"{pid}.json").write_text(json.dumps(gt), encoding="utf-8")
    quote = "t(58) = 2.25"
    _write_paper(run, "I01-1")  # missed: nothing found
    _write_paper(run, "I02-1", [_finding("I02-1", "F-001", PARA.format(pid="I02-1"), "K-S01", quote=quote)])
    _write_paper(run, "I05-1", [_finding("I05-1", "F-001", TABLE.format(pid="I05-1"), "K-S04")])  # table contains cell
    _write_paper(run, "I08-1", [_finding("I08-1", "F-001", CELL.format(pid="I08-1", r=2, c=3), "K-S03",
                                         confidence="medium")])  # right check, wrong cell
    claim = Claim(claim_id="C01", paper_id="I11-1", text="x", locators=[parse_locator(PARA.format(pid="I11-1"))],
                  kind="primary", quantitative=True)
    verdict = ClaimVerdict(claim_id="C01", verdict="Partially supported", confidence="low", rationale="r")
    _write_paper(run, "I11-1", dossier=_dossier("I11-1", [claim], [verdict]))
    _write_paper(run, "C01", [
        _finding("C01", "F-001", PARA.format(pid="C01"), "K-S01", severity="medium", quote="not in the text"),
        _finding("C01", "F-002", PARA.format(pid="C01"), "K-S01", severity="low", confidence="low"),
        _finding("C01", "F-003", PARA.format(pid="C01"), "K-S01", severity="critical", status="dropped"),
        _finding("C01", "F-004", PARA.format(pid="C01"), "K-S01", severity="high", cls="confirmation"),
    ], md=drop_md_for != "C01")
    _write_paper(run, "D16a-1")
    return run, fx


def test_recall_locator_accuracy_and_false_alarm_arithmetic(tmp_path):
    run, fx = _build(tmp_path)
    r = score_run(run, fx)
    by = r["recall"]["by_type"]
    assert {t: (row["detected"], row["expected"]) for t, row in by.items()} == {
        "1": (0, 1), "2": (1, 1), "5": (1, 1), "8": (0, 1)}
    assert by["1"]["missed"] == ["I01-1"] and by["8"]["missed"] == ["I08-1"]
    assert r["recall"]["recall"] == pytest.approx(0.5)
    assert r["recall"]["recall_deterministic"] == pytest.approx(0.5)
    # right class and check found in I02, I05 (table cites its cell) and I08 (wrong cell): 2 of 3 overlap
    assert r["locator_accuracy"]["detections"] == 3
    assert r["locator_accuracy"]["with_overlapping_locator"] == 2
    # only C01's verified medium discrepancy counts: low, dropped and confirmation findings do not
    assert r["false_alarm"]["alarms"] == 1 and r["false_alarm"]["papers"] == 2
    assert r["false_alarm"]["rate"] == pytest.approx(0.5)
    assert r["false_alarm"]["per_paper"] == {"C01": ["F-001"]}


def test_llm_injection_is_skipped_in_a_no_llm_run_with_a_reason(tmp_path):
    run, fx = _build(tmp_path, no_llm=True)
    r = score_run(run, fx)
    assert [s["paper_id"] for s in r["skipped"]] == ["I11-1"]
    assert "no_llm" in r["skipped"][0]["reason"]
    assert "11" not in r["recall"]["by_type"]
    llm = score_run(*_build(tmp_path / "again", no_llm=False))
    assert llm["skipped"] == []


def test_calibration_counts_high_confidence_discrepancies_that_match_the_injection(tmp_path):
    run, fx = _build(tmp_path)
    cal = score_run(run, fx)["calibration"]
    # I02 (correct), I05 (correct), and C01's F-004 is a confirmation; C01 F-001 is high but wrong: 2 of 3
    assert cal["high_confidence_discrepancies"] == 3
    assert cal["correct"] == 2
    assert cal["share_correct"] == pytest.approx(2 / 3)
    assert cal["incorrect"] == [{"paper_id": "C01", "finding_id": "F-001", "check_ids": ["K-S01"]}]


def test_collateral_check_findings_count_as_correct_without_locator_overlap(tmp_path):
    run, fx = _build(tmp_path)
    gt_path = fx / "ground_truth" / "I02-1.json"
    gt = json.loads(gt_path.read_text(encoding="utf-8"))
    gt["collateral_check_ids"] = ["K-A03"]
    gt_path.write_text(json.dumps(gt), encoding="utf-8")
    knock_on = _finding("I02-1", "F-002", CELL.format(pid="I02-1", r=3, c=3), "K-A03")
    other = _finding("I02-1", "F-003", CELL.format(pid="I02-1", r=3, c=3), "K-S05")
    d = run / "papers" / "I02-1" / "findings.json"
    old = json.loads(d.read_text(encoding="utf-8"))
    d.write_text(json.dumps(old + [knock_on.model_dump(mode="json"), other.model_dump(mode="json")]),
                 encoding="utf-8")
    cal = score_run(run, fx)["calibration"]
    # previously 2 of 3; the collateral K-A03 is correct, the unrelated K-S05 is not
    assert (cal["high_confidence_discrepancies"], cal["correct"]) == (5, 3)
    assert {"paper_id": "I02-1", "finding_id": "F-003", "check_ids": ["K-S05"]} in cal["incorrect"]
    # collateral findings never touch recall or the false-alarm rate
    r = score_run(run, fx)
    assert r["recall"]["by_type"]["2"]["detected"] == 1 and r["false_alarm"]["alarms"] == 1


def test_citation_validity_revalidates_every_citation_against_the_saved_index(tmp_path):
    run, fx = _build(tmp_path)
    cv = score_run(run, fx)["citation_validity"]
    # citations: I02, I05, I08 + four in C01 (one with a quote that is not in the unit)
    assert cv["citations"] == 7 and cv["citations_valid"] == 6
    assert cv["rate"] == pytest.approx(7 / 8)  # the rate also counts the one valid dossier locator
    assert [(i["paper_id"], i["reason"]) for i in cv["invalid"]] == [("C01", "quote_not_found")]


def test_dossier_locators_are_counted_with_citations(tmp_path):
    run, fx = _build(tmp_path)
    cv = score_run(run, fx)["citation_validity"]
    assert cv["dossier_locators"] == 1 and cv["dossier_locators_valid"] == 1  # the claim in I11-1


def test_verdict_accuracy_needs_claim_verdicts(tmp_path):
    run, fx = _build(tmp_path, no_llm=False)
    va = score_run(run, fx)["verdict_accuracy"]
    assert (va["assessed"], va["correct"], va["accuracy"]) == (1, 1, 1.0)
    # a paper without verdicts is not assessed rather than counted wrong
    (run / "papers" / "I11-1" / "dossier.json").write_text(_dossier("I11-1").model_dump_json(), encoding="utf-8")
    assert score_run(run, fx)["verdict_accuracy"]["accuracy"] is None


def test_wrong_verdict_is_counted_wrong(tmp_path):
    run, fx = _build(tmp_path, no_llm=False)
    d = _dossier("I11-1", [Claim(claim_id="C01", paper_id="I11-1", text="x", kind="primary", quantitative=True,
                                 locators=[parse_locator(PARA.format(pid="I11-1"))])],
                 [ClaimVerdict(claim_id="C01", verdict="Supported", confidence="high", rationale="r")])
    (run / "papers" / "I11-1" / "dossier.json").write_text(d.model_dump_json(), encoding="utf-8")
    va = score_run(run, fx)["verdict_accuracy"]
    assert (va["assessed"], va["correct"]) == (1, 0)


def test_dossier_completeness_flags_a_missing_rendered_file(tmp_path):
    run, fx = _build(tmp_path)
    assert score_run(run, fx)["dossier_completeness"]["rate"] == 1.0
    run2, fx2 = _build(tmp_path / "b", drop_md_for="C01")
    dc = score_run(run2, fx2)["dossier_completeness"]
    assert dc["complete"] == dc["dossiers"] - 1
    assert dc["problems"] == {"C01": ["dossier.md missing"]}


def test_unrunnable_code_metric_is_na_without_injection_14_and_counts_discrepancies_with_it(tmp_path):
    run, fx = _build(tmp_path)
    assert score_run(run, fx)["unrunnable_code"] == {
        "cases": 0, "discrepancies": None, "papers": [], "not_run_reported": None, "not_run_papers": []}
    pid = "I14-1"
    (fx / "ground_truth" / f"{pid}.json").write_text(json.dumps(_gt(pid, itype=14)), encoding="utf-8")
    _write_paper(run, pid, [_finding(pid, "F-001", PARA.format(pid=pid), "K-S01", cls="verified_discrepancy")])
    ur = score_run(run, fx)["unrunnable_code"]
    assert ur["cases"] == 1 and ur["discrepancies"] == 1 and ur["papers"] == [pid]
    assert ur["not_run_reported"] == 0


def test_unrunnable_code_safe_run_reports_the_verified_not_run_finding(tmp_path):
    run, fx = _build(tmp_path)
    pid = "I14-1"
    gt = _gt(pid, itype=14, check="K-R01", cls="not_run", should_flag=False, requires_docker=True)
    (fx / "ground_truth" / f"{pid}.json").write_text(json.dumps(gt), encoding="utf-8")
    nr = _finding(pid, "F-001", f"{pid}/code/analysis.py#L1-3", "K-R01", cls="not_run", severity="info",
                  confidence="high")
    dropped = _finding(pid, "F-002", f"{pid}/code/analysis.py#L1-3", "K-R02", status="dropped")
    _write_paper(run, pid, [nr, dropped])
    ur = score_run(run, fx)["unrunnable_code"]
    assert (ur["cases"], ur["discrepancies"], ur["not_run_reported"], ur["not_run_papers"]) == (1, 0, 1, [pid])


def _docker_run(tmp_path, no_code=False, unavailable=False):
    run, fx = _build(tmp_path)
    code = "{pid}/code/analysis.py#L6-6"
    gt = _gt("I10-1", itype=10, check="K-C05", locators=[code.format(pid="I10-1")], requires_docker=True)
    (fx / "ground_truth" / "I10-1.json").write_text(json.dumps(gt), encoding="utf-8")
    # the finding cites a wider range of the same file: overlaps the expected line
    _write_paper(run, "I10-1", [_finding("I10-1", "F-001", "I10-1/code/analysis.py#L4-9", "K-C05")])
    if no_code:
        man = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
        man["options"]["no_code"] = True
        (run / "manifest.json").write_text(json.dumps(man), encoding="utf-8")
    if unavailable:
        (run / "papers" / "I10-1" / "checks.json").write_text(json.dumps([
            {"check_id": "K-R01", "reason": "sandbox_unavailable: docker not found", "outcome": "not_run"}]),
            encoding="utf-8")
    return run, fx


def test_code_injection_is_scored_when_the_run_executed_code_with_line_range_overlap(tmp_path):
    r = score_run(*_docker_run(tmp_path))
    assert r["recall"]["by_type"]["10"]["detected"] == 1 and all(x["paper_id"] != "I10-1" for x in r["skipped"])
    # detections: I02, I05, I08 as before plus I10; overlapping: I02, I05 and I10
    assert (r["locator_accuracy"]["detections"], r["locator_accuracy"]["with_overlapping_locator"]) == (4, 3)
    assert r["sandbox"] == {"no_code": False, "papers_requiring_docker": 1, "unavailable": []}


def test_code_injection_is_skipped_only_when_its_check_needs_the_sandbox(tmp_path):
    # Explicitly asked not to run code: skipped.
    r = score_run(*_docker_run(tmp_path / "no_code", no_code=True))
    assert "10" not in r["recall"]["by_type"]
    assert [(s["paper_id"], s["reason"]) for s in r["skipped"] if s["paper_id"] == "I10-1"] == [
        ("I10-1", "code execution disabled or sandbox unavailable")]
    # Docker absent, but K-C05 is a static check: injection 10 is still scored.
    r = score_run(*_docker_run(tmp_path / "unavailable", unavailable=True))
    assert r["recall"]["by_type"]["10"]["detected"] == 1
    assert all(s["paper_id"] != "I10-1" for s in r["skipped"])
    assert r["sandbox"]["unavailable"] == ["I10-1"]


def test_an_execution_injection_is_skipped_when_the_sandbox_is_unavailable(tmp_path):
    """K-R01 stores the category in `reported`; the neutral reason does not repeat the code."""
    run, fx = _build(tmp_path)
    pid = "I09-1"
    gt = _gt(pid, itype=9, check="K-R02", locators=[f"{pid}/code/analysis.py#L1-3"], requires_docker=True)
    (fx / "ground_truth" / f"{pid}.json").write_text(json.dumps(gt), encoding="utf-8")
    _write_paper(run, pid)
    (run / "papers" / pid / "checks.json").write_text(json.dumps([
        {"check_id": "K-R01", "reported": {"category": "sandbox_unavailable"},
         "reason": "The supplied code could not be executed: the docker daemon is not running.",
         "outcome": "not_run"}]), encoding="utf-8")
    r = score_run(run, fx)
    assert "9" not in r["recall"]["by_type"]
    assert [(s["paper_id"], s["reason"]) for s in r["skipped"] if s["paper_id"] == pid] == [
        (pid, "code execution disabled or sandbox unavailable")]
    assert r["sandbox"]["unavailable"] == [pid]


def test_deterministic_recall_includes_types_9_and_10(tmp_path):
    run, fx = _docker_run(tmp_path)
    r = score_run(run, fx)["recall"]
    assert r["recall_deterministic"] == pytest.approx(r["detected"] / r["expected"])
    assert r["by_type"]["10"]["recall"] == 1.0
    # type 10 detected, types 1 and 8 missed: 3 of 5 expected deterministic injections
    assert (r["detected"], r["expected"]) == (3, 5)


def test_code_locator_overlap_rule():
    found = parse_locator("P/code/analysis.py#L4-9")
    assert locators_overlap(found, "P/code/analysis.py#L6-6")
    assert locators_overlap(found, "P/code/analysis.py#L9-12")
    assert not locators_overlap(found, "P/code/analysis.py#L10-12")
    assert not locators_overlap(found, "P/code/other.py#L6-6")
    assert not locators_overlap(found, "Q/code/analysis.py#L6-6")
    assert not locators_overlap(found, "P/paper.pdf#p1/table2")


def test_cost_reads_tokens_and_seconds_and_is_na_otherwise(tmp_path):
    run, fx = _build(tmp_path)
    assert score_run(run, fx)["cost"]["tokens_per_paper"] is None
    logs = run / "papers" / "I02-1" / "logs"
    (logs / "llm_calls.jsonl").write_text(
        json.dumps({"prompt_tokens": 100, "completion_tokens": 20}) + "\n"
        + json.dumps({"prompt_tokens": 30, "completion_tokens": 0, "cached": True}) + "\n", encoding="utf-8")
    (logs / "stages.json").write_text(json.dumps([{"stage": "analysis", "seconds": 2.5}]), encoding="utf-8")
    cost = score_run(run, fx)["cost"]
    assert cost["per_paper"]["I02-1"] == {"tokens": 150, "seconds": 2.5}
    assert cost["tokens_per_paper"] == 150 and cost["seconds_per_paper"] == 2.5


def test_papers_missing_from_the_run_are_listed_not_scored(tmp_path):
    run, fx = _build(tmp_path)
    (fx / "ground_truth" / "I04-1.json").write_text(
        json.dumps(_gt("I04-1", itype=4, check="K-A03", locators=[PARA.format(pid="I04-1")])), encoding="utf-8")
    r = score_run(run, fx)
    assert r["papers_not_run"] == ["I04-1"] and "4" not in r["recall"]["by_type"]


def test_table_overlap_rule():
    cell = CELL.format(pid="P", r=3, c=3)
    other = CELL.format(pid="P", r=2, c=2)
    assert locators_overlap(parse_locator(cell), cell)
    assert locators_overlap(parse_locator(TABLE.format(pid="P")), cell)
    assert locators_overlap(parse_locator(cell), TABLE.format(pid="P"))
    assert not locators_overlap(parse_locator(other), cell)
    assert not locators_overlap(parse_locator(PARA.format(pid="P")), cell)


def test_report_is_printable_and_serialisable(tmp_path):
    run, fx = _build(tmp_path)
    r = score_run(run, fx)
    text = format_report(r)
    assert "Recall by injection type" in text and "Skipped:" in text and "n/a" in text
    out = write_report(r, tmp_path / "report.json")
    assert json.loads(out.read_text(encoding="utf-8"))["papers_scored"] == r["papers_scored"]


def _concern_run(tmp_path, no_llm=False, findings=()):
    run, fx = _build(tmp_path, no_llm=no_llm)
    pid = "I15-1"
    para2 = "{pid}/paper.pdf#p1/s4/para1"
    gt = _gt(pid, itype=15, cls="methodological_concern", locators=[PARA.format(pid=pid), para2.format(pid=pid)],
             requires_llm=True)
    gt["expected_class"] = "methodological_concern"
    (fx / "ground_truth" / f"{pid}.json").write_text(json.dumps(gt), encoding="utf-8")
    _write_paper(run, pid, list(findings))
    return run, fx


def test_methodological_concern_is_detected_by_class_and_overlapping_locator(tmp_path):
    pid = "I15-1"
    concern = _finding(pid, "F-001", PARA.format(pid=pid), cls="methodological_concern",
                       severity="medium", check=None, confidence="medium")
    r = score_run(*_concern_run(tmp_path, findings=[concern]))
    row = r["recall"]["by_type"]["15"]
    assert (row["detected"], row["expected"], row["recall"]) == (1, 1, 1.0)
    assert r["concern_papers"] == {"cases": 1, "discrepancies": 0, "papers": {}}
    # a concern at an unrelated locator, a dropped concern, or a discrepancy-class finding does not detect it
    other = _finding(pid, "F-002", CELL.format(pid=pid, r=2, c=2), cls="methodological_concern", check=None)
    dropped = _finding(pid, "F-003", PARA.format(pid=pid), cls="methodological_concern", check=None,
                       status="dropped")
    wrong_class = _finding(pid, "F-004", PARA.format(pid=pid), "K-S01", confidence="medium")
    r2 = score_run(*_concern_run(tmp_path / "b", findings=[other, dropped, wrong_class]))
    assert r2["recall"]["by_type"]["15"]["missed"] == [pid]


def test_concern_type_counts_in_overall_recall_but_not_in_deterministic_recall(tmp_path):
    pid = "I15-1"
    concern = _finding(pid, "F-001", PARA.format(pid=pid), cls="methodological_concern", check=None)
    r = score_run(*_concern_run(tmp_path, findings=[concern]))["recall"]
    assert r["recall_deterministic"] == pytest.approx(0.5)  # unchanged: types 1, 2, 5, 8
    assert (r["detected"], r["expected"]) == (3, 5)


def test_concern_papers_are_skipped_in_a_no_llm_run(tmp_path):
    r = score_run(*_concern_run(tmp_path, no_llm=True))
    assert "15" not in r["recall"]["by_type"]
    assert "I15-1" in [s["paper_id"] for s in r["skipped"]]


def test_discrepancies_on_concern_papers_are_counted_and_make_high_confidence_wrong(tmp_path):
    pid = "I15-1"
    disc = _finding(pid, "F-001", PARA.format(pid=pid), "K-S01", confidence="high")
    low = _finding(pid, "F-002", PARA.format(pid=pid), "K-S01", status="dropped")
    run, fx = _concern_run(tmp_path, findings=[disc, low])
    r = score_run(run, fx)
    assert r["concern_papers"] == {"cases": 1, "discrepancies": 1, "papers": {pid: ["F-001"]}}
    assert {"paper_id": pid, "finding_id": "F-001", "check_ids": ["K-S01"]} in r["calibration"]["incorrect"]
    assert "Discrepancies on concern papers" in format_report(r)


def test_concern_metric_is_na_without_concern_papers(tmp_path):
    run, fx = _build(tmp_path)
    assert score_run(run, fx)["concern_papers"] == {"cases": 0, "discrepancies": None, "papers": {}}
