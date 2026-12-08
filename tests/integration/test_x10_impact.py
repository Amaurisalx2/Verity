"""X10 acceptance (product spec 8.3): marking a source unreliable flags exactly what depends on it, the dossier shows the
flag instead of a stale conclusion, and a re-run keeps what the user flagged."""

import json

import pytest
from fastapi.testclient import TestClient

from eval.inject import build_fixture_set
from sei.api.app import create_app
from sei.config import load_config
from sei.dossier.flags import clear_flag, read_flags, set_flag
from sei.dossier.validate import validate_dossier
from sei.ingest.index import build_index
from sei.ingest.intake import intake_paper
from sei.models import Dossier, Finding
from sei.pipeline import runner
from sei.verify.impact import depends_on
from tests.integration.test_m2_acceptance import scripted

CFG = load_config()
PID = "I01-1"


def _llm(fx):
    index = build_index(intake_paper(fx / "papers" / PID, CFG), CFG, isolated=False)
    llm = scripted(index)
    llm.on("skeptic", lambda req: {"outcome": "upheld", "reason": "r"})
    llm.on("methodology", lambda req: {"concerns": []})
    llm.on("recompute_plan", lambda req: {"targets": []})
    llm.on("code_review", lambda req: {"comparisons": []})
    return llm


@pytest.fixture()
def env(tmp_path):
    fx = tmp_path / "fx"
    build_fixture_set(fx, seeds=(7,), include_llm_only=True)
    runs = tmp_path / "runs"
    run_dir = runner.run_pipeline(fx / "papers", runs, {"papers": [PID], "no_code": True, "isolated_ingest": False}, run_id="r", llm=_llm(fx))
    return fx, runs, run_dir, run_dir / "papers" / PID


def _findings(pdir):
    return [Finding.model_validate(f) for f in json.loads((pdir / "findings.json").read_text(encoding="utf-8"))]


def test_dependency_follows_containment_not_string_similarity():
    t = "P/paper.pdf#p3/Table2"
    assert depends_on(t + "/r3c2", t) and depends_on(t, t + "/r3c2") and depends_on(t, t)
    assert not depends_on("P/paper.pdf#p3/Table20/r1c1", t) and not depends_on("P/paper.pdf#p4/Table2", t)
    assert depends_on("P/data/r.csv#rows1-5", "P/data/r.csv") and not depends_on("P/data/r.csv2#rows1-5", "P/data/r.csv")


def test_flagging_a_cited_source_marks_exactly_its_dependents_and_the_dossier_says_so(env):
    _, _, run_dir, pdir = env
    findings = _findings(pdir)
    target = next(f for f in findings if f.status == "verified" and f.class_ == "verified_discrepancy")
    source = target.citations[0].locator.canonical
    dependents = {f.finding_id for f in findings if f.status != "dropped" and any(
        depends_on(c.locator.canonical, source) for c in f.citations)}
    flag = set_flag(pdir, source, "the table was parsed incorrectly")
    assert set(flag.findings) == dependents and target.finding_id in dependents
    after = _findings(pdir)
    assert {f.finding_id for f in after if f.review_flag} == dependents
    d = Dossier.model_validate_json((pdir / "dossier.json").read_text(encoding="utf-8"))
    assert d.review_flags[0].source == source and set(d.review_flags[0].claims) == {v.claim_id for v in d.claim_verdicts if v.needs_review}
    assert flag.claims and all(v.needs_review for v in d.claim_verdicts if v.claim_id in flag.claims)
    md = (pdir / "dossier.md").read_text(encoding="utf-8")
    assert "NEEDS REVIEW" in md and "This recommendation was not recomputed" in md and "the table was parsed incorrectly" in md
    assert validate_dossier(d, after, set()) == []
    assert d.recommendation.label  # flagging marks; it never rewrites a verdict


def test_clearing_a_flag_restores_the_dossier_and_an_unknown_flag_is_reported(env):
    _, _, _, pdir = env
    src = next(f for f in _findings(pdir) if f.status == "verified").citations[0].locator.canonical
    before = (pdir / "dossier.md").read_text(encoding="utf-8")
    set_flag(pdir, src, "r")
    assert clear_flag(pdir, src) is True and clear_flag(pdir, src) is False and read_flags(pdir) == []
    assert (pdir / "dossier.md").read_text(encoding="utf-8") == before


def test_a_rerun_keeps_the_flag_and_recomputes_what_depends_on_it(env):
    fx, _, run_dir, pdir = env
    src = next(f for f in _findings(pdir) if f.status == "verified" and f.class_ == "verified_discrepancy").citations[0].locator.canonical
    set_flag(pdir, src, "unreliable table")
    runner.rerun_paper(run_dir, PID, CFG, _llm(fx))
    assert read_flags(pdir)[0].source == src and read_flags(pdir)[0].findings
    assert any(f.review_flag for f in _findings(pdir)) and "NEEDS REVIEW" in (pdir / "dossier.md").read_text(encoding="utf-8")


def test_the_api_previews_flags_and_unflags(env):
    _, runs, run_dir, pdir = env
    c = TestClient(create_app(runs))
    src = next(f for f in _findings(pdir) if f.status == "verified" and f.class_ == "verified_discrepancy").citations[0].locator.canonical
    imp = c.get(f"/api/runs/r/papers/{PID}/impact", params={"source": src}).json()
    assert imp["findings"] and imp["source"] == src
    assert c.get(f"/api/runs/r/papers/{PID}/flags").json() == []
    r = c.post(f"/api/runs/r/papers/{PID}/flags", json={"source": src, "reason": "misparsed"})
    assert r.status_code == 200 and r.json()["findings"] == imp["findings"]
    assert c.get(f"/api/runs/r/papers/{PID}/dossier").json()["review_flags"][0]["reason"] == "misparsed"
    assert any(f["review_flag"] == "misparsed" for f in c.get(f"/api/runs/r/papers/{PID}/findings").json())
    ev = [json.loads(x) for x in (run_dir / "events.jsonl").read_text().splitlines()]
    assert ev[-1]["type"] == "source.flagged" and ev[-1]["findings"] == imp["findings"]
    assert c.post(f"/api/runs/r/papers/{PID}/flags", json={"source": "OTHER/x#y", "reason": "r"}).status_code == 400
    assert c.post(f"/api/runs/r/papers/{PID}/flags", json={"source": src, "reason": " "}).status_code == 400
    assert c.delete(f"/api/runs/r/papers/{PID}/flags", params={"source": src}).status_code == 204
    assert c.delete(f"/api/runs/r/papers/{PID}/flags", params={"source": src}).status_code == 404
    assert c.get(f"/api/runs/r/papers/{PID}/flags").json() == []
