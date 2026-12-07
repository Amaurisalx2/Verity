from pathlib import Path

import pytest

from sei.config import load_config
from sei.ingest.index import BM25Index, LocatorNotFound, build_index, extract_identifiers, resolve
from sei.ingest.intake import intake_paper
from sei.models import SourceIndex, parse_locator

FIXTURE_PAPER = Path(__file__).resolve().parents[1] / "fixtures" / "papers" / "P01"
CFG = load_config()


@pytest.fixture(scope="module")
def index() -> SourceIndex:
    pm = intake_paper(FIXTURE_PAPER, CFG)
    return build_index(pm, CFG, isolated=False)


def test_index_covers_pdf_code_and_data(index):
    kinds = {u.kind for u in index.units}
    assert {"heading", "paragraph", "caption", "table", "table_cell", "figure", "code_block"} <= kinds
    assert index.page_counts == {"paper.pdf": 2}
    assert [p.path for p in index.data_profiles] == ["data/results.csv"]
    assert index.data_profiles[0].rows == 60 and index.data_profiles[0].error is None
    assert index.main_pdf == "paper.pdf" and index.paper_id == "P01"


def test_every_unit_id_is_unique_and_a_valid_locator(index):
    ids = [u.unit_id for u in index.units]
    assert len(ids) == len(set(ids))
    for u in index.units:
        assert parse_locator(u.unit_id).canonical == u.locator.canonical


def test_every_pdf_unit_has_a_box_and_code_units_have_line_ranges(index):
    for u in index.units:
        if u.locator.kind == "code":
            assert u.locator.line_start >= 1 and not u.locator.bboxes
        else:
            assert u.locator.bboxes, u.unit_id


def test_resolve_text_unit_returns_text_and_boxes(index):
    para = next(u for u in index.units if u.kind == "paragraph" and u.locator.section == "s3")
    r = resolve(index, FIXTURE_PAPER, para.unit_id)
    assert r.text == para.text and r.bboxes == para.locator.bboxes and r.unit == para


def test_resolve_table_cell(index):
    r = resolve(index, FIXTURE_PAPER, "P01/paper.pdf#p1/table1/r3c3")
    assert r.text.startswith("Treatment | Mean (SD) |") and r.bboxes


def test_resolve_arbitrary_code_range_reads_real_file_lines(index):
    r = resolve(index, FIXTURE_PAPER, "P01/code/analysis.py#L1-1")
    assert r.text == '"""Reproduces the statistics reported in the paper. Run from the paper folder."""'
    assert r.bboxes == [] and r.locator.line_end == 1


def test_resolve_data_cell_by_row_and_column_name(index):
    r = resolve(index, FIXTURE_PAPER, "P01/data/results.csv#r1/group")
    assert r.text == "Control"
    assert resolve(index, FIXTURE_PAPER, "P01/data/results.csv#r60/group").text == "Treatment"


@pytest.mark.parametrize("bad", [
    "P01/paper.pdf#p9/s9/para1",            # no such unit
    "P01/code/analysis.py#L1-9999",         # beyond end of file
    "P01/code/missing.py#L1-2",             # no such file
    "P01/data/results.csv#r61/group",       # row beyond data
    "P01/data/results.csv#r1/nope",         # no such column
    "P02/paper.pdf#p1/title/para0",         # wrong paper
])
def test_unresolvable_locators_raise_locator_not_found(index, bad):
    with pytest.raises(LocatorNotFound):
        resolve(index, FIXTURE_PAPER, bad)


def test_resolve_refuses_to_leave_the_paper_folder(index, tmp_path):
    (tmp_path / "outside.txt").write_text("secret\n", encoding="utf-8")
    root = tmp_path / "P01"
    root.mkdir()
    loc = parse_locator("P01/code/x.py#L1-1")
    loc2 = loc.model_copy(update={"file": "../outside.txt"})
    with pytest.raises(LocatorNotFound):
        resolve(index, root, loc2)


def test_identifiers_come_from_references_and_availability_statements():
    refs = ["[1] Smith. doi:10.5555/xyz.001.", "[2] https://github.com/org/repo, accessed 2020"]
    ids = extract_identifiers(refs, [("u1", "Data: https://zenodo.org/records/1234567; trial NCT01234567; GSE12345")])
    got = {(i.type, i.value, i.where) for i in ids}
    assert ("doi", "10.5555/xyz.001", "references") in got
    assert ("github", "github.com/org/repo", "references") in got
    assert ("zenodo", "1234567", "u1") in got
    assert ("nct", "NCT01234567", "u1") in got
    assert ("geo", "GSE12345", "u1") in got


def test_bm25_ranks_the_relevant_unit_first_and_filters_by_kind(index):
    bm = BM25Index(index.units)
    top = bm.search("independent-samples t-test equal variances alpha", k=3)
    first = next(u for u in index.units if u.unit_id == top[0][0])
    assert first.locator.section == "s2.3"
    cells = bm.search("Treatment Mean (SD)", k=3, kinds={"table_cell"})
    assert cells and all(next(u for u in index.units if u.unit_id == i).kind == "table_cell" for i, _ in cells)
    assert bm.search("zzzzqqq", k=3) == []


def test_pdf_failure_is_recorded_as_a_warning_not_raised(tmp_path):
    root = tmp_path / "P05"
    root.mkdir()
    (root / "paper.pdf").write_bytes(b"not a pdf at all" * 20)
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    idx = build_index(intake_paper(root, CFG), CFG, isolated=True)
    assert any(w.code == "pdf_parse_failed" and w.file == "paper.pdf" for w in idx.ingest_warnings)
    assert [u.kind for u in idx.units] == ["code_block"]  # the rest of the paper is still indexed


def test_paper_without_pdf_gets_a_warning(tmp_path):
    root = tmp_path / "P06"
    root.mkdir()
    (root / "a.py").write_text("x = 1\n", encoding="utf-8")
    idx = build_index(intake_paper(root, CFG), CFG, isolated=False)
    assert any(w.code == "no_main_pdf" for w in idx.ingest_warnings)
