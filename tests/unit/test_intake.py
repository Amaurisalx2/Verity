import hashlib

from sei.config import load_config
from sei.ingest.intake import classify, intake, intake_paper


def test_classification_covers_plan_file_types():
    assert classify("paper.pdf", True) == "paper_pdf"
    assert classify("supp/S1.pdf", False) == "supp_pdf"
    for name in ("d.csv", "d.TSV", "d.xlsx", "d.json"):
        assert classify(name, False) == "data"
    for name in ("a.py", "a.R", "a.ipynb", "a.m", "a.jl", "a.do", "a.sh"):
        assert classify(name, False) == "code"
    for name in ("requirements.txt", "environment.yml", "renv.lock", "Dockerfile"):
        assert classify(name, False) == "environment"
    assert classify("README.md", False) == "readme"
    assert classify("x.zip", False) == "archive"
    assert classify("x.bin", False) == "other"


def test_manifest_records_size_and_sha256(tmp_path):
    (tmp_path / "P01").mkdir()
    payload = b"hello"
    (tmp_path / "P01" / "paper.pdf").write_bytes(payload)
    pm = intake_paper(tmp_path / "P01", load_config())
    f = pm.files[0]
    assert (f.size, f.sha256) == (5, hashlib.sha256(payload).hexdigest())


def test_paper_id_is_the_folder_name(tmp_path):
    (tmp_path / "P07").mkdir()
    papers, _ = intake(tmp_path, load_config())
    assert [p.paper_id for p in papers] == ["P07"]


def test_oversized_file_is_listed_unreadable_not_hashed(tmp_path):
    cfg = load_config()
    cfg.ingest.max_file_bytes = 3
    (tmp_path / "P01").mkdir()
    (tmp_path / "P01" / "big.csv").write_bytes(b"12345")
    f = intake_paper(tmp_path / "P01", cfg).files[0]
    assert f.status == "unreadable" and f.sha256 is None and "larger" in f.reason


def test_main_pdf_prefers_paper_pdf_and_warns_when_ambiguous(tmp_path):
    (tmp_path / "P01").mkdir()
    (tmp_path / "P01" / "a.pdf").write_bytes(b"x")
    (tmp_path / "P01" / "b.pdf").write_bytes(b"x")
    pm = intake_paper(tmp_path / "P01", load_config())
    assert pm.main_pdf == "a.pdf" and any("multiple PDFs" in w for w in pm.warnings)
    (tmp_path / "P01" / "paper.pdf").write_bytes(b"x")
    pm = intake_paper(tmp_path / "P01", load_config())
    assert pm.main_pdf == "paper.pdf" and not pm.warnings


def test_papers_filter_selects_and_reports_unknown_ids(tmp_path):
    for pid in ("P01", "P02"):
        (tmp_path / pid).mkdir()
    papers, warnings = intake(tmp_path, load_config(), only=["P02", "P99"])
    assert [p.paper_id for p in papers] == ["P02"]
    assert any("P99" in w for w in warnings)
