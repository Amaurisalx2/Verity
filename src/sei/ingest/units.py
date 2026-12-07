"""Shared constructor for SourceUnit records."""

from __future__ import annotations

import hashlib

from sei.ingest.numbers import parse_numbers
from sei.models import Locator, SourceUnit
from sei.models.source import ParsedNumber, UnitKind


def make_unit(locator: Locator, kind: UnitKind, text: str, *, parent_id: str | None = None,
              structured: dict | None = None, confidence: float = 1.0,
              numbers: list[ParsedNumber] | None = None) -> SourceUnit:
    return SourceUnit(
        unit_id=locator.canonical, locator=locator, kind=kind, text=text,
        numbers=parse_numbers(text) if numbers is None else numbers,
        parent_id=parent_id, structured=structured,
        content_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        extraction_confidence=confidence,
    )
