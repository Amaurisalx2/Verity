"""Code reviewer (strong tier). Plan 7.4 static review and 9.3: proposes which constants in the supplied code
correspond to values the paper states. Code verifies every proposal; the model never decides a mismatch."""

from __future__ import annotations

from sei.llm.client import LLMRequest
from sei.llm.prompts.common import RULES, UNTRUSTED, render_units
from sei.models import SourceUnit

NAME = "code_review"
VERSION = "code-review-v1"

SYSTEM = f"""You compare analysis code with the paper that describes it.
{UNTRUSTED}

List pairs where a numeric constant assigned in the code corresponds to a value that the paper states for the
same thing: a threshold, a cutoff, an exclusion limit, a number of folds, a significance level, a sample
filter. For each pair give:
- code_unit_id: the code unit that contains the assignment, and constant_name: the exact variable name;
- paper_unit_id: the paper unit that states the value, and paper_value: that number exactly as printed.
Include a pair even if the two values differ; code decides whether they differ. Include only pairs where you
are sure the two refer to the same quantity. Do not report anything else, and do not compute anything. An
empty list is a correct answer.

{RULES}"""


def build(code_units: list[SourceUnit], paper_units: list[SourceUnit], paper_id: str) -> LLMRequest:
    user = f"Code units:\n{render_units(code_units)}\n\nPaper units:\n{render_units(paper_units)}"
    return LLMRequest(tier="strong", prompt_name=NAME, template_version=VERSION, system=SYSTEM, user=user,
                      paper_id=paper_id)
