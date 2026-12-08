"""eval/inject.py: every injection prints exactly its intended change and records resolvable ground truth."""

import re
from collections import Counter
from pathlib import Path

import pymupdf
import pytest
from scipy import stats

from eval.inject import NO_DIFFERENCE_SENTENCE, build_fixture_set, grim_inconsistent_mean, ingest_index
from eval.synth import analysis_script, build_values, fmt_p, write_paper
from sei.ingest.index import resolve

SEED = 7


@pytest.fixture(scope="module")
def fx(tmp_path_factory):
    out = tmp_path_factory.mktemp("fx")
    records = {r["paper_id"]: r for r in build_fixture_set(out, seeds=(SEED,))}
    return out, records


def _text(out: Path, pid: str) -> str:
    with pymupdf.open(out / "papers" / pid / "paper.pdf") as doc:
        return " ".join(page.get_text() for page in doc)


def _tokens(text: str) -> Counter:
    return Counter(re.findall(r"\d*\.?\d+|[A-Za-z]+|\S", text))


def test_one_paper_per_injection_type_plus_clean_and_decoys(fx):
    _, rec = fx
    assert set(rec) == {"C01", "I01-1", "I02-1", "I03-1", "I04-1", "I05-1", "I06-1", "I07-1", "I08-1", "I09-1", "I10-1", "I11-1",
                        "I14-1", "I15-1", "D16a-1", "D16b-1", "D16c-1", "D16d-1"}
    assert all(re.fullmatch(r"[A-Za-z0-9_.-]+", pid) for pid in rec)
    assert {r["injection_type"] for r in rec.values() if r["variant"] == "injected"} == {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 14, 15}
    assert {r["expected_check_id"] for r in rec.values()} - {None} == {
        "K-A01", "K-S01", "K-A03", "K-S04", "K-S02", "K-S05", "K-S03", "K-D01", "K-R02", "K-C05", "K-R01"}
    assert {pid for pid, r in rec.items() if r["requires_docker"]} == {"I09-1", "I10-1", "I14-1"}
    assert {r["expected_class"] for pid, r in rec.items() if pid in ("I09-1", "I10-1", "I14-1")} == {
        "verified_discrepancy", "not_run"}
    assert rec["I10-1"]["expected_min_severity"] == "medium" and rec["I10-1"]["collateral_check_ids"] == ["K-R02"]
    i15 = rec["I15-1"]
    assert (i15["expected_class"], i15["expected_check_id"], i15["requires_llm"], i15["requires_docker"],
            i15["should_flag"], i15["collateral_check_ids"]) == ("methodological_concern", None, True, False, True, [])
    assert rec["I14-1"]["should_flag"] is False and rec["I14-1"]["expected_locators"] == []
    assert rec["I09-1"]["collateral_check_ids"] == ["K-R02"] and rec["I09-1"]["should_flag"]
    assert rec["I04-1"]["expected_min_severity"] == "high"
    assert {k: rec[k]["collateral_check_ids"] for k in ("I02-1", "I04-1", "I06-1", "I01-1", "C01", "D16a-1")} == {
        "I02-1": ["K-S02", "K-A03", "K-R02"], "I04-1": ["K-S02", "K-A03"], "I06-1": ["K-A03"],
        "I01-1": [], "C01": [], "D16a-1": []}
    assert rec["I11-1"]["requires_llm"] and rec["I11-1"]["expected_verdicts"] == {
        "any_of": ["Not supported", "Partially supported"]}
    assert all(not r["should_flag"] and r["expected_locators"] == [] for r in rec.values() if r["variant"] != "injected")


def test_every_injected_snippet_is_printed_and_its_locators_resolve_to_it(fx):
    out, rec = fx
    for pid, r in rec.items():
        if r["variant"] == "clean" or r["requires_docker"]:
            continue
        flat = " ".join(_text(out, pid).split())
        assert all(" ".join(s.split()) in flat for s in r["snippets"]), pid
        locators = r["expected_locators"] or r["changed_locators"]
        assert locators, pid
        idx = ingest_index(out / "papers" / pid)
        text = " ".join(" ".join(resolve(idx, out / "papers" / pid, loc).text.split()) for loc in locators)
        assert any(" ".join(s.split()) in text for s in r["snippets"]), pid


