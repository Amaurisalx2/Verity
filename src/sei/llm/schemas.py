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


class InvestigatorStep(BaseModel):
    """One step of a claim investigator: look something up, or finish with the edges found. Defaults let a model that answers
    straight away (an empty or finished answer) pass; strict decoding still requires every field."""

    thought: str = ""  # why this step; logged only
    action: Literal["search", "read", "checks", "finish"] = "finish"
    query: str | None = None  # for search
    unit_id: str | None = None  # for read
    edges: list[LLMEdge] = []  # only on finish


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


class ConstantComparison(BaseModel):
    code_unit_id: str  # code unit containing the assignment
    constant_name: str  # exact name of a numeric constant assigned in that unit
    paper_unit_id: str  # paper unit that states the corresponding value
    paper_value: float  # the number as printed in that paper unit


class CodeReviewOutput(BaseModel):
    comparisons: list[ConstantComparison]


class SkepticOutput(BaseModel):
    outcome: Literal["upheld", "weakened", "overturned"]
    reason: str  # one or two sentences; logged, never shown as a verdict


class SkepticStep(BaseModel):
    """One step of the skeptic that challenges a finding: look something up, or finish with an outcome."""

    thought: str = ""
    action: Literal["search", "read", "checks", "finish"] = "finish"
    query: str | None = None
    unit_id: str | None = None
    outcome: Literal["upheld", "weakened", "overturned"] | None = None  # only on finish
    reason: str = ""


class VisionCellOutput(BaseModel):
    legible: bool
    value: str | None  # the cell text exactly as printed, or null when illegible


ChecklistItem = Literal[
    "sample_size_justification", "control_group", "inclusion_exclusion", "assignment_randomization",
    "selection_bias", "statistical_test_appropriateness", "causal_wording", "multiple_comparisons",
    "missing_data", "limitations_coverage",
]


class MethodConcern(BaseModel):
    item: ChecklistItem
    statement: str  # neutral, phrased as a potential limitation
    unit_ids: list[str]  # the methods text relied on
    quote: str | None  # verbatim from the first cited unit, at most 200 characters
    severity: Literal["low", "medium"]
    claim_ids: list[str]  # claims whose wording or support this affects
    question: str  # a suggested question for the authors


class MethodologyOutput(BaseModel):
    concerns: list[MethodConcern]


Direction = Literal["positive", "negative", "null", "unclear"]


class ClaimTag(BaseModel):
    claim_id: str
    population: str  # short noun phrase, lower case
    exposure: str  # exposure or intervention, normalised noun phrase
    outcome: str  # normalised noun phrase
    subgroup: str | None
    direction: Direction  # outcome higher/better with the exposure, lower/worse, no difference, or unclear
    significant: bool | None  # whether the paper reports the result as statistically significant
    effect_measure: str | None  # for example "mean difference" or "odds ratio"


class CohortTag(BaseModel):
    name: str  # a named cohort, registry or dataset the paper analyses
    unit_id: str  # unit that names it
    quote: str | None  # verbatim, at most 200 characters


class PaperTags(BaseModel):
    claims: list[ClaimTag]
    cohorts: list[CohortTag]


class PairVerdict(BaseModel):
    pair: int
    same_hypothesis: bool


class HypothesisOutput(BaseModel):
    pairs: list[PairVerdict]


class Difference(BaseModel):
    aspect: Literal["population", "measure", "follow_up", "subgroup", "other"]
    description: str  # neutral, one sentence
    unit_ids: list[str]  # where the papers document the difference


class ConflictClass(BaseModel):
    pair: int
    kind: Literal["direct", "explained"]
    differences: list[Difference]


class ConflictOutput(BaseModel):
    items: list[ConflictClass]


class InstructionOutput(BaseModel):
    depth: Literal["quick", "standard", "thorough"] = "standard"
    focus: list[Literal["statistics", "methodology", "data", "reproducibility", "claims", "collection"]] = []
    skip: list[Literal["methodology", "statistical", "data", "reproducibility"]] = []
    clarification: str | None = None


class AskOutput(BaseModel):
    can_answer: bool
    answer: str  # grounded in the records, at most about 150 words
    record_ids: list[str] = []  # records the answer relies on (ids exactly as given)
    missing: str | None = None  # when can_answer is false: what the review would need to answer
