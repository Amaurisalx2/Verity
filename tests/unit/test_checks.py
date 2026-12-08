"""S4a checks (plan 7.2): table-driven cases, including rounding boundaries and one-sided tests."""

import pytest

from sei.checks import run_stat_checks
from sei.checks.rounding import consistent, input_interval, propagate
from tests.helpers_checks import CFG, index_of

NUM = CFG.numeric


def run(sections=None, tables=None, check=None):
    results = run_stat_checks(index_of(sections=sections, tables=tables), CFG)
    return [r for r in results if check is None or r.check_id == check]


def results_para(*texts: str, extra=()):
    return [("s3", "results", list(texts)), *extra]


def outcomes(sections=None, tables=None, check=None):
    return [r.outcome for r in run(sections, tables, check)]


# --- rounding rule (7.1) ---------------------------------------------------------------------------------


@pytest.mark.parametrize("reported,decimals,interval,ok", [
    (0.05, 2, (0.0502, 0.0502), True),    # 0.0502 rounds to .05
    (0.04, 2, (0.0502, 0.0502), False),
    (0.054, 2, (0.0502, 0.0502), True),   # right at the rounding edge .055 - .0502 = .0048 <= .005
    (0.056, 2, (0.0502, 0.0502), False),
    (100.0, None, (100.9, 100.9), True),  # unknown decimals: 1% relative tolerance
    (100.0, None, (102.0, 102.0), False),
])
def test_consistent_follows_the_half_unit_rule(reported, decimals, interval, ok):
    assert consistent(reported, decimals, interval, NUM) is ok


def test_input_interval_and_propagation_cover_rounded_inputs():
    lo, hi = input_interval(6.1, 1, NUM)
    assert lo == pytest.approx(6.05, abs=1e-6) and hi == pytest.approx(6.15, abs=1e-6)
    a, b = propagate(lambda x, y: x - y, [(6.05, 6.15), (0.95, 1.05)])
    assert (a, b) == pytest.approx((5.0, 5.2))


# --- K-S01 -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text,expected", [
    ("The effect was significant, t(58) = 2.25, p = .028.", "pass"),
    ("The effect was significant, t(58) = 2.25, p = .008.", "fail"),
    ("The effect was significant, t(58) = 2.00, p = .05.", "pass"),     # rounding interval
    ("The effect was significant, t(58) = 2.00, p = .04.", "fail"),
    ("The effect was large, t(58) = 5.5, p < .001.", "pass"),
    ("The effect was null, t(58) = 1.0, p < .05.", "fail"),
    ("A one-tailed test gave t(58) = 2.25, p = .014.", "pass"),          # halved p accepted when stated
    ("A two-tailed test gave t(58) = 2.25, p = .014.", "fail"),
    ("The test gave F(2, 57) = 4.10, p = .022.", "pass"),
    ("The test gave χ²(1) = 5.2, p = .023.", "pass"),
    ("The test gave r(58) = .30, p = .019.", "pass"),
    ("The test gave t = 2.25, p = .028.", "not_applicable"),             # no df: never guess
])
def test_k_s01_p_value_recomputation(text, expected):
    assert outcomes(results_para(text), check="K-S01") == [expected]


def test_k_s01_marks_a_significance_decision_error():
    (r,) = run(results_para("The test gave t(58) = 1.00, p = .03."), check="K-S01")
    assert r.outcome == "fail" and r.recomputed["decision_error"] is True
    (r,) = run(results_para("The test gave t(58) = 2.25, p = .008."), check="K-S01")
    assert r.recomputed["decision_error"] is False
    assert "two-tailed p for t(58) = 2.25 is .028" in r.reason


