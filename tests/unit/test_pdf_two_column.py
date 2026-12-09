from __future__ import annotations

from sei.config import load_config
from sei.ingest.pdf import parse_pdf
from tests.pdfgen import two_column_headings_refs_pdf


def test_two_column_headings_and_references_are_detected(tmp_path):
    path = tmp_path / "paper.pdf"
    two_column_headings_refs_pdf(path)
    res = parse_pdf(path, "P01", "paper.pdf", load_config(), is_main=True)
    headings = [u.text for u in res.units if u.kind == "heading"]
    assert len(headings) >= 8, headings
    assert len(res.references) >= 60, len(res.references)
