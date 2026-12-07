import ast
import hashlib

import pymupdf
import pandas as pd
from scipy import stats

from eval.synth import build_values, fmt_p, write_paper


def test_fmt_p_follows_apa_style():
    assert fmt_p(0.0004) == "< .001"
    assert fmt_p(0.012) == "= .012"


def test_ground_truth_matches_csv_recomputation(tmp_path):
    truth = write_paper(tmp_path, "P01")
    v = truth["values"]
    df = pd.read_csv(tmp_path / "papers" / "P01" / "data" / "results.csv")
    t = df[df.group == "Treatment"]["score"]
    c = df[df.group == "Control"]["score"]
    res = stats.ttest_ind(t, c, equal_var=True)
    assert round(float(res.statistic), 2) == v["t"]
    assert round(float(res.pvalue), 3) == v["p"]
    assert round(t.mean() - c.mean(), 1) == v["diff"]
    assert len(df) == v["n_total"] == 60
    assert v["p"] < 0.05  # clean paper has a clearly significant primary result


def test_every_reported_number_appears_in_the_pdf_text(tmp_path):
    truth = write_paper(tmp_path, "P01")
    v = truth["values"]
    with pymupdf.open(tmp_path / "papers" / "P01" / "paper.pdf") as doc:
        text = " ".join(page.get_text() for page in doc)
    flat = " ".join(text.split())
    assert f"t({v['df']}) = {v['t']:.2f}" in flat
    assert f"{v['diff']:.1f} points" in flat
    assert f"N = {v['n_total']}" in flat
    for g in ("Control", "Treatment"):
        assert f"{v['score_mean'][g]:.1f} ({v['score_sd'][g]:.1f})" in flat
        assert f"{v['responders'][g]} ({v['responder_pct'][g]:.1f}%)" in flat
    for heading in ("Abstract", "2 Methods", "3 Results", "Table 1.", "Table 2.", "Figure 1.", "References"):
        assert heading in flat


def test_generated_script_parses_and_is_not_executed_here(tmp_path):
    write_paper(tmp_path, "P01")
    src = (tmp_path / "papers" / "P01" / "code" / "analysis.py").read_text(encoding="utf-8")
    ast.parse(src)  # syntax only; supplied code never runs outside the sandbox (plan 14.3)
    assert "RESPONDER_THRESHOLD = 70.0" in src and "data/results.csv" in src


def test_generation_is_deterministic(tmp_path):
    write_paper(tmp_path / "a", "P01")
    write_paper(tmp_path / "b", "P01")
    for rel in ("paper.pdf", "data/results.csv", "code/analysis.py"):
        a = (tmp_path / "a" / "papers" / "P01" / rel).read_bytes()
        b = (tmp_path / "b" / "papers" / "P01" / rel).read_bytes()
        assert hashlib.sha256(a).hexdigest() == hashlib.sha256(b).hexdigest(), rel


def test_build_values_is_stable_for_a_seed():
    assert build_values(7)[1] == build_values(7)[1]