# --- K-S02 -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("text,expected", [
    ("The difference was 6.1 points (95% CI [0.7, 11.6]).", "pass"),
    ("The difference was 6.1 points (95% CI [6.9, 12.3]).", "fail"),       # estimate outside
    ("The difference was 6.1 points (95% CI [0.7, 15.0]).", "fail"),       # asymmetric
    ("The odds ratio was 2.0 (95% CI [1.0, 4.0]).", "pass"),               # symmetric on the log scale
    ("The odds ratio was 2.0 (95% CI [1.0, 3.0]).", "fail"),
    ("Scores were 6.1 (95% CI [0.7, 15.0]).", "pass"),                      # unknown measure: no symmetry test
])
def test_k_s02_estimate_versus_confidence_interval(text, expected):
    assert outcomes(results_para(text), check="K-S02") == [expected]


def test_k_s02_p_implied_by_the_interval_needs_the_df_in_the_same_text():
    ok = "Difference 6.1 points (95% CI [0.7, 11.6]), t(58) = 2.25, p = .028."
    bad = "Difference 6.1 points (95% CI [0.7, 11.6]), t(58) = 2.25, p = .0001."
    assert outcomes(results_para(ok), check="K-S02") == ["pass"]
    (r,) = run(results_para(bad), check="K-S02")
    assert r.outcome == "fail" and "implies p between" in r.reason


# --- K-S03 GRIM and K-S04 percentages ------------------------------------------------------------------------


def table_n(mean_cell="4.27 (1.62)"):
    return [("1", [["Group", "n", "Mean (SD)"], ["Control", "30", "70.0 (11.0)"], ["Treatment", "30", "76.1 (10.1)"]]),
            ("2", [["Outcome", "Control", "Treatment"], ["Symptom count, mean (SD)", mean_cell, "2.60 (1.33)"]])]


@pytest.mark.parametrize("cell,expected", [("4.27 (1.62)", "pass"), ("4.28 (1.62)", "fail"), ("4.30 (1.62)", "pass")])
def test_k_s03_grim(cell, expected):
    assert outcomes(tables=table_n(cell), check="K-S03")[0] == expected


def test_k_s03_is_not_applicable_when_the_test_is_uninformative():
    t = [("1", [["Group", "n", "Symptom count, mean (SD)"], ["Control", "300", "4.2 (1.6)"]])]
    assert outcomes(tables=t, check="K-S03") == ["not_applicable"]


def test_k_s03_ignores_non_integer_measures():
    assert outcomes(tables=table_n(), check="K-S03") == ["pass", "pass"]  # only the symptom-count row
    t = [("1", [["Group", "n", "Mean (SD)"], ["Control", "30", "70.1 (11.0)"]])]
    assert outcomes(tables=t, check="K-S03") == []


@pytest.mark.parametrize("cell,expected", [("22 (73.3%)", "pass"), ("22 (83.3%)", "fail"), ("22 (73%)", "pass")])
def test_k_s04_percentage_in_a_table_cell(cell, expected):
    t = [("1", [["Group", "n", "Mean (SD)"], ["Control", "30", "70.0 (11.0)"]]),
         ("2", [["Outcome", "Control"], ["Responders, n (%)", cell]])]
    assert outcomes(tables=t, check="K-S04") == [expected]


@pytest.mark.parametrize("text,expected", [("22 of 30 (73.3%) responded.", "pass"),
                                           ("22 of 30 (63.3%) responded.", "fail")])
def test_k_s04_percentage_in_text(text, expected):
    assert outcomes(results_para(text), check="K-S04") == [expected]


# --- K-S05 -----------------------------------------------------------------------------------------------


def methods(design: str, extra: str = ""):
    return ("s2", "methods", [f"Adults (N = 60) were compared with an {design} t-test. {extra}".strip()])


@pytest.mark.parametrize("design,df,expected", [("independent-samples", 58, "pass"), ("independent-samples", 59, "fail"),
                                                ("paired", 59, "pass"), ("paired", 58, "fail")])
def test_k_s05_degrees_of_freedom_follow_the_declared_design(design, df, expected):
    sections = [methods(design), *results_para(f"We found t({df}) = 2.25, p = .03.")]
    assert outcomes(sections, check="K-S05") == [expected]


