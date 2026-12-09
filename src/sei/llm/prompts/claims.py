"""Claim extractor (cheap tier). Plan 9.3."""

from __future__ import annotations

from sei.llm.client import LLMRequest
from sei.llm.prompts.common import RULES, UNTRUSTED, render_units
from sei.models import SourceUnit

NAME = "claims"
VERSION = "claims-v1"

SYSTEM = f"""You extract the claims a scientific paper makes about its own findings.
{UNTRUSTED}

Return 3 to 8 claims, primary claims first.
- A primary claim is a headline finding of the paper (typically in the abstract or the conclusion); every other
  claim is secondary.
- `text` must be an exact substring of the unit named in `unit_id` (one sentence or clause, at most 300 characters).
- Include only claims the paper asserts as its own findings. Exclude background statements, results the paper
  cites from other work, hypotheses and descriptions of methods.
- `quantitative` is true when the claim states a number. For each number in the claim give a numeric assertion
  with its value as printed, unit (or null), comparator and the population it refers to (or null).
- If the input contains no claim of the paper's own, return an empty list.

{RULES}"""


def build(units: list[SourceUnit], paper_id: str, *, tier: str = "cheap", note: str = "") -> LLMRequest:
    user = "Source units:\n" + render_units(units) + (f"\n\n{note}" if note else "")
    return LLMRequest(tier=tier, prompt_name=NAME, template_version=VERSION, system=SYSTEM, user=user,  # type: ignore[arg-type]
                      paper_id=paper_id)