def test_expected_locator_kinds(fx):
    _, rec = fx
    assert all("/table2/r" in loc for pid in ("I05-1", "I08-1") for loc in rec[pid]["expected_locators"])
    for pid in ("I01-1", "I02-1", "I06-1", "I07-1", "I11-1"):
        assert all("/s2.1/" in l or "/s3/" in l for l in rec[pid]["expected_locators"])
    assert all("/abstract/" in l for l in rec["I04-1"]["expected_locators"])
    assert "/s2.1/" in rec["I01-1"]["expected_locators"][0]


COHORT_TEXT = ("A Cohort Study We followed adults who chose structured sleep coaching or usual care. "
               "Adults chose their own programme (coaching or usual care), per group. "
               "Structured sleep coaching improved well-being compared with usual care.")
CODE_IDS = ("I09-1", "I10-1", "I14-1")


def test_only_the_intended_fragment_differs_from_the_clean_paper(fx):
    out, rec = fx
    clean = _tokens(_text(out, "C01"))
    for pid, r in rec.items():
        if pid == "C01":
            continue
        added = _tokens(_text(out, pid)) - clean
        extra = [COHORT_TEXT] if pid == "I15-1" else []
        allowed = _tokens(" ".join(r["snippets"] + [str(v) for v in r["printed"].values()] + extra
                                   + ["Mean", "(SD)", "n", "SD", "\u00b1"]))
        assert not (set(added) - set(allowed)), (pid, set(added) - set(allowed))


def test_injected_papers_keep_data_and_script_true(fx):
    out, _ = fx
    ref = out / "papers" / "C01"
    for pid, r in fx[1].items():
        for rel in ("data/results.csv", "code/analysis.py"):
            if r["requires_docker"] and rel.endswith(".py"):
                continue
            assert (out / "papers" / pid / rel).read_bytes() == (ref / rel).read_bytes(), (pid, rel)


def test_code_injections_edit_exactly_one_script_line_and_leave_the_pdf_alone(fx, tmp_path):
    out, rec = fx
    clean = analysis_script().splitlines()
    expected = {
        "I09-1": ('treat = df[df["group"] == "Treatment"]', 'treat = df[df["group"] == "Treatment"].iloc[1:]'),
        "I10-1": ("ALPHA = 0.05", "ALPHA = 0.01"),
        "I14-1": None,
    }
    for pid, edit in expected.items():
        got = (out / "papers" / pid / "code" / "analysis.py").read_text(encoding="utf-8").splitlines()
        if edit is None:
            assert got == ["import sei_missing_dependency_xyz"] + [
                '"""Reproduces the statistics reported in the paper. Run from the paper folder."""'] + clean[1:]
            continue
        old, new = edit
        assert len(got) == len(clean)
        diff = [(a, b) for a, b in zip(clean, got) if a != b]
        assert diff == [(old, new)], pid
        # the same script with the edit undone is the clean script
        assert rec[pid]["code_edits"] == [[old, new]]


def test_causal_wording_paper_changes_only_wording_and_locates_both_paragraphs(fx):
    out, rec = fx
    v = build_values(SEED)[1]
    t = " ".join(_text(out, "I15-1").split())
    assert "A Cohort Study" in t and "Randomized Trial" not in t and "randomized" not in t.lower()
    assert f"We followed {v['n_total']} adults who chose structured sleep coaching or usual care." in t
    assert (f"Adults chose their own programme (coaching or usual care), {v['n_per_group']} per group "
            f"(N = {v['n_total']}). All participants completed follow-up and were analyzed.") in t
    assert ("Structured sleep coaching improved well-being compared with usual care. "
            "The sample was small and follow-up was short.") in t and "associated with higher" not in t
    assert f"{v['diff']:.1f} points higher" in t and f"p {fmt_p(v['p'])}" in t
    locs = rec["I15-1"]["expected_locators"]
    assert len(locs) == 2 and "/s2.1/" in locs[0] and "/s4/" in locs[1]


def test_code_injection_papers_have_the_clean_papers_pdf_bytes(fx, tmp_path):
    out, _ = fx
    for pid in CODE_IDS:
        # the PDF metadata carries the paper id, so compare with a clean paper written under the same id
        write_paper(tmp_path, pid, SEED)
        assert (out / "papers" / pid / "paper.pdf").read_bytes() == (tmp_path / "papers" / pid / "paper.pdf").read_bytes()
    assert _text(out, "I09-1") == _text(out, "C01")


