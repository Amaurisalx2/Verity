"""Deterministic numeric grounding for generated prose.

A sentence may only state a number that appears in the text it cites. This is the cheap half of invariant 2: the
citation validator proves the quote exists, and this proves no other figure was invented around it.
"""

from __future__ import annotations

import re

_NUMBER = re.compile(r"\d[\d,.]*")
# Claim, finding, relation and paper-scoped ids contain digits but are not evidence.
_ID = re.compile(r"\b(?:[A-Za-z][\w.-]*:[A-Za-z]*\d+|[FUDCR]-\d{3,}|SHA-\d+)\b")


def number_values(text: str, *, ignore_ids: bool = False) -> set[float]:
    """Numbers written in `text`, with thousands separators and decimal commas normalised."""
    if ignore_ids:
        text = _ID.sub(" ", text)
    values: set[float] = set()
    for raw in _NUMBER.findall(text):
        raw = raw.rstrip(".,")
        if not raw:
            continue
        if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", raw):
            raw = raw.replace(",", "")
        else:
            raw = raw.replace(",", ".")
        try:
            values.add(float(raw))
        except ValueError:
            continue
    return values


def numbers_grounded(text: str, sources: str, *, ignore_ids: bool = False) -> bool:
    """True when every number in `text` also appears in `sources`."""
    return number_values(text, ignore_ids=ignore_ids) <= number_values(sources)
