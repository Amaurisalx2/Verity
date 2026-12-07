"""S4b: data recomputation (plan 7.3). The interpreter runs a declarative plan with pandas, SciPy and
Statsmodels. It never evaluates model-written code: statistics come from a fixed allowlist, every column must
exist in the file, filter values are parsed against the column type, and formulas are token-checked.

A plan target whose mapping is shaky, or whose filter or model the paper does not state, is `not_applicable`;
it never fails (plan 7.3 step 5).
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats as sps

from sei.checks.evidence import make_result, text_evidence
from sei.checks.rounding import half_ulp
from sei.checks.sample import consensus_total, total_mentions
from sei.checks.view import PaperView
from sei.config import Config
from sei.llm.schemas import PlanFilter, PlanTarget
from sei.models import CheckResult, SourceIndex
from sei.models.source import ParsedNumber

CHECK_ID = "K-D01"
INTEGRITY_ID = "K-D02"
MAX_DATA_BYTES = 200 * 1024 * 1024


class PlanRejected(ValueError):
    """The plan asks for something outside the allowlist or something the data cannot answer."""


# --- loading ------------------------------------------------------------------------------------------


def load_dataframe(path: Path) -> pd.DataFrame:
    ext = path.suffix.lower()
    if path.stat().st_size > MAX_DATA_BYTES:
        raise PlanRejected("data file is too large to load")
    if ext == ".csv":
        return pd.read_csv(path)
    if ext == ".tsv":
        return pd.read_csv(path, sep="\t")
    if ext == ".xlsx":
        return pd.read_excel(path)
    if ext == ".json":
        return pd.read_json(path)
    raise PlanRejected(f"unsupported data type {ext}")


def _safe_path(root: Path, rel: str) -> Path:
    base = root.resolve()
    p = (base / rel).resolve()
    if not p.is_relative_to(base) or not p.is_file():
        raise PlanRejected(f"data file {rel!r} is not in the paper folder")
    return p


# --- interpreter --------------------------------------------------------------------------------------


def _col(df: pd.DataFrame, name: str, numeric: bool = False) -> pd.Series:
    if name not in df.columns:
        raise PlanRejected(f"column {name!r} does not exist")
    s = df[name]
    if numeric and not pd.api.types.is_numeric_dtype(s):
        raise PlanRejected(f"column {name!r} is not numeric")
    return s


def _typed(s: pd.Series, value: str):
    if pd.api.types.is_bool_dtype(s):
        if value.lower() in ("true", "1"):
            return True
        if value.lower() in ("false", "0"):
            return False
        raise PlanRejected(f"filter value {value!r} is not boolean")
    if pd.api.types.is_numeric_dtype(s):
        try:
            return float(value)
        except ValueError as exc:
            raise PlanRejected(f"filter value {value!r} is not numeric") from exc
    return value


def apply_filters(df: pd.DataFrame, filters: list[PlanFilter]) -> pd.DataFrame:
    for f in filters:
        s = _col(df, f.column)
        v = _typed(s, f.value)
        mask = {"==": s == v, "!=": s != v, "<": s < v, "<=": s <= v, ">": s > v, ">=": s >= v}[f.op]
        df = df[mask]
    return df


_FORMULA = re.compile(r"^[A-Za-z0-9_+\-*:~()\s.]+$")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _check_formula(formula: str, df: pd.DataFrame) -> None:
    if not _FORMULA.match(formula) or formula.count("~") != 1:
        raise PlanRejected("formula contains characters outside the allowlist")
    for m in _IDENT.finditer(formula):
        name = m.group(0)
        if name in df.columns:
            continue
        if name == "C" and formula[m.end():m.end() + 1] == "(":
            continue
        raise PlanRejected(f"formula uses {name!r}, which is not a column")


def _levels(df: pd.DataFrame, group: str, levels: list[str]) -> list[pd.Series]:
    s = _col(df, group)
    out = []
    for lv in levels:
        v = _typed(s, lv)
        out.append(df[s == v])
    return out


def _fit(df: pd.DataFrame, t: PlanTarget, logit: bool):
    import statsmodels.formula.api as smf

    if not t.formula:
        raise PlanRejected("model statistic without a formula")
    _check_formula(t.formula, df)
    try:
        res = (smf.logit if logit else smf.ols)(t.formula, data=df).fit(**({"disp": 0} if logit else {}))
    except Exception as exc:  # noqa: BLE001 - singular matrices, perfect separation, bad dtypes
        raise PlanRejected(f"model could not be fitted: {type(exc).__name__}") from exc
    if not t.coef or t.coef not in res.params.index:
        raise PlanRejected(f"model has no term {t.coef!r}")
    if t.output == "p":
        return float(res.pvalues[t.coef])
    if t.output == "df":
        return float(res.df_resid) if not logit else float(res.df_model)
    return float(res.params[t.coef])


def compute(df: pd.DataFrame, t: PlanTarget) -> list[float]:
    """Candidate recomputed values (more than one only where conventions differ, e.g. a continuity
    correction). Raises PlanRejected for anything outside the allowlist or not answerable from the data."""
    df = apply_filters(df, t.filters)
    st, out = t.statistic, t.output
    cols = t.columns
    if len(df) == 0:
        raise PlanRejected("the filters select no rows")

    def need(n: int) -> None:
        if len(cols) < n:
            raise PlanRejected(f"{st} needs {n} column(s)")

    if st in ("count", "sum", "mean", "sd", "median", "iqr", "min", "max", "proportion"):
        if st == "count" and not cols:
            return [float(len(df))]
        need(1)
        s = _col(df, cols[0], numeric=st != "count").dropna()
        if st == "count":
            return [float(len(s))]
        if st == "proportion":
            vals = set(pd.unique(s.astype(float)))
            if not vals <= {0.0, 1.0}:
                raise PlanRejected(f"{cols[0]!r} is not a 0/1 column")
            return [float(s.astype(float).mean())]
        if len(s) < (2 if st == "sd" else 1):
            raise PlanRejected("too few values")
        fn = {"sum": s.sum, "mean": s.mean, "sd": lambda: s.std(ddof=1), "median": s.median, "min": s.min,
              "max": s.max, "iqr": lambda: s.quantile(0.75) - s.quantile(0.25)}[st]
        return [float(fn())]

    if st in ("pearson", "spearman"):
        need(2)
        a, b = _col(df, cols[0], True), _col(df, cols[1], True)
        ok = a.notna() & b.notna()
        if ok.sum() < 3:
            raise PlanRejected("too few complete pairs")
        r, p = (sps.pearsonr if st == "pearson" else sps.spearmanr)(a[ok], b[ok])
        if out == "df":
            return [float(ok.sum() - 2)]
        return [float(p if out == "p" else r)]

    if st in ("t_pooled", "t_welch"):
        need(1)
        if not t.group_column or len(t.group_levels) != 2:
            raise PlanRejected("t test needs a group column and exactly two levels")
        ga, gb = (g[cols[0]].dropna().astype(float) for g in _levels(df, t.group_column, t.group_levels))
        if len(ga) < 2 or len(gb) < 2:
            raise PlanRejected("a group has fewer than two values")
        res = sps.ttest_ind(ga, gb, equal_var=st == "t_pooled")
        if out == "df":
            if st == "t_pooled":
                return [float(len(ga) + len(gb) - 2)]
            va, vb = ga.var(ddof=1) / len(ga), gb.var(ddof=1) / len(gb)
            return [float((va + vb) ** 2 / (va ** 2 / (len(ga) - 1) + vb ** 2 / (len(gb) - 1)))]
        return [float(res.pvalue if out == "p" else abs(res.statistic))]

    if st == "t_paired":
        need(2)
        a, b = _col(df, cols[0], True), _col(df, cols[1], True)
        ok = a.notna() & b.notna()
        if ok.sum() < 2:
            raise PlanRejected("too few complete pairs")
        res = sps.ttest_rel(a[ok], b[ok])
        if out == "df":
            return [float(ok.sum() - 1)]
        return [float(res.pvalue if out == "p" else abs(res.statistic))]

    if st == "chi2_independence":
        need(2)
        table = pd.crosstab(_col(df, cols[0]), _col(df, cols[1]))
        if table.shape[0] < 2 or table.shape[1] < 2:
            raise PlanRejected("contingency table is smaller than 2 x 2")
        vals = []
        for corr in ([True, False] if table.shape == (2, 2) else [False]):
            chi2, p, dof, _ = sps.chi2_contingency(table, correction=corr)
            vals.append(float(p if out == "p" else dof if out == "df" else chi2))
        return vals

    if st == "anova_oneway":
        need(1)
        if not t.group_column:
            raise PlanRejected("ANOVA needs a group column")
        g = _col(df, t.group_column)
        values = _col(df, cols[0], True)
        keep = [_typed(g, lv) for lv in t.group_levels] if t.group_levels else list(pd.unique(g.dropna()))
        groups = [values[g == k].dropna().astype(float) for k in keep]
        if len(groups) < 2 or any(len(x) < 2 for x in groups):
            raise PlanRejected("ANOVA needs at least two groups of two or more values")
        res = sps.f_oneway(*groups)
        if out == "df":
            return [float(len(groups) - 1)]
        return [float(res.pvalue if out == "p" else res.statistic)]

    if st in ("ols_coef", "logit_coef"):
        return [_fit(df, t, st == "logit_coef")]

    raise PlanRejected(f"statistic {st!r} is not supported")


# --- comparison ---------------------------------------------------------------------------------------


def _reported_number(unit_numbers: list[ParsedNumber], label: str | None) -> ParsedNumber | None:
    if label:
        hits = [n for n in unit_numbers if n.label == label]
        return hits[0] if len(hits) == 1 else None
    return unit_numbers[0] if len(unit_numbers) == 1 else None


def _matches(rep: ParsedNumber, x: float, cfg: Config, *, absolute: bool) -> bool:
    tol = half_ulp(rep.decimals, rep.value, cfg.numeric)
    want = abs(rep.value) if absolute else rep.value
    cmp_ = rep.comparator or "="
    if cmp_ in ("<", "<="):
        return x <= want + tol
    if cmp_ in (">", ">="):
        return x >= want - tol
    return abs(x - want) <= tol


def run_plan(targets: list[PlanTarget], index: SourceIndex, paper_root: Path, cfg: Config) -> list[CheckResult]:
    view = PaperView(index, cfg)
    frames: dict[str, pd.DataFrame] = {}
    sha = {p.path: p.sha256 for p in index.data_profiles}
    results: list[CheckResult] = []
    for t in targets:
        unit = index.get_unit(t.target_unit_id)
        if unit is None:
            continue  # the planner named a unit that does not exist; the agent layer logs and drops these
        ev = [text_evidence(unit, {"reported": n}) for n in [_reported_number(unit.numbers, t.reported_label)]
              if n is not None]
        base = {"file": t.file, "statistic": t.statistic, "output": t.output, "columns": t.columns,
                "label_context": t.expected_label_context, "mapping_confidence": t.mapping_confidence,
                "sha256": sha.get(t.file)}

        def na(reason: str, evidence=ev, base=base) -> None:
            ev_ = evidence or [{"locator": unit.unit_id, "quote": None, "values": None}]
            results.append(make_result(view, CHECK_ID, "data_recompute", ev_, "not_applicable", reason, base))

        rep = _reported_number(unit.numbers, t.reported_label)
        if t.mapping_confidence < cfg.checks.mapping_confidence_threshold:
            na(f"The mapping of the reported value to {t.file} has low confidence "
               f"({t.mapping_confidence:.2f}), so no comparison was made.")
            continue
        if not t.spec_stated_in_paper:
            na(f"The paper does not state the filter, test or model needed to recompute this value "
               f"from {t.file}, so no comparison was made.")
            continue
        if rep is None:
            na("The reported number could not be identified unambiguously in the cited text.")
            continue
        try:
            if t.file not in frames:
                frames[t.file] = load_dataframe(_safe_path(paper_root, t.file))
            candidates = compute(frames[t.file], t)
        except PlanRejected as exc:
            na(f"The recompute plan could not be run: {exc}.")
            continue
        except Exception as exc:  # noqa: BLE001 - untrusted data files
            na(f"The data file could not be analysed ({type(exc).__name__}).")
            continue
        as_pct = rep.unit == "%" or rep.label == "pct"
        scale = 100.0 if (as_pct and t.statistic == "proportion" and t.output == "value") else 1.0
        values = [c * scale for c in candidates]
        absolute = t.statistic in ("t_pooled", "t_welch", "t_paired") and t.output == "value"
        reported = {**base, "value": rep.value}
        recomputed = {"values": values}
        tolerance = {"rule": "plan 7.1", "decimals": rep.decimals}
        label = t.expected_label_context or t.statistic
        if any(_matches(rep, x, cfg, absolute=absolute) for x in values):
            results.append(make_result(
                view, CHECK_ID, "data_recompute", ev, "pass",
                f"The {t.statistic} computed from {t.file} ({label}) agrees with the reported {rep.raw}.",
                reported, recomputed, tolerance))
        else:
            results.append(make_result(
                view, CHECK_ID, "data_recompute", ev, "fail",
                f"The paper reports {rep.raw} for {label}. The {t.statistic} computed from {t.file} "
                f"is {values[0]:.{max(rep.decimals or 0, 2)}f}.", reported, recomputed, tolerance))
    return results


# --- integrity checks (plan 7.3 step 6) ---------------------------------------------------------------

_PCT_COL = re.compile(r"pct|percent|%", re.IGNORECASE)
_NONNEG_COL = re.compile(r"^(n|count|age|num\w*|number\w*|\w*_count|n_\w+|\w*_n)$", re.IGNORECASE)
_ID_COL = re.compile(r"(^|_)(id|subject|participant|patient)(_|$)|^id$", re.IGNORECASE)


def run_integrity(index: SourceIndex, paper_root: Path, cfg: Config) -> list[CheckResult]:
    view = PaperView(index, cfg)
    results: list[CheckResult] = []
    profiles = [p for p in index.data_profiles if p.error is None and p.rows is not None]
    total = consensus_total(view)
    pid = index.paper_id

    for prof in profiles:
        try:
            df = load_dataframe(_safe_path(paper_root, prof.path))
        except Exception:  # noqa: BLE001
            continue
        problems = 0
        base = {"file": prof.path, "rows": int(len(df)), "sha256": prof.sha256}
        # duplicate rows
        dup = df[df.duplicated(keep="first")]
        if len(dup):
            first = int(dup.index[0]) + 1
            col = next((c for c in df.columns if "#" not in str(c)), None)
            val = df.iloc[first - 1][col] if col is not None else None
            if col is not None and isinstance(val, (int, float, np.integer, np.floating)) and not pd.isna(val):
                problems += 1
                ev = [{"locator": f"{pid}/{prof.path}#r{first}/{col}", "quote": None, "values": {str(col): float(val)}}]
                results.append(make_result(
                    view, INTEGRITY_ID, "data_integrity", ev, "fail",
                    f"{prof.path} contains {len(dup)} fully duplicated row(s); the first duplicate is "
                    f"record {first}.", {**base, "duplicate_rows": int(len(dup))}))
        # impossible values
        for col in df.columns:
            if "#" in str(col) or not pd.api.types.is_numeric_dtype(df[col]):
                continue
            s = df[col].dropna()
            bad = s[(s < 0) | (s > 100)] if _PCT_COL.search(str(col)) else (
                s[s < 0] if _NONNEG_COL.match(str(col)) else s.iloc[0:0])
            if len(bad):
                row = int(bad.index[0]) + 1
                what = "outside 0 to 100" if _PCT_COL.search(str(col)) else "negative"
                problems += 1
                ev = [{"locator": f"{pid}/{prof.path}#r{row}/{col}", "quote": None,
                       "values": {str(col): float(bad.iloc[0])}}]
                results.append(make_result(
                    view, INTEGRITY_ID, "data_integrity", ev, "fail",
                    f"Column {col} in {prof.path} has {len(bad)} value(s) {what}; the first is in record {row}.",
                    {**base, "column": str(col), "count": int(len(bad))}))
        # row count versus reported N
        if len(profiles) == 1 and total is not None and any(_ID_COL.search(str(c)) for c in df.columns):
            mention = next((m for m in total_mentions(view) if m.value == total), None)
            ev = ([text_evidence(mention.unit, {"n": mention.num})]
                  if mention is not None and mention.unit is not None and mention.num is not None else [])
            if len(df) != total and ev:
                if view.has_exclusions:
                    problems += 1  # an open question: not reported as a clean file
                    results.append(make_result(
                        view, INTEGRITY_ID, "data_integrity", ev, "not_applicable",
                        f"{prof.path} has {len(df)} records and the paper reports N = {total}; the paper "
                        f"mentions exclusions or missing data that could explain this.", base))
                else:
                    problems += 1
                    results.append(make_result(
                        view, INTEGRITY_ID, "data_integrity", ev, "fail",
                        f"{prof.path} has {len(df)} records, while the paper reports N = {total}.",
                        {**base, "reported_n": total}))
        if not problems:
            results.append(make_result(view, INTEGRITY_ID, "data_integrity", [], "pass",
                                       f"No integrity problem was found in {prof.path}.", base))
    return results
