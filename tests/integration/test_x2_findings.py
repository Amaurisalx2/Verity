"""X2 acceptance (product spec 4.7, 6.2.7, 7.7): findings are announced as needing verification, then settled by the
Evidence Guardian with a recorded disposition. Offline: the model is scripted."""

import json
from collections import Counter

import pytest

from eval.inject import build_fixture_set
from sei.config import load_config
from sei.ingest.index import build_index
from sei.ingest.intake import intake_paper
from sei.models import Citation, Finding, Locator, Validation
from sei.pipeline import runner
from sei.verify.guardian import contributors_of, dispose
from tests.integration.test_m2_acceptance import scripted

CFG = load_config()
OPTS = {"isolated_ingest": False, "no_code": True}


@pytest.fixture(scope="module")
def fx(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("x2")
    root = tmp / "fx"
    build_fixture_set(root, seeds=(7,), include_llm_only=True)
    return tmp, root


def _llm(root, pid, skeptic="upheld"):
    index = build_index(intake_paper(root / "papers" / pid, CFG), CFG, isolated=False)
    llm = scripted(index)
    llm.on("skeptic", lambda req: {"outcome": skeptic, "reason": "r"})
    llm.on("methodology", lambda req: {"concerns": []})
    llm.on("recompute_plan", lambda req: {"targets": []})
    llm.on("code_review", lambda req: {"comparisons": []})
    return llm


def _run(fx, pid, name, skeptic="upheld", **opts):
    tmp, root = fx
    run_dir = runner.run_pipeline(root / "papers", tmp / name, {**OPTS, "papers": [pid], **opts}, run_id=name,
                                  llm=_llm(root, pid, skeptic))
    ev = [json.loads(x) for x in (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()]
    findings = [Finding.model_validate(f) for f in json.loads((run_dir / "papers" / pid / "findings.json").read_text(encoding="utf-8"))]
    return run_dir, ev, findings


FINDING_EVENTS = ("finding.detected", "finding.verified", "finding.revised", "finding.rejected")


def test_a_discrepancy_is_announced_before_it_is_settled_and_every_finding_gets_one_settlement(fx):
    _, ev, findings = _run(fx, "I01-1", "a")
    detected = {e["ref"]: e for e in ev if e["type"] == "finding.detected"}
    settled = Counter(e["ref"] for e in ev if e["type"] in FINDING_EVENTS[1:])
    assert settled and all(n == 1 for n in settled.values()), "each finding is settled exactly once"
    assert set(settled) == set(detected), "everything announced is settled, and nothing is settled unannounced"
    assert {f.ref for f in findings} <= set(settled)
    disc = next(f for f in findings if f.class_ == "verified_discrepancy" and f.status == "verified")
    d, s = detected[disc.ref], next(e for e in ev if e["type"] == "finding.verified" and e["ref"] == disc.ref)
    assert d["status"] == "needs_verification" and d["seq"] < s["seq"]
    assert s["finding_id"] == disc.finding_id and s["disposition"] == "accepted" and "citation validated" in s["checks"]
    assert disc.guardian.disposition == "accepted" and "evidence_guardian" in disc.contributors
    assert "statistical" in disc.contributors or "data" in disc.contributors


def test_every_finding_in_the_review_carries_a_guardian_record(fx):
    _, _, findings = _run(fx, "I01-1", "b")
    assert findings and all(f.guardian is not None and f.ref and f.contributors for f in findings)
    assert len({f.ref for f in findings}) == len(findings)


def test_a_finding_the_skeptic_overturns_is_rejected_and_never_reported_as_verified(fx):
    run_dir, ev, findings = _run(fx, "I01-1", "c", skeptic="overturned")
    rejected = [f for f in findings if f.guardian.disposition == "rejected" and f.dropped_reason == "skeptic_overturned"]
    assert rejected and all(f.status == "dropped" for f in rejected)
    for f in rejected:
        e = next(e for e in ev if e["type"] == "finding.rejected" and e["ref"] == f.ref)
        assert e["reasons"] == ["skeptic_overturned"] and e["disposition"] == "rejected"
        assert not any(x["type"] == "finding.verified" and x["ref"] == f.ref for x in ev)
    md = (run_dir / "papers" / "I01-1" / "dossier.md").read_text(encoding="utf-8")
    assert all(f.finding_id not in md for f in rejected)


def test_a_weakened_finding_is_downgraded_with_the_reason(fx):
    _, ev, findings = _run(fx, "I01-1", "d", skeptic="weakened")
    weak = [f for f in findings if f.validation.skeptic == "weakened"]
    assert weak and all(f.guardian.disposition == "downgraded" and "less certain" in f.guardian.reasons[0] for f in weak)
    assert all(any(e["type"] == "finding.revised" and e["ref"] == f.ref for e in ev) for f in weak)


def test_with_no_model_the_check_findings_are_still_announced_and_settled(fx):
    _, ev, findings = _run(fx, "I01-1", "e", no_llm=True)
    refs = {e["ref"] for e in ev if e["type"] == "finding.detected"}
    assert refs and refs == {e["ref"] for e in ev if e["type"] in FINDING_EVENTS[1:]}


def _f(**kw) -> Finding:
    base = dict(finding_id="F-001", paper_id="P", class_="verified_discrepancy", section="evidence_check", title="t",
                statement="s", severity="high", citations=[Citation(locator=Locator(paper_id="P", kind="text", file="p.pdf", page=1, section="1", para=1),
                                                                     role="contradicts")],
                verification_method="llm_entailed", validation=Validation(citation_valid=True, entailment="entailed", skeptic="upheld"),
                confidence="high", status="verified")
    base.update(kw)
    return Finding(**base)


def test_dispositions_follow_the_validation_record():
    assert dispose(_f()).disposition == "accepted"
    assert dispose(_f(status="dropped", dropped_reason="not_entailed")).reasons == ["not_entailed"]
    assert dispose(_f(status="unverified", dropped_reason="entailment_unavailable")).disposition == "downgraded"
    assert dispose(_f(demoted_reason="parser_disagreement")).disposition == "downgraded"
    assert dispose(_f(validation=Validation(citation_valid=True, entailment="partial", skeptic="not_run"))).disposition == "revised"
    assert "skeptic pass: upheld" in dispose(_f()).checks and "entailment: entailed" in dispose(_f()).checks
    assert contributors_of(_f(check_ids=["K-S01", "K-D01"])) == ["statistical", "data", "evidence_guardian"]
    assert contributors_of(_f(class_="methodological_concern")) == ["methodology", "evidence_guardian"]
