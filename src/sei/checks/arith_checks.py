"""S4a arithmetic and consistency checks K-A01 .. K-A04 (plan 7.2).

These compare what the paper says in one place with what it says in another. They fail only when code can
attribute both sides to the same population and quantity; otherwise they return `not_applicable`, so that
the question goes to the authors rather than being raised as a discrepancy.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sei.checks.evidence import cell_evidence, make_result, text_evidence
from sei.checks.rounding import half_ulp
from sei.checks.sample import NMention, per_group_mentions, total_mentions
from sei.checks.view import PaperView, norm_label
from sei.models import CheckResult, SourceUnit
from sei.models.source import ParsedNumber

_PLAIN = re.compile(r"^[-+]?\d[\d,]*\.?\d*$|^[-+]?\.\d+$")


# --- K-A01 sample-size consistency ---------------------------------------------------------------------


def _mention_evidence(m: NMention) -> list[dict]:
    if m.unit is not None and m.num is not None:
        return [text_evidence(m.unit, {"n": m.num})]
    return [cell_evidence(c, {"n": float(c.value.strip().replace(",", ""))}) for c in (m.cells or [])]


def _describe(m: NMention) -> str:
    if m.source == "table_sum" and m.cells:
        return f"{m.value} as the sum of the group sizes in Table {m.cells[0].unit.locator.table_id}"
    if m.source == "table_total_row" and m.cells:
        return f"{m.value} in the total row of Table {m.cells[0].unit.locator.table_id}"
    return f"{m.value} in the text"


def k_a01(view: PaperView) -> list[CheckResult]:
    out: list[CheckResult] = []
    mentions = total_mentions(view)
    first: dict[int, NMention] = {}
    for m in mentions:
        first.setdefault(m.value, m)
    if len(first) >= 2:
        ms = list(first.values())[:4]
        ev = [e for m in ms for e in _mention_evidence(m)]
        reported = {"totals": sorted(first)}
        if view.has_exclusions:
            out.append(make_result(view, "K-A01", "sample_size_consistency", ev, "not_applicable",
                                   "Different total sample sizes are stated (" + "; ".join(_describe(m) for m in ms)
                                   + "), and the paper mentions exclusions or missing data that could explain this.",
                                   reported))
        else:
            out.append(make_result(view, "K-A01", "sample_size_consistency", ev, "fail",
                                   "The paper states different total sample sizes: "
                                   + "; ".join(_describe(m) for m in ms)
                                   + ". No exclusion is documented that would explain the difference.", reported))
    elif len(mentions) >= 2:
        ev = [e for m in mentions[:3] for e in _mention_evidence(m)]
        out.append(make_result(view, "K-A01", "sample_size_consistency", ev, "pass",
                               f"All {len(mentions)} total sample-size statements agree (N = {mentions[0].value}).",
                               {"totals": sorted(first)}))

    # a group stated with different sizes in different tables
    for label, entries in view.group_n.items():
        values = {n for n, _ in entries}
        if len(values) < 2:
            continue
        ev = [cell_evidence(c, {"n": float(n)}) for n, c in entries[:3]]
        reason = (f"The size of group '{label}' is given as " + " and ".join(str(n) for n in sorted(values)) + ".")
        if view.has_exclusions:
            out.append(make_result(view, "K-A01", "sample_size_consistency", ev, "not_applicable",
                                   reason + " The paper mentions exclusions or missing data that could explain this.",
                                   {"group": label, "sizes": sorted(values)}))
        else:
            out.append(make_result(view, "K-A01", "sample_size_consistency", ev, "fail",
                                   reason + " No exclusion is documented that would explain the difference.",
                                   {"group": label, "sizes": sorted(values)}))

    # "30 per group" against the group sizes the tables state
    sizes = {n for entries in view.group_n.values() for n, _ in entries}
    if len(sizes) == 1:
        (size,) = sizes
        cell = next(c for entries in view.group_n.values() for _, c in entries)
        for m in per_group_mentions(view):
            if m.value != size:
                ev = _mention_evidence(m) + [cell_evidence(cell, {"n": float(size)})]
                reason = f"The text gives {m.value} participants per group; the tables give {size}."
                if view.has_exclusions:
                    out.append(make_result(view, "K-A01", "sample_size_consistency", ev, "not_applicable",
                                           reason + " The paper mentions exclusions or missing data.", {}))
                else:
                    out.append(make_result(view, "K-A01", "sample_size_consistency", ev, "fail",
                                           reason + " No exclusion is documented that would explain the "
                                           "difference.", {"per_group_text": m.value, "table": size}))
    return out


# --- K-A02 table totals --------------------------------------------------------------------------------


def _plain(value: str) -> tuple[float, int] | None:
    v = value.strip()
    if not _PLAIN.match(v):
        return None
    t = v.replace(",", "")
    return float(t), (len(t.split(".")[1]) if "." in t else 0)


def k_a02(view: PaperView) -> list[CheckResult]:
    out: list[CheckResult] = []
    num = view.cfg.numeric
    for t in view.tables:
        rows = sorted({c.row for c in t.data_cells()})
        cols = sorted({c.col for c in t.data_cells()})
        grid = {(c.row, c.col): c for c in t.data_cells()}

        def label_of(r: int) -> str:
            return next((c.row_label for c in t.row(r)), "")

        def check(total_cell, parts, what: str) -> None:
            tv = _plain(total_cell.value)
            pv = [_plain(c.value) for c in parts]
            if tv is None or len(parts) < 2 or any(p is None for p in pv):
                return
            s = sum(p[0] for p in pv)  # type: ignore[index]
            tol = half_ulp(tv[1], tv[0], num) + sum(half_ulp(p[1], p[0], num) for p in pv)  # type: ignore[index]
            ev = [cell_evidence(total_cell, {"total": tv[0]}),
                  *[cell_evidence(c, {"part": p[0]}) for c, p in zip(parts, pv)]]  # type: ignore[index]
            reported = {"total": tv[0], "parts": [p[0] for p in pv]}  # type: ignore[index]
            if abs(s - tv[0]) <= tol:
                out.append(make_result(view, "K-A02", "table_totals", ev, "pass",
                                       f"The {what} sum to the reported total {total_cell.value.strip()}.",
                                       reported, {"sum": s}))
            else:
                out.append(make_result(view, "K-A02", "table_totals", ev, "fail",
                                       f"The {what} in Table {t.table_id} sum to {s:g}, but the reported total is "
                                       f"{total_cell.value.strip()}.", reported, {"sum": s}, {"rule": "plan 7.1"}))

        for r in rows:  # a row labelled Total: each column sums
            if norm_label(label_of(r)).startswith("total"):
                for c in cols:
                    tc = grid.get((r, c))
                    if tc and tc.col > 1:
                        check(tc, [grid[(rr, c)] for rr in rows if rr != r and (rr, c) in grid
                                   and not norm_label(label_of(rr)).startswith("total")], "column values")
        for c in cols:  # a column headed Total: each row sums
            header = next((cc.column_header for cc in t.data_cells() if cc.col == c), "")
            if norm_label(header).startswith("total"):
                for r in rows:
                    tc = grid.get((r, c))
                    if tc:
                        check(tc, [grid[(r, cc)] for cc in cols if cc != c and cc > 1 and (r, cc) in grid
                                   and not norm_label(next((x.column_header for x in t.data_cells()
                                                            if x.col == cc), "")).startswith("total")],
                              "row values")
    return out


# --- K-A03 abstract and conclusion against results ------------------------------------------------------


@dataclass
class Assertion:
    key: str
    vals: tuple[float, ...]
    decs: tuple[int, ...]
    cmp: str
    unit: SourceUnit
    nums: dict[str, ParsedNumber]
    text: str = ""
    extra: dict = field(default_factory=dict)


_NUM = r"(\d*\.?\d+)"
_SIGNED = r"([-\u2212+]?\d*\.?\d+)"
_EFFECT_A = re.compile(rf"{_NUM}\s*(?:[A-Za-z%]{{1,14}}\s+)?(?:higher|lower|greater|less|more|fewer|better|worse|"
                       rf"larger|smaller)\b", re.IGNORECASE)
_EFFECT_B = re.compile(rf"\b(?:difference|change|effect|improvement|reduction|increase|decrease)\s+"
                       rf"(?:in\s+[\w\s-]{{1,30}}?\s+)?(?:was|of|=)\s*{_SIGNED}", re.IGNORECASE)
_STAT_KEYS = ("t", "F", "chi2", "z", "d", "r", "p")


def _assertions(view: PaperView, u: SourceUnit) -> list[Assertion]:
    out: list[Assertion] = []
    for n in u.numbers:
        if n.label in _STAT_KEYS:
            out.append(Assertion(n.label, (n.value,), (n.decimals or 0,), n.comparator or "=", u, {"value": n}))
    lows = [n for n in u.numbers if n.label == "ci_low"]
    for lo in lows:
        hi = next((n for n in u.numbers if n.label == "ci_high" and n.span[0] > lo.span[1]), None)
        if hi is not None:
            out.append(Assertion("ci", (lo.value, hi.value), (lo.decimals or 0, hi.decimals or 0), "=", u,
                                 {"ci_low": lo, "ci_high": hi}))
    for pat in (_EFFECT_A, _EFFECT_B):
        for m in pat.finditer(u.text):
            n = next((x for x in u.numbers if x.span == m.span(1)), None)
            if n is not None:
                out.append(Assertion("effect", (n.value,), (n.decimals or 0,), "=", u, {"value": n}))
    return out


def _interval(v: float, d: int, cmp: str, eps: float) -> tuple[float, float]:
    h = 0.5 * 10 ** -d + eps
    if cmp in ("<", "<="):
        return (float("-inf"), v + h)
    if cmp in (">", ">="):
        return (v - h, float("inf"))
    return (v - h, v + h)


def _agrees(a: Assertion, r: Assertion, eps: float) -> bool:
    for i in range(len(a.vals)):
        va, vr = (abs(a.vals[i]), abs(r.vals[i])) if a.key in ("d", "effect", "t", "r") else (a.vals[i], r.vals[i])
        d = min(a.decs[i], r.decs[i])
        ia, ir = _interval(va, d, a.cmp, eps), _interval(vr, d, r.cmp, eps)
        if ia[1] < ir[0] or ir[1] < ia[0]:
            return False
    return True


def _a_text(a: Assertion) -> str:
    if a.key == "ci":
        return f"CI [{a.nums['ci_low'].raw}, {a.nums['ci_high'].raw}]"
    n = a.nums["value"]
    if a.key == "effect":
        return f"a difference of {n.raw}"
    return f"p {a.cmp} {n.raw}" if a.key == "p" else f"{a.key} = {n.raw}"


def k_a03(view: PaperView) -> list[CheckResult]:
    out: list[CheckResult] = []
    eps = view.cfg.numeric.rounding_epsilon
    summary_units = [u for u in view.text_units if view.slug_of(u) == "abstract"
                     or view.slug_of(u).startswith("conclusion")]
    result_units = [u for u in view.text_units if view.slug_of(u).startswith("result")]
    if not summary_units or not result_units:
        return out
    results = [a for u in result_units for a in _assertions(view, u)]
    for u in summary_units:
        location = "abstract" if view.slug_of(u) == "abstract" else "conclusion"
        for a in _assertions(view, u):
            same = [r for r in results if r.key == a.key]
            if not same:
                continue
            match = next((r for r in same if _agrees(a, r, eps)), None)
            reported = {"key": a.key, "location": location, "values": list(a.vals)}
            if match is not None:
                ev = [text_evidence(u, a.nums), text_evidence(match.unit, match.nums)]
                out.append(make_result(view, "K-A03", "abstract_vs_results", ev, "pass",
                                       f"The {_a_text(a)} stated in the {location} agrees with the results.",
                                       reported))
            elif len(same) == 1:
                r = same[0]
                ev = [text_evidence(u, a.nums), text_evidence(r.unit, r.nums)]
                out.append(make_result(
                    view, "K-A03", "abstract_vs_results", ev, "fail",
                    f"The {location} states {_a_text(a)}, whereas the results section states {_a_text(r)}.",
                    reported, {"results_values": list(r.vals)}, {"rule": "plan 7.1"}))
            else:
                ev = [text_evidence(u, a.nums)]
                out.append(make_result(
                    view, "K-A03", "abstract_vs_results", ev, "not_applicable",
                    f"The {location} states {_a_text(a)}, which matches none of the {len(same)} comparable "
                    f"values in the results; the correspondence cannot be attributed with confidence.", reported))
    return out


# --- K-A04 numbers printed in figures against tables ----------------------------------------------------

_FIG_PAIR = re.compile(r"([A-Za-z][A-Za-z ]{1,30}?)\s*[:=]?\s*(\d+\.\d+|\d+)\b")


def k_a04(view: PaperView) -> list[CheckResult]:
    """Labelled numbers printed in a figure against the single table cell with the same labels.

    Values read off a plot are never used. A printed number without a label that identifies exactly one
    table cell produces no result.
    """
    out: list[CheckResult] = []
    for u in view.units:
        if u.kind != "figure":
            continue
        printed = str((u.structured or {}).get("printed_text") or "")
        for m in _FIG_PAIR.finditer(printed):
            label = norm_label(m.group(1))
            cands = []
            for t in view.tables:
                for c in t.data_cells():
                    v = _plain(c.value)
                    if v is not None and label in (norm_label(c.row_label), norm_label(c.column_header)):
                        cands.append((c, v))
            if len(cands) != 1:
                continue
            c, (tv, td) = cands[0]
            pv = float(m.group(2))
            pd = len(m.group(2).split(".")[1]) if "." in m.group(2) else 0
            ok = abs(pv - tv) <= 0.5 * 10 ** -min(pd, td) + view.cfg.numeric.rounding_epsilon
            fig_num = next((n for n in u.numbers if n.value == pv), None)
            if fig_num is None:
                continue
            ev = [text_evidence(u, {"printed": fig_num}), cell_evidence(c, {"table": tv})]
            reported = {"printed": pv, "table": tv}
            if ok:
                out.append(make_result(view, "K-A04", "figure_vs_table", ev, "pass",
                                       f"The value {m.group(2)} printed in the figure matches the table.", reported))
            else:
                out.append(make_result(view, "K-A04", "figure_vs_table", ev, "fail",
                                       f"The figure prints {m.group(2)} for {m.group(1).strip()}; the table "
                                       f"gives {c.value.strip()}.", reported))
    return out


ARITH_CHECKS = [k_a01, k_a02, k_a03, k_a04]
