"""S4a statistical checks K-S01 .. K-S08 (plan 7.2). Pure functions of a PaperView; no model is consulted.

Every comparison follows the rounding rule of plan 7.1 (`rounding.py`): inputs are widened to their rounding
ranges and the reported value passes if it lies anywhere in the resulting interval. A check that cannot be
attributed with confidence returns `not_applicable` with the reason, or nothing when the pattern is absent.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable

from scipy import stats as sps

from sei.checks.evidence import cell_evidence, fmt_p_value, make_result, text_evidence
from sei.checks.rounding import Interval, consistent, half_ulp, input_interval, propagate
from sei.checks.sample import consensus_total
from sei.checks.view import (
    Num, PaperView, StatReport, Summary, cell_count_pct, cell_int, cell_mean_sd, decimals_of, norm_label,
)
from sei.models import CheckResult
from sei.models.source import ParsedNumber

_STAT_SYMBOL = {"t": "t", "F": "F", "chi2": "χ²", "z": "z", "r": "r"}
_NEEDED_DF = {"t": 1, "F": 2, "chi2": 1, "r": 1, "z": 0}
_RATIO_LABELS = {"or", "hr", "rr"}
_ESTIMATE_LABELS = {None, "or", "hr", "rr", "d", "g", "beta", "mean", "pm_value"}
_DIFF_WORDS = re.compile(r"difference|\bmean\b|higher|lower|greater|\bless\b|change|increase|decrease|reduction|"
                         r"\bgain\b|\bloss\b|improv|\bdiff\b", re.IGNORECASE)
_NEG_WORDS = re.compile(r"\b(lower|less|fewer|smaller|decreas\w*|reduc\w*|declin\w*|drop\w*)\b", re.IGNORECASE)
_RATIO_WORDS = re.compile(r"odds ratio|hazard ratio|risk ratio|relative risk|rate ratio", re.IGNORECASE)


def stat_name(s: ParsedNumber) -> str:
    sym = _STAT_SYMBOL[s.label or "t"]
    df = ", ".join(f"{d:g}" for d in s.df)
    return f"{sym}({df}) = {s.raw}" if df else f"{sym} = {s.raw}"


def p_text(p: ParsedNumber) -> str:
    return f"p {p.comparator or '='} {p.raw}"


def _tol(decimals: int | None, value: float, view: PaperView) -> float:
    return half_ulp(decimals, value, view.cfg.numeric)


# --- K-S01 ---------------------------------------------------------------------------------------


def p_from_statistic(label: str, value: float, df: list[float]) -> float | None:
    """Two-tailed p (one-tailed for F and chi-square) for a test statistic, or None if df are missing."""
    a = abs(value)
    if label == "t" and df:
        return float(2 * sps.t.sf(a, df[0]))
    if label == "z":
        return float(2 * sps.norm.sf(a))
    if label == "F" and len(df) >= 2:
        return float(sps.f.sf(a, df[0], df[1]))
    if label == "chi2" and df:
        return float(sps.chi2.sf(a, df[0]))
    if label == "r" and df and a < 1:
        return float(2 * sps.t.sf(a * math.sqrt(df[0] / (1 - a * a)), df[0]))
    return None


def p_interval(s: ParsedNumber, view: PaperView) -> Interval | None:
    """Range of p over the rounding range of the reported statistic."""
    lo, hi = input_interval(s.value, s.decimals, view.cfg.numeric)
    one_sided_dist = s.label in ("F", "chi2")
    a_lo = max(lo, 0.0) if one_sided_dist or lo > 0 else (0.0 if lo <= 0 <= hi else min(abs(lo), abs(hi)))
    a_hi = max(abs(lo), abs(hi))
    p_hi = p_from_statistic(s.label or "", a_lo, s.df)
    p_lo = p_from_statistic(s.label or "", a_hi, s.df)
    if p_hi is None or p_lo is None:
        return None
    return (min(p_lo, p_hi), max(p_lo, p_hi))


def _p_consistent(p: ParsedNumber, rng: Interval, view: PaperView) -> bool:
    tol = _tol(p.decimals, p.value, view)
    cmp = p.comparator or "="
    if cmp == "=":
        return rng[0] - tol <= p.value <= rng[1] + tol
    if cmp in ("<", "<="):
        return rng[0] <= p.value + tol
    return rng[1] >= p.value - tol  # ">" and ">="


def _significant(p: ParsedNumber, alpha: float) -> bool | None:
    cmp = p.comparator or "="
    if cmp in ("<", "<="):
        return True if p.value <= alpha else None
    if cmp == "=":
        return p.value < alpha
    return False if p.value >= alpha else None


def k_s01(view: PaperView) -> list[CheckResult]:
    out: list[CheckResult] = []
    for rep in view.stats:
        s, p = rep.stat, rep.p
        if p is None:
            continue
        ev = [text_evidence(rep.unit, {"stat": s, "p": p, **({"df": d} if (d := _df_number(rep.unit, s)) else {})})]
        label = s.label or "t"
        reported = {"statistic": stat_name(s), "p": p_text(p)}
        if len(s.df) < _NEEDED_DF[label]:
            out.append(make_result(view, "K-S01", "pvalue_recompute", ev, "not_applicable",
                                   f"The paper reports {stat_name(s)}, {p_text(p)} without the degrees of freedom "
                                   f"needed to recompute p.", reported))
            continue
        rng = p_interval(s, view)
        assert rng is not None
        alts = [rng]
        if view.one_sided_stated and label in ("t", "z", "r"):
            alts.append((rng[0] / 2, rng[1] / 2))
        ok = any(_p_consistent(p, a, view) for a in alts)
        nominal = p_from_statistic(label, s.value, s.df)
        assert nominal is not None
        recomputed = {"p_two_tailed": nominal, "p_range": list(rng)}
        tolerance = {"rule": "plan 7.1", "p_decimals": p.decimals, "statistic_decimals": s.decimals}
        if ok:
            out.append(make_result(view, "K-S01", "pvalue_recompute", ev, "pass",
                                   f"The p reported with {stat_name(s)} is consistent with the recomputed p "
                                   f"{fmt_p_value(nominal)}.", reported, recomputed, tolerance))
            continue
        sig_rep = _significant(p, view.alpha)
        flip = sig_rep is not None and ((sig_rep and rng[0] >= view.alpha) or (not sig_rep and rng[1] < view.alpha))
        recomputed["decision_error"] = bool(flip)
        reason = (f"The paper reports {stat_name(s)}, {p_text(p)}. The {'' if label in ('F', 'chi2') else 'two-tailed '}"
                  f"p for {stat_name(s)} is {fmt_p_value(nominal)}.")
        if flip:
            reason += f" The two values fall on different sides of the significance level {view.alpha:g}."
        out.append(make_result(view, "K-S01", "pvalue_recompute", ev, "fail", reason, reported, recomputed, tolerance))
    return out


def _df_number(unit, s: ParsedNumber) -> ParsedNumber | None:
    """The parsed df number that belongs to statistic `s` (first df label before it), if any."""
    cands = [n for n in unit.numbers if n.label == "df" and n.span[1] <= s.span[0] and s.span[0] - n.span[1] <= 20]
    return cands[-1] if cands else None


# --- K-S02 ---------------------------------------------------------------------------------------


def _estimate_before(rep_unit, cut: int) -> ParsedNumber | None:
    text = rep_unit.text
    best = None
    for n in rep_unit.numbers:
        if n.span[1] > cut:
            break
        if n.label in _ESTIMATE_LABELS:
            best = n
    if best is None:
        return None
    between = text[best.span[1]:cut]
    if len(between) > 90 or re.search(r"\d", between) or re.search(r"[.?!]\s", between):
        return None
    return best


def k_s02(view: PaperView) -> list[CheckResult]:
    out: list[CheckResult] = []
    num = view.cfg.numeric
    for u in view.units:
        if u.kind not in ("paragraph", "caption"):
            continue
        lows = [n for n in u.numbers if n.label == "ci_low"]
        for lo_n in lows:
            hi_n = next((n for n in u.numbers if n.label == "ci_high" and n.span[0] > lo_n.span[1]), None)
            if hi_n is None:
                continue
            level_n = next((n for n in reversed(u.numbers) if n.label == "ci_level" and n.span[1] < lo_n.span[0]
                            and lo_n.span[0] - n.span[1] < 30), None)
            ci_pos = u.text.rfind("CI", 0, lo_n.span[0])
            if ci_pos == -1:
                ci_pos = u.text.lower().rfind("confidence interval", 0, lo_n.span[0])
            cut = min(x for x in (level_n.span[0] if level_n else None, ci_pos if ci_pos != -1 else None)
                      if x is not None) if (level_n or ci_pos != -1) else lo_n.span[0]
            est = _estimate_before(u, cut)
            if est is None:
                continue  # no estimate attached to this interval: nothing to check
            prev_sentence = u.text.rfind(". ", 0, est.span[0])
            seg_start = prev_sentence + 2 if prev_sentence != -1 else 0
            seg = u.text[seg_start:cut]
            kind = ("ratio" if est.label in _RATIO_LABELS or _RATIO_WORDS.search(seg)
                    else "difference" if _DIFF_WORDS.search(seg) else "unknown")
            named = {"estimate": est, "ci_low": lo_n, "ci_high": hi_n}
            p_n = next((n for n in u.numbers if n.label == "p" and hi_n.span[1] <= n.span[0] <= hi_n.span[1] + 40),
                       None)
            ev = [text_evidence(u, {**named, **({"p": p_n} if p_n else {})})]
            e_val = est.value
            if e_val > 0 and not re.search(r"[-\u2212]", est.raw) and hi_n.value < 0:
                # "8.3 points lower (95% CI [-14.9, -1.6])": the sign is carried by a word, not by the number
                if _NEG_WORDS.search(u.text[max(0, est.span[0] - 40):cut]):
                    e_val = -e_val
                else:
                    out.append(make_result(
                        view, "K-S02", "ci_consistency", ev, "not_applicable",
                        f"The estimate {est.raw} is printed without a sign while its interval [{lo_n.raw}, {hi_n.raw}] "
                        f"is negative, so the direction of the estimate cannot be attributed with confidence."))
                    continue
            e_i, l_i, h_i = (input_interval(v_, n.decimals, num) for v_, n in
                             ((e_val, est), (lo_n.value, lo_n), (hi_n.value, hi_n)))
            problems: list[str] = []
            recomputed: dict = {"checks": []}
            if e_i[1] < l_i[0] or e_i[0] > h_i[1]:
                problems.append(f"The estimate {est.raw} lies outside its confidence interval "
                                f"[{lo_n.raw}, {hi_n.raw}].")
            recomputed["checks"].append("estimate_within_interval")
            if kind == "difference":
                wl = (e_i[0] - l_i[1], e_i[1] - l_i[0])
                wh = (h_i[0] - e_i[1], h_i[1] - e_i[0])
                recomputed["checks"].append("interval_symmetry")
                if wl[1] < wh[0] or wh[1] < wl[0]:
                    problems.append(f"The interval [{lo_n.raw}, {hi_n.raw}] is not symmetric around the estimate "
                                    f"{est.raw} beyond rounding (distances {est.value - lo_n.value:.4g} and "
                                    f"{hi_n.value - est.value:.4g}).")
            elif kind == "ratio" and min(est.value, lo_n.value, hi_n.value) > 0:
                ln = math.log
                wl = propagate(lambda e, lo: ln(e) - ln(lo), [e_i, l_i])
                wh = propagate(lambda e, hi: ln(hi) - ln(e), [e_i, h_i])
                recomputed["checks"].append("interval_symmetry_log")
                if wl[1] < wh[0] or wh[1] < wl[0]:
                    problems.append(f"The interval [{lo_n.raw}, {hi_n.raw}] is not symmetric around the ratio "
                                    f"{est.raw} on the log scale beyond rounding.")
            # p implied by the interval, only when the same text gives the test's degrees of freedom
            t_rep = next((r for r in view.stats if r.unit is u and r.stat.label == "t" and r.stat.df), None)
            if (kind == "difference" and p_n is not None and (p_n.comparator or "=") == "=" and t_rep is not None
                    and level_n is not None and 50 <= level_n.value < 100):
                df = t_rep.stat.df[0]
                crit = float(sps.t.ppf(1 - (1 - level_n.value / 100) / 2, df))
                se = propagate(lambda lo, hi: (hi - lo) / (2 * crit), [l_i, h_i])
                if se[0] > 0:
                    ratio_rng = propagate(lambda e, s_: abs(e) / s_, [e_i, se])
                    rng = (float(2 * sps.t.sf(ratio_rng[1], df)), float(2 * sps.t.sf(ratio_rng[0], df)))
                    recomputed["checks"].append("p_implied_by_interval")
                    recomputed["p_implied_range"] = list(rng)
                    if not consistent(p_n.value, p_n.decimals, rng, num):
                        problems.append(f"The interval implies p between {fmt_p_value(rng[0])} and "
                                        f"{fmt_p_value(rng[1])}, but the paper reports {p_text(p_n)}.")
            reported = {"estimate": e_val, "ci_low": lo_n.value, "ci_high": hi_n.value, "measure": kind}
            if problems:
                out.append(make_result(view, "K-S02", "ci_consistency", ev, "fail", " ".join(problems), reported,
                                       recomputed, {"rule": "plan 7.1"}))
            else:
                out.append(make_result(view, "K-S02", "ci_consistency", ev, "pass",
                                       f"The estimate {est.raw} and its interval [{lo_n.raw}, {hi_n.raw}] are "
                                       f"mutually consistent.", reported, recomputed, {"rule": "plan 7.1"}))
    return out


# --- K-S03 GRIM and K-S04 percentages ----------------------------------------------------------------

_INTEGER_MEASURE = re.compile(r"\bcount\b|\bcounts\b|number of|no\. of|\bitems?\b|\bepisodes?\b|\bsymptoms?\b",
                              re.IGNORECASE)


def k_s03(view: PaperView) -> list[CheckResult]:
    out: list[CheckResult] = []
    num = view.cfg.numeric
    for s in view.summaries:
        c = s.cell
        if not _INTEGER_MEASURE.search(f"{c.row_label} {c.column_header}") or s.mean.decimals < 1:
            continue
        ev = [cell_evidence(c, {"mean": s.mean.value, "sd": s.sd.value}),
              *[cell_evidence(nc, {"n": float(s.n)}) for nc in s.n_cells]]
        reported = {"mean": s.mean.value, "n": s.n, "group": s.group, "outcome": s.outcome}
        if 10 ** s.mean.decimals <= s.n:
            out.append(make_result(view, "K-S03", "grim", ev, "not_applicable",
                                   f"GRIM is not informative for n = {s.n} and {s.mean.decimals} decimals.", reported))
            continue
        h = 0.5 * 10 ** -s.mean.decimals + num.rounding_epsilon
        k0 = round(s.mean.value * s.n)
        ok = any(abs(k / s.n - s.mean.value) <= h for k in (k0 - 1, k0, k0 + 1))
        if ok:
            out.append(make_result(view, "K-S03", "grim", ev, "pass",
                                   f"A mean of {s.mean.raw} is possible for n = {s.n} integer values.", reported,
                                   {"nearest_sum": k0, "nearest_mean": k0 / s.n}))
        else:
            lower, upper = math.floor(s.mean.value * s.n) / s.n, math.ceil(s.mean.value * s.n) / s.n
            out.append(make_result(
                view, "K-S03", "grim", ev, "fail",
                f"The paper reports a mean of {s.mean.raw} for {s.group} on {s.outcome} with n = {s.n}. "
                f"No set of {s.n} integer values has that mean; the nearest possible means are "
                f"{lower:.{s.mean.decimals + 1}f} and {upper:.{s.mean.decimals + 1}f}.", reported,
                {"nearest_possible": [lower, upper]}, {"decimals": s.mean.decimals}))
    return out


_COUNT_OF = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+)\s*(?:of|/)\s*(\d{1,3}(?:,\d{3})+|\d+)\s*\(\s*(\d*\.?\d+)\s*%\s*\)")


def _pct_ok(count: float, den: float, pct: Num | float, dec: int, view: PaperView) -> tuple[bool, float]:
    expected = 100.0 * count / den
    value = pct.value if isinstance(pct, Num) else pct
    return abs(expected - value) <= 0.5 * 10 ** -dec + view.cfg.numeric.rounding_epsilon, expected


def k_s04(view: PaperView) -> list[CheckResult]:
    out: list[CheckResult] = []
    for t in view.tables:
        for cell in t.data_cells():
            cp = cell_count_pct(cell)
            if cp is None:
                continue
            res = view.resolve_n(cell.column_header) or view.resolve_n(cell.row_label)
            if res is None:
                continue
            den, n_cells = res
            count, pct = cp
            ev = [cell_evidence(cell, {"count": count.value, "pct": pct.value}),
                  *[cell_evidence(nc, {"n": float(den)}) for nc in n_cells]]
            ok, expected = _pct_ok(count.value, den, pct, pct.decimals, view)
            reported = {"count": count.value, "denominator": den, "pct": pct.value}
            recomputed = {"pct": expected}
            if ok:
                out.append(make_result(view, "K-S04", "pct_vs_counts", ev, "pass",
                                       f"{count.raw} of {den} is {expected:.{pct.decimals}f}%, matching the "
                                       f"reported {pct.raw}%.", reported, recomputed))
            else:
                out.append(make_result(
                    view, "K-S04", "pct_vs_counts", ev, "fail",
                    f"The paper reports {count.raw} ({pct.raw}%) with a denominator of {den}. "
                    f"{count.raw} of {den} is {expected:.{pct.decimals}f}%.", reported, recomputed,
                    {"rule": "plan 7.1", "decimals": pct.decimals}))
    for u in view.text_units:
        for m in _COUNT_OF.finditer(u.text):
            nums = {k: next((n for n in u.numbers if n.span == m.span(i)), None)
                    for k, i in (("count", 1), ("denominator", 2), ("pct", 3))}
            if any(v is None for v in nums.values()):
                continue
            count, den, pct = (float(m.group(1).replace(",", "")), float(m.group(2).replace(",", "")),
                               float(m.group(3)))
            dec = len(m.group(3).split(".")[1]) if "." in m.group(3) else 0
            ok, expected = _pct_ok(count, den, pct, dec, view)
            ev = [text_evidence(u, nums)]  # type: ignore[arg-type]
            reported = {"count": count, "denominator": den, "pct": pct}
            if ok:
                out.append(make_result(view, "K-S04", "pct_vs_counts", ev, "pass",
                                       f"{m.group(1)} of {m.group(2)} is {expected:.{dec}f}%, matching the "
                                       f"reported {m.group(3)}%.", reported, {"pct": expected}))
            else:
                out.append(make_result(
                    view, "K-S04", "pct_vs_counts", ev, "fail",
                    f"The paper reports {m.group(1)} of {m.group(2)} ({m.group(3)}%). "
                    f"{m.group(1)} of {m.group(2)} is {expected:.{dec}f}%.", reported, {"pct": expected},
                    {"rule": "plan 7.1", "decimals": dec}))
    return out


# --- K-S05 degrees of freedom vs sample size --------------------------------------------------------------

_PAIRED = re.compile(r"\bpaired\b|\bone-sample\b|repeated[- ]measures?|within[- ]subjects?|related[- ]samples|"
                     r"\bdependent[- ]samples\b", re.IGNORECASE)
_INDEPENDENT = re.compile(r"\bindependent[- ](?:samples?|groups?)\b|two[- ]sample|\bunpaired\b|between[- ]groups?|"
                          r"\bstudent'?s t\b|equal variances", re.IGNORECASE)
_ANOVA = re.compile(r"\banova\b", re.IGNORECASE)
_NOT_ONE_WAY = re.compile(r"repeated|mixed|two-way|factorial|ancova|covariate|manova", re.IGNORECASE)


def _test_designs(view: PaperView) -> set[str]:
    designs = set()
    for u in view.text_units:
        if re.search(r"t[- ]?tests?", u.text, re.IGNORECASE):
            if _PAIRED.search(u.text):
                designs.add("paired")
            if _INDEPENDENT.search(u.text):
                designs.add("independent")
    return designs


def k_s05(view: PaperView) -> list[CheckResult]:
    out: list[CheckResult] = []
    total = consensus_total(view)
    designs = _test_designs(view)
    for rep in view.stats:
        s = rep.stat
        if s.label not in ("t", "F", "r") or len(s.df) < _NEEDED_DF[s.label]:
            continue
        ev = [text_evidence(rep.unit, {"stat": s, **({"df": d} if (d := _df_number(rep.unit, s)) else {})})]
        reported = {"statistic": stat_name(s), "df": s.df}

        def na(reason: str) -> None:
            out.append(make_result(view, "K-S05", "df_vs_n", ev, "not_applicable", reason, reported))

        if total is None:
            na("The paper does not state a single total sample size to compare the degrees of freedom with.")
            continue
        if s.label == "t":
            if not float(s.df[0]).is_integer():
                continue  # Welch-type fractional df: no exact expectation
            allowed = ({total - 2} if designs == {"independent"} else {total - 1} if designs == {"paired"}
                       else {total - 2, total - 1})
        elif s.label == "r":
            allowed = {total - 2}
        else:
            if not _ANOVA.search(view.full_text) or _NOT_ONE_WAY.search(view.full_text):
                na("The design of the F test is not stated as a one-way ANOVA, so no expected df can be derived.")
                continue
            allowed = {total - int(s.df[0]) - 1}
        got = s.df[-1] if s.label == "F" else s.df[0]
        if got in allowed:
            out.append(make_result(view, "K-S05", "df_vs_n", ev, "pass",
                                   f"The degrees of freedom of {stat_name(s)} match the stated N = {total}.",
                                   reported, {"expected_df": sorted(allowed)}))
        elif view.has_exclusions:
            na("The degrees of freedom differ from the value implied by the stated N, and the paper mentions "
               "exclusions or missing data that could explain this.")
        else:
            exp = " or ".join(f"{a}" for a in sorted(allowed))
            out.append(make_result(
                view, "K-S05", "df_vs_n", ev, "fail",
                f"The paper reports {stat_name(s)} for a total sample of N = {total}. The degrees of freedom "
                f"implied by that sample size are {exp}.", {**reported, "total_n": total},
                {"expected_df": sorted(allowed)}))
    return out


# --- K-S06 / K-S07 statistic and effect size from summary statistics ---------------------------------------


def _pairs(view: PaperView) -> list[tuple[Summary, Summary]]:
    out = []
    ss = view.summaries
    for i, a in enumerate(ss):
        for b in ss[i + 1:]:
            if (a.cell.unit.locator.table_id == b.cell.unit.locator.table_id
                    and a.cell.unit.locator.page == b.cell.unit.locator.page
                    and norm_label(a.outcome) == norm_label(b.outcome) and norm_label(a.group) != norm_label(b.group)):
                out.append((a, b))
    return out


def _t_ranges(a: Summary, b: Summary, view: PaperView) -> tuple[Interval, Interval]:
    num = view.cfg.numeric
    ranges = [input_interval(x.value, x.decimals, num) for x in (a.mean, b.mean, a.sd, b.sd)]
    n1, n2 = a.n, b.n

    def pooled(m1: float, m2: float, s1: float, s2: float) -> float:
        sp = math.sqrt(((n1 - 1) * s1 ** 2 + (n2 - 1) * s2 ** 2) / (n1 + n2 - 2))
        return abs(m1 - m2) / (sp * math.sqrt(1 / n1 + 1 / n2))

    def welch(m1: float, m2: float, s1: float, s2: float) -> float:
        return abs(m1 - m2) / math.sqrt(s1 ** 2 / n1 + s2 ** 2 / n2)

    def lower_zero(fn: Callable[..., float]) -> Interval:
        lo, hi = propagate(fn, ranges)
        # the sign of the mean difference may change inside the rounding box
        d_lo = ranges[0][0] - ranges[1][1]
        d_hi = ranges[0][1] - ranges[1][0]
        return (0.0 if d_lo <= 0 <= d_hi else lo, hi)

    return lower_zero(pooled), lower_zero(welch)


def _candidate_pairs(rep: StatReport, view: PaperView) -> list[tuple[Summary, Summary]]:
    """Summary pairs whose sample sizes fit the reported t's degrees of freedom."""
    if rep.stat.label != "t" or not rep.stat.df:
        return []
    df = rep.stat.df[0]
    return [(a, b) for a, b in _pairs(view) if abs(a.n + b.n - 2 - df) < 0.5
            or (not float(df).is_integer() and min(a.n, b.n) - 1 <= df <= a.n + b.n - 2)]


