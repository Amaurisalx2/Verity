"""X11 (product spec 9.7, 17.3): refusing an unprotected public bind, run provenance, and replay of stored events."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from eval.inject import build_fixture_set
from sei.api.app import create_app
from sei.cli import bind_problem
from sei.pipeline import runner


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("x11")
    fx = tmp / "fx"
    build_fixture_set(fx, seeds=(7,), include_llm_only=False)
    out = tmp / "runs"
    runner.run_pipeline(fx / "papers", out, {"papers": ["I02-1"], "no_llm": True, "no_code": True, "isolated_ingest": False}, run_id="live")
    runner.run_pipeline(fx / "papers", out, {"papers": ["I02-1"], "no_llm": True, "no_code": True, "isolated_ingest": False,
                                             "provenance": "scripted"}, run_id="demo")
    runner.run_pipeline(fx / "papers", out, {"papers": ["I02-1"], "no_llm": True, "no_code": True, "isolated_ingest": False}, run_id="cached")
    (out / "cached" / "llm_usage.json").write_text(json.dumps({"calls": 3, "cache_hits": 2, "tokens_used": 0, "by_model": {}}))
    return out


def test_a_public_bind_needs_a_token_or_an_explicit_override():
    assert bind_problem("127.0.0.1", None, False) is None and bind_problem("localhost", None, False) is None
    assert "VERITY_TOKEN" in bind_problem("0.0.0.0", None, False)
    assert bind_problem("0.0.0.0", "t", False) is None and bind_problem("0.0.0.0", None, True) is None
    assert bind_problem("192.168.1.5", "", False) is not None


def test_runs_say_whether_their_model_answers_were_live_cached_or_scripted(runs):
    c = TestClient(create_app(runs))
    by_id = {r["run_id"]: r["provenance"] for r in c.get("/api/runs").json()}
    assert by_id == {"live": "live", "demo": "scripted", "cached": "cached"}
    assert c.get("/api/runs/demo").json()["run"]["provenance"] == "scripted"


def stream(c, url, **kw):
    with c.stream("GET", url, **kw) as r:
        body = "".join(r.iter_text())
    return [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ") and line != "data: {}"], body


def test_replay_streams_the_stored_events_in_order_and_announces_that_it_is_precomputed(runs):
    c = TestClient(create_app(runs))
    stored = [json.loads(x) for x in (runs / "live" / "events.jsonl").read_text().splitlines()]
    events, body = stream(c, "/api/runs/live/events", params={"replay": "true", "speed": 1000})
    assert events[0] == {"seq": 0, "type": "replay.started", "precomputed": True, "events": len(stored)}
    assert [e["seq"] for e in events[1:]] == [e["seq"] for e in stored] and "event: end" in body
    after, _ = stream(c, "/api/runs/live/events", params={"replay": "true", "speed": 1000, "after": 5})
    assert [e["seq"] for e in after[1:]] == [e["seq"] for e in stored if e["seq"] > 5]


def test_replay_keeps_the_original_pace_divided_by_speed(runs, tmp_path):
    d = tmp_path / "runs" / "paced"
    d.mkdir(parents=True)
    (d / "manifest.json").write_text("{}")
    (d / "events.jsonl").write_text("\n".join(json.dumps(e) for e in (
        {"seq": 1, "type": "a", "ts": 100.0}, {"seq": 2, "type": "b", "ts": 100.4}, {"seq": 3, "type": "c", "ts": 130.0})) + "\n")
    c = TestClient(create_app(tmp_path / "runs"))
    t = time.time()
    events, _ = stream(c, "/api/runs/paced/events", params={"replay": "true", "speed": 1})
    took = time.time() - t
    assert [e["type"] for e in events] == ["replay.started", "a", "b", "c"]
    assert 0.4 + 2.0 - 0.3 <= took < 6  # 0.4 s, then the 29.6 s gap capped at 2 s
