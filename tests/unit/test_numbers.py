import pytest

from sei.ingest.numbers import parse_numbers


def _by_label(text):
    return {(n.label, n.raw): n for n in parse_numbers(text)}


@pytest.mark.parametrize("text", [
    "p < .05", "p = 0.003", "n = 120", "t(28) = 2.31", "F(2, 57) = 4.1", "χ²(1) = 5.2",
    "95% CI [1.2, 3.4]", "74.2 ± 6.1", "Mean = 74.2 (SD = 6.1)", "45.5% of 1,234 people", "Table 2 shows −3.2",
    "r = −.32, 0,05 and 2,31", "OR = 1.5; d = 0.52", "P01 S1 H2O v1.2.3",
])
def test_every_span_indexes_the_raw_token_exactly(text):
    for n in parse_numbers(text):
        assert text[n.span[0]:n.span[1]] == n.raw


def test_p_with_comparator_and_leading_dot():
    (n,) = [x for x in parse_numbers("p < .05") if x.label == "p"]
    assert (n.value, n.comparator, n.decimals, n.raw) == (0.05, "<", 2, ".05")


def test_p_equals_decimal():
    (n,) = [x for x in parse_numbers("p = 0.003") if x.label == "p"]
    assert (n.value, n.comparator, n.decimals) == (0.003, "=", 3)


def test_sample_size():
    (n,) = [x for x in parse_numbers("n = 120") if x.label == "n"]
    assert (n.value, n.decimals) == (120.0, 0)
    assert any(x.label == "n" and x.value == 60 for x in parse_numbers("N = 60"))


def test_t_statistic_carries_df_and_df_is_also_a_number():
    nums = parse_numbers("t(28) = 2.31")
    t = next(x for x in nums if x.label == "t")
    assert (t.value, t.df, t.decimals) == (2.31, [28.0], 2)
    assert any(x.label == "df" and x.value == 28 for x in nums)


def test_f_statistic_with_two_df():
    f = next(x for x in parse_numbers("F(2, 57) = 4.1") if x.label == "F")
    assert (f.value, f.df) == (4.1, [2.0, 57.0])


def test_chi_square_symbol_normalized_label():
    c = next(x for x in parse_numbers("χ²(1) = 5.2") if x.label == "chi2")
    assert (c.value, c.df) == (5.2, [1.0])


def test_confidence_interval_level_and_bounds():
    nums = {x.label: x for x in parse_numbers("95% CI [1.2, 3.4]")}
    assert (nums["ci_level"].value, nums["ci_level"].unit) == (95.0, "%")
    assert (nums["ci_low"].value, nums["ci_high"].value) == (1.2, 3.4)


def test_ci_with_negative_bound_and_to_separator():
    nums = {x.label: x for x in parse_numbers("95% CI −1.5 to 0.5".replace("CI ", "CI (") + ")")}
    assert (nums["ci_low"].value, nums["ci_high"].value) == (-1.5, 0.5)


def test_plus_minus_pair():
    nums = {x.label: x for x in parse_numbers("74.2 ± 6.1")}
    assert (nums["pm_value"].value, nums["pm_spread"].value) == (74.2, 6.1)


def test_mean_sd_in_text():
    nums = {x.label: x for x in parse_numbers("Mean = 74.2 (SD = 6.1)")}
    assert (nums["mean"].value, nums["sd"].value) == (74.2, 6.1)


def test_percentages_carry_unit():
    (n,) = parse_numbers("45.5% responded")
    assert (n.value, n.unit, n.decimals) == (45.5, "%", 1)


def test_unicode_minus_is_normalized():
    (n,) = parse_numbers("a change of −3.2 points")
    assert n.value == -3.2


def test_thousands_separator_and_decimal_comma():
    assert parse_numbers("1,234")[0].value == 1234.0
    assert parse_numbers("1,234,567")[0].value == 1234567.0
    assert parse_numbers("1,234.5")[0].value == 1234.5
    comma = parse_numbers("p = 0,003")
    p = next(x for x in comma if x.label == "p")
    assert (p.value, p.decimals) == (0.003, 3)
    assert parse_numbers("2,31")[0].value == 2.31
    assert parse_numbers("0,234")[0].value == 0.234  # a leading zero cannot start a thousands group


def test_hyphen_between_numbers_is_a_range_not_a_negative():
    assert [n.value for n in parse_numbers("10-15 items")] == [10.0, 15.0]


def test_identifiers_and_reference_numbers_are_not_data():
    assert parse_numbers("P01 and S1 in Table 2, Figure 3, Section 4.1") == []


def test_decimal_dot_after_sentence_end_is_not_consumed():
    (n,) = [x for x in parse_numbers("The sample was n = 60.") if x.label == "n"]
    assert n.raw == "60"


def test_p_equals_and_less_than_variants_equivalent():
    a = next(x for x in parse_numbers("p<.001") if x.label == "p")
    b = next(x for x in parse_numbers("p < 0.001") if x.label == "p")
    assert (a.value, a.comparator) == (b.value, b.comparator) == (0.001, "<")
    assert a.decimals == b.decimals == 3  # decoy notation changes nothing a check depends on


def test_odds_ratio_and_effect_size_names():
    labels = {x.label for x in parse_numbers("OR = 1.5; Cohen's d = 0.52; SD = 6.1")}
    assert {"or", "d", "sd"} <= labels


def test_numbers_are_sorted_by_position():
    spans = [n.span[0] for n in parse_numbers("n = 12, p = .03, 4.5%")]
    assert spans == sorted(spans)
