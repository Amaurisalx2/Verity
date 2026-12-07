"""Output schemas handed to the LLMs (plan 9.1). They are deliberately flat and fully required, with
nullable fields for 'not found', so strict constrained decoding applies. Dicts are avoided (open-ended
objects cannot be strict); named values are lists of {name, value}.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class NamedValue(BaseModel):
    name: str
    value: float


class LLMNumericAssertion(BaseModel):
    value: float
    unit: str | None
    comparator: Literal["=", "<", ">", "<=", ">=", "approx"]
    population: str | None


class LLMClaim(BaseModel):
    text: str  # verbatim substring of the cited unit
    unit_id: str
    kind: Literal["primary", "secondary"]
    quantitative: bool
    numeric_assertions: list[LLMNumericAssertion]


class ClaimsOutput(BaseModel):
    claims: list[LLMClaim]


class LLMEdge(BaseModel):
    relation: Literal["supported_by", "contradicted_by", "qualified_by"]
    unit_id: str
    quote: str | None  # verbatim, at most 200 characters
    values: list[NamedValue]  # numbers the statement relies on, as printed in the unit
    title: str  # at most 12 words
    statement: str  # neutral sentence naming what the unit reports and how it relates to the claim


class EvidenceOutput(BaseModel):
    edges: list[LLMEdge]
    reasoning: str  # brief; logged only, never used as a verdict


class EntailmentOutput(BaseModel):
    verdict: Literal["entailed", "partial", "not_entailed"]
    reason: str  # one sentence


class SummarySentence(BaseModel):
    text: str
    unit_id: str


class SummaryOutput(BaseModel):
    sentences: list[SummarySentence]


class QuestionOutput(BaseModel):
    question: str


class QuoteRepairOutput(BaseModel):
    quote: str | None  # corrected verbatim quote from the unit, or null when the unit does not contain it
