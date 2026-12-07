"""S4b (plan 7.3): the declarative interpreter, the comparison rule, and the integrity checks."""

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from sei.checks.data_recompute import PlanRejected, compute, run_integrity, run_plan
from sei.llm.schemas import PlanFilter, PlanTarget
from sei.models import Claim, DataProfile, NumericAssertion
from sei.verify.check_findings import findings_from_checks
from tests.helpers_checks import CFG, index_of

ROWS = [(i, g, float(s), int(sc >= 70), int(k)) for i, (g, s, sc, k) in enumerate(
    [("A", 70.0, 70, 4), ("A", 62.5, 62, 5), ("A", 81.0, 81, 3), ("A", 55.5, 55, 6), ("B", 78.0, 78, 2),
     ("B", 85.5, 85, 1), ("B", 66.0, 66, 3), ("B", 90.0, 90, 2)], start=1)]
DF = pd.DataFrame(ROWS, columns=["participant_id", "group", "score", "resp", "symptoms"])


def target(**kw) -> PlanTarget:
    base = dict(target_unit_id="T01/paper.pdf#p1/table1/r2c2", reported_label=None, file="d.csv", filters=[],
                statistic="mean", output="value", columns=["score"], group_column=None, group_levels=[],
                formula=None, coef=None, expected_label_context="A mean", spec_stated_in_paper=True,
                mapping_confidence=0.9)
    return PlanTarget(**{**base, **kw})


def a_only() -> list[PlanFilter]:
    return [PlanFilter(column="group", op="==", value="A")]


# --- interpreter -------------------------------------------------------------------------------------


@pytest.mark.parametrize("kw,expected", [
    (dict(statistic="mean", filters=a_only()), DF[DF.group == "A"].score.mean()),
    (dict(statistic="sd", filters=a_only()), DF[DF.group == "A"].score.std(ddof=1)),
    (dict(statistic="count", columns=[], filters=a_only()), 4.0),
    (dict(statistic="proportion", columns=["resp"], filters=a_only()), 0.5),
    (dict(statistic="median"), DF.score.median()),
    (dict(statistic="iqr"), DF.score.quantile(0.75) - DF.score.quantile(0.25)),
    (dict(statistic="min"), 55.5), (dict(statistic="max"), 90.0), (dict(statistic="sum"), DF.score.sum()),
    (dict(statistic="mean", filters=[PlanFilter(column="score", op=">=", value="80")]), DF[DF.score >= 80].score.mean()),
])
def test_single_column_statistics(kw, expected):
    assert compute(DF, target(**kw)) == pytest.approx([expected])


def test_group_tests_match_scipy():
    a, b = DF[DF.group == "A"].score, DF[DF.group == "B"].score
    t = dict(group_column="group", group_levels=["A", "B"])
    assert compute(DF, target(statistic="t_pooled", **t)) == pytest.approx([abs(stats.ttest_ind(a, b).statistic)])
    assert compute(DF, target(statistic="t_welch", output="p", **t)) == pytest.approx(
        [stats.ttest_ind(a, b, equal_var=False).pvalue])
    assert compute(DF, target(statistic="t_pooled", output="df", **t)) == [6.0]
    assert compute(DF, target(statistic="anova_oneway", group_column="group")) == pytest.approx(
        [stats.f_oneway(a, b).statistic])
    assert compute(DF, target(statistic="pearson", columns=["score", "symptoms"])) == pytest.approx(
        [stats.pearsonr(DF.score, DF.symptoms)[0]])
    assert compute(DF, target(statistic="t_paired", columns=["score", "symptoms"], output="p")) == pytest.approx(
        [stats.ttest_rel(DF.score, DF.symptoms).pvalue])


def test_chi_square_of_a_2x2_table_offers_both_continuity_conventions():
    two = compute(DF, target(statistic="chi2_independence", columns=["group", "resp"]))
    assert len(two) == 2 and two[0] != two[1]


def test_regression_coefficient_through_a_checked_formula():
    got = compute(DF, target(statistic="ols_coef", formula="score ~ group + symptoms", coef="group[T.B]"))
    import statsmodels.formula.api as smf
    assert got == pytest.approx([smf.ols("score ~ group + symptoms", DF).fit().params["group[T.B]"]])


