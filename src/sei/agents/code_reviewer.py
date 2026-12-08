"""S4c code reviewer (plan 7.4): the strong model proposes constant-to-paper pairs; code verifies them."""

from __future__ import annotations

from sei.agents.context import section_categories
from sei.llm.client import LLMClient
from sei.llm.prompts import code_review as prompt
from sei.llm.schemas import CodeReviewOutput, ConstantComparison
from sei.models import SourceIndex, SourceUnit

MAX_CHARS = 24_000


def review_units(index: SourceIndex) -> tuple[list[SourceUnit], list[SourceUnit]]:
    cats = section_categories(index)
    code = [u for u in index.units if u.kind == "code_block" and (u.structured or {}).get("language") == "python"
            and any(n for n in u.numbers)]
    paper = [u for u in index.units if u.kind == "paragraph" and u.numbers
             and cats.get(u.locator.section or "") in ("methods", "results", "abstract", None, "other")]
    out: tuple[list[SourceUnit], list[SourceUnit]] = ([], [])
    size = 0
    for target, units in ((out[0], code), (out[1], paper)):
        for u in units:
            if size + len(u.text) <= MAX_CHARS:
                target.append(u)
                size += len(u.text)
    return out


def propose_constants(index: SourceIndex, llm: LLMClient, paper_id: str) -> list[ConstantComparison]:
    """Raises LLMError subclasses. Returns the model's proposals unverified."""
    code, paper = review_units(index)
    if not code or not paper:
        return []
    return llm.complete(prompt.build(code, paper, paper_id), CodeReviewOutput).comparisons