def test_k_s05_defers_to_the_authors_when_exclusions_are_documented():
    sections = [methods("independent-samples", "Two participants were excluded."),
                *results_para("We found t(54) = 2.25, p = .03.")]
    assert outcomes(sections, check="K-S05") == ["not_applicable"]


def test_k_s05_needs_a_single_stated_total():
    sections = [("s2", "methods", ["Adults (N = 60) and later (N = 58) were compared."]),
                *results_para("We found t(58) = 2.25, p = .03.")]
    assert outcomes(sections, check="K-S05") == ["not_applicable"]


# --- K-S06 / K-S07 / K-S08 ------------------------------------------------------------------------------------

GROUPS = [("1", [["Group", "n", "Mean (SD)"], ["Control", "30", "70.0 (11.0)"], ["Treatment", "30", "76.1 (10.1)"]])]


@pytest.mark.parametrize("t,expected", [("2.25", "pass"), ("2.24", "pass"), ("4.00", "fail")])
def test_k_s06_t_from_summary_statistics(t, expected):
    sections = results_para(f"Groups differed, t(58) = {t}, p = .03.")
    assert outcomes(sections, GROUPS, check="K-S06") == [expected]


def test_k_s06_never_fails_when_two_tables_could_be_the_source():
    tables = GROUPS + [("2", [["Group", "n", "Mean (SD)"], ["Control", "30", "50.0 (5.0)"], ["Treatment", "30", "51.0 (5.0)"]])]
    sections = results_para("Groups differed, t(58) = 4.00, p = .03.")
    assert outcomes(sections, tables, check="K-S06") == ["not_applicable"]


@pytest.mark.parametrize("d,expected", [("0.58", "pass"), ("0.90", "fail")])
def test_k_s07_effect_size(d, expected):
    sections = results_para(f"Groups differed, t(58) = 2.25, p = .028, Cohen's d = {d}.")
    assert outcomes(sections, GROUPS, check="K-S07") == [expected]


def test_k_s08_plausibility_from_stated_range():
    ok = [("1", [["Group", "n", "Mean", "SD", "Min", "Max"], ["Control", "30", "5.0", "2.0", "1", "10"]])]
    bad_mean = [("1", [["Group", "n", "Mean", "SD", "Min", "Max"], ["Control", "30", "12.0", "2.0", "1", "10"]])]
    bad_sd = [("1", [["Group", "n", "Mean", "SD", "Min", "Max"], ["Control", "30", "5.0", "6.0", "1", "10"]])]
    assert outcomes(tables=ok, check="K-S08") == ["pass"]
    assert outcomes(tables=bad_mean, check="K-S08") == ["fail"]
    assert outcomes(tables=bad_sd, check="K-S08") == ["fail"]


# --- K-A01 -----------------------------------------------------------------------------------------------


def test_k_a01_flags_conflicting_totals_and_names_both_mentions():
    sections = [("abstract", "abstract", ["We randomized 60 adults."]),
                ("s2", "methods", ["Participants (N = 58) were analyzed."])]
    (r,) = run(sections, check="K-A01")
    assert r.outcome == "fail" and len(r.reported["evidence"]) == 2


def test_k_a01_does_not_fail_when_exclusions_are_documented():
    sections = [("abstract", "abstract", ["We randomized 60 adults."]),
                ("s2", "methods", ["Participants (N = 58) were analyzed after two dropouts were excluded."])]
    assert outcomes(sections, check="K-A01") == ["not_applicable"]


def test_k_a01_group_sizes_in_tables_must_agree_with_the_text_per_group():
    sections = results_para("There were 28 participants per group.")
    assert outcomes(sections, GROUPS, check="K-A01") == ["fail"]
    assert outcomes(results_para("There were 30 participants per group."), GROUPS, check="K-A01") == []


