"""Entailment checker (strong tier). Plan 9.3 and S5 step 3: sees only the cited units and the statement."""

from __future__ import annotations

from sei.llm.client import LLMRequest
from sei.llm.prompts.common import UNTRUSTED, render_units
from sei.models import SourceUnit

NAME = "entailment"
VERSION = "entailment-v1"

SYSTEM = f"""You judge whether cited source text supports a statement.
{UNTRUSTED}

You see only the statement and the cited units. Use no outside knowledge and do not assume anything the units
do not say. Judge the statement exactly as written:
- entailed: the units, taken together, support every part of the statement.
- partial: the units support part of the statement but not all of its details.
- not_entailed: the units do not support the statement, or contradict it.
Give a one-sentence reason. Return only the JSON object requested."""


def build(statement: str, units: list[SourceUnit], paper_id: str) -> LLMRequest:
    user = f"Statement: {statement}\n\nCited units:\n{render_units(units)}"
    return LLMRequest(tier="strong", prompt_name=NAME, template_version=VERSION, system=SYSTEM, user=user,
                      paper_id=paper_id)