def _pair_evidence(a: Summary, b: Summary) -> list[dict]:
    ev: list[dict] = []
    for x in (a, b):
        ev.append(cell_evidence(x.cell, {"mean": x.mean.value, "sd": x.sd.value}))
        ev += [cell_evidence(nc, {"n": float(x.n)}) for nc in x.n_cells]
    return ev


def k_s06(view: PaperView) -> list[CheckResult]:
    """Reported t against the group summaries in the paper's tables.

    The statistic passes if any table fitting its df explains it. It fails only when exactly one table
    fits, because with several candidates code cannot tell which one the paper meant.
    """
    out: list[CheckResult] = []
    for rep in view.stats:
        s = rep.stat
        if s.label != "t" or not s.df or not _pairs(view):
            continue
        ev_t = text_evidence(rep.unit, {"stat": s, **({"df": d} if (d := _df_number(rep.unit, s)) else {})})
        cands = _candidate_pairs(rep, view)
        reported = {"statistic": stat_name(s), "t": s.value}
        if not cands:
            out.append(make_result(view, "K-S06", "t_from_summary", [ev_t], "not_applicable",
                                   f"No table of group means and SDs has sample sizes that fit {stat_name(s)}.",
                                   reported))
            continue
        ranges = [(pair, *_t_ranges(*pair, view)) for pair in cands]
        num = view.cfg.numeric
        hit = next((r for r in ranges if consistent(abs(s.value), s.decimals, r[1], num)
                    or consistent(abs(s.value), s.decimals, r[2], num)), None)
        if hit is not None:
            (a, b), pooled, welch = hit
            out.append(make_result(view, "K-S06", "t_from_summary", [ev_t, *_pair_evidence(a, b)], "pass",
                                   f"{stat_name(s)} is consistent with the group means, SDs and sizes in the table.",
                                   reported, {"t_pooled_range": list(pooled), "t_welch_range": list(welch)}))
        elif len(cands) == 1:
            (a, b), pooled, welch = ranges[0]
            out.append(make_result(
                view, "K-S06", "t_from_summary", [ev_t, *_pair_evidence(a, b)], "fail",
                f"The paper reports {stat_name(s)}. From the group summaries in the table "
                f"({a.group}: n = {a.n}, mean {a.mean.raw}, SD {a.sd.raw}; {b.group}: n = {b.n}, mean {b.mean.raw}, "
                f"SD {b.sd.raw}) the pooled t is {sum(pooled) / 2:.2f} and the Welch t is {sum(welch) / 2:.2f}.",
                reported, {"t_pooled_range": list(pooled), "t_welch_range": list(welch)}, {"rule": "plan 7.1"}))
        else:
            out.append(make_result(view, "K-S06", "t_from_summary", [ev_t], "not_applicable",
                                   f"{len(cands)} tables fit {stat_name(s)} and none reproduces it, so the "
                                   f"statistic cannot be attributed to one of them.", reported))
    return out


