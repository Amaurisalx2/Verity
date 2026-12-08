import json
import re
from pathlib import Path

import pytest

from sei import cli
from sei.dossier.render import SECTION_NAMES
from sei.models import Dossier, EvidenceGraph, RunManifest
from sei.pipeline import runner

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "papers"
TREE = ["source_index.json", "claims.json", "evidence_graph.json", "checks.json", "findings.json",
        "dossier.json", "dossier.md", "dossier.html"]


def _run(tmp_path, input_dir=FIXTURES, **kw):
    return runner.run_pipeline(input_dir, tmp_path / "runs", {"isolated_ingest": False, "no_llm": True, "no_code": True}, run_id="r1", **kw)


def _section_titles(md: str) -> list[str]:
    return re.findall(r"^## \d+\. (.+)$", md, flags=re.M)


def test_run_on_fixture_writes_full_output_tree(tmp_path):
    run_dir = _run(tmp_path)
    assert (run_dir / "manifest.json").is_file()
    for name in TREE:
        assert (run_dir / "papers" / "P01" / name).is_file(), name
    assert (run_dir / "papers" / "P01" / "logs").is_dir()
    for name in ("summary.json", "summary.md", "relations.json"):
        assert (run_dir / "collection" / name).is_file(), name


def test_every_dossier_section_present_in_order_and_non_empty(tmp_path):
    run_dir = _run(tmp_path)
    md = (run_dir / "papers" / "P01" / "dossier.md").read_text(encoding="utf-8")
    assert _section_titles(md) == SECTION_NAMES
    sections = re.split(r"^## \d+\. .+$", md, flags=re.M)[1:]
    assert len(sections) == len(SECTION_NAMES) == 8
    for body in sections:
        assert body.replace("---", "").strip(), "a section is empty"
    html_text = (run_dir / "papers" / "P01" / "dossier.html").read_text(encoding="utf-8")
    for name in SECTION_NAMES:
        assert name in html_text


def test_json_files_validate_against_models(tmp_path):
    run_dir = _run(tmp_path)
    paper = run_dir / "papers" / "P01"
    dossier = Dossier.model_validate_json((paper / "dossier.json").read_text(encoding="utf-8"))
    EvidenceGraph.model_validate_json((paper / "evidence_graph.json").read_text(encoding="utf-8"))
    RunManifest.model_validate_json((run_dir / "manifest.json").read_text(encoding="utf-8"))
    assert dossier.paper_id == "P01"
    assert dossier.recommendation.confidence == "low"
    assert [n.what for n in dossier.data_code_check.not_run] == ["code/analysis.py"]


def test_manifest_hashes_and_classifies_fixture_files(tmp_path):
    run_dir = _run(tmp_path)
    m = RunManifest.model_validate_json((run_dir / "manifest.json").read_text(encoding="utf-8"))
    files = {f.path: f for f in m.papers[0].files}
    assert files["paper.pdf"].cls == "paper_pdf"
    assert files["data/results.csv"].cls == "data"
    assert files["code/analysis.py"].cls == "code"
    assert all(len(f.sha256) == 64 for f in files.values())
    assert m.papers[0].main_pdf == "paper.pdf"


def test_paper_without_pdf_still_gets_a_complete_dossier(tmp_path):
    inp = tmp_path / "in"
    (inp / "P09").mkdir(parents=True)
    (inp / "P09" / "notes.txt").write_text("no pdf here", encoding="utf-8")
    run_dir = _run(tmp_path, inp)
    md = (run_dir / "papers" / "P09" / "dossier.md").read_text(encoding="utf-8")
    assert _section_titles(md) == SECTION_NAMES
    assert "No main PDF was found" in md


