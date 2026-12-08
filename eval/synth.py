"""Synthetic paper generator (plan 13.1).

Builds one small, internally consistent paper: `paper.pdf`, `data/results.csv` and
`code/analysis.py`, plus a ground-truth record outside the paper folder. Because the generator
writes every number, it knows every ground-truth value. `eval/inject.py` builds error
variants on top of `build_values` / `write_paper`.

Usage: python -m eval.synth OUT_DIR [--paper-id P01] [--seed 7]
Writes OUT_DIR/papers/<paper_id>/... and OUT_DIR/ground_truth/<paper_id>.json
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from scipy import stats

ALPHA = 0.05
RESPONDER_THRESHOLD = 70.0
N_PER_GROUP = 30
GROUPS = ("Control", "Treatment")


def fmt_p(p: float) -> str:
    """APA-style p: '< .001' or '= .012' (no leading zero)."""
    return "< .001" if p < 0.001 else "= " + f"{p:.3f}".lstrip("0")


def build_values(seed: int = 7, direction: str = "positive") -> tuple[list[dict], dict]:
    """Return (csv rows, ground-truth values). Seeds are searched so the clean paper has a
    clearly significant, non-borderline primary result. `direction` "negative" swaps the group means so
    the Treatment group scores lower than Control."""
    means = (68.0, 76.0) if direction == "positive" else (76.0, 68.0)
    for s in range(seed, seed + 200):
        rng = np.random.RandomState(s)
        rows: list[dict] = []
        pid = 0
        for group, mu in zip(GROUPS, means):
            scores = np.round(rng.normal(mu, 11.0, N_PER_GROUP), 1)
            symptoms = rng.binomial(10, 0.45 if group == "Control" else 0.30, N_PER_GROUP)
            for sc, sy in zip(scores, symptoms):
                pid += 1
                rows.append({
                    "participant_id": pid, "group": group, "score": float(sc),
                    "symptom_count": int(sy), "responder": int(sc >= RESPONDER_THRESHOLD),
                })
        c = np.array([r["score"] for r in rows if r["group"] == "Control"])
        t_ = np.array([r["score"] for r in rows if r["group"] == "Treatment"])
        res = stats.ttest_ind(t_, c, equal_var=True)
        if 0.005 < res.pvalue < 0.04:
            break
    else:  # pragma: no cover
        raise RuntimeError("no suitable seed found")

    df = {g: np.array([r["score"] for r in rows if r["group"] == g]) for g in GROUPS}
    sy = {g: np.array([r["symptom_count"] for r in rows if r["group"] == g]) for g in GROUPS}
    resp = {g: int(sum(r["responder"] for r in rows if r["group"] == g)) for g in GROUPS}
    n1, n2 = len(df["Treatment"]), len(df["Control"])
    diff = float(df["Treatment"].mean() - df["Control"].mean())
    sp = float(np.sqrt(((n1 - 1) * df["Treatment"].var(ddof=1) + (n2 - 1) * df["Control"].var(ddof=1))
                       / (n1 + n2 - 2)))
    se = sp * float(np.sqrt(1 / n1 + 1 / n2))
    tcrit = float(stats.t.ppf(0.975, n1 + n2 - 2))
    values = {
        "seed": s, "alpha": ALPHA, "responder_threshold": RESPONDER_THRESHOLD,
        "n_total": n1 + n2, "n_per_group": N_PER_GROUP,
        "score_mean": {g: round(float(df[g].mean()), 1) for g in GROUPS},
        "score_sd": {g: round(float(df[g].std(ddof=1)), 1) for g in GROUPS},
        "diff": round(diff, 1),
        "ci_low": round(diff - tcrit * se, 1), "ci_high": round(diff + tcrit * se, 1),
        "t": round(float(res.statistic), 2), "df": n1 + n2 - 2, "p": round(float(res.pvalue), 3),
        "cohens_d": round(diff / sp, 2),
        "symptom_mean": {g: round(float(sy[g].mean()), 2) for g in GROUPS},
        "symptom_sd": {g: round(float(sy[g].std(ddof=1)), 2) for g in GROUPS},
        "responders": resp,
        "responder_pct": {g: round(100.0 * resp[g] / N_PER_GROUP, 1) for g in GROUPS},
    }
    if direction != "positive":
        values["direction"] = direction
    return rows, values


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


REQUIREMENTS = "numpy==2.0.2\npandas==2.2.3\nscipy==1.14.1\n"  # pinned, so a clean paper has no version note


def analysis_script() -> str:
    """Python script that recomputes every reported statistic from data/results.csv."""
    return f'''"""Reproduces the statistics reported in the paper. Run from the paper folder."""
import numpy as np
import pandas as pd
from scipy import stats

ALPHA = {ALPHA}
RESPONDER_THRESHOLD = {RESPONDER_THRESHOLD}

df = pd.read_csv("data/results.csv")
df["responder"] = (df["score"] >= RESPONDER_THRESHOLD).astype(int)

treat = df[df["group"] == "Treatment"]
ctrl = df[df["group"] == "Control"]

for name, g in (("Control", ctrl), ("Treatment", treat)):
    print(f"Table 1 | {{name}} | n {{len(g)}} | Mean {{g['score'].mean():.1f}} | SD {{g['score'].std(ddof=1):.1f}}")

res = stats.ttest_ind(treat["score"], ctrl["score"], equal_var=True)
dof = len(treat) + len(ctrl) - 2
diff = treat["score"].mean() - ctrl["score"].mean()
sp = np.sqrt(((len(treat) - 1) * treat["score"].var(ddof=1) + (len(ctrl) - 1) * ctrl["score"].var(ddof=1)) / dof)
se = sp * np.sqrt(1 / len(treat) + 1 / len(ctrl))
tcrit = stats.t.ppf(1 - ALPHA / 2, dof)
print(f"Difference {{diff:.1f}} | 95% CI [{{diff - tcrit * se:.1f}}, {{diff + tcrit * se:.1f}}]")
print(f"t({{dof}}) = {{res.statistic:.2f}} | p = {{res.pvalue:.3f}} | d = {{diff / sp:.2f}}")

for name, g in (("Control", ctrl), ("Treatment", treat)):
    print(f"Table 2 | {{name}} | Symptom count Mean {{g['symptom_count'].mean():.2f}} | SD {{g['symptom_count'].std(ddof=1):.2f}}")
    print(f"Table 2 | {{name}} | Responders {{int(g['responder'].sum())}} | {{100 * g['responder'].mean():.1f}}%")
'''


def _bar_figure(v: dict) -> Drawing:
    d = Drawing(300, 150)
    chart = VerticalBarChart()
    chart.x, chart.y, chart.width, chart.height = 40, 25, 220, 105
    chart.data = [[v["score_mean"]["Control"], v["score_mean"]["Treatment"]]]
    chart.categoryAxis.categoryNames = list(GROUPS)
    chart.valueAxis.valueMin, chart.valueAxis.valueMax, chart.valueAxis.valueStep = 0, 100, 25
    chart.barLabelFormat = "%.1f"
    chart.barLabels.nudge = 7
    chart.bars[0].fillColor = colors.HexColor("#4477aa")
    d.add(chart)
    return d


def _pieces(v: dict, printed: dict | None, style: dict | None) -> dict:
    """Every printed fragment that an injection or decoy may change. With no overrides the fragments are
    exactly the clean paper's. `printed` overrides content (the printed value differs from the true one);
    `style` changes only notation (the printed value stays the true one)."""
    pr, st = printed or {}, style or {}
    sdec = int(st.get("score_decimals", 1))

    def num(x: float) -> str:
        return f"{x:.{sdec}f}"

    def p_part(where: str) -> str:
        p = v["p"]
        key = "abs_p" if where == "abs" else "res_p"
        if key in pr:
            return f"p {pr[key]}"
        ps = st.get("p_style")
        if ps == "leading_zero":
            return f"p={p:.3f}" if where == "abs" else f"p = {p:.3f}"
        if ps == "two_decimals":
            return f"p = {p:.2f}".replace("0.", ".", 1)
        return f"p {fmt_p(p)}"

    def ci_part(where: str) -> str:
        key = "abs_ci" if where == "abs" else "res_ci"
        if key in pr:
            return pr[key]
        lo, hi = v["ci_low"], v["ci_high"]
        cs = st.get("ci_style")
        if cs == "variants":
            return f"{lo:.1f} to {hi:.1f}" if where == "abs" else f"[{lo:.1f}; {hi:.1f}]"
        return f"[{lo:.1f}, {hi:.1f}]"

    return {
        "n_participants": str(pr.get("n_participants", v["n_total"])),
        "abs_diff": str(pr.get("abs_diff", f"{abs(v['diff']):.1f}")),
        "abs_ci": ci_part("abs"), "res_ci": ci_part("res"),
        "abs_p": p_part("abs"), "res_p": p_part("res"),
        "res_t": str(pr.get("res_t", f"{v['t']:.2f}")), "res_df": str(pr.get("res_df", v["df"])),
        "extra_results": pr.get("extra_results", ""),
        "cell_score_treatment": pr.get("cell_score_treatment", ""),
        "cell_symptom_control": pr.get(
            "cell_symptom_control", f"{v['symptom_mean']['Control']:.2f} ({v['symptom_sd']['Control']:.2f})"),
        "cell_responder_treatment": pr.get(
            "cell_responder_treatment", f"{v['responders']['Treatment']} ({v['responder_pct']['Treatment']:.1f}%)"),
        "num": num,
    }


def write_pdf(path: Path, paper_id: str, v: dict, printed: dict | None = None, style: dict | None = None) -> None:
    """Write the paper PDF. `printed` / `style` (see `_pieces`) default to none: the clean paper."""
    path.parent.mkdir(parents=True, exist_ok=True)
    ss = getSampleStyleSheet()
    body, h1, h2 = ss["BodyText"], ss["Heading2"], ss["Heading3"]
    cap = ParagraphStyle("cap", parent=body, fontSize=9, leading=11)
    m, sd = v["score_mean"], v["score_sd"]
    r = v["responders"]
    pc = _pieces(v, printed, style)
    num = pc["num"]
    extra = f" {pc['extra_results']}" if pc["extra_results"] else ""
    obs = (style or {}).get("design") == "observational"
    neg = (style or {}).get("direction") == "negative"
    higher, improved = ("lower", "reduced") if neg else ("higher", "improved")
    # a negative effect is described by a word in the abstract ("8.3 points lower") and signed in the results
    lead = (f"Well-being at follow-up was {abs(v['diff']):.1f} points lower with coaching than with usual care"
            if neg else
            f"Well-being at follow-up was {pc['abs_diff']} points higher with coaching than with usual care")
    title = ("Structured Sleep Coaching and Well-Being: A Cohort Study" if obs
             else "Structured Sleep Coaching and Well-Being: A Randomized Trial")
    enrolment = (f"We followed {v['n_total']} adults who chose structured sleep coaching or usual care. " if obs
                 else f"We randomized {v['n_total']} adults to structured sleep coaching or usual care. ")
    participants = (f"Adults chose their own programme (coaching or usual care), {v['n_per_group']} per group "
                    f"(N = {pc['n_participants']}). All participants completed follow-up and were analyzed."
                    if obs else
                    f"Adults were randomized in a 1:1 ratio, {v['n_per_group']} per group "
                    f"(N = {pc['n_participants']}). All participants completed follow-up and were analyzed.")
    discussion = (f"Structured sleep coaching {improved} well-being compared with usual care. "
                  "The sample was small and follow-up was short." if obs else
                  f"Structured sleep coaching was associated with {higher} well-being than usual care in this "
                  "randomized comparison. The sample was small and follow-up was short.")
    if (style or {}).get("table1_layout") == "mean_pm_sd":
        table1 = [["Group", "Mean \u00b1 SD", "n"],
                  ["Control", f"{num(m['Control'])} \u00b1 {num(sd['Control'])}", str(v["n_per_group"])],
                  ["Treatment", f"{num(m['Treatment'])} \u00b1 {num(sd['Treatment'])}", str(v["n_per_group"])]]
    else:
        table1 = [["Group", "n", "Mean (SD)"],
                  ["Control", str(v["n_per_group"]), f"{num(m['Control'])} ({num(sd['Control'])})"],
                  ["Treatment", str(v["n_per_group"]),
                   pc["cell_score_treatment"] or f"{num(m['Treatment'])} ({num(sd['Treatment'])})"]]

    def tbl(data):
        t = Table(data, hAlign="LEFT")
        t.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
            ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
        ]))
        return t

    story = [
        Paragraph(title, ss["Title"]),
        Paragraph("Abstract", h1),
        Paragraph(
            f"{enrolment}"
            f"{lead} "
            f"(95% CI {pc['abs_ci']}, {pc['abs_p']}). Coaching {improved} well-being.", body),
        Paragraph("1 Introduction", h1),
        Paragraph("Poor sleep is associated with lower well-being. We tested whether a structured coaching "
                  "programme improves a 0-100 well-being score.", body),
        Paragraph("2 Methods", h1),
        Paragraph("2.1 Participants", h2),
        Paragraph(participants, body),
        Paragraph("2.2 Outcomes", h2),
        Paragraph("The primary outcome was the well-being score (0-100) at follow-up. Secondary outcomes were "
                  "a symptom count (integer, 0-10) and the proportion of responders, defined as a "
                  f"well-being score of at least {v['responder_threshold']:.0f}.", body),
        Paragraph("2.3 Statistical analysis", h2),
        Paragraph(f"Groups were compared with a two-sided independent-samples t-test with equal variances "
                  f"(alpha = {v['alpha']:.2f}). Analysis code and data are provided as supplementary files.", body),
        Paragraph("3 Results", h1),
        Paragraph(
            f"Mean well-being was {num(m['Treatment'])} (SD {num(sd['Treatment'])}) with coaching and "
            f"{num(m['Control'])} (SD {num(sd['Control'])}) with usual care (Table 1). The difference was "
            f"{v['diff']:.1f} points (95% CI {pc['res_ci']}), t({pc['res_df']}) = {pc['res_t']}, {pc['res_p']}, "
            f"Cohen's d = {v['cohens_d']:.2f}. A total of {r['Treatment']} of {v['n_per_group']} "
            f"({v['responder_pct']['Treatment']:.1f}%) participants responded with coaching versus "
            f"{r['Control']} of {v['n_per_group']} ({v['responder_pct']['Control']:.1f}%) with usual care "
            f"(Table 2).{extra}", body),
        Paragraph("Table 1. Well-being score at follow-up by group.", cap),
        tbl(table1),
        Spacer(1, 10),
        Paragraph("Table 2. Secondary outcomes by group.", cap),
        tbl([["Outcome", "Control", "Treatment"],
             ["Symptom count, mean (SD)",
              pc["cell_symptom_control"],
              f"{v['symptom_mean']['Treatment']:.2f} ({v['symptom_sd']['Treatment']:.2f})"],
             ["Responders, n (%)",
              f"{r['Control']} ({v['responder_pct']['Control']:.1f}%)",
              pc["cell_responder_treatment"]]]),
        Spacer(1, 10),
        _bar_figure(v),
        Paragraph("Figure 1. Mean well-being score by group.", cap),
        Paragraph("4 Discussion", h1),
        Paragraph(discussion, body),
        Paragraph("Data availability", h1),
        Paragraph("The data file data/results.csv and the script code/analysis.py reproduce every statistic "
                  "reported here.", body),
        Paragraph("References", h1),
        Paragraph("[1] Example A. Sleep and well-being. Journal of Examples, 2020.", body),
    ]
    doc = SimpleDocTemplate(str(path), pagesize=letter, invariant=1, title=f"{paper_id} synthetic paper",
                            author="synthetic")
    doc.build(story)


def apply_code_edits(script: str, code_edits: list[tuple[str, str]]) -> str:
    """Apply exact old -> new replacements to the analysis script; each old string must occur exactly once."""
    for old, new in code_edits:
        assert script.count(old) == 1, f"code edit target {old!r} occurs {script.count(old)} times"
        script = script.replace(old, new)
    return script


def write_paper(out_dir: Path, paper_id: str, seed: int = 7, printed: dict | None = None,
                style: dict | None = None, code_edits: list[tuple[str, str]] | None = None) -> dict:
    """Write papers/<paper_id>/ and ground_truth/<paper_id>.json; return the ground-truth record.
    The CSV and script carry the true data unless `code_edits` change the script; `printed` / `style` only
    change the PDF."""
    rows, values = build_values(seed, (style or {}).get("direction", "positive"))
    root = out_dir / "papers" / paper_id
    write_pdf(root / "paper.pdf", paper_id, values, printed, style)
    write_csv(root / "data" / "results.csv", rows)
    (root / "code").mkdir(parents=True, exist_ok=True)
    (root / "code" / "analysis.py").write_text(
        apply_code_edits(analysis_script(), code_edits or []), encoding="utf-8", newline="\n")
    (root / "requirements.txt").write_text(REQUIREMENTS, encoding="utf-8", newline="\n")
    truth = {"paper_id": paper_id, "variant": "clean", "injection_type": None, "should_flag": False,
             "values": values}
    gt = out_dir / "ground_truth"
    gt.mkdir(parents=True, exist_ok=True)
    (gt / f"{paper_id}.json").write_text(json.dumps(truth, indent=2), encoding="utf-8")
    return truth


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Generate one clean synthetic paper")
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--paper-id", default="P01")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args(argv)
    write_paper(args.out_dir, args.paper_id, args.seed)
    print(f"wrote {args.out_dir / 'papers' / args.paper_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
