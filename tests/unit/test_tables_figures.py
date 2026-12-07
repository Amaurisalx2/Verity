from pathlib import Path

import pytest

from sei.config import load_config
from sei.ingest.pdf import parse_pdf
from tests import pdfgen

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "papers" / "P01" / "paper.pdf"
CFG = load_config()


@pytest.fixture(scope="module")
def res():
    return parse_pdf(FIXTURE, "P01", "paper.pdf", CFG, is_main=True)


def _unit(res, uid):
    return next(u for u in res.units if u.unit_id == uid)


def test_table_units_cell_grid_and_context_text(res):
    t1 = _unit(res, "P01/paper.pdf#p1/table1")
    assert t1.structured["n_rows"] == 3 and t1.structured["n_cols"] == 3
    assert t1.structured["rows"][0] == ["Group", "n", "Mean (SD)"]
    cell = _unit(res, "P01/paper.pdf#p1/table1/r3c3")
    assert cell.text.startswith("Treatment | Mean (SD) | ")
    assert cell.parent_id == t1.unit_id
    assert (cell.locator.row, cell.locator.col) == (3, 3)


def test_both_extractors_agree_on_ruled_table_and_confidence_is_high(res):
    t = _unit(res, "P01/paper.pdf#p1/table2")
    assert t.structured["extractors_agree"] is True
    assert t.structured["alt_extractor"] in ("pdfplumber", "pymupdf")
    assert t.extraction_confidence == 0.95


def test_cell_numbers_are_labelled_by_header_and_row_context(res):
    mean_sd = _unit(res, "P01/paper.pdf#p1/table1/r2c3")
    labels = {n.label: n for n in mean_sd.numbers}
    assert set(labels) == {"mean", "sd"}
    for n in mean_sd.numbers:  # spans index the unit text, which carries a context prefix
        assert mean_sd.text[n.span[0]:n.span[1]] == n.raw
    pct = _unit(res, "P01/paper.pdf#p1/table2/r3c3")
    labels = {n.label: n for n in pct.numbers}
    assert set(labels) == {"count", "pct"} and labels["pct"].unit == "%"


def test_every_table_cell_has_a_box_inside_the_table_box(res):
    t = _unit(res, "P01/paper.pdf#p1/table1").locator.bboxes[0]
    for u in res.units:
        if u.kind == "table_cell" and u.locator.table_id == "1":
            b = u.locator.bboxes[0]
            assert t.x0 - 1 <= b.x0 and b.x1 <= t.x1 + 1 and t.y0 - 1 <= b.y0 and b.y1 <= t.y1 + 1


def test_figure_printed_numbers_are_captured_and_not_left_as_paragraphs(res):
    fig = _unit(res, "P01/paper.pdf#p2/fig1")
    assert "Printed text:" in fig.text
    assert any(n.value in (70.0, 76.1) for n in fig.numbers)
    paragraphs = [u.text for u in res.units if u.kind == "paragraph"]
    assert not any(t in ("Control", "Treatment") for t in paragraphs)


def test_caption_without_extractable_table_is_reported_not_dropped(tmp_path):
    p = tmp_path / "plain.pdf"
    pdfgen.table_without_rulings_pdf(p)
    r = parse_pdf(p, "P09", "paper.pdf", CFG, is_main=True)
    w = [x for x in r.warnings if x.code == "table_extraction_failed"]
    assert len(w) == 1 and "Table 1" in w[0].message
    assert not any(u.kind in ("table", "table_cell") for u in r.units)
    assert any("70.0" in u.text for u in r.units)  # the numbers stay available as paragraph text


def test_ruled_table_without_caption_gets_an_id_and_a_warning(tmp_path):
    p = tmp_path / "nocap.pdf"
    pdfgen.table_with_rulings_no_caption_pdf(p)
    r = parse_pdf(p, "P10", "paper.pdf", CFG, is_main=True)
    tables = [u for u in r.units if u.kind == "table"]
    assert [t.locator.table_id for t in tables] == ["u1"]
    assert any(w.code == "table_without_caption" for w in r.warnings)


def test_running_headers_and_page_numbers_are_dropped(tmp_path):
    p = tmp_path / "run.pdf"
    pdfgen.running_header_pdf(p)
    r = parse_pdf(p, "P11", "paper.pdf", CFG, is_main=True)
    texts = [u.text for u in r.units]
    assert not any("Journal of Examples" in t for t in texts)
    assert not any(t.strip() in ("1", "2", "3") for t in texts)
    body = [t for t in texts if "Body line" in t]
    assert len(body) == 3 and all("Body line 3" in t for t in body)  # one paragraph per page, all lines kept
