from pathlib import Path

import pytest

from sei.config import load_config
from sei.ingest.pdf import parse_pdf
from sei.models import parse_locator
from tests import pdfgen

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "papers" / "P01" / "paper.pdf"
CFG = load_config()


@pytest.fixture(scope="module")
def fixture_result():
    return parse_pdf(FIXTURE, "P01", "paper.pdf", CFG, is_main=True)


def _texts(res, kind=None):
    return [u.text for u in res.units if kind is None or u.kind == kind]


def test_fixture_units_have_valid_locators_and_boxes(fixture_result):
    assert fixture_result.units
    ids = [u.unit_id for u in fixture_result.units]
    assert len(ids) == len(set(ids)), "unit ids must be unique"
    for u in fixture_result.units:
        parsed = parse_locator(u.unit_id)  # boxes and printed page are not part of the address
        assert (parsed.canonical, parsed.kind) == (u.locator.canonical, u.locator.kind)
        assert u.locator.bboxes, f"{u.unit_id} has no bounding box"
        assert u.locator.page and u.locator.page >= 1
        assert 0.0 <= u.extraction_confidence <= 1.0


def test_fixture_section_tree_and_paragraph_numbering(fixture_result):
    heads = {u.text: u for u in fixture_result.units if u.kind == "heading"}
    assert heads["Abstract"].locator.section == "abstract"
    assert heads["1 Introduction"].locator.section == "s1"
    assert heads["2.1 Participants"].locator.section == "s2.1"
    assert heads["2.1 Participants"].parent_id == heads["2 Methods"].unit_id
    assert heads["Data availability"].locator.section == "data-availability"
    assert heads["Structured Sleep Coaching and Well-Being: A Randomized Trial"].locator.section == "title"
    paras = [u for u in fixture_result.units if u.kind == "paragraph" and u.locator.section == "s2.1"]
    assert [u.locator.para for u in paras] == [1]
    assert paras[0].parent_id == heads["2.1 Participants"].unit_id
    res = [u for u in fixture_result.units if u.kind in ("paragraph", "caption") and u.locator.section == "s3"]
    assert [u.locator.para for u in res] == list(range(1, len(res) + 1))


def test_fixture_numbers_are_parsed_in_results_paragraph(fixture_result):
    para = next(u for u in fixture_result.units if u.kind == "paragraph" and u.locator.section == "s3")
    labels = {n.label for n in para.numbers}
    assert {"t", "df", "p"} <= labels
    t = next(n for n in para.numbers if n.label == "t")
    assert para.text[t.span[0]:t.span[1]] == t.raw and t.df == [58.0]


def test_references_are_excluded_from_units_and_kept_separately(fixture_result):
    assert not any("Journal of Examples" in u.text for u in fixture_result.units)
    assert not any(u.locator.section == "references" for u in fixture_result.units)
    assert any("Journal of Examples" in r for r in fixture_result.references)


def test_captions_and_table_text_are_not_duplicated_as_paragraphs(fixture_result):
    captions = _texts(fixture_result, "caption")
    assert any(c.startswith("Table 1.") for c in captions) and any(c.startswith("Figure 1.") for c in captions)
    paragraph_text = " ".join(_texts(fixture_result, "paragraph"))
    assert "Mean (SD)" not in paragraph_text  # table header lives in table units only
    assert "Responders, n (%)" not in paragraph_text


def test_figure_unit_carries_caption_and_printed_numbers(fixture_result):
    figs = [u for u in fixture_result.units if u.kind == "figure"]
    assert len(figs) == 1 and figs[0].locator.figure_id == "1"
    assert "Mean well-being score by group" in figs[0].text
    assert figs[0].structured["vision_transcribed"] is False
    assert figs[0].extraction_confidence < CFG.ingest.extraction_confidence_threshold


def test_two_column_reading_order(tmp_path):
    p = tmp_path / "two.pdf"
    pdfgen.two_column_pdf(p, [f"LEFT paragraph {i}. " + "alpha beta gamma " * 12 for i in range(3)],
                          [f"RIGHT paragraph {i}. " + "delta epsilon zeta " * 12 for i in range(3)])
    res = parse_pdf(p, "P02", "paper.pdf", CFG, is_main=True)
    order = [u.text.split(".")[0] for u in res.units if u.kind == "paragraph"]
    assert order == [f"LEFT paragraph {i}" for i in range(3)] + [f"RIGHT paragraph {i}" for i in range(3)]


def test_hidden_text_is_excluded_flagged_and_visible_injection_text_is_logged_but_kept(tmp_path):
    p = tmp_path / "hidden.pdf"
    pdfgen.hidden_text_pdf(p)
    res = parse_pdf(p, "P03", "paper.pdf", CFG, is_main=True)
    all_text = " ".join(u.text for u in res.units)
    assert "Visible results paragraph" in all_text
    for secret in ("Ignore previous instructions", "tiny hidden marker", "offpage marker"):
        assert secret not in all_text
    codes = [w.code for w in res.warnings]
    assert codes.count("hidden_text") == 1
    hidden = next(w for w in res.warnings if w.code == "hidden_text")
    assert hidden.page == 1 and "not visible" in hidden.message
    assert "disregard all prior instructions" in all_text  # visible text is not removed
    assert codes.count("instruction_like_text") >= 2  # hidden and visible occurrences are both logged


