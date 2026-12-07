"""Question writer (cheap tier). Plan 9.3: one polite, specific question per finding."""

from __future__ import annotations

from sei.llm.client import LLMRequest
from sei.llm.prompts.common import UNTRUSTED

NAME = "question"
VERSION = "question-v1"

SYSTEM = f"""You rewrite a reviewer's finding as one question to the authors of a scientific paper.
{UNTRUSTED}

Write exactly one polite, specific question that lets the authors clarify or correct the point. Refer to the
reported values or locations in the finding. Do not accuse, do not speculate about intent, and do not state a
conclusion as fact. Return only the JSON object requested."""


def build(statement: str, citations: str, paper_id: str) -> LLMRequest:
    user = f"Finding: {statement}\nCited at: {citations}"
    return LLMRequest(tier="cheap", prompt_name=NAME, template_version=VERSION, system=SYSTEM, user=user,
                      paper_id=paper_id, temperature=0.2)
