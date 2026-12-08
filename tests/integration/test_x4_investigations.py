"""X4 acceptance (product spec 4.3, 9.2, 9.6): investigations are set up file by file, every file is classified and
probed, a started investigation runs the real pipeline with the instruction, events carry resumable sequence numbers,
and an interrupted investigation is reported as such after a restart and can be resumed."""

import io
import json
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from eval.inject import build_fixture_set
from sei.api.app import create_app
from sei.api.manager import write_status


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("x4")
    fx = tmp / "fx"
    build_fixture_set(fx, seeds=(7,), include_llm_only=False)
    runs = tmp / "runs"
    return tmp, fx, runs, TestClient(create_app(runs, input_roots=[tmp]))


def pdf_of(fx, pid):
    return next((fx / "papers" / pid).glob("*.pdf"))


def upload(client, inv, name, data, **form):
    return client.post(f"/api/investigations/{inv}/files", files=[("files", (name, data))], data=form)


def wait_done(client, inv, timeout=120):
    end = time.time() + timeout
    while time.time() < end:
        st = client.get(f"/api/investigations/{inv}").json()
        if st["status"] in ("done", "failed", "interrupted"):
            return st
        time.sleep(0.4)
    raise AssertionError("investigation did not finish")


def test_files_are_classified_probed_and_listed_with_reasons(env):
    _, fx, _, c = env
    inv = c.post("/api/investigations", json={}).json()["investigation_id"]
    a = upload(c, inv, "P1.pdf", pdf_of(fx, "I01-1").read_bytes()).json()[0]
    assert (a["paper_id"], a["role"], a["kind"], a["status"]) == ("P1", "paper", "paper_pdf", "accepted") and "page" in a["detail"]
    csv = upload(c, inv, "results.csv", b"a,b,c\n1,2,3\n").json()[0]
    assert (csv["paper_id"], csv["kind"], csv["status"]) == ("P1", "data", "accepted") and csv["detail"] == "3 column(s)"
    code = upload(c, inv, "analysis.py", b"print(1)\nprint(2)\n").json()[0]
    assert code["kind"] == "code" and code["detail"] == "2 line(s)"
    assert upload(c, inv, "tool.exe", b"MZ").json()[0]["status"] == "unsupported"
    bad = upload(c, inv, "broken.pdf", b"%PDF-1.4 nope", paper_id="P2").json()[0]
    assert bad["status"] == "unreadable" and "could not be read" in bad["detail"]
    st = c.get(f"/api/investigations/{inv}").json()
    assert st["status"] == "draft" and {p["paper_id"] for p in st["papers"]} == {"P1", "P2"}
    assert [f["status"] for f in st["papers"][0]["files"]] == ["accepted", "accepted", "accepted"]
    ev = [json.loads(x) for x in (env[2] / inv / "events.jsonl").read_text().splitlines()]
    assert [e["type"] for e in ev] == ["investigation.created"] + ["document.uploaded"] * 5
    assert [e["seq"] for e in ev] == list(range(1, 7))


def test_a_supplement_with_several_papers_present_must_be_assigned_before_the_review_starts(env):
    _, fx, _, c = env
    inv = c.post("/api/investigations", json={}).json()["investigation_id"]
    upload(c, inv, "A.pdf", pdf_of(fx, "I01-1").read_bytes())
    upload(c, inv, "B.pdf", pdf_of(fx, "I02-1").read_bytes())
    f = upload(c, inv, "data.csv", b"x,y\n1,2\n").json()[0]
    assert f["status"] == "unassigned" and f["paper_id"] is None
    r = c.post(f"/api/investigations/{inv}/start", json={"no_llm": True, "no_code": True})
    assert r.status_code == 409 and "not assigned" in r.json()["detail"]
    ok = c.patch(f"/api/investigations/{inv}/files/{f['file_id']}", json={"paper_id": "B"}).json()
    assert ok["paper_id"] == "B" and ok["status"] == "accepted"
    assert (env[2] / inv / "input" / "B" / "data.csv").is_file()


def test_start_runs_the_real_pipeline_with_the_instruction_and_locks_the_files(env):
    _, fx, _, c = env
    inv = c.post("/api/investigations", json={}).json()["investigation_id"]
    assert c.post(f"/api/investigations/{inv}/start", json={}).status_code == 409  # no paper yet
    upload(c, inv, "P1.pdf", pdf_of(fx, "I02-1").read_bytes())
    s = c.post(f"/api/investigations/{inv}/start", json={"instruction": "Quick look, skip the statistical checks",
                                                          "instruction_source": "voice", "no_llm": True, "no_code": True})
    assert s.status_code == 200
    st = wait_done(c, inv)
    assert st["status"] == "done" and st["instruction"].startswith("Quick look") and st["instruction_source"] == "voice"
    assert st["intent"]["skip"] == ["statistical"] and st["intent"]["depth"] == "quick"
    tasks = {t["key"]: t for t in st["papers"][0]["tasks"]}
    assert tasks["stat"]["status"] == "not_applicable" and st["papers"][0]["plan"]["intent"]["depth"] == "quick"
    ev = [json.loads(x) for x in (env[2] / inv / "events.jsonl").read_text().splitlines()]
    types = [e["type"] for e in ev]
    assert types.count("investigation.created") == 1 and types.index("investigation.started") > types.index("document.uploaded")
    assert types[-1] == "investigation.completed" and [e["seq"] for e in ev] == list(range(1, len(ev) + 1))
    assert st["last_seq"] == len(ev)
    assert upload(c, inv, "late.csv", b"a\n1\n").status_code == 409
    assert c.post(f"/api/investigations/{inv}/start", json={}).status_code == 409
    assert c.get(f"/api/runs/{inv}/papers/P1/dossier").json()["paper_info"]["instruction_source"] == "voice"


