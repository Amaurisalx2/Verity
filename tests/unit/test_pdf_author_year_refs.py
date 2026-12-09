from sei.config import load_config
from sei.ingest.pdf import parse_pdf
from tests.pdfgen import (author_year_edge_cases_pdf, author_year_inline_heading_pdf, author_year_merged_block_pdf,
                          author_year_refs_pdf, body_citations_before_references_pdf, numbered_refs_pdf,
                          two_column_back_matter_then_refs_pdf, two_column_inline_refs_pdf)


def test_author_year_entries_merge_and_running_headers_are_skipped(tmp_path):
    path = tmp_path / "paper.pdf"
    author_year_refs_pdf(path)
    res = parse_pdf(path, "P01", "paper.pdf", load_config(), is_main=True)
    assert len(res.references) == 4, res.references
    assert "the emotions in words" in res.references[0]
    assert all("www.frontiersin.org" not in r for r in res.references)
    assert all("Copyright" not in r for r in res.references)


def test_author_year_entries_in_one_block_are_split(tmp_path):
    path = tmp_path / "paper.pdf"
    author_year_merged_block_pdf(path)
    res = parse_pdf(path, "P01", "paper.pdf", load_config(), is_main=True)
    assert len(res.references) == 4, res.references
    assert "Bannerman" not in res.references[0]
    assert "Bannerman" in res.references[2]
    assert "Sanseido" in res.references[1]
    assert "Semantic priming" in res.references[3]


def test_references_heading_sharing_a_block_keeps_every_entry(tmp_path):
    path = tmp_path / "paper.pdf"
    author_year_inline_heading_pdf(path)
    res = parse_pdf(path, "P01", "paper.pdf", load_config(), is_main=True)
    assert len(res.references) == 3, res.references
    assert res.references[0].startswith("Aird F")
    assert res.references[1].startswith("Allen C")
    assert res.references[2].startswith("Anderson MS")


def test_numbered_list_under_references_stays_numbered(tmp_path):
    path = tmp_path / "paper.pdf"
    numbered_refs_pdf(path)
    res = parse_pdf(path, "P01", "paper.pdf", load_config(), is_main=True)
    assert len(res.references) == 2, res.references
    assert res.references[0].startswith("1. Moraes")
    assert res.references[1].startswith("2. Doe")


def test_year_suffixes_doi_boundaries_and_corporate_authors(tmp_path):
    path = tmp_path / "paper.pdf"
    author_year_edge_cases_pdf(path)
    res = parse_pdf(path, "P01", "paper.pdf", load_config(), is_main=True)
    assert len(res.references) == 5, res.references
    assert res.references[0].startswith("Chen J")
    assert res.references[1].startswith("Qian B-Z")
    assert res.references[2].startswith("R Development Core Team")
    assert res.references[3].startswith("Raj L")
    assert "Reproducibility Project: Cancer Biology" in res.references[4]


def test_body_citations_do_not_start_the_reference_list(tmp_path):
    path = tmp_path / "paper.pdf"
    body_citations_before_references_pdf(path)
    res = parse_pdf(path, "P01", "paper.pdf", load_config(), is_main=True)
    assert len(res.references) == 2, res.references
    assert res.references[0].startswith("[1] Alpha A")
    assert res.references[1].startswith("[2] Beta B")


def test_reference_entry_higher_in_other_column_is_kept(tmp_path):
    path = tmp_path / "paper.pdf"
    two_column_inline_refs_pdf(path)
    res = parse_pdf(path, "P01", "paper.pdf", load_config(), is_main=True)
    assert len(res.references) == 2, res.references
    assert res.references[0].startswith("Aird F")
    assert res.references[1].startswith("Budd JM")


def test_back_matter_in_other_column_is_not_a_reference(tmp_path):
    path = tmp_path / "paper.pdf"
    two_column_back_matter_then_refs_pdf(path)
    res = parse_pdf(path, "P01", "paper.pdf", load_config(), is_main=True)
    assert len(res.references) == 2, res.references
    assert res.references[0].startswith("Abbassi E")
    assert res.references[1].startswith("Amano S")
    assert all("datasets generated" not in r for r in res.references)
