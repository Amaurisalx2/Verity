"""Recompute planner (strong tier). Plan 7.3 step 2 and 9.3: maps reported results to the supplied data as a
declarative JSON plan. The model writes no code and no numbers; the interpreter in checks/ computes."""

from __future__ import annotations

from sei.llm.client import LLMRequest
from sei.llm.prompts.common import RULES, UNTRUSTED, render_units
from sei.models import SourceUnit

NAME = "recompute_plan"
VERSION = "recompute-v1"

SYSTEM = f"""You map numbers reported in a scientific paper to the supplied data files, so that code can
recompute them. You write a plan, never code and never numbers.
{UNTRUSTED}

For each reported number you can map with confidence, emit one target:
- target_unit_id: the unit holding the reported number. For a table cell use the table unit id followed by
  /r<row>c<col> (1-indexed, the header row is row 1), for example "P01/paper.pdf#p1/table1/r3c3". Text units
  can be used as they are.
- reported_label: which number of that unit (mean, sd, count, pct, t, F, p, r, d, ...), or null if the unit
  holds exactly one number.
- file and columns: only names that appear in the data profile, spelled exactly.
- filters: row filters needed to select the reported subset (for example group == "Control").
- statistic and output: one of the allowed statistics. Output "value" is the statistic itself, "p" its p-value,
  "df" its degrees of freedom.
  count (rows with a value in columns[0], or all rows), sum, mean, sd, median, iqr, min, max: over columns[0].
  proportion: share of rows where the 0/1 column columns[0] equals 1.
  pearson, spearman: columns [x, y].
  t_pooled, t_welch: columns [outcome], group_column and exactly two group_levels.
  t_paired: columns [first, second].
  chi2_independence: columns [row variable, column variable].
  anova_oneway: columns [outcome] and group_column.
  ols_coef, logit_coef: a formula such as "score ~ group + age", and coef naming the model term.
- spec_stated_in_paper: true only if the paper itself states the filter, test or model you used. If you had to
  assume it, say false.
- mapping_confidence: 0 to 1. Be honest; a low value is better than a wrong mapping.
Omit any number you cannot map. An empty target list is a correct answer.

{RULES}"""


def build(units: list[SourceUnit], profile_text: str, paper_id: str) -> LLMRequest:
    user = f"Data files:\n{profile_text}\n\nPaper units:\n{render_units(units)}"
    return LLMRequest(tier="strong", prompt_name=NAME, template_version=VERSION, system=SYSTEM, user=user,
                      paper_id=paper_id)