# --- K-A02 -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("total,expected", [("60", "pass"), ("62", "fail")])
def test_k_a02_table_totals(total, expected):
    t = [("1", [["Group", "n", "Events"], ["Control", "30", "5"], ["Treatment", "30", "7"], ["Total", total, "12"]])]
    res = run(tables=t, check="K-A02")
    assert [r.outcome for r in res][0] == expected
    assert res[1].outcome == "pass"  # the Events column sums to 12


# --- K-A03 -----------------------------------------------------------------------------------------------

RESULTS = "The difference was 6.1 points (95% CI [0.7, 11.6]), t(58) = 2.25, p = .028."


@pytest.mark.parametrize("abstract,expected", [
    ("Coaching helped (95% CI [0.7, 11.6], p = .028).", ["pass", "pass"]),
    ("Coaching helped (p = 0.028).", ["pass"]),                                  # notation only
    ("Coaching helped (p < .05).", ["pass"]),                                    # inequality satisfied
    ("Coaching helped (p = .008).", ["fail"]),
    ("Coaching helped (95% CI [0.7, 15.0]).", ["fail"]),
    ("The difference was 3.0 points.", ["fail"]),
    ("The difference was 6.1 points.", ["pass"]),
])
def test_k_a03_abstract_against_results(abstract, expected):
    sections = [("abstract", "abstract", [abstract]), ("s3", "results", [RESULTS])]
    assert outcomes(sections, check="K-A03") == expected


def test_k_a03_marks_an_abstract_headline_as_critical_and_asks_instead_of_failing_when_ambiguous():
    sections = [("abstract", "abstract", ["Coaching helped (p = .3)."]),
                ("s3", "results", ["First, p = .028. Second, p = .41."])]
    (r,) = run(sections, check="K-A03")
    assert r.outcome == "not_applicable"
    sections = [("abstract", "abstract", ["Coaching helped (p = .3)."]), ("s3", "results", ["Only, p = .028."])]
    (r,) = run(sections, check="K-A03")
    assert r.outcome == "fail" and r.reported["location"] == "abstract"


# --- a failing check never takes the paper down ----------------------------------------------------------------


def test_every_result_has_a_reason_and_targets_that_resolve():
    idx = index_of(sections=results_para(RESULTS), tables=GROUPS)
    for r in run_stat_checks(idx, CFG):
        assert r.reason
        for loc in r.targets:
            assert idx.get_unit(loc.canonical) is not None


# --- negative effects: the sign may be carried by a word ("8.3 points lower") ------------------------------------


@pytest.mark.parametrize("text,expected", [
    ("The score was 8.3 points lower (95% CI [-14.9, -1.6]).", "pass"),                 # word carries the sign
    ("The score was -8.3 points lower (95% CI [-14.9, -1.6]).", "pass"),                # signed form
    ("The difference was -8.3 points (95% CI [-14.9, -1.6]).", "pass"),
    ("The difference was -8.3 points (95% CI [-7.0, 2.0]).", "fail"),                   # signed estimate outside
    ("The score was 8.3 points lower (95% CI [-7.0, -1.0]).", "fail"),                  # wording says negative, outside
    ("The score fell by 8.3 (95% CI [-14.9, -1.6]).", "not_applicable"),                # unsigned, no negative word: ask
    ("The score was 8.3 points lower (95% CI [1.6, 14.9]).", "pass"),                   # magnitude convention
])
def test_k_s02_sign_carried_by_a_word_never_gives_a_false_failure(text, expected):
    assert outcomes(results_para(text), check="K-S02") == [expected]


def test_k_a03_compares_a_worded_negative_abstract_effect_with_the_signed_results():
    results = "The difference was -8.3 points (95% CI [-14.9, -1.6]), t(58) = -2.50, p = .015."
    sections = lambda a: [("abstract", "abstract", [a]), ("s3", "results", [results])]  # noqa: E731
    assert outcomes(sections("Well-being was 8.3 points lower with coaching."), check="K-A03") == ["pass"]
    assert outcomes(sections("Well-being was 3.0 points lower with coaching."), check="K-A03") == ["fail"]
