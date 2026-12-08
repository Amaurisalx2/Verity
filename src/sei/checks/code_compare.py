"""S4c comparison of code output with the paper (plan 7.4 'Comparing outputs to the paper').

A reported value is `reproduced` when an output number with matching label context, or (for values with at
least two decimals) the same numeric value, lies within the rounding tolerance of plan 7.1. It is a
`mismatch` only when exactly one output number matches its label context and it differs. A value with no
counterpart is `not_found`, which is informational and never a failure. Stochastic code widens the
tolerance by the spread observed across repeated runs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sei.checks.rounding import half_ulp
from sei.config import NumericConfig
from sei.ingest.numbers import parse_numbers
from sei.models import SourceIndex, SourceUnit
from sei.models.source import ParsedNumber

_WORD = re.compile(r"[A-Za-z][A-Za-z0-9_]*")
_OWN = {"mean": {"mean", "m", "avg", "average"}, "sd": {"sd", "std", "stdev", "stddev"},
        "count": {"n", "count"}, "pct": {"pct", "percent", "percentage"}, "n": {"n", "count"},
        "t": {"t"}, "F": {"f"}, "chi2": {"chi2", "chisq", "chi"}, "z": {"z"}, "r": {"r"}, "p": {"p", "pvalue"},
        "d": {"d", "cohen", "cohens"}}
_STOP = {"group", "outcome", "table", "mean", "sd", "n", "pct", "percent", "total", "the", "of", "and", "by", "in"}
_TARGET_LABELS = {"mean", "sd", "count", "pct", "t", "F", "chi2", "z", "r", "p", "d"}


@dataclass
class OutNum:
    value: float
    decimals: int
    raw: str
    own: set[str]
    line: str
    line_words: set[str]
    percent: bool
    spread: float = 0.0
    source: str = "stdout"


def _words(text: str) -> set[str]:
    return {w.lower() for w in _WORD.findall(text)}


def parse_output_lines(text: str, source: str = "stdout") -> list[list[OutNum]]:
    lines = []
    for line in text.splitlines():
        words = _words(line)
        nums = []
        for n in parse_numbers(line):
            before = _WORD.findall(line[:n.span[0]])
            own = {before[-1].lower()} if before else set()
            if n.label:
                own.add(n.label.lower())
                own |= _OWN.get(n.label, set())
            nums.append(OutNum(value=n.value, decimals=n.decimals or 0, raw=n.raw, own=own, line=line.strip(),
                               line_words=words, percent=n.unit == "%", source=source))
        lines.append(nums)
    return lines


def merge_runs(runs: list[list[list[OutNum]]]) -> list[list[OutNum]]:
    """Output of the first run with per-number spreads over all runs, when the runs print the same structure."""
    first = runs[0]
    if len(runs) == 1 or not all([len(x) for x in r] == [len(x) for x in first] for r in runs):
        return first
    for li, line in enumerate(first):
        for ni, num in enumerate(line):
            vals = [r[li][ni].value for r in runs]
            num.spread = max(vals) - min(vals)
    return first


@dataclass
class Reported:
    unit: SourceUnit
    number: ParsedNumber
    own: set[str]
    context: set[str]
    percent: bool
    description: str


def reported_numbers(index: SourceIndex) -> list[Reported]:
    out: list[Reported] = []
    for u in index.units:
        if u.locator.kind in ("code", "data_cell"):
            continue
        if u.kind == "table_cell":
            st = u.structured or {}
            row, col = str(st.get("row_label", "")), str(st.get("column_header", ""))
            for n in u.numbers:
                label = n.label if n.label in _TARGET_LABELS else ("n" if col.strip().lower() == "n" else None)
                if label is None:
                    continue
                own = set(_OWN.get(label, {label}))
                ctx = (_words(row) | _words(col)) - own - _STOP
                out.append(Reported(u, n, own, ctx, n.unit == "%" or label == "pct", f"{row} / {col}".strip(" /")))
        elif u.kind in ("paragraph", "caption"):
            for n in u.numbers:
                if n.label in ("t", "F", "chi2", "z", "r", "p", "d"):
                    out.append(Reported(u, n, set(_OWN[n.label]), set(), False, n.label))
    return out


def _within(rep: ParsedNumber, x: OutNum, num: NumericConfig) -> bool:
    tol = half_ulp(rep.decimals, rep.value, num) + x.spread
    target = abs(rep.value) if rep.label in ("t",) else rep.value
    xv = abs(x.value) if rep.label in ("t",) else x.value
    cmp_ = rep.comparator or "="
    if cmp_ in ("<", "<="):
        return xv <= target + tol
    if cmp_ in (">", ">="):
        return xv >= target - tol
    return abs(xv - target) <= tol


@dataclass
class Comparison:
    reported: Reported
    status: str  # reproduced | mismatch | not_found
    output: OutNum | None = None
    candidates: int = 0


def compare(reported: list[Reported], lines: list[list[OutNum]], num: NumericConfig) -> list[Comparison]:
    flat = [n for line in lines for n in line]
    results: list[Comparison] = []
    for r in reported:
        labelled = [x for x in flat if r.context <= x.line_words and (
            r.own & x.own or (r.percent and x.percent)
            or ("count" in r.own and x.own & r.context))]
        hit = next((x for x in labelled if _within(r.number, x, num)), None)
        if hit is None and (r.number.decimals or 0) >= 2:
            hit = next((x for x in flat if _within(r.number, x, num)), None)
        if hit is not None:
            results.append(Comparison(r, "reproduced", hit, len(labelled)))
        elif len(labelled) == 1:
            results.append(Comparison(r, "mismatch", labelled[0], 1))
        else:
            results.append(Comparison(r, "not_found", None, len(labelled)))
    return results
