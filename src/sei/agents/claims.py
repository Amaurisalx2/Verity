"""S2 claim extraction (plan S2): the LLM proposes, code validates. Every kept claim's text is a verbatim
substring of a unit that was in the prompt; the others are dropped and reported."""

from __future__ import annotations

from dataclasses import dataclass, field
from difflib import SequenceMatcher

from sei.agents.context import claim_input_units
from sei.config import Config
from sei.llm.client import LLMClient
from sei.llm.prompts import claims as prompt
from sei.llm.schemas import ClaimsOutput
from sei.models import Claim, NumericAssertion, SourceIndex
from sei.verify.validator import find_quote, normalize_with_map

MAX_CLAIMS = 8
MAX_CLAIM_CHARS = 400


@dataclass
class ClaimResult:
    claims: list[Claim] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)  # one neutral reason per dropped proposal


SWEEP_NOTE = ("An earlier, narrower reading of this document found no claim. Read all of it, including slides, headings and "
              "conclusions, and return what it asserts as its own findings or conclusions.")


def sweep_windows(index: SourceIndex) -> list[list]:
    """The whole text in reading order, in windows the model can take (re-planning after a first reading found nothing)."""
    from sei.agents.context import MAX_CLAIM_INPUT_CHARS

    body = [u for u in index.units if u.kind in ("paragraph", "heading") and u.locator.kind == "text" and len(u.text) >= 12]
    windows: list[list] = [[]]
    size = 0
    for u in body:
        if size + len(u.text) > MAX_CLAIM_INPUT_CHARS and windows[-1]:
            windows.append([])
            size = 0
        windows[-1].append(u)
        size += len(u.text)
    return windows[:3]


def extract_claims(index: SourceIndex, llm: LLMClient, cfg: Config, paper_id: str, *, sweep: bool = False) -> ClaimResult:
    """Raises LLMError subclasses; the caller degrades the paper (`Cannot be assessed`). `sweep` is the second attempt: the
    strong model reads the whole document in windows."""
    res = ClaimResult()
    if sweep:
        windows = sweep_windows(index)
        units = [u for w in windows for u in w]
        proposals = []
        for w in windows:
            proposals += llm.complete(prompt.build(w, paper_id, tier="strong", note=SWEEP_NOTE), ClaimsOutput).claims
        out = ClaimsOutput(claims=proposals)
    else:
        units = claim_input_units(index)
        if units:
            out = llm.complete(prompt.build(units, paper_id), ClaimsOutput)
    if not units:
        res.dropped.append("no abstract, results or discussion paragraphs were found to extract claims from")
        return res
    by_id = {u.unit_id: u for u in units}

    kept: list[tuple[str, Claim]] = []
    for proposal in out.claims:
        unit = by_id.get(proposal.unit_id)
        if unit is None:
            res.dropped.append(f"claim cites {proposal.unit_id!r}, which was not in the input")
            continue
        exact = find_quote(unit.text, proposal.text, cfg.validator.fuzzy_min_similarity)
        if exact is None or len(exact) > MAX_CLAIM_CHARS:
            res.dropped.append(f"claim text not found verbatim in {unit.unit_id}")
            continue
        norm = normalize_with_map(exact)[0].lower()
        if any(norm == n or SequenceMatcher(None, norm, n, autojunk=False).ratio() >= 0.9 for n, _ in kept):
            res.dropped.append(f"duplicate claim in {unit.unit_id}")
            continue
        kept.append((norm, Claim(
            claim_id="", paper_id=paper_id, text=exact, locators=[unit.locator], kind=proposal.kind,
            quantitative=proposal.quantitative,
            numeric_assertions=[NumericAssertion(value=a.value, unit=a.unit, comparator=a.comparator,
                                                 population=a.population) for a in proposal.numeric_assertions])))

    ordered = [c for _, c in kept if c.kind == "primary"] + [c for _, c in kept if c.kind != "primary"]
    if len(ordered) > MAX_CLAIMS:
        res.dropped.append(f"{len(ordered) - MAX_CLAIMS} claims beyond the limit of {MAX_CLAIMS} were not kept")
        ordered = ordered[:MAX_CLAIMS]
    for i, c in enumerate(ordered, start=1):
        c.claim_id = f"C{i:02d}"
    res.claims = ordered
    return res
