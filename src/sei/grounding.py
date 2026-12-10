"""Deterministic numeric grounding for generated prose.

A sentence may only state a number that appears in the text it cites. This is the cheap half of invariant 2: the
citation validator proves the quote exists, and this proves no other figure was invented around it.
"""

from __future__ import annotations

import re

from sei.ingest.numbers import parse_numbers

# Claim, finding and protocol ids contain digits but are not evidence.
_ID = re.compile(r"\b(?:[FUDCR]-\d{2,}|SHA-\d+)\b")


def number_values(text: str, *, ignore_ids: bool = False) -> set[float]:
    """Numbers written in `text`, parsed with the same rules as the paper (decimal commas, leading-dot decimals)."""
    if ignore_ids:
        text = _ID.sub(" ", text)
    return {n.value for n in parse_numbers(text)}


def numbers_grounded(text: str, sources: str, *, ignore_ids: bool = False) -> bool:
    """True when every number in `text` also appears in `sources`."""
    return number_values(text, ignore_ids=ignore_ids) <= number_values(sources)
