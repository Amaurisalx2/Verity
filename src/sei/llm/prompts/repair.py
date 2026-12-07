"""Quote repair (cheap tier). Plan S5 step 2: one attempt to fix a quote that failed validation."""

from __future__ import annotations

from sei.llm.client import LLMRequest
from sei.llm.prompts.common import RULES, UNTRUSTED, render_units
from sei.models import SourceUnit

NAME = "quote_repair"
VERSION = "quote-repair-v1"

SYSTEM = f"""A quote was meant to come from a source unit but does not match it.
{UNTRUSTED}

Return the corrected quote: an exact substring of the unit (at most 200 characters) that says what the failed
quote was meant to say. If the unit does not contain it, return null.

{RULES}"""


def build(unit: SourceUnit, failed_quote: str, paper_id: str) -> LLMRequest:
    user = f"Failed quote: {failed_quote}\n\n{render_units([unit])}"
    return LLMRequest(tier="cheap", prompt_name=NAME, template_version=VERSION, system=SYSTEM, user=user,
                      paper_id=paper_id)
