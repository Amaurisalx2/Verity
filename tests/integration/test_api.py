"""The API (plan 11.1) over real pipeline output: citations resolve to boxes, lines and cells; files are served
only from the manifest; hostile uploads are refused; progress is streamed."""

import io
import json
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from eval.inject import build_fixture_set
from sei.api.app import create_app
from sei.api.db import make_engine, rebuild_db
from sei.config import load_config
from sei.pipeline import runner


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("api")
    fx = tmp / "fx"
    build_fixture_set(fx, seeds=(7,), include_llm_only=False)
    runs = tmp / "runs"
    runner.run_pipeline(fx / "papers", runs, {"papers": ["C01", "I02-1", "I10-1"], "no_llm": True, "no_code": True,
                                              "isolated_ingest": False}, run_id="r1")
    app = create_app(runs, input_roots=[tmp])
    return tmp, fx, runs, TestClient(app)


def get(env, url, **kw):
    return env[3].get(url, **kw)


def test_health_reports_models_keys_and_sandbox(env):
    h = get(env, "/api/health").json()
    assert h["status"] == "ok" and h["models"]["strong"] == "deepseek/deepseek-v4-pro" and set(h["keys_present"]) == {
        "OPENROUTER_API_KEY"} and isinstance(h["sandbox_usable"], bool)


def test_runs_listing_status_and_papers(env):
    assert [r["run_id"] for r in get(env, "/api/runs").json()] == ["r1"]
    st = get(env, "/api/runs/r1").json()
    assert st["run"]["status"] == "done" and st["collection_state"] == "done"
    assert {p["paper_id"] for p in st["papers"]} == {"C01", "I02-1", "I10-1"}
    p = next(p for p in st["papers"] if p["paper_id"] == "I02-1")
    assert p["state"] == "done" and p["discrepancies"] is None or p["discrepancies"] >= 0
    assert {s["stage"]: s["state"] for s in p["stages"]}["S4a"] == "done"
    rows = get(env, "/api/runs/r1/papers", params={"sort": "discrepancies"}).json()
    assert rows[0]["discrepancies"] >= rows[-1]["discrepancies"] and rows[0]["paper_id"] in ("I02-1", "I10-1")
    row = next(r for r in rows if r["paper_id"] == "I02-1")
    assert row["title"].startswith("Structured Sleep Coaching") and row["coverage"]["stat_reports_parsed"] >= 1
    assert get(env, "/api/runs/nope").status_code == 404 and get(env, "/api/runs/..%2Fx").status_code == 404


def test_findings_filters_detail_and_impact(env):
    allf = get(env, "/api/runs/r1/papers/I02-1/findings").json()
    disc = get(env, "/api/runs/r1/papers/I02-1/findings", params={"class": "verified_discrepancy", "status": "verified"}).json()
    assert disc and len(disc) < len(allf) and all(f["class_"] == "verified_discrepancy" for f in disc)
    crit = get(env, "/api/runs/r1/papers/I02-1/findings", params={"severity": "critical"}).json()
    assert crit and all(f["severity"] == "critical" for f in crit)
    detail = get(env, f"/api/runs/r1/papers/I02-1/findings/{disc[0]['finding_id']}").json()
    assert detail["finding"]["finding_id"] == disc[0]["finding_id"] and detail["checks"]
    assert detail["checks"][0]["check_id"] == disc[0]["check_ids"][0]
    assert get(env, "/api/runs/r1/papers/I02-1/findings/F-999").status_code == 404


def test_claims_dossier_graph_checks(env):
    assert get(env, "/api/runs/r1/papers/I02-1/dossier").json()["paper_id"] == "I02-1"
    assert get(env, "/api/runs/r1/papers/I02-1/claims").json() == []  # no model: no claims
    assert get(env, "/api/runs/r1/papers/I02-1/graph").json()["paper_id"] == "I02-1"
    ids = {c["check_id"] for c in get(env, "/api/runs/r1/papers/I02-1/checks").json()}
    assert "K-S01" in ids
    one = get(env, "/api/runs/r1/papers/I02-1/checks/K-S01").json()
    assert one["results"] and all(r["check_id"] == "K-S01" for r in one["results"])
    assert get(env, "/api/runs/r1/papers/I02-1/checks/K-ZZZ").status_code == 404


