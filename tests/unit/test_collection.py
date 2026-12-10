"""S7: shared-data detection, conflicts, gaps, summary validation (plan 10)."""

import hashlib
from pathlib import Path

import pandas as pd
import pytest

from sei.collection.analyze import _validate
from sei.collection.conflicts import Tagging, conflict_candidates, detect, tag_papers, TaggedClaim
from sei.collection.data_relations import (
    clusters, identical_data, numeric_conflicts, overlapping_data, relation_candidates, same_source_cited,
)
from sei.collection.gaps import cross_cutting, evidence_needed
from sei.collection.load import PaperRecord
from sei.collection.summary import build_collection_summary, validate_collection
from sei.config import load_config
from sei.llm.client import LLMError, MockLLMClient
from sei.llm.schemas import ClaimTag
from sei.models import (
    Citation, Claim, Coverage, DataCodeCheck, Dossier, Finding, Identifier, ManifestFile, PaperManifest,
    Recommendation, Relation, Validation,
)
from tests.helpers_checks import index_of

CFG = load_config()


def df(n=40, seed=0, extra=()):
    rng = pd.Series(range(n))
    out = pd.DataFrame({"id": rng, "score": (rng * 3 + seed) % 17, "group": ["a", "b"] * (n // 2), "age": 20 + rng % 30})
    for c in extra:
        out[c] = rng % 5
    return out


def record(tmp_path: Path, pid: str, files: dict[str, bytes] | None = None, sections=None, claims=None,
           identifiers=(), findings=(), scripts=(0, 0), data_cls=True) -> PaperRecord:
    root = tmp_path / pid
    root.mkdir(parents=True, exist_ok=True)
    manifest_files = []
    for rel, content in (files or {}).items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(content)
        manifest_files.append(ManifestFile(path=rel, cls="data" if data_cls else "other", size=len(content),
                                           sha256=hashlib.sha256(content).hexdigest()))
    idx = index_of(sections=sections or [("s2", "methods", ["Participants (N = 40) were analyzed."])], paper_id=pid)
    idx.identifiers = list(identifiers)
    pm = PaperManifest(paper_id=pid, root=str(root), main_pdf="paper.pdf", files=manifest_files)
    claims = claims or []
    d = Dossier(paper_id=pid, summary="s", claims=claims,
                data_code_check=DataCodeCheck(), recommendation=Recommendation(label="Minor revision", confidence="low"),
                coverage=Coverage(claims_total=len(claims), scripts_total=scripts[0], scripts_run=scripts[1]),
                generated_at="x", model_versions={})
    return PaperRecord(pid, root, pm, idx, d, list(findings))


def csv(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(index=False).encode()


# --- shared data ---------------------------------------------------------------------------------------------


def test_identical_files_give_a_high_confidence_relation_with_a_valid_citation_in_each_paper(tmp_path):
    a = record(tmp_path, "A", {"data/r.csv": csv(df())})
    b = record(tmp_path, "B", {"data/other_name.csv": csv(df())})
    c = record(tmp_path, "C", {"data/r.csv": csv(df(seed=5))})
    (cand,) = identical_data([a, b, c], CFG)
    assert (cand.type, cand.papers, cand.method, cand.confidence) == ("identical_data", ("A", "B"), "hash", "high")
    rel, why = _validate(cand, {r.pid: r for r in (a, b, c)}, CFG)
    assert why is None and {x.locator.paper_id for x in rel.citations} == {"A", "B"}
    assert all(x.locator.kind == "data_cell" for x in rel.citations)


def test_overlapping_rows_need_shared_columns_and_enough_matching_rows(tmp_path):
    full = df(60)
    a = record(tmp_path, "A", {"d.csv": csv(full)})
    sub = record(tmp_path, "B", {"d.csv": csv(pd.concat([full.iloc[:30], df(30, seed=9).assign(id=lambda x: x.id + 1000)]))})
    (cand,) = overlapping_data([a, sub], CFG, set())
    assert cand.type == "overlapping_data" and cand.method == "row_overlap" and "identical rows" in cand.explanation
    rel, _ = _validate(cand, {"A": a, "B": sub}, CFG)
    assert {c.locator.paper_id for c in rel.citations} == {"A", "B"}
    disjoint = record(tmp_path, "C", {"d.csv": csv(df(60, seed=3).assign(id=lambda x: x.id + 5000))})
    assert overlapping_data([a, disjoint], CFG, set()) == []
    other_cols = record(tmp_path, "D", {"d.csv": csv(full.rename(columns={"score": "s", "age": "a", "group": "g"}))})
    assert overlapping_data([a, other_cols], CFG, set()) == []
    assert overlapping_data([a, sub], CFG, {("A", "B")}) == []  # already an identical-data pair


def test_repository_identifiers_link_papers_but_dois_and_references_do_not(tmp_path):
    sec = [("s2", "methods", ["Data are on Zenodo, record zenodo.org/records/123456."])]
    unit_id = index_of(sections=sec, paper_id="A").units[1].unit_id
    ids = lambda pid: [Identifier(type="zenodo", value="123456", where=unit_id.replace("A/", f"{pid}/", 1)),  # noqa: E731
                       Identifier(type="doi", value="10.1/x", where=unit_id.replace("A/", f"{pid}/", 1)),
                       Identifier(type="osf", value="abcde", where="references")]
    a = record(tmp_path, "A", sections=sec, identifiers=ids("A"))
    b = record(tmp_path, "B", sections=sec, identifiers=ids("B"))
    (cand,) = same_source_cited([a, b])
    assert (cand.type, cand.method, cand.confidence) == ("same_source_cited", "identifier", "high")
    rel, why = _validate(cand, {"A": a, "B": b}, CFG)
    assert why is None and rel.citations[0].quote == "123456"


def test_a_relation_without_a_validated_citation_in_every_paper_is_dropped(tmp_path):
    a = record(tmp_path, "A", {"d.csv": csv(df())})
    b = record(tmp_path, "B", {"d.csv": csv(df())})
    (cand,) = identical_data([a, b], CFG)
    cand.citations[1] = Citation(locator=cand.citations[1].locator.model_copy(update={"data_row": 9999, "canonical": ""}),
                                 role="context")
    rel, why = _validate(cand, {"A": a, "B": b}, CFG)
    assert rel is None and "no validated citation in B" in why


def test_evidence_needed_never_prints_an_unvalidated_model_population_name(tmp_path):
    a = record(tmp_path, "A")
    tagging = Tagging(populations={"9999 invented cohort": {"A"}, "adults": {"A", "B"}})
    text = " ".join(evidence_needed([a], [], [], CFG, tagging))
    assert "9999 invented cohort" not in text
    assert "1 population(s)" in text and "A" in text


def test_relation_explanation_with_an_invented_number_is_dropped(tmp_path):
    a, b = claims_pair(tmp_path)
    llm = scripted({"A": {"claims": [tags()], "cohorts": []}, "B": {"claims": [tags(direction="negative")], "cohorts": []}})
    (cand,), _, _ = run_conflicts(a, b, llm)
    cand.explanation += " They share 9999 participants."
    rel, why = _validate(cand, {"A": a, "B": b}, CFG)
    assert rel is None and "number absent from the cited units" in why


def test_papers_sharing_data_but_reporting_different_totals_get_a_low_confidence_numeric_conflict(tmp_path):
    a = record(tmp_path, "A", {"d.csv": csv(df())})
    b = record(tmp_path, "B", {"d.csv": csv(df())}, sections=[("s2", "methods", ["Participants (N = 38) were analyzed."])])
    rels = relation_candidates([a, b], CFG)
    assert sorted(r.type for r in rels) == ["identical_data", "numeric_conflict"]
    nc = next(r for r in rels if r.type == "numeric_conflict")
    assert nc.confidence == "low" and "40" in nc.explanation and "38" in nc.explanation
    same = record(tmp_path, "C", {"d.csv": csv(df())})
    assert "numeric_conflict" not in {r.type for r in relation_candidates([a, same], CFG)}


def test_clusters_group_papers_through_strong_relations_only():
    def rel(t, a, b):
        return Relation(relation_id="R", type=t, paper_ids=[a, b], claim_ids=[], citations=[], method="hash",
                        confidence="high", explanation="e")
    rels = [rel("identical_data", "A", "B"), rel("same_source_cited", "B", "C"), rel("possible_overlap", "C", "D")]
    assert clusters(["A", "B", "C", "D", "E"], rels) == [["A", "B", "C"]]


# --- conflicts -----------------------------------------------------------------------------------------------


TEXT_A, TEXT_B = "Coaching raised well-being in adults.", "Coaching lowered well-being in adults."


def claim_for(rec: PaperRecord, text: str) -> Claim:
    unit = next(u for u in rec.index.units if u.kind == "paragraph")
    return Claim(claim_id="C01", paper_id=rec.pid, text=text, locators=[unit.locator], kind="primary", quantitative=False)


def claims_pair(tmp_path, ta=TEXT_A, tb=TEXT_B):
    secs = [("abstract", "abstract", [ta])]
    a = record(tmp_path, "A", sections=secs)
    b = record(tmp_path, "B", sections=[("abstract", "abstract", [tb])])
    a.dossier.claims, b.dossier.claims = [claim_for(a, ta)], [claim_for(b, tb)]
    return a, b


def tags(**kw):
    base = dict(claim_id="C01", population="adults", exposure="coaching", outcome="well-being", subgroup=None,
                direction="positive", significant=True, effect_measure=None)
    return {**base, **kw}


def scripted(per_paper, same=True, kind="direct", differences=()):
    llm = MockLLMClient()
    llm.on("collection_tag", lambda req: per_paper[next(p for p in per_paper if f"/{p}/" in req.user or f"<unit id=\"{p}/" in req.user)])
    llm.on("collection_hypothesis", lambda req: {"pairs": [{"pair": 0, "same_hypothesis": same}]})
    llm.on("collection_conflict", lambda req: {"items": [{"pair": 0, "kind": kind, "differences": list(differences)}]})
    return llm


def run_conflicts(a, b, llm):
    tagging = tag_papers([a, b], llm)
    notes: list[str] = []
    return conflict_candidates(tagging, llm, CFG, notes), notes, tagging


@pytest.mark.parametrize("ta,tb,expected", [
    (dict(), dict(direction="negative"), "direction"),
    (dict(), dict(significant=False), "significance"),
    (dict(), dict(), "agreement"),
    (dict(direction="unclear"), dict(), None),
    (dict(direction="null", significant=False), dict(direction="positive"), "direction"),
])
def test_conflict_detection_is_decided_by_code_from_the_tags(tmp_path, ta, tb, expected):
    a, b = claims_pair(tmp_path)
    mk = lambda r, t: TaggedClaim(r, r.dossier.claims[0], ClaimTag(**tags(**t)))  # noqa: E731
    assert detect(mk(a, ta), mk(b, tb)) == expected


def test_opposite_directions_give_a_conflict_citing_both_claims(tmp_path):
    a, b = claims_pair(tmp_path)
    llm = scripted({"A": {"claims": [tags()], "cohorts": []}, "B": {"claims": [tags(direction="negative")], "cohorts": []}})
    (cand,), notes, _ = run_conflicts(a, b, llm)
    assert (cand.type, cand.papers, cand.claim_ids, cand.method) == ("conflict", ("A", "B"), ["A:C01", "B:C01"], "llm_tag")
    assert "different directions" in cand.explanation and "No documented difference" in cand.explanation
    rel, why = _validate(cand, {"A": a, "B": b}, CFG)
    assert why is None and {c.locator.paper_id for c in rel.citations} == {"A", "B"}
    assert all(c.quote for c in rel.citations)


def test_a_documented_difference_makes_it_a_subgroup_difference_and_unshown_units_are_ignored(tmp_path):
    a, b = claims_pair(tmp_path)
    unit_b = next(u.unit_id for u in b.index.units if u.kind == "paragraph")
    per = {"A": {"claims": [tags()], "cohorts": []}, "B": {"claims": [tags(direction="negative")], "cohorts": []}}
    good = [{"aspect": "population", "description": "B studied older adults.", "unit_ids": [unit_b]}]
    (cand,), _, _ = run_conflicts(a, b, scripted(per, kind="explained", differences=good))
    assert cand.type == "subgroup_difference" and "population: B studied older adults." in cand.explanation
    bad = [{"aspect": "population", "description": "B studied older adults.", "unit_ids": ["B/paper.pdf#p9/zz/para1"]}]
    (cand,), _, _ = run_conflicts(a, b, scripted(per, kind="explained", differences=bad))
    assert cand.type == "conflict"
    accusing = [{"aspect": "other", "description": "B made an error.", "unit_ids": [unit_b]}]
    (cand,), _, _ = run_conflicts(a, b, scripted(per, kind="explained", differences=accusing))
    assert cand.type == "conflict"


def test_same_direction_is_an_agreement_and_an_unconfirmed_hypothesis_gives_nothing(tmp_path):
    a, b = claims_pair(tmp_path)
    per = {"A": {"claims": [tags()], "cohorts": []}, "B": {"claims": [tags()], "cohorts": []}}
    (cand,), _, _ = run_conflicts(a, b, scripted(per))
    assert cand.type == "agreement"
    cands, _, _ = run_conflicts(a, b, scripted(per, same=False))
    assert cands == []


def test_unrelated_claims_are_never_paired_and_model_failures_become_notes(tmp_path):
    a, b = claims_pair(tmp_path)
    per = {"A": {"claims": [tags()], "cohorts": []}, "B": {"claims": [tags(exposure="statins", outcome="mortality")],
                                                           "cohorts": []}}
    cands, _, _ = run_conflicts(a, b, scripted(per))
    assert cands == []
    llm = MockLLMClient()
    llm.on("collection_tag", lambda req: (_ for _ in ()).throw(LLMError("down")))
    tagging = tag_papers([a, b], llm)
    assert tagging.claims == [] and len(tagging.notes) == 2


def test_named_cohorts_give_a_possible_overlap_only(tmp_path):
    from sei.collection.conflicts import cohort_candidates
    a, b = claims_pair(tmp_path)
    ua = next(u.unit_id for u in a.index.units if u.kind == "paragraph")
    ub = next(u.unit_id for u in b.index.units if u.kind == "paragraph")
    per = {"A": {"claims": [tags()], "cohorts": [{"name": "Sleep Health Cohort Study", "unit_id": ua, "quote": "Coaching raised"}]},
           "B": {"claims": [tags()], "cohorts": [{"name": "the Sleep Health cohort", "unit_id": ub, "quote": None}]}}
    tagging = tag_papers([a, b], scripted(per))
    (cand,) = cohort_candidates(tagging)
    assert (cand.type, cand.confidence) == ("possible_overlap", "medium") and "possible overlap only" in cand.explanation


# --- gaps and summary ---------------------------------------------------------------------------------------


def finding(fid="F-001", check="K-S01", cls="verified_discrepancy"):
    return Finding(finding_id=fid, paper_id="A", class_=cls, section="reporting_gap_documented", title="t", statement="s",
                   severity="medium", verification_method="code_recompute", check_ids=[check],
                   validation=Validation(citation_valid=True, entailment="skipped", skeptic="not_run"),
                   confidence="high", status="verified")


def test_gap_statements_name_the_papers_and_findings_they_come_from(tmp_path):
    a = record(tmp_path, "A", findings=[finding()], scripts=(0, 0), data_cls=True)
    b = record(tmp_path, "B", {"d.csv": csv(df())}, scripts=(1, 0),
               sections=[("s2", "methods", ["Participants (N = 12) were analyzed."])])
    needed = " ".join(evidence_needed([a, b], [], [["A", "B"]], CFG, None))
    assert "without supplied data" in needed and "A" in needed and "Small samples" in needed and "B (N = 12)" in needed
    assert "could not be executed" in needed and "does not indicate an error" in needed
    assert "share one data source" in needed
    cross = cross_cutting([a, b])
    assert any("1 of 2 papers show a reported statistic" in c and "A:F-001" in c for c in cross)


def make_summary(records, relations=(), **kw):
    return build_collection_summary(records, list(relations), [], kw.get("needed", []), kw.get("cross", []), CFG,
                                    conflicts_ran=kw.get("ran", True), compared_claims=2, notes=[])


def test_summary_has_the_four_sections_explicit_empty_text_and_validates(tmp_path):
    a, b = claims_pair(tmp_path)
    s = make_summary([a, b])
    assert "No conflicting findings were detected among the 2 claims" in s.conflicting_findings[0]
    assert "No shared data were detected" in s.shared_data[0]
    assert validate_collection(s, [], [a, b], CFG) == []
    assert "Not evaluated" in make_summary([a, b], ran=False).conflicting_findings[0]


def test_summary_is_shortened_to_the_word_limit(tmp_path):
    a, b = claims_pair(tmp_path)
    s = make_summary([a, b], needed=[f"Item {i} " + "word " * 50 for i in range(30)])
    assert any("omitted here" in x for x in s.cross_cutting_issues) and any("shortened" in n for n in s.notes)
    assert validate_collection(s, [], [a, b], CFG) == []


def test_validation_rejects_unbacked_locators_unverified_finding_refs_and_overlong_text(tmp_path):
    a, b = claims_pair(tmp_path)
    s = make_summary([a, b])
    s.evidence_needed = ["See A/paper.pdf#p1/abstract/para1 and A:F-009.", "word " * 700]
    problems = " ".join(validate_collection(s, [], [a, b], CFG))
    assert "A/paper.pdf#p1/abstract/para1 appears in the summary without a validated relation citation" in problems
    assert "A:F-009 is cited but is not a verified finding" in problems and "word limit" in problems


def test_a_locator_followed_by_a_full_stop_is_checked_without_the_stop(tmp_path):
    a, b = claims_pair(tmp_path)
    cand = identical_data([record(tmp_path, "X", {"d.csv": csv(df())}), record(tmp_path, "Y", {"d.csv": csv(df())})], CFG)[0]
    rel, _ = _validate(cand, {"X": record(tmp_path, "X", {"d.csv": csv(df())}), "Y": record(tmp_path, "Y", {"d.csv": csv(df())})}, CFG)
    rel.relation_id = "R-001"
    s = make_summary([a, b], relations=[rel])
    assert any(rel.citations[1].locator.canonical + "." in line for line in s.shared_data)  # "Sources: a; b."
    assert validate_collection(s, [rel], [a, b], CFG) == []
