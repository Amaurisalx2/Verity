"""Citation validator (plan S5 step 2, invariant 2): proves that cited text and numbers exist where cited.

It checks that the locator resolves, that the quote is a substring of the cited text after normalisation
(whitespace, hyphenation, ligatures, Unicode variants) or matches with similarity >= 0.95, and that every
cited number appears among the numbers parsed from that text. An accepted quote is rewritten to the exact
source substring and the locator gets the unit's bounding boxes. Validity is not relevance: whether the
text supports a conclusion is the entailment check's job.
"""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

from pydantic import BaseModel

from sei.config import Config
from sei.ingest.index import LocatorNotFound, resolve
from sei.ingest.numbers import parse_numbers
from sei.models import Citation, SourceIndex

_DASHES = dict.fromkeys(map(ord, "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"), "-")
_QUOTES = {ord("\u2018"): "'", ord("\u2019"): "'", ord("\u201c"): '"', ord("\u201d"): '"',
           ord("\u00b4"): "'", ord("`"): "'"}
_REMOVE = {"\u00ad", "\u200b", "\u200c", "\u200d", "\ufeff"}
_SEED = 8


def normalize_with_map(text: str) -> tuple[str, list[int]]:
    """Normalised text and, for each normalised character, the index of the source character it came from."""
    chars: list[str] = []
    idx: list[int] = []
    for i, ch in enumerate(text):
        if ch in _REMOVE:
            continue
        if ch.isspace():
            if chars and chars[-1] != " ":
                chars.append(" ")
                idx.append(i)
            continue
        for out in unicodedata.normalize("NFKC", ch).translate(_DASHES).translate(_QUOTES):
            chars.append(out)
            idx.append(i)
    while chars and chars[-1] == " ":
        chars.pop()
        idx.pop()
    # A hyphen followed by whitespace between lowercase letters is a line-break hyphenation: join.
    joined = "".join(chars)
    drop: set[int] = set()
    for m in re.finditer(r"(?<=[a-z])-\s+(?=[a-z])", joined):
        drop.update(range(m.start(), m.end()))
    if drop:
        keep = [i for i in range(len(chars)) if i not in drop]
        return "".join(chars[i] for i in keep), [idx[i] for i in keep]
    return joined, idx


def _original_span(text: str, idx: list[int], start: int, end: int) -> str:
    return text[idx[start]: idx[end - 1] + 1]


def find_quote(text: str, quote: str, min_similarity: float) -> str | None:
    """The exact substring of `text` that `quote` refers to, or None."""
    nt, tmap = normalize_with_map(text)
    nq, _ = normalize_with_map(quote)
    if not nq:
        return None
    pos = nt.find(nq)
    if pos != -1:
        return _original_span(text, tmap, pos, pos + len(nq))
    if len(nq) < _SEED:
        return None
    grams = {}
    for j in range(len(nq) - _SEED + 1):
        grams.setdefault(nq[j:j + _SEED], j)
    starts: set[int] = set()
    for i in range(len(nt) - _SEED + 1):
        j = grams.get(nt[i:i + _SEED])
        if j is not None:
            starts.add(i - j)
    best, best_ratio = None, 0.0
    for s in sorted(starts):
        s = max(s, 0)
        window = nt[s:s + len(nq)]
        if len(window) < len(nq) * 0.9:
            continue
        r = SequenceMatcher(None, window, nq, autojunk=False).ratio()
        if r > best_ratio:
            best, best_ratio = (s, s + len(window)), r
    if best and best_ratio >= min_similarity:
        return _original_span(text, tmap, best[0], best[1])
    return None


class CitationResult(BaseModel):
    valid: bool
    reason: str | None = None  # locator_not_found | quote_too_long | quote_not_found | number_not_found
    citation: Citation


def validate_citation(citation: Citation, index: SourceIndex, paper_root: Path, cfg: Config) -> CitationResult:
    def fail(reason: str) -> CitationResult:
        return CitationResult(valid=False, reason=reason, citation=citation)

    try:
        resolved = resolve(index, paper_root, citation.locator)
    except LocatorNotFound:
        return fail("locator_not_found")

    if resolved.unit is not None and (resolved.unit.structured or {}).get("instruction_like"):
        return fail("instruction_like_text")

    quote = citation.quote
    if quote is not None:
        if len(quote) > cfg.validator.max_quote_chars:
            return fail("quote_too_long")
        exact = find_quote(resolved.text, quote, cfg.validator.fuzzy_min_similarity)
        if exact is None:
            return fail("quote_not_found")
        if len(exact) > cfg.validator.max_quote_chars:
            return fail("quote_too_long")
        quote = exact

    if citation.values:
        numbers = resolved.unit.numbers if resolved.unit is not None else parse_numbers(resolved.text)
        for v in citation.values.values():
            if not any(abs(v - n.value) <= 1e-9 * max(1.0, abs(v)) for n in numbers):
                return fail("number_not_found")

    fixed = citation.model_copy(update={"quote": quote, "locator": resolved.locator.model_copy(
        update={"bboxes": resolved.bboxes})})
    return CitationResult(valid=True, citation=fixed)
