"""Reproduces the statistics reported in the paper. Run from the paper folder."""
import numpy as np
import pandas as pd
from scipy import stats

ALPHA = 0.05
RESPONDER_THRESHOLD = 70.0

df = pd.read_csv("data/results.csv")
df["responder"] = (df["score"] >= RESPONDER_THRESHOLD).astype(int)

treat = df[df["group"] == "Treatment"]
ctrl = df[df["group"] == "Control"]

for name, g in (("Control", ctrl), ("Treatment", treat)):
    print(f"Table 1 | {name} | n {len(g)} | Mean {g['score'].mean():.1f} | SD {g['score'].std(ddof=1):.1f}")

res = stats.ttest_ind(treat["score"], ctrl["score"], equal_var=True)
dof = len(treat) + len(ctrl) - 2
diff = treat["score"].mean() - ctrl["score"].mean()
sp = np.sqrt(((len(treat) - 1) * treat["score"].var(ddof=1) + (len(ctrl) - 1) * ctrl["score"].var(ddof=1)) / dof)
se = sp * np.sqrt(1 / len(treat) + 1 / len(ctrl))
tcrit = stats.t.ppf(1 - ALPHA / 2, dof)
print(f"Difference {diff:.1f} | 95% CI [{diff - tcrit * se:.1f}, {diff + tcrit * se:.1f}]")
print(f"t({dof}) = {res.statistic:.2f} | p = {res.pvalue:.3f} | d = {diff / sp:.2f}")

for name, g in (("Control", ctrl), ("Treatment", treat)):
    print(f"Table 2 | {name} | Symptom count Mean {g['symptom_count'].mean():.2f} | SD {g['symptom_count'].std(ddof=1):.2f}")
    print(f"Table 2 | {name} | Responders {int(g['responder'].sum())} | {100 * g['responder'].mean():.1f}%")
