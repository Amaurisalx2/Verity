"""Quote repair (plan S5 step 2): one LLM attempt to fix a quote that failed validation."""

from __future__ import annotations

from sei.llm.client import LLMClient
from sei.llm.prompts import repair as prompt
from sei.llm.schemas import QuoteRepairOutput
from sei.models import SourceUnit


def repair_quote(unit: SourceUnit, failed_quote: str, llm: LLMClient, paper_id: str) -> str | None:
    """A corrected quote proposed by the model (still to be validated by code), or None."""
    return llm.complete(prompt.build(unit, failed_quote, paper_id), QuoteRepairOutput).quote
