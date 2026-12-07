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


Statistic = Literal[
    "count", "sum", "mean", "sd", "median", "iqr", "min", "max", "proportion", "pearson", "spearman",
    "t_pooled", "t_welch", "t_paired", "chi2_independence", "anova_oneway", "ols_coef", "logit_coef",
]


class PlanFilter(BaseModel):
    column: str
    op: Literal["==", "!=", "<", "<=", ">", ">="]
    value: str  # parsed against the column's type by the interpreter


class PlanTarget(BaseModel):
    """One reported number mapped to the data, in the declarative format of plan 7.3 (never code)."""

    target_unit_id: str  # table cell or text unit that holds the reported number
    reported_label: str | None  # which number of that unit: "mean", "sd", "count", "pct", "t", "p", ...
    file: str  # data file, relative to the paper folder
    filters: list[PlanFilter]
    statistic: Statistic
    output: Literal["value", "p", "df"]
    columns: list[str]
    group_column: str | None
    group_levels: list[str]  # the two compared levels for t tests; optional subset for ANOVA
    formula: str | None  # for ols_coef / logit_coef only
    coef: str | None  # the model term whose coefficient is reported
    expected_label_context: str  # the row and column labels the number sits under
    spec_stated_in_paper: bool  # the paper states the filter, test or model used for this number
    mapping_confidence: float  # 0 to 1


class RecomputePlan(BaseModel):
    targets: list[PlanTarget]