@pytest.mark.parametrize("kw,why", [
    (dict(columns=["nope"]), "does not exist"),
    (dict(columns=["group"]), "not numeric"),
    (dict(filters=[PlanFilter(column="group", op="==", value="C")]), "no rows"),
    (dict(filters=[PlanFilter(column="score", op="==", value="abc")]), "not numeric"),
    (dict(statistic="proportion", columns=["score"]), "0/1"),
    (dict(statistic="t_pooled", group_column="group", group_levels=["A"]), "two levels"),
    (dict(statistic="ols_coef", formula="score ~ __import__('os').system('x')", coef="x"), "allowlist"),
    (dict(statistic="ols_coef", formula="score ~ secret", coef="secret"), "not a column"),
    (dict(statistic="ols_coef", formula="score ~ group", coef="missing"), "no term"),
])
def test_interpreter_rejects_what_the_data_or_the_allowlist_cannot_answer(kw, why):
    with pytest.raises(PlanRejected, match=why):
        compute(DF, target(**kw))


# --- comparison through run_plan ---------------------------------------------------------------------------


def paper(tmp_path, cell="70.0 (11.0)"):
    DF.to_csv(tmp_path / "d.csv", index=False)
    idx = index_of(tables=[("1", [["Group", "n", "Mean (SD)"], ["Control", "4", cell], ["Treatment", "4", "81.0 (5.0)"]])],
                   sections=[("s3", "results", ["Groups differed, t(6) = 1.20, p = .28."])])
    idx.data_profiles = [DataProfile(path="d.csv", sha256="x", rows=8)]
    return idx


CELL = "T01/paper.pdf#p1/table1/r2c3"
MEAN_A = dict(target_unit_id=CELL, reported_label="mean", filters=a_only())


def plan(tmp_path, cell="67.25 (11.0)", **kw):
    return run_plan([target(**{**MEAN_A, **kw})], paper(tmp_path, cell), tmp_path, CFG)


def test_matching_value_passes_and_names_file_and_cell(tmp_path):
    (r,) = plan(tmp_path)
    assert r.outcome == "pass" and r.check_id == "K-D01" and r.check_type == "data_recompute"
    assert r.targets[0].canonical == CELL and r.reported["sha256"] == "x"


@pytest.mark.parametrize("cell,outcome", [("67.25 (11.0)", "pass"), ("67.3 (11.0)", "pass"), ("67.2 (11.0)", "pass"),
                                          ("67.4 (11.0)", "fail"), ("70.0 (11.0)", "fail")])
def test_rounding_rule_decides_pass_or_fail(tmp_path, cell, outcome):
    (r,) = plan(tmp_path, cell)
    assert r.outcome == outcome
    if outcome == "fail":
        assert "computed from d.csv is 67.25" in r.reason


def test_percent_is_scaled_and_p_comparators_are_honoured(tmp_path):
    idx = index_of(tables=[("2", [["Outcome", "Control"], ["Responders, n (%)", "2 (50.0%)"]])])
    idx.data_profiles = [DataProfile(path="d.csv", sha256="x", rows=8)]
    DF.to_csv(tmp_path / "d.csv", index=False)
    t = target(target_unit_id="T01/paper.pdf#p1/table2/r2c2", reported_label="pct", statistic="proportion",
               columns=["resp"], filters=a_only())
    assert run_plan([t], idx, tmp_path, CFG)[0].outcome == "pass"
    idx2 = paper(tmp_path)
    p = dict(target_unit_id="T01/paper.pdf#p1/s3/para1", reported_label="p", statistic="t_pooled", output="p",
             group_column="group", group_levels=["A", "B"], reported_label_="p")
    p.pop("reported_label_")
    true_p = stats.ttest_ind(DF[DF.group == "A"].score, DF[DF.group == "B"].score).pvalue
    assert true_p > 0.05
    assert run_plan([target(**p)], idx2, tmp_path, CFG)[0].outcome == "fail"  # reported .28 vs the recomputed p