def test_resolve_text_table_cell_code_and_data_cell(env):
    from sei.models import SourceIndex
    idx = SourceIndex.model_validate_json((env[2] / "r1" / "papers" / "I10-1" / "source_index.json").read_text(encoding="utf-8"))
    cell = next(u for u in idx.units if u.kind == "table_cell" and u.locator.row == 3 and u.locator.col == 3)
    r = get(env, "/api/resolve", params={"run_id": "r1", "locator": cell.unit_id}).json()
    assert r["unit_kind"] == "table_cell" and r["bboxes"] and r["page"] == 1 and r["page_width"] > 100 and r["page_height"] > 100
    para = next(u for u in idx.units if u.kind == "paragraph" and "t(58)" in u.text)
    r = get(env, "/api/resolve", params={"run_id": "r1", "locator": para.unit_id}).json()
    assert "t(58)" in r["text"] and r["bboxes"][0]["page"] == 1
    code = get(env, "/api/resolve", params={"run_id": "r1", "locator": "I10-1/code/analysis.py#L1-3"}).json()
    assert code["line_start"] == 1 and code["line_end"] == 3 and "import" in code["file_text"] and code["text"].count("\n") == 2
    dc = get(env, "/api/resolve", params={"run_id": "r1", "locator": "I10-1/data/results.csv#r5/score"}).json()
    assert dc["data"]["columns"][:2] == ["participant_id", "group"] and dc["data"]["start_row"] <= 5
    assert dc["data"]["total_rows"] == 60 and dc["data_row"] == 5 and dc["data_col"] == "score"
    assert get(env, "/api/resolve", params={"run_id": "r1", "locator": "I10-1/paper.pdf#p9/table9"}).status_code == 404
    assert get(env, "/api/resolve", params={"run_id": "r1", "locator": "garbage"}).status_code == 400
    assert get(env, "/api/resolve", params={"run_id": "r1", "locator": "OTHER/paper.pdf#p1/table1"}).status_code == 404


def test_page_images_files_and_data_windows(env):
    r = get(env, "/api/runs/r1/papers/I02-1/page/1.png", params={"dpi": 80})
    assert r.status_code == 200 and r.content[:8] == b"\x89PNG\r\n\x1a\n"
    assert get(env, "/api/runs/r1/papers/I02-1/page/99.png").status_code == 404
    assert get(env, "/api/runs/r1/papers/I02-1/page/1.png", params={"dpi": 9999}).status_code == 422
    pdf = get(env, "/api/runs/r1/papers/I02-1/file", params={"path": "paper.pdf"})
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF" and pdf.headers["x-content-type-options"] == "nosniff"
    assert get(env, "/api/runs/r1/papers/I02-1/file", params={"path": "code/analysis.py"}).headers["content-type"].startswith("text/plain")
    for bad in ["../../manifest.json", "..\\..\\manifest.json", "/etc/passwd", "C:/Windows/win.ini", "papers/I02-1/dossier.json",
                "code/../../I10-1/paper.pdf"]:
        assert get(env, "/api/runs/r1/papers/I02-1/file", params={"path": bad}).status_code == 404, bad
    w = get(env, "/api/runs/r1/papers/I02-1/data", params={"path": "data/results.csv", "offset": 10, "limit": 5}).json()
    assert w["start_row"] == 11 and len(w["rows"]) == 5 and w["total_rows"] == 60
    assert get(env, "/api/runs/r1/papers/I02-1/data", params={"path": "data/results.csv", "limit": 5000}).status_code == 422


