import time
from pathlib import Path

import pytest

from sei.config import load_config
from sei.ingest.worker import WorkerError, parse_pdf_isolated, run_isolated
from tests import helpers_worker as h

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "papers" / "P01" / "paper.pdf"


def test_returns_the_childs_result():
    assert run_isolated(h.echo, ("abc",), timeout=30) == "ABC"


def test_exception_in_child_becomes_worker_error_with_message():
    with pytest.raises(WorkerError, match="ValueError: bad pdf"):
        run_isolated(h.raiser, (), timeout=30)


def test_hung_child_is_killed_at_the_timeout():
    t0 = time.monotonic()
    with pytest.raises(WorkerError, match="timed out"):
        run_isolated(h.sleeper, (60,), timeout=2)
    assert time.monotonic() - t0 < 20


def test_hard_crash_of_child_is_reported_not_propagated():
    with pytest.raises(WorkerError, match="exit code 3"):
        run_isolated(h.crasher, (), timeout=30)


def test_isolated_parse_matches_in_process_parse():
    from sei.ingest.pdf import parse_pdf

    cfg = load_config()
    iso = parse_pdf_isolated(FIXTURE, "P01", "paper.pdf", cfg, is_main=True)
    direct = parse_pdf(FIXTURE, "P01", "paper.pdf", cfg, is_main=True)
    assert [u.unit_id for u in iso.units] == [u.unit_id for u in direct.units]
    assert iso.page_count == direct.page_count == 2


def test_garbage_bytes_fail_that_file_only(tmp_path):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"this is definitely not a pdf" * 10)
    with pytest.raises(WorkerError):
        parse_pdf_isolated(bad, "P01", "bad.pdf", load_config(), is_main=True)
