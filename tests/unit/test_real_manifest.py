import hashlib
import re

from eval.real.download import load_manifest, verify_entry


def test_manifest_has_six_unique_real_papers_with_hashes_and_licenses():
    papers = load_manifest()
    assert len(papers) == 6
    assert len({p["paper_id"] for p in papers}) == 6
    for p in papers:
        assert p["doi"] and p["url"] and p["license"]
        assert p["layout"] in ("two_column", "single_column")
        assert re.fullmatch(r"[0-9a-f]{64}", p["sha256"])
        assert p["pending_human_confirmation"] is True


def test_manifest_has_at_least_three_two_column_papers():
    assert sum(1 for p in load_manifest() if p["layout"] == "two_column") >= 3


def test_verify_entry_accepts_the_manifest_hash_and_rejects_a_mismatch(tmp_path):
    data = b"%PDF-1.4 fake"
    entry = {"paper_id": "x", "sha256": hashlib.sha256(data).hexdigest()}
    (tmp_path / "x.pdf").write_bytes(data)
    assert verify_entry(entry, tmp_path) is None
    entry["sha256"] = "0" * 64
    problem = verify_entry(entry, tmp_path)
    assert problem and "mismatch" in problem


def test_verify_entry_reports_a_missing_file(tmp_path):
    entry = {"paper_id": "missing", "sha256": "0" * 64}
    assert "missing" in verify_entry(entry, tmp_path)


def test_score_counts_reports_recall_and_a_pending_label(tmp_path):
    from eval.real.headings import score_counts

    assert score_counts(9, 10) == 0.9
    assert score_counts(0, 0) == 0.0
    assert score_counts(5, None) is None
