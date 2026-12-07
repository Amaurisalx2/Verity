"""Entailment check (plan S5 step 3): do the cited units support the statement as written?"""

from __future__ import annotations

from sei.llm.client import LLMClient
from sei.llm.prompts import entailment as prompt
from sei.llm.schemas import EntailmentOutput
from sei.models import SourceUnit


def check_entailment(statement: str, units: list[SourceUnit], llm: LLMClient, paper_id: str) -> EntailmentOutput:
    """The model sees nothing but the statement and the cited units. Raises LLMError subclasses."""
    return llm.complete(prompt.build(statement, units, paper_id), EntailmentOutput)
