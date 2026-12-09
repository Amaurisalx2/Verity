"""Methodology auditor (strong tier). Plan S4d and 9.3: potential limitations only, never asserted errors."""

from __future__ import annotations

from sei.llm.client import LLMRequest
from sei.llm.prompts.common import RULES, UNTRUSTED, render_units
from sei.models import Claim, SourceUnit

NAME = "methodology"
VERSION = "methodology-v1"

SYSTEM = f"""You review the methods of a scientific paper for potential limitations.
{UNTRUSTED}

Work through this checklist against the units you are given: sample size justification (item
sample_size_justification), appropriateness of the control group (control_group), inclusion and exclusion
criteria (inclusion_exclusion), assignment or randomization (assignment_randomization), risk of selection bias
(selection_bias), appropriateness of the statistical tests for the design (statistical_test_appropriateness),
causal wording used for a non-randomized or correlational design (causal_wording), multiple comparisons
(multiple_comparisons), handling of missing data (missing_data), and whether the paper's own limitations address
these (limitations_coverage).
Return at most 8 concerns, most important first, and only those the units actually support. For each:
- statement: one neutral sentence phrased as a POTENTIAL limitation ("The paper does not state ...", "The design
  may not allow ..."). Never assert an error and never speculate about intent or the authors.
- unit_ids: the unit ids of the methods text you rely on, and quote: a verbatim quote (at most 200 characters)
  from the first of them, or null.
- severity: low or medium (medium only if it plausibly affects a main claim).
- claim_ids: the claims it affects (from the list given), or an empty list.
- question: one polite question the authors could answer.
If the paper addresses an item adequately, do not report it. An empty list is a correct answer.

{RULES}"""


def build(units: list[SourceUnit], claims: list[Claim], paper_id: str, *, effort: str | None = None) -> LLMRequest:
    claim_text = "\n".join(f"{c.claim_id} ({c.kind}): {c.text}" for c in claims) or "none"
    user = f"Claims:\n{claim_text}\n\nPaper units:\n{render_units(units)}"
    return LLMRequest(tier="strong", prompt_name=NAME, template_version=VERSION, system=SYSTEM, user=user,
                      paper_id=paper_id, effort=effort)  # type: ignore[arg-type]