def test_shaky_or_unstated_mappings_never_fail(tmp_path):
    for kw, word in [(dict(mapping_confidence=0.3), "low confidence"),
                     (dict(spec_stated_in_paper=False), "does not state")]:
        (r,) = plan(tmp_path, "10.0 (11.0)", **kw)
        assert r.outcome == "not_applicable" and word in r.reason


def test_rejected_plan_and_unreadable_file_are_not_applicable(tmp_path):
    (r,) = plan(tmp_path, columns=["nope"])
    assert r.outcome == "not_applicable" and "does not exist" in r.reason
    (r,) = plan(tmp_path, file="../outside.csv")
    assert r.outcome == "not_applicable" and "not in the paper folder" in r.reason


def test_unknown_target_unit_is_skipped_and_ambiguous_number_is_not_guessed(tmp_path):
    assert plan(tmp_path, target_unit_id="T01/paper.pdf#p1/table9/r1c1") == []
    (r,) = plan(tmp_path, reported_label=None)  # the cell holds mean and SD: which one?
    assert r.outcome == "not_applicable" and "unambiguously" in r.reason


# --- findings ------------------------------------------------------------------------------------------


def test_failed_recomputation_becomes_a_high_finding_on_a_primary_claim_in_the_data_section(tmp_path):
    idx = paper(tmp_path, "70.0 (11.0)")
    cell_unit = idx.get_unit(CELL)
    claim = Claim(claim_id="C01", paper_id="T01", text="x", locators=[cell_unit.locator], kind="primary",
                  quantitative=True, numeric_assertions=[NumericAssertion(value=70.0)])
    checks = run_plan([target(**MEAN_A)], idx, tmp_path, CFG)
    (f,) = findings_from_checks(checks, [claim], idx, tmp_path, CFG)
    assert (f.class_, f.section, f.severity, f.status, f.check_ids) == (
        "verified_discrepancy", "data_code", "high", "verified", ["K-D01"])
    assert f.citations[0].locator.canonical == CELL and f.claim_ids == ["C01"]


def test_low_confidence_mapping_becomes_a_question_not_a_discrepancy(tmp_path):
    idx = paper(tmp_path)
    checks = run_plan([target(**MEAN_A, mapping_confidence=0.2)], idx, tmp_path, CFG)
    (f,) = findings_from_checks(checks, [], idx, tmp_path, CFG)
    assert (f.class_, f.section, f.verification_method) == ("missing_information", "author_question", "none")


# --- integrity ------------------------------------------------------------------------------------------


def integrity(tmp_path, df, sections=None):
    df.to_csv(tmp_path / "d.csv", index=False)
    idx = index_of(sections=sections or [])
    idx.data_profiles = [DataProfile(path="d.csv", sha256="x", rows=len(df))]
    return idx, run_integrity(idx, tmp_path, CFG)


def test_duplicates_and_impossible_values_are_low_severity_findings_citing_the_data_cell(tmp_path):
    df = pd.concat([DF, DF.iloc[[0]]]).assign(age=-1)
    idx, results = integrity(tmp_path, df)
    assert sorted(r.outcome for r in results) == ["fail", "fail"]
    findings = findings_from_checks(results, [], idx, tmp_path, CFG)
    assert {f.severity for f in findings} == {"low"} and all(f.status == "verified" for f in findings)
    assert all(f.citations[0].locator.kind == "data_cell" for f in findings)


def test_row_count_versus_reported_n(tmp_path):
    sections = [("s2", "methods", ["Participants (N = 10) were analyzed."])]
    _, (r,) = integrity(tmp_path, DF, sections)
    assert r.outcome == "fail" and "8 records" in r.reason and "N = 10" in r.reason
    _, (r,) = integrity(tmp_path, DF, [("s2", "methods", ["Participants (N = 10) were analyzed after exclusions."])])
    assert r.outcome == "not_applicable"
    _, (r,) = integrity(tmp_path, DF, [("s2", "methods", ["Participants (N = 8) were analyzed."])])
    assert r.outcome == "pass"


def test_clean_file_gives_a_pass_that_never_reaches_the_findings(tmp_path):
    idx, results = integrity(tmp_path, DF)
    assert [r.outcome for r in results] == ["pass"] and findings_from_checks(results, [], idx, tmp_path, CFG) == []