def test_analysis_exception_degrades_that_paper_and_other_papers_still_run(tmp_path, monkeypatch):
    inp = tmp_path / "in"
    for pid in ("P01", "P02"):
        (inp / pid).mkdir(parents=True)
        (inp / pid / "paper.pdf").write_bytes(b"%PDF-1.4\n")
    real = runner.analyze_paper

    def flaky(pm, cfg, options, llm=None, logs_dir=None, sink=None, **kw):
        if pm.paper_id == "P01":
            raise RuntimeError("boom")
        return real(pm, cfg, options, llm, logs_dir, sink, **kw)

    monkeypatch.setattr(runner, "analyze_paper", flaky)
    run_dir = _run(tmp_path, inp)
    d1 = json.loads((run_dir / "papers" / "P01" / "dossier.json").read_text(encoding="utf-8"))
    assert any("RuntimeError: boom" in n for n in d1["assessment_notes"])
    for pid in ("P01", "P02"):
        md = (run_dir / "papers" / pid / "dossier.md").read_text(encoding="utf-8")
        assert _section_titles(md) == SECTION_NAMES


def test_many_intake_warnings_cannot_break_the_summary_word_limit(tmp_path):
    inp = tmp_path / "in"
    (inp / "P01").mkdir(parents=True)
    for i in range(40):
        (inp / "P01" / f"v{i}.pdf").write_bytes(b"%PDF-1.4\n")
    pm_dir = _run(tmp_path, inp) / "papers" / "P01"
    d = Dossier.model_validate_json((pm_dir / "dossier.json").read_text(encoding="utf-8"))
    assert len(d.summary.split()) <= 150


def test_collection_summary_has_four_required_sections_and_states_what_was_not_evaluated(tmp_path):
    run_dir = _run(tmp_path)
    md = (run_dir / "collection" / "summary.md").read_text(encoding="utf-8")
    assert _section_titles(md) == ["Conflicting findings", "Shared data and independence",
                                   "Evidence still needed", "Cross-cutting reporting issues"]
    assert "Not evaluated: comparing claims across papers needs a language model" in md  # no model: said, not blank


def test_loose_file_without_a_matching_pdf_is_reported_not_ignored_silently(tmp_path):
    inp = tmp_path / "in"
    (inp / "P01").mkdir(parents=True)
    (inp / "orphan.csv").write_bytes(b"a\n1\n")
    run_dir = _run(tmp_path, inp)
    m = RunManifest.model_validate_json((run_dir / "manifest.json").read_text(encoding="utf-8"))
    assert any("orphan.csv" in w for w in m.warnings)


def test_cli_run_writes_tree_and_prints_run_dir(tmp_path, capsys):
    rc = cli.main(["run", str(FIXTURES), "--out", str(tmp_path / "runs"), "--run-id", "c1", "--cheap",
                   "--papers", "P01"])
    assert rc == 0
    assert capsys.readouterr().out.strip().endswith("c1")
    m = json.loads((tmp_path / "runs" / "c1" / "manifest.json").read_text(encoding="utf-8"))
    assert m["options"]["cheap"] is True and m["options"]["papers"] == ["P01"]


def test_stage_command_rejects_unknown_stage_run_and_paper(tmp_path, capsys):
    assert cli.main(["stage", "S99", "P01", "--runs", str(tmp_path)]) == 2
    assert cli.main(["stage", "S1", "P01", "--runs", str(tmp_path)]) == 2
    run_dir = _run(tmp_path)
    assert cli.main(["stage", "S1", "NOPE", "--runs", str(run_dir.parent)]) == 2
    err = capsys.readouterr().err
    assert "unknown stage" in err and "no such run" in err and "is not in run" in err


def test_stage_command_reruns_the_paper_from_the_newest_run(tmp_path, capsys):
    run_dir = _run(tmp_path)
    dossier = run_dir / "papers" / "P01" / "dossier.json"
    before = json.loads(dossier.read_text(encoding="utf-8"))["generated_at"]
    dossier.write_text("{}", encoding="utf-8")  # a damaged file is rewritten by the re-run
    assert cli.main(["stage", "S5", "P01", "--runs", str(run_dir.parent)]) == 0
    assert "re-run end to end" in capsys.readouterr().out
    assert json.loads(dossier.read_text(encoding="utf-8"))["paper_id"] == "P01" and before


def test_cli_rejects_missing_input_dir(tmp_path, capsys):
    assert cli.main(["run", str(tmp_path / "nope")]) == 2
