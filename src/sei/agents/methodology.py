"""S4d methodology auditor (plan S4d): the strong model proposes potential limitations from the methods;
`verify/concerns.py` checks every proposal with code and the entailment step."""

from __future__ import annotations

from sei.agents.context import paragraphs_in
from sei.llm.client import LLMClient
from sei.llm.prompts import methodology as prompt
from sei.llm.schemas import MethodConcern, MethodologyOutput
from sei.models import Claim, SourceIndex, SourceUnit

MAX_CHARS = 28_000
MIN_CHARS = 1_500  # below this the heading-based selection found too little to audit
MAX_CONCERNS = 8


def audit_units(index: SourceIndex) -> list[SourceUnit]:
    """Methods, discussion and conclusion text, plus the abstract (where design and causal wording show)."""
    wanted = paragraphs_in(index, {"abstract", "methods", "discussion", "conclusion"})
    if sum(len(u.text) for u in wanted) < MIN_CHARS:  # an essay, a report or slides: no such headings, so read the whole text
        wanted = [u for u in index.units if u.kind == "paragraph" and u.locator.kind == "text" and len(u.text) >= 12]
    out, size = [], 0
    for u in wanted:
        if size + len(u.text) <= MAX_CHARS:
            out.append(u)
            size += len(u.text)
    return out


def audit_methodology(index: SourceIndex, claims: list[Claim], llm: LLMClient, paper_id: str, *, effort: str | None = None
                      ) -> tuple[list[SourceUnit], list[MethodConcern]]:
    """The units the model saw and its concerns (unverified). Raises LLMError subclasses."""
    units = audit_units(index)
    if not units:
        return [], []
    out = llm.complete(prompt.build(units, claims, paper_id, effort=effort), MethodologyOutput)
    return units, out.concerns[:MAX_CONCERNS]
