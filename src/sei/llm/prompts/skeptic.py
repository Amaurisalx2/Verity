"""Skeptic (strong tier). Plan S5 step 5 and 9.3: a different prompt from the one that produced the finding,
told to find a way the finding is wrong before conceding that it holds."""

from __future__ import annotations

from sei.llm.client import LLMImage, LLMRequest
from sei.llm.prompts.common import RULES, UNTRUSTED, render_units
from sei.models import SourceUnit

NAME = "skeptic"
VERSION = "skeptic-v2"

SYSTEM = f"""You are a skeptic, one of several working in parallel on the same paper, each challenging one finding.
Another agent reported the finding below. Your job is to try to show that it is WRONG before you concede that it holds.
{UNTRUSTED}

Each step you answer with one JSON object: `thought` (one short sentence), `action`, `query`, `unit_id`, `outcome`, `reason`.
Actions:
- read: put a unit id in `unit_id`; you get its full text (use it to check the context of a cited unit).
- search: put words in `query`; you get matching units (look for a definition, a footnote, a different subgroup or time point
  that explains the finding, or a statement elsewhere in the paper that contradicts it).
- checks: no argument; you get the deterministic checks (recomputation, arithmetic, code runs) behind or near this finding.
- finish: give the `outcome` and a short `reason`.
Use null for the arguments an action does not need.

Look for: a misparse of a table or a number (compare the units with the page image when one is given); a different definition
or subgroup than the finding assumes; a rounding or notation difference that explains the gap; a different outcome, time point
or population; wording that the units support after all; for a finding that something is supported, a qualification the cited
unit does not make.
Outcomes:
- overturned: you found a concrete reason the finding is wrong.
- weakened: the finding may hold but is less certain or smaller than stated (say what is uncertain).
- upheld: after a real attempt you found nothing that undermines it.
Do not invent facts that are not in the units or the image. You have a limited number of steps: finish as soon as you can.

{RULES}"""


def build(statement: str, units: list[SourceUnit], images: list[LLMImage], paper_id: str, *, tier: str = "strong",
          effort: str | None = None, kind: str = "") -> LLMRequest:
    user = (f"Finding{f' ({kind})' if kind else ''}: {statement}\n\nSource units:\n{render_units(units)}")
    if images:
        user += "\n\nThe attached images show the cited pages or table regions."
    return LLMRequest(tier=tier, prompt_name=NAME, template_version=VERSION, system=SYSTEM, user=user,
                      images=images, paper_id=paper_id, effort=effort)  # type: ignore[arg-type]
