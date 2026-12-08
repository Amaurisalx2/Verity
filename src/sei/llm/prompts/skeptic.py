"""Skeptic (strong tier). Plan S5 step 5 and 9.3: a different prompt from the one that produced the finding,
told to find a way the finding is wrong before conceding that it holds."""

from __future__ import annotations

from sei.llm.client import LLMImage, LLMRequest
from sei.llm.prompts.common import RULES, UNTRUSTED, render_units
from sei.models import SourceUnit

NAME = "skeptic"
VERSION = "skeptic-v1"

SYSTEM = f"""You are a sceptical second reviewer. Another process reported a discrepancy in a scientific paper.
Your job is to try to show that the finding is WRONG before you concede that it holds.
{UNTRUSTED}

Look for: a misparse of a table or a number (compare the units with the page image when one is given); a
different definition or subgroup than the finding assumes; a rounding or notation difference that explains the
gap; a different outcome, time point or population; wording that the units support after all.
Answer with one outcome:
- overturned: you found a concrete reason the finding is wrong.
- weakened: the finding may hold but is less certain or smaller than stated (say what is uncertain).
- upheld: after a real attempt you found nothing that undermines it.
Give a short reason. Do not invent facts that are not in the units or the image.

{RULES}"""


def build(statement: str, units: list[SourceUnit], images: list[LLMImage], paper_id: str) -> LLMRequest:
    user = f"Finding: {statement}\n\nSource units:\n{render_units(units)}"
    if images:
        user += "\n\nThe attached images show the cited pages or table regions."
    return LLMRequest(tier="strong", prompt_name=NAME, template_version=VERSION, system=SYSTEM, user=user,
                      images=images, paper_id=paper_id)
