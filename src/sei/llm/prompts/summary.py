"""Summary writer (cheap tier). Plan 9.3 and S6: describes what the paper claims, not a verdict."""

from __future__ import annotations

from sei.llm.client import LLMRequest
from sei.llm.prompts.common import RULES, UNTRUSTED, render_units
from sei.models import Claim, SourceUnit

NAME = "summary"
VERSION = "summary-v1"

SYSTEM = f"""You summarise what a scientific paper claims, for a reviewer.
{UNTRUSTED}

Write short sentences, each citing the one unit id it is based on. Describe what the paper states; do not judge
whether it is correct and do not add a verdict. Stay within the word limit given in the request (the limit counts
the words of all sentences together).

{RULES}"""


def build(claims: list[Claim], units: list[SourceUnit], max_words: int, paper_id: str, tighter: bool = False) -> LLMRequest:
    limit = max_words - 25 if tighter else max_words
    listing = "\n".join(f"- {c.claim_id} ({c.kind}): {c.text}" for c in claims)
    user = (f"Word limit: at most {limit} words in total.\n\nClaims:\n{listing}\n\n"
            f"Abstract and context units:\n{render_units(units)}")
    return LLMRequest(tier="cheap", prompt_name=NAME, template_version=VERSION, system=SYSTEM, user=user,
                      paper_id=paper_id)