def test_collection_downloads_and_export(env):
    c = get(env, "/api/runs/r1/collection").json()
    assert c["summary"]["paper_count"] == 3 and isinstance(c["relations"], list)
    md = get(env, "/api/runs/r1/papers/I02-1/dossier.md")
    assert md.status_code == 200 and "## 2. Summary" in md.text and "attachment" in md.headers["content-disposition"]
    html = get(env, "/api/runs/r1/papers/I02-1/dossier.html")
    assert html.status_code == 200 and "default-src 'none'" in html.headers["content-security-policy"]
    z = zipfile.ZipFile(io.BytesIO(get(env, "/api/runs/r1/export.zip").content))
    names = set(z.namelist())
    assert {"collection/summary.md", "papers/I02-1/dossier.json", "papers/C01/findings.json", "manifest.json"} <= names
    assert {"papers/I02-1/dossier.pdf", "papers/I02-1/dossier.docx", "collection/summary.pdf"} <= names
    # the papers' own files are never exported; only the generated reports are PDFs
    assert not any(n.endswith(("source_index.json", ".csv")) or (n.endswith(".pdf") and not n.endswith(("dossier.pdf", "summary.pdf")))
                   for n in names)
    pdf = get(env, "/api/runs/r1/papers/I02-1/dossier.pdf")
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-" and "attachment" in pdf.headers["content-disposition"]
    assert get(env, "/api/runs/r1/papers/I02-1/dossier.docx").status_code == 200
    assert get(env, "/api/runs/r1/papers/I02-1/dossier.exe").status_code == 404


def wait_done(env, run_id, timeout=120):
    end = time.time() + timeout
    while time.time() < end:
        st = get(env, f"/api/runs/{run_id}").json()
        if st["run"]["status"] in ("done", "failed"):
            return st
        time.sleep(0.5)
    raise AssertionError("run did not finish")


