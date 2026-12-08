"""M3 acceptance (plan 15.1): recall of at least 90% on the deterministic injection types and a false-alarm
rate of at most 0.05 on clean and decoy papers, scored by the harness on generated fixtures. Offline: the run
uses --no-llm, so only ingestion and the S4a checks produce findings."""

import json
from pathlib import Path

import pytest

from eval.inject import build_fixture_set
from eval.score import score_run
from sei.config import load_config
from sei.models import Dossier, Finding
from sei.pipeline import runner

CFG = load_config()


@pytest.fixture(scope="module")
def evaluated(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("m3")
    fixtures = tmp / "fx"
    build_fixture_set(fixtures, seeds=(7, 21), include_llm_only=False)
    run_dir = runner.run_pipeline(fixtures / "papers", tmp / "runs", {"no_llm": True, "no_code": True, "isolated_ingest": False},
                                  run_id="m3")
    return run_dir, score_run(run_dir, fixtures)


def test_recall_on_deterministic_injection_types(evaluated):
    _, report = evaluated
    assert report["recall"]["recall_deterministic"] >= 0.90
    assert report["recall"]["detected"] == report["recall"]["expected"] > 0
    assert report["locator_accuracy"]["rate"] >= 0.95


def test_no_false_alarms_on_clean_and_decoy_papers(evaluated):
    _, report = evaluated
    assert report["false_alarm"]["rate"] <= 0.05


def test_every_citation_validates_and_every_dossier_is_complete(evaluated):
    _, report = evaluated
    assert report["citation_validity"]["rate"] == 1.0
    assert report["dossier_completeness"]["rate"] == 1.0


def test_an_injected_discrepancy_reaches_the_dossier_with_its_check_and_both_sources(evaluated):
    run_dir, _ = evaluated
    paper = run_dir / "papers" / "I02-1"
    findings = [Finding.model_validate(f) for f in json.loads((paper / "findings.json").read_text(encoding="utf-8"))]
    hit = next(f for f in findings if f.check_ids == ["K-S01"])
    assert hit.status == "verified" and hit.class_ == "verified_discrepancy" and hit.verification_method == "code_recompute"
    assert hit.confidence == "high" and hit.citations and all(c.quote for c in hit.citations)
    dossier = Dossier.model_validate_json((paper / "dossier.json").read_text(encoding="utf-8"))
    assert hit.finding_id in dossier.reporting_gaps_documented
    assert dossier.coverage.stat_reports_checked >= 1
    md = (paper / "dossier.md").read_text(encoding="utf-8")
    assert "The two-tailed p for t(58)" in md and hit.citations[0].locator.canonical in md


def test_dossier_html_is_self_contained_with_citations_quotes_and_page_references(evaluated):
    run_dir, _ = evaluated
    html_text = (run_dir / "papers" / "I02-1" / "dossier.html").read_text(encoding="utf-8")
    assert "Appendix: cited evidence" in html_text and "page 1" in html_text
    assert "<script" not in html_text and "http://" not in html_text and "https://" not in html_text  # no server or CDN
    findings = [Finding.model_validate(f) for f in json.loads(
        (run_dir / "papers" / "I02-1" / "findings.json").read_text(encoding="utf-8"))]
    hit = next(f for f in findings if f.check_ids == ["K-S01"])
    import html as h
    assert h.escape(hit.citations[0].quote) in html_text