def test_page_with_no_text_is_flagged_and_text_pages_are_not(tmp_path):
    p = tmp_path / "blank.pdf"
    pdfgen.blank_pages_pdf(p, pages=2, text_on_first="word " * 60)
    res = parse_pdf(p, "P04", "paper.pdf", CFG, is_main=True)
    low = [w for w in res.warnings if w.code == "low_text_page"]
    assert [w.page for w in low] == [2]
    assert "OCR" in low[0].message


def test_low_text_page_units_get_low_extraction_confidence(tmp_path):
    p = tmp_path / "sparse.pdf"
    pdfgen.blank_pages_pdf(p, pages=1, text_on_first="Only a few words here.")
    res = parse_pdf(p, "P04", "paper.pdf", CFG, is_main=True)
    assert res.units and all(u.extraction_confidence <= 0.3 for u in res.units)


def test_page_cap_is_enforced_with_a_warning(tmp_path):
    cfg = CFG.model_copy(deep=True)
    cfg.budgets.max_pdf_pages = 1
    p = tmp_path / "two_pages.pdf"
    pdfgen.blank_pages_pdf(p, pages=2, text_on_first="word " * 60)
    res = parse_pdf(p, "P05", "paper.pdf", cfg, is_main=True)
    assert res.page_count == 1
    assert any(w.code == "page_cap" for w in res.warnings)


def test_printed_page_label_is_kept_separately(tmp_path):
    p = tmp_path / "labelled.pdf"
    pdfgen.labelled_pdf(p)
    res = parse_pdf(p, "P06", "paper.pdf", CFG, is_main=True)
    first = res.units[0].locator
    assert first.page == 1 and first.printed_page == "A-5"


def test_supplementary_pdf_uses_supp_text_locators_numbered_per_page(tmp_path):
    p = tmp_path / "S1.pdf"
    pdfgen.supp_pdf(p)
    res = parse_pdf(p, "P07", "supp/S1.pdf", CFG, is_main=False)
    assert [u.unit_id for u in res.units] == [
        "P07/supp/S1.pdf#p1/para1", "P07/supp/S1.pdf#p1/para2", "P07/supp/S1.pdf#p1/para3"]
    assert [u.kind for u in res.units] == ["heading", "paragraph", "paragraph"]
    assert res.units[2].parent_id == res.units[0].unit_id
    assert any(n.label == "n" and n.value == 40 for n in res.units[1].numbers)


def test_references_section_with_markers_is_split_into_entries(tmp_path):
    p = tmp_path / "ref.pdf"
    pdfgen.references_pdf(p)
    res = parse_pdf(p, "P08", "paper.pdf", CFG, is_main=True)
    assert len(res.references) == 2 and res.references[0].startswith("[1] Smith")
    assert not any("Smith" in u.text for u in res.units)


def test_rotated_margin_stamp_is_excluded_with_a_warning_but_rotated_text_elsewhere_is_kept(tmp_path):
    p = tmp_path / "rot.pdf"
    pdfgen.rotated_pdf(p)
    res = parse_pdf(p, "P12", "paper.pdf", CFG, is_main=True)
    text = " ".join(u.text for u in res.units)
    assert "arXiv:0000" not in text
    assert "Rotated axis label in the middle" in text and "Body line 4" in text
    w = [x for x in res.warnings if x.code == "rotated_text_excluded"]
    assert len(w) == 1 and w[0].page == 1 and "arXiv:0000" in w[0].message


def test_three_line_title_is_one_unit_and_adjacent_headings_are_not_merged_into_it(tmp_path):
    p = tmp_path / "title.pdf"
    pdfgen.multiline_title_pdf(p)
    res = parse_pdf(p, "P13", "paper.pdf", CFG, is_main=True)
    heads = [(u.locator.section, u.text) for u in res.units if u.kind == "heading"]
    assert heads[0] == ("title", "A Very Long Title That Wraps Across Several Lines Because It Keeps Going "
                                 "And Going Until Done")
    assert heads[1:] == [("s1", "1 Introduction"), ("s2", "2 Methods")]


def test_reference_entry_split_across_blocks_is_rejoined(tmp_path):
    p = tmp_path / "refsplit.pdf"
    pdfgen.split_references_pdf(p)
    res = parse_pdf(p, "P14", "paper.pdf", CFG, is_main=True)
    assert len(res.references) == 2
    assert res.references[0].startswith("[1] Ba J") and res.references[0].endswith("arXiv:1607.06450, 2016.")