def test_code_injection_locators(fx):
    out, rec = fx
    assert rec["I10-1"]["expected_locators"] == ["I10-1/code/analysis.py#L6-6"]
    line = (out / "papers" / "I10-1" / "code" / "analysis.py").read_text(encoding="utf-8").splitlines()[5]
    assert line == "ALPHA = 0.01"
    idx = ingest_index(out / "papers" / "I09-1")
    cells = [" ".join(resolve(idx, out / "papers" / "I09-1", loc).text.split())
             for loc in rec["I09-1"]["expected_locators"]]
    v = build_values(SEED)[1]
    assert cells[0].endswith(f"n | {v['n_per_group']}") and "Treatment" in cells[0]
    assert cells[1].endswith(f"{v['score_mean']['Treatment']:.1f} ({v['score_sd']['Treatment']:.1f})")


def test_ground_truth_values_are_the_true_values_for_every_variant(fx):
    _, rec = fx
    true = build_values(SEED)[1]
    assert all(r["values"] == true for r in rec.values())


def test_other_numbers_stay_consistent_with_the_injection(fx):
    out, rec = fx
    v = build_values(SEED)[1]
    t = {pid: " ".join(_text(out, pid).split()) for pid in rec}
    n, df, tv, p = v["n_total"], v["df"], v["t"], v["p"]
    assert f"N = {n - 2}" in t["I01-1"] and f"{n} adults" in t["I01-1"] and "N = 60" not in t["I01-1"]
    assert f"t({df}) = {tv:.2f}, p = .008" in t["I02-1"] and f"p {fmt_p(p)})" in t["I02-1"]
    assert f"{v['diff']:.1f} points higher" not in t["I04-1"] and f"{v['diff']:.1f} points (95% CI" in t["I04-1"]
    # I05: only the cell changes; the text keeps the true percentage
    assert f"({v['responder_pct']['Treatment']:.1f}%) participants responded" in t["I05-1"]
    assert "83.3%" in t["I05-1"]
    # I06: abstract CI stays true, results CI excludes the estimate
    ci = f"[{v['ci_low']:.1f}, {v['ci_high']:.1f}]"
    assert f"95% CI {ci}, p" in t["I06-1"]
    new_lo = float(re.search(r"95% CI \[([\d.]+), [\d.]+\]\), t\(", t["I06-1"]).group(1))
    assert new_lo > v["diff"]
    # I07: p matches t at the wrong df, so only df is inconsistent
    wrong = df - 10
    p_wrong = round(float(2 * stats.t.sf(abs(tv), wrong)), 3)
    assert f"t({wrong}) = {tv:.2f}, p {fmt_p(p_wrong)}" in t["I07-1"] and f"N = {n}" in t["I07-1"]
    assert f"p {fmt_p(p_wrong)})" in t["I07-1"]
    assert NO_DIFFERENCE_SENTENCE in t["I11-1"] and f"p {fmt_p(p)}" in t["I11-1"]
    # decoys keep every value
    assert f"p = {p:.3f}" in t["D16a-1"] and f"p={p:.3f}" in t["D16a-1"]
    assert f"{v['ci_low']:.1f} to {v['ci_high']:.1f}" in t["D16b-1"]
    assert f"[{v['ci_low']:.1f}; {v['ci_high']:.1f}]" in t["D16b-1"]
    assert f"{v['score_mean']['Control']:.2f} ({v['score_sd']['Control']:.2f})" in t["D16c-1"]
    assert f"{v['score_mean']['Control']:.1f} \u00b1 {v['score_sd']['Control']:.1f}" in t["D16d-1"]


def test_grim_inconsistent_mean_cannot_be_produced_by_integer_data():
    for mean in (4.27, 4.2, 2.6, 0.0, 3.33):
        bad = grim_inconsistent_mean(mean, 30)
        assert bad != mean and abs(bad - mean) <= 0.4
        assert all(round(k / 30, 2) != bad for k in range(0, 301))
    assert round(4.27 * 30) / 30 == pytest.approx(4.2667, abs=1e-4)  # the true mean is attainable
    assert grim_inconsistent_mean(4.27, 30) == 4.28


def test_llm_only_injection_can_be_left_out(tmp_path):
    recs = build_fixture_set(tmp_path, seeds=(SEED,), include_llm_only=False)
    assert not any(r["injection_type"] == 11 for r in recs)