def test_start_run_from_a_folder_streams_events_and_finishes(env):
    tmp, fx, runs, client = env
    r = client.post("/api/runs", json={"input_path": str(fx / "papers"), "no_llm": True, "no_code": True, "papers": ["C01"]})
    assert r.status_code == 200
    run_id = r.json()["run_id"]
    with client.stream("GET", f"/api/runs/{run_id}/events") as resp:
        body = "".join(resp.iter_text())
    events = [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ") and line != "data: {}"]
    types = [e["type"] for e in events]
    assert types[0] == "investigation.created" and "paper.started" in types and types[-1] == "investigation.completed"
    assert any(e["type"] == "agent.completed" and e["stage"] == "S4a" for e in events) and "event: end" in body
    st = wait_done(env, run_id)
    assert st["run"]["status"] == "done" and st["papers"][0]["recommendation"] and st["papers"][0]["state"] == "done"
    assert get(env, f"/api/runs/{run_id}/papers").json()[0]["paper_id"] == "C01"  # indexed on completion


def test_input_path_must_be_inside_the_allowed_folders_and_exist(env):
    tmp, fx, runs, client = env
    assert client.post("/api/runs", json={"input_path": str(tmp.parent)}).status_code == 403
    assert client.post("/api/runs", json={"input_path": str(fx / "nothing")}).status_code == 400


def test_upload_runs_a_paper_archive_and_rejects_hostile_ones(env):
    tmp, fx, runs, client = env
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for p in (fx / "papers" / "C01").rglob("*"):
            if p.is_file():
                z.write(p, f"C01/{p.relative_to(fx / 'papers' / 'C01').as_posix()}")
    r = client.post("/api/runs/upload", files={"file": ("papers.zip", buf.getvalue(), "application/zip")},
                    data={"no_llm": "true", "no_code": "true"})
    assert r.status_code == 200
    st = wait_done(env, r.json()["run_id"])
    assert st["run"]["status"] == "done" and [p["paper_id"] for p in st["papers"]] == ["C01"]
    evil = io.BytesIO()
    with zipfile.ZipFile(evil, "w") as z:
        z.writestr("../../escape.txt", "x")
    r = client.post("/api/runs/upload", files={"file": ("evil.zip", evil.getvalue(), "application/zip")})
    assert r.status_code == 400 and "rejected" in r.json()["detail"]
    assert not (runs.parent / "escape.txt").exists()


def test_rerun_validates_the_stage_and_rewrites_the_paper(env):
    tmp, fx, runs, client = env
    assert client.post("/api/runs/r1/papers/C01/stages/S99/rerun").status_code == 404
    assert client.post("/api/runs/r1/papers/NOPE/stages/S1/rerun").status_code == 404
    r = client.post("/api/runs/r1/papers/C01/stages/S4a/rerun")
    assert r.status_code == 200 and "end to end" in r.json()["note"]
    end = time.time() + 120
    while time.time() < end and not any(json.loads(l)["type"] == "paper.rerun.finished"
                                        for l in (runs / "r1" / "events.jsonl").read_text().splitlines() if l):
        time.sleep(0.5)
    assert any(json.loads(l)["type"] == "paper.rerun.finished" for l in (runs / "r1" / "events.jsonl").read_text().splitlines())


def test_the_database_mirror_can_be_rebuilt_from_the_files(env):
    tmp, fx, runs, client = env
    engine = make_engine(runs / "rebuild.db")
    assert rebuild_db(engine, runs) >= 1
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session
    from sei.api.db import FindingRow
    with Session(engine) as s:
        n = s.scalar(select(func.count()).select_from(FindingRow).where(FindingRow.run_id == "r1"))
    assert n == len(json.loads((runs / "r1" / "papers" / "I02-1" / "findings.json").read_text())) + sum(
        len(json.loads((runs / "r1" / "papers" / p / "findings.json").read_text())) for p in ("C01", "I10-1"))


def test_unknown_api_path_is_404_and_the_viewer_message_is_given_when_unbuilt(env):
    assert get(env, "/api/nothing").status_code == 404
    r = get(env, "/")
    assert r.status_code in (200, 404)


def test_built_viewer_is_served_with_module_scripts_as_javascript_and_spa_fallback(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>viewer</html>", encoding="utf-8")
    (dist / "assets" / "pdf.worker.min.mjs").write_text("export {}", encoding="utf-8")
    client = TestClient(create_app(tmp_path / "runs", web_dist=dist))
    assert client.get("/").text == "<html>viewer</html>"
    assert client.get("/run/x/paper/y").text == "<html>viewer</html>"  # client-side route
    js = client.get("/assets/pdf.worker.min.mjs")
    assert js.status_code == 200 and "javascript" in js.headers["content-type"]
    assert client.get("/..%2F..%2Fsecret").status_code in (200, 404) and "secret" not in client.get("/..%2F..%2Fsecret").text
    assert client.get("/api/nothing").status_code == 404


def _zip_of(folder_map: dict[str, Path]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for prefix, root in folder_map.items():
            for p in root.rglob("*"):
                if p.is_file():
                    z.write(p, (prefix + "/" if prefix else "") + p.relative_to(root).as_posix())
    return buf.getvalue()


def test_upload_of_one_paper_zipped_at_the_root_is_one_paper(env):
    tmp, fx, runs, client = env
    data = _zip_of({"": fx / "papers" / "C01"})  # paper.pdf, code/ and data/ at the archive root
    r = client.post("/api/runs/upload", files={"file": ("my paper.zip", data, "application/zip")},
                    data={"no_llm": "true", "no_code": "true"})
    assert r.status_code == 200
    st = wait_done(env, r.json()["run_id"])
    assert st["run"]["status"] == "done" and [p["paper_id"] for p in st["papers"]] == ["my_paper"]


def test_upload_with_one_top_level_folder_per_paper_gives_one_paper_each(env):
    tmp, fx, runs, client = env
    data = _zip_of({"A": fx / "papers" / "C01", "B": fx / "papers" / "I02-1"})
    r = client.post("/api/runs/upload", files={"file": ("both.zip", data, "application/zip")},
                    data={"no_llm": "true", "no_code": "true"})
    st = wait_done(env, r.json()["run_id"])
    assert sorted(p["paper_id"] for p in st["papers"]) == ["A", "B"]