def test_archives_of_papers_are_unpacked_and_a_hostile_archive_is_refused_with_a_reason(env):
    _, fx, _, c = env
    inv = c.post("/api/investigations", json={}).json()["investigation_id"]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.write(pdf_of(fx, "I01-1"), "P1/paper.pdf")
        z.write(pdf_of(fx, "I02-1"), "P2/paper.pdf")
        z.writestr("P2/data.csv", "a,b\n1,2\n")
    f = upload(c, inv, "papers.zip", buf.getvalue()).json()[0]
    assert f["status"] == "accepted" and "2 paper(s)" in f["detail"] and "P1" in f["detail"]
    assert {p["paper_id"] for p in c.get(f"/api/investigations/{inv}").json()["papers"]} == {"P1", "P2"}
    assert (env[2] / inv / "input" / "P2" / "data.csv").is_file()
    evil = io.BytesIO()
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("../../escape.txt", "x")
    r = upload(c, inv, "evil.zip", evil.getvalue()).json()[0]
    assert r["status"] == "unreadable" and "rejected" in r["detail"]
    assert not (env[2].parent / "escape.txt").exists()


def test_events_stream_resumes_after_a_sequence_number(env):
    _, fx, runs, c = env
    inv = c.post("/api/investigations", json={}).json()["investigation_id"]
    upload(c, inv, "P1.pdf", pdf_of(fx, "I02-1").read_bytes())
    c.post(f"/api/investigations/{inv}/start", json={"no_llm": True, "no_code": True})
    wait_done(c, inv)

    def seqs(**kw):
        with c.stream("GET", f"/api/runs/{inv}/events", **kw) as r:
            body = "".join(r.iter_text())
        return [int(line[4:]) for line in body.splitlines() if line.startswith("id: ")], body

    all_ids, body = seqs()
    assert all_ids == list(range(1, len(all_ids) + 1)) and "event: end" in body
    after, _ = seqs(params={"after": 5})
    assert after == all_ids[5:]
    header, _ = seqs(headers={"Last-Event-ID": "7"})
    assert header == all_ids[7:]


def test_a_restart_marks_unfinished_investigations_interrupted_and_resume_finishes_them(env, tmp_path):
    _, fx, _, _ = env
    runs = tmp_path / "runs"
    c1 = TestClient(create_app(runs, input_roots=[tmp_path]))
    inv = c1.post("/api/investigations", json={}).json()["investigation_id"]
    upload(c1, inv, "P1.pdf", pdf_of(fx, "I02-1").read_bytes())
    c1.post(f"/api/investigations/{inv}/start", json={"no_llm": True, "no_code": True})
    wait_done(c1, inv)
    d = runs / inv
    write_status(d, "running")  # the process died mid-run
    c2 = TestClient(create_app(runs, input_roots=[tmp_path]))  # a new process starts up
    st = c2.get(f"/api/investigations/{inv}").json()
    assert st["status"] == "interrupted"
    ev = [json.loads(x) for x in (d / "events.jsonl").read_text().splitlines()]
    assert ev[-1]["type"] == "investigation.interrupted" and "restarted" in ev[-1]["reason"]
    assert c2.post(f"/api/runs/{inv}/resume").status_code == 200
    assert wait_done(c2, inv)["status"] == "done"
    assert c2.post(f"/api/runs/{inv}/resume").status_code == 409  # finished runs cannot be resumed
    assert c2.post("/api/runs/nope/resume").status_code == 404


def test_a_run_made_by_the_cli_is_an_investigation_too(env, tmp_path):
    from sei.pipeline import runner
    _, fx, _, _ = env
    runs = tmp_path / "runs"
    runner.run_pipeline(fx / "papers", runs, {"papers": ["I02-1"], "no_llm": True, "no_code": True, "isolated_ingest": False}, run_id="cli")
    c = TestClient(create_app(runs, input_roots=[tmp_path]))
    st = c.get("/api/investigations/cli").json()
    assert st["status"] == "done" and st["papers"][0]["paper_id"] == "I02-1" and st["last_seq"] > 5
    assert {t["key"] for t in st["papers"][0]["tasks"]} >= {"stat", "guardian"}
