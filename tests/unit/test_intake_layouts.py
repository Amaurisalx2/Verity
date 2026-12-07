import io
import tarfile
import zipfile
from pathlib import Path

from sei.config import load_config
from sei.ingest.intake import intake

CFG = load_config()


def _files(pm):
    return {f.path: f.cls for f in pm.files}


def test_loose_pdfs_group_sibling_files_by_stem_prefix(tmp_path):
    inp, work = tmp_path / "in", tmp_path / "work"
    inp.mkdir()
    for name in ("P01.pdf", "P01_data.csv", "P01_code.py", "P01_supp.pdf", "P10.pdf", "P10-notes.txt", "stray.txt"):
        (inp / name).write_bytes(b"x")
    papers, warnings = intake(inp, CFG, work_dir=work)
    by_id = {p.paper_id: p for p in papers}
    assert set(by_id) == {"P01", "P10"}
    assert _files(by_id["P01"]) == {"P01.pdf": "paper_pdf", "P01_data.csv": "data", "P01_code.py": "code",
                                    "P01_supp.pdf": "supp_pdf"}
    assert by_id["P01"].main_pdf == "P01.pdf"
    assert _files(by_id["P10"]) == {"P10.pdf": "paper_pdf", "P10-notes.txt": "other"}
    assert any("stray.txt" in w for w in warnings)
    assert Path(by_id["P01"].root) == (work / "P01").resolve()
    assert (work / "P01" / "P01_data.csv").is_file()


def test_papers_yaml_maps_files_overrides_detection_and_rejects_escapes(tmp_path):
    inp, work = tmp_path / "in", tmp_path / "work"
    (inp / "pdfs").mkdir(parents=True)
    (inp / "data").mkdir()
    (inp / "pdfs" / "final.pdf").write_bytes(b"x")
    (inp / "data" / "a1.csv").write_bytes(b"a\n1\n")
    (inp / "data" / "a2.csv").write_bytes(b"a\n2\n")
    (tmp_path / "secret.csv").write_bytes(b"secret")
    (inp / "papers.yaml").write_text(
        "papers:\n  A1:\n    main_pdf: pdfs/final.pdf\n    files: ['data/*.csv', '../secret.csv', '/etc/passwd', 'missing.py']\n",
        encoding="utf-8")
    papers, warnings = intake(inp, CFG, work_dir=work)
    (p,) = papers
    assert p.paper_id == "A1" and p.main_pdf == "pdfs/final.pdf"
    assert set(_files(p)) == {"pdfs/final.pdf", "data/a1.csv", "data/a2.csv"}
    msgs = " ".join(p.warnings)
    assert "../secret.csv" in msgs and "/etc/passwd" in msgs and "missing.py" in msgs
    assert not (work / "A1" / "secret.csv").exists()


def test_invalid_papers_yaml_warns_and_falls_back_to_auto_detection(tmp_path):
    inp = tmp_path / "in"
    (inp / "P01").mkdir(parents=True)
    (inp / "P01" / "paper.pdf").write_bytes(b"x")
    (inp / "papers.yaml").write_text("papers: [this is: not a mapping", encoding="utf-8")
    papers, warnings = intake(inp, CFG, work_dir=tmp_path / "w")
    assert [p.paper_id for p in papers] == ["P01"]
    assert any("papers.yaml" in w for w in warnings)


def test_folder_with_archive_is_staged_and_extracted_contents_are_listed(tmp_path):
    inp, work = tmp_path / "in", tmp_path / "work"
    (inp / "P01").mkdir(parents=True)
    (inp / "P01" / "paper.pdf").write_bytes(b"x")
    with zipfile.ZipFile(inp / "P01" / "supp.zip", "w") as z:
        z.writestr("tables/r.csv", "a\n1\n")
        z.writestr("inner.zip", b"PK nested")
    papers, _ = intake(inp, CFG, work_dir=work)
    (p,) = papers
    files = _files(p)
    assert files["supp.zip"] == "archive"
    assert files["supp/tables/r.csv"] == "data"
    assert Path(p.root) == (work / "P01").resolve()
    assert any("nested archive" in w for w in p.warnings)
    assert not (inp / "P01" / "supp").exists(), "inputs are never modified"


def test_hostile_archive_is_rejected_with_a_warning_and_the_paper_survives(tmp_path):
    inp, work = tmp_path / "in", tmp_path / "work"
    (inp / "P01").mkdir(parents=True)
    (inp / "P01" / "paper.pdf").write_bytes(b"x")
    with zipfile.ZipFile(inp / "P01" / "bad.zip", "w") as z:
        z.writestr("../evil.txt", "x")
    papers, _ = intake(inp, CFG, work_dir=work)
    (p,) = papers
    assert p.main_pdf == "paper.pdf"
    assert any("bad.zip" in w and "escapes" in w for w in p.warnings)
    assert not (tmp_path / "work" / "evil.txt").exists()


def test_plain_folder_stays_in_place_without_a_work_dir(tmp_path):
    (tmp_path / "P01").mkdir()
    (tmp_path / "P01" / "paper.pdf").write_bytes(b"x")
    papers, _ = intake(tmp_path, CFG)
    assert Path(papers[0].root) == (tmp_path / "P01").resolve()


def test_duplicate_paper_id_between_folder_and_loose_pdf_is_reported(tmp_path):
    inp = tmp_path / "in"
    (inp / "P01").mkdir(parents=True)
    (inp / "P01" / "paper.pdf").write_bytes(b"x")
    (inp / "P01.pdf").write_bytes(b"x")
    papers, warnings = intake(inp, CFG, work_dir=tmp_path / "w")
    assert [p.paper_id for p in papers] == ["P01"]
    assert any("duplicate" in w.lower() for w in warnings)


def test_papers_yaml_names_the_pdfs_it_leaves_out_but_not_data_folders_it_claims(tmp_path):
    inp = tmp_path / "in"
    (inp / "P01").mkdir(parents=True)
    (inp / "P01" / "paper.pdf").write_bytes(b"x")
    (inp / "P02").mkdir()
    (inp / "P02" / "paper.pdf").write_bytes(b"x")
    (inp / "notes").mkdir()
    (inp / "notes" / "a.txt").write_bytes(b"x")
    (inp / "papers.yaml").write_text("papers:\n  P01:\n    main_pdf: P01/paper.pdf\n", encoding="utf-8")
    papers, warnings = intake(inp, CFG, work_dir=tmp_path / "w")
    assert [p.paper_id for p in papers] == ["P01"]
    joined = " ".join(warnings)
    assert "'P02'" in joined and "not listed in papers.yaml" in joined
    assert "notes" not in joined and "'P01'" not in joined
