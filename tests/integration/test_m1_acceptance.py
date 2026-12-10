"""M1 acceptance (plan 15.1): on the fixture every unit has a valid locator and bounding box, table cells
are extracted, and resolve(locator) returns unit text and boxes."""

import json
import shutil
import zipfile
from pathlib import Path

import pytest

from sei.ingest.index import resolve
from sei.models import Dossier, RunManifest, SourceIndex, parse_locator
from sei.pipeline import runner

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "papers"


@pytest.fixture(scope="module")
def run_dir(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("m1")
    return runner.run_pipeline(FIXTURES, tmp / "runs", {"no_llm": True}, run_id="m1")  # default: PDFs parsed in a worker process


def _index(run_dir, pid="P01") -> SourceIndex:
    return SourceIndex.model_validate_json((run_dir / "papers" / pid / "source_index.json").read_text(encoding="utf-8"))


def test_source_index_is_written_and_has_no_ingest_warnings_on_the_clean_fixture(run_dir):
    idx = _index(run_dir)
    assert idx.paper_id == "P01" and idx.main_pdf == "paper.pdf"
    assert idx.page_counts == {"paper.pdf": 2}
    assert idx.ingest_warnings == []
    assert len(idx.units) > 40


def test_every_unit_has_a_valid_locator_and_a_bounding_box_or_line_range(run_dir):
    for u in _index(run_dir).units:
        loc = parse_locator(u.unit_id)
        assert loc.canonical == u.locator.canonical
        if u.locator.kind == "code":
            assert 1 <= u.locator.line_start <= u.locator.line_end
        else:
            assert u.locator.bboxes and u.locator.page >= 1


def test_table_cells_are_extracted_for_both_fixture_tables(run_dir):
    cells = [u for u in _index(run_dir).units if u.kind == "table_cell"]
    by_table = {t: [c for c in cells if c.locator.table_id == t] for t in ("1", "2")}
    assert len(by_table["1"]) == 9 and len(by_table["2"]) == 9


def test_every_unit_resolves_to_its_own_text_and_boxes(run_dir):
    idx = _index(run_dir)
    root = Path(RunManifest.model_validate_json((run_dir / "manifest.json").read_text(encoding="utf-8"))
                .papers[0].root)
    for u in idx.units:
        r = resolve(idx, root, u.unit_id)
        assert r.text == u.text
        assert r.bboxes == u.locator.bboxes


def test_reported_statistics_appear_as_parsed_numbers_in_the_results_paragraph(run_dir):
    idx = _index(run_dir)
    para = next(u for u in idx.units if u.kind == "paragraph" and u.locator.section == "s3")
    p = next(n for n in para.numbers if n.label == "p")
    assert 0 < p.value < 0.05 and p.decimals == 3


def test_dossier_still_complete_and_notes_say_what_was_skipped(run_dir):
    d = Dossier.model_validate_json((run_dir / "papers" / "P01" / "dossier.json").read_text(encoding="utf-8"))
    assert any("--no-llm" in n for n in d.assessment_notes)
    assert not any("Ingest:" in n for n in d.assessment_notes)  # clean fixture: no ingest notes


def test_loose_layout_runs_end_to_end(tmp_path):
    inp = tmp_path / "in"
    inp.mkdir()
    src = FIXTURES / "P01"
    shutil.copy(src / "paper.pdf", inp / "Q01.pdf")
    shutil.copy(src / "data" / "results.csv", inp / "Q01_results.csv")
    shutil.copy(src / "code" / "analysis.py", inp / "Q01_analysis.py")
    rd = runner.run_pipeline(inp, tmp_path / "runs", {"isolated_ingest": False, "no_llm": True, "no_code": True}, run_id="x")
    idx = SourceIndex.model_validate_json((rd / "papers" / "Q01" / "source_index.json").read_text(encoding="utf-8"))
    assert idx.main_pdf == "Q01.pdf"
    assert any(u.unit_id.startswith("Q01/Q01.pdf#p1/") for u in idx.units)
    assert [p.path for p in idx.data_profiles] == ["Q01_results.csv"]
    root = Path(RunManifest.model_validate_json((rd / "manifest.json").read_text(encoding="utf-8")).papers[0].root)
    assert resolve(idx, root, "Q01/Q01_results.csv#r1/group").text == "Control"
    parsed = [json.loads(line) for line in (rd / "events.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    event = next(e for e in parsed if e["type"] == "document.parsed" and e.get("paper_id") == "Q01")
    assert event["isolation"] == "in-process" and "isolated_ingest=False" in event["notice"]


def test_archive_contents_are_indexed(tmp_path):
    inp = tmp_path / "in" / "P01"
    inp.mkdir(parents=True)
    shutil.copy(FIXTURES / "P01" / "paper.pdf", inp / "paper.pdf")
    with zipfile.ZipFile(inp / "supp.zip", "w") as z:
        z.write(FIXTURES / "P01" / "code" / "analysis.py", "analysis.py")
    rd = runner.run_pipeline(tmp_path / "in", tmp_path / "runs", {"isolated_ingest": False, "no_llm": True, "no_code": True}, run_id="z")
    idx = SourceIndex.model_validate_json((rd / "papers" / "P01" / "source_index.json").read_text(encoding="utf-8"))
    assert any(u.unit_id.startswith("P01/supp/analysis.py#L") for u in idx.units)