def k_s07(view: PaperView) -> list[CheckResult]:
    """Reported d or g against the group summaries; attribution as for K-S06 through the t in the same text."""
    out: list[CheckResult] = []
    num = view.cfg.numeric
    for u in view.text_units:
        rep = next((r for r in view.stats if r.unit is u and r.stat.label == "t"), None)
        cands = _candidate_pairs(rep, view) if rep else []
        for dn in (n for n in u.numbers if n.label in ("d", "g")):
            if not cands:
                continue
            name = "Cohen's d" if dn.label == "d" else "Hedges' g"
            scored = []
            for a, b in cands:
                ranges = [input_interval(x.value, x.decimals, num) for x in (a.mean, b.mean, a.sd, b.sd)]

                def effect(m1: float, m2: float, s1: float, s2: float, a=a, b=b, g=dn.label == "g") -> float:
                    sp = math.sqrt(((a.n - 1) * s1 ** 2 + (b.n - 1) * s2 ** 2) / (a.n + b.n - 2))
                    d = abs(m1 - m2) / sp
                    return d * (1 - 3 / (4 * (a.n + b.n - 2) - 1)) if g else d

                lo, hi = propagate(effect, ranges)
                crosses = ranges[0][0] - ranges[1][1] <= 0 <= ranges[0][1] - ranges[1][0]
                scored.append(((a, b), (0.0 if crosses else lo, hi)))
            reported = {"effect_size": dn.value, "kind": dn.label}
            hit = next((x for x in scored if consistent(abs(dn.value), dn.decimals, x[1], num)), None)
            if hit is not None:
                ev = [text_evidence(u, {"effect_size": dn}), *_pair_evidence(*hit[0])]
                out.append(make_result(view, "K-S07", "effect_size", ev, "pass",
                                       f"The reported {name} = {dn.raw} is consistent with the group summaries.",
                                       reported, {"range": list(hit[1])}))
            elif len(scored) == 1:
                ev = [text_evidence(u, {"effect_size": dn}), *_pair_evidence(*scored[0][0])]
                out.append(make_result(
                    view, "K-S07", "effect_size", ev, "fail",
                    f"The paper reports {name} = {dn.raw}. From the group summaries in the table the "
                    f"standardized mean difference is {sum(scored[0][1]) / 2:.2f}.", reported,
                    {"range": list(scored[0][1])}, {"rule": "plan 7.1"}))
    return out


