"""Claim and EvidenceEdge (plan 5.2)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from .locator import Locator


class NumericAssertion(BaseModel):
    value: float
    unit: str | None = None
    comparator: Literal["=", "<", ">", "<=", ">=", "approx"] = "="
    population: str | None = None


class Claim(BaseModel):
    claim_id: str  # "C01"
    paper_id: str
    text: str  # verbatim from the paper
    locators: list[Locator]
    kind: Literal["primary", "secondary"]
    quantitative: bool
    numeric_assertions: list[NumericAssertion] = []


class EvidenceEdge(BaseModel):
    edge_id: str
    paper_id: str
    src: str  # node id: claim, table, figure, analysis, dataset, code_file, check
    dst: str
    relation: Literal[
        "supported_by", "contradicted_by", "qualified_by", "depends_on", "computed_from", "verified_by"
    ]
    locators: list[Locator] = []
    origin: Literal["llm", "code"]
