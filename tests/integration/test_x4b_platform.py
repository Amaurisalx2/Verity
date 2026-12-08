"""X4 platform pieces (product spec 9.2, 9.5, 10.1): migrations, a configurable database, optional access token with
read-only sharing, and speech to text through a provider."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect

from eval.inject import build_fixture_set
from sei.api import app as app_module
from sei.api.app import create_app
from sei.api.db import Base, make_engine, rebuild_db
from sei.pipeline import runner


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("x4b")
    fx = tmp / "fx"
    build_fixture_set(fx, seeds=(7,), include_llm_only=False)
    out = tmp / "runs"
    for rid in ("r1", "r2"):
        runner.run_pipeline(fx / "papers", out, {"papers": ["I02-1"], "no_llm": True, "no_code": True, "isolated_ingest": False}, run_id=rid)
    return out


def test_a_new_database_is_migrated_and_an_old_one_is_adopted_without_losing_rows(tmp_path):
    e = make_engine(tmp_path / "new.db")
    with e.connect() as c:
        assert {"runs", "papers", "findings", "alembic_version"} <= set(inspect(c).get_table_names())
    old = tmp_path / "old.db"
    legacy = create_engine(f"sqlite:///{old.as_posix()}")
    Base.metadata.create_all(legacy)  # how databases were made before migrations
    with legacy.begin() as c:
        c.exec_driver_sql("insert into runs (run_id, created_at, status, papers, options) values ('keep', '', 'done', 0, '{}')")
    adopted = make_engine(old)
    with adopted.connect() as c:
        assert "alembic_version" in inspect(c).get_table_names()
        assert c.exec_driver_sql("select run_id from runs").scalars().all() == ["keep"]
    make_engine(old)  # idempotent


def test_rebuild_keeps_the_schema_and_recreates_rows_from_the_files(tmp_path, runs):
    e = make_engine(tmp_path / "r.db")
    assert rebuild_db(e, runs) == 2 and rebuild_db(e, runs) == 2
    with e.connect() as c:
        assert c.exec_driver_sql("select count(*) from runs").scalar() == 2 and "alembic_version" in inspect(c).get_table_names()


def test_database_url_selects_the_database(tmp_path, runs):
    url = f"sqlite:///{(tmp_path / 'chosen.db').as_posix()}"
    c = TestClient(create_app(runs, database_url=url))
    assert c.get("/api/runs/r1/papers").status_code == 200
    assert (tmp_path / "chosen.db").is_file()
    with create_engine(url).connect() as conn:
        assert conn.exec_driver_sql("select count(*) from papers").scalar() >= 1


def test_the_access_token_protects_the_api_but_not_health(runs):
    c = TestClient(create_app(runs, token="s3cret"))
    assert c.get("/api/health").json()["auth_required"] is True
    r = c.get("/api/runs")
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"
    assert c.get("/api/runs", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert c.get("/api/runs", headers={"Authorization": "Bearer s3cret"}).status_code == 200
    assert c.get("/api/runs", params={"token": "s3cret"}).status_code == 200
    assert TestClient(create_app(runs)).get("/api/health").json()["auth_required"] is False


def test_a_share_link_opens_one_run_read_only(runs):
    c = TestClient(create_app(runs, token="s3cret"))
    h = {"Authorization": "Bearer s3cret"}
    tok = c.post("/api/runs/r1/share", headers=h).json()["share_token"]
    assert c.post("/api/runs/r1/share", headers=h).json()["share_token"] == tok  # stable until revoked
    assert c.get("/api/runs/r1/papers", params={"share": tok}).status_code == 200
    assert c.get("/api/runs/r1/papers/I02-1/dossier.md", params={"share": tok}).status_code == 200
    assert c.get("/api/runs/r2/papers", params={"share": tok}).status_code == 401  # another run
    assert c.get("/api/runs", params={"share": tok}).status_code == 401  # the listing
    assert c.post("/api/runs/r1/resume", params={"share": tok}).status_code == 401  # never a write
    assert c.post("/api/runs/r1/share", params={"share": tok}).status_code == 401
    assert c.delete("/api/runs/r1/share", headers=h).status_code == 204
    assert c.get("/api/runs/r1/papers", params={"share": tok}).status_code == 401


def stt_client(monkeypatch, runs, handler, key="k-secret"):
    if key:
        monkeypatch.setenv("STT_API_KEY", key)
    else:
        monkeypatch.delenv("STT_API_KEY", raising=False)
    return TestClient(create_app(runs, stt_transport=httpx.MockTransport(handler)))


def test_transcription_returns_text_and_records_it_on_the_investigation(monkeypatch, runs, tmp_path):
    seen = {}

    def handler(req: httpx.Request):
        seen["auth"], seen["path"] = req.headers["authorization"], req.url.path
        return httpx.Response(200, json={"text": " Review this paper thoroughly. "})

    c = stt_client(monkeypatch, runs, handler)
    assert c.get("/api/health").json()["stt_configured"] is True
    inv = c.post("/api/investigations", json={}).json()["investigation_id"]
    r = c.post("/api/voice/transcribe", files={"audio": ("a.webm", b"\x1aE\xdf\xa3", "audio/webm")}, data={"investigation_id": inv})
    assert r.status_code == 200 and r.json()["text"] == "Review this paper thoroughly."
    assert seen == {"auth": "Bearer k-secret", "path": "/v1/audio/transcriptions"}
    ev = [json.loads(x) for x in (runs / inv / "events.jsonl").read_text().splitlines()]
    assert ev[-1]["type"] == "voice.transcribed" and ev[-1]["text"] == "Review this paper thoroughly."


def test_transcription_failures_are_reported_without_leaking_the_key(monkeypatch, runs):
    c = stt_client(monkeypatch, runs, lambda req: httpx.Response(500, text="boom k-secret"))
    r = c.post("/api/voice/transcribe", files={"audio": ("a.webm", b"x", "audio/webm")})
    assert r.status_code == 502 and "500" in r.json()["detail"] and "k-secret" not in r.text
    empty = stt_client(monkeypatch, runs, lambda req: httpx.Response(200, json={"text": "  "}))
    assert empty.post("/api/voice/transcribe", files={"audio": ("a.webm", b"x", "audio/webm")}).status_code == 502
    monkeypatch.setattr(app_module, "MAX_AUDIO_BYTES", 10)
    big = stt_client(monkeypatch, runs, lambda req: httpx.Response(200, json={"text": "x"}))
    assert big.post("/api/voice/transcribe", files={"audio": ("a.webm", b"x" * 11, "audio/webm")}).status_code == 413


def test_without_a_provider_transcription_says_so_and_typing_still_works(monkeypatch, runs):
    c = stt_client(monkeypatch, runs, lambda req: httpx.Response(200, json={"text": "x"}), key=None)
    r = c.post("/api/voice/transcribe", files={"audio": ("a.webm", b"x", "audio/webm")})
    assert r.status_code == 503 and "type" in r.json()["detail"] and c.get("/api/health").json()["stt_configured"] is False