# --- K-S08 plausibility of mean and SD -------------------------------------------------------------------


def _plain_num(cell) -> Num | None:
    if cell is None or not re.fullmatch(r"[-+]?\d*\.?\d+", cell.value.strip()):
        return None
    v = cell.value.strip()
    return Num(float(v), decimals_of(v), v)


def k_s08(view: PaperView) -> list[CheckResult]:
    """Mean outside the stated min-max range, or SD above the largest SD possible for that range."""
    out: list[CheckResult] = []
    num = view.cfg.numeric
    for t in view.tables:
        for r in sorted({c.row for c in t.data_cells()}):
            cells = t.row(r)
            by_header = {c.column_header.strip().lower(): c for c in cells}
            mn = _plain_num(by_header.get("min") or by_header.get("minimum"))
            mx = _plain_num(by_header.get("max") or by_header.get("maximum"))
            msd = next((c for c in cells if cell_mean_sd(c)), None)
            if msd is not None:
                mean, sd = cell_mean_sd(msd)  # type: ignore[misc]
                m_cell, sd_cell = msd, None
            else:
                m_cell, sd_cell = by_header.get("mean"), by_header.get("sd") or by_header.get("s.d.")
                mean, sd = _plain_num(m_cell), _plain_num(sd_cell)  # type: ignore[assignment]
            if mn is None or mx is None or mean is None:
                continue
            n_cell = next((c for c in cells if c.column_header.strip().lower() == "n" and cell_int(c)), None)
            n_res = view.resolve_n(m_cell.row_label)  # type: ignore[union-attr]
            n = cell_int(n_cell) if n_cell else (n_res[0] if n_res else None)
            ev = [cell_evidence(m_cell, {"mean": mean.value, **({"sd": sd.value} if sd else {})}),  # type: ignore[arg-type]
                  cell_evidence(by_header.get("min") or by_header["minimum"], {"min": mn.value}),
                  cell_evidence(by_header.get("max") or by_header["maximum"], {"max": mx.value})]
            lo, hi = mn.value, mx.value
            m_i = input_interval(mean.value, mean.decimals, num)
            problems = []
            if m_i[1] < lo or m_i[0] > hi:
                problems.append(f"The mean {mean.raw} lies outside the stated range [{mn.raw}, {mx.raw}].")
            if sd is not None and n and n > 1:
                sd_lo = input_interval(sd.value, sd.decimals, num)[0]

                def max_sd(m: float) -> float:
                    m = min(max(m, lo), hi)
                    return math.sqrt(max((m - lo) * (hi - m), 0.0) * n / (n - 1))

                best = max(max_sd(m_i[0]), max_sd(m_i[1]), max_sd(min(max((lo + hi) / 2, m_i[0]), m_i[1])))
                if sd_lo > best + 1e-9:
                    problems.append(f"The SD {sd.raw} exceeds the largest SD possible ({best:.3g}) for values "
                                    f"between {mn.raw} and {mx.raw} with that mean and n = {n}.")
            reported = {"mean": mean.value, "sd": sd.value if sd else None, "min": lo, "max": hi, "n": n}
            if problems:
                out.append(make_result(view, "K-S08", "plausibility", ev, "fail", " ".join(problems), reported))
            else:
                out.append(make_result(view, "K-S08", "plausibility", ev, "pass",
                                       "The mean and SD are possible for the stated range.", reported))
    return out


STAT_CHECKS = [k_s01, k_s02, k_s03, k_s04, k_s05, k_s06, k_s07, k_s08]
