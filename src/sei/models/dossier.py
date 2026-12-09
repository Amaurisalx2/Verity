"""Dossier and collection records (plan 5.4, 10.5)."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, field_validator, model_validator

from .claim import Claim
from .finding import Citation, ClaimVerdict, Level

SUMMARY_MAX_WORDS = 150  # mirrors config dossier.summary_max_words; the model enforces the plan's hard cap

# A locator token as it appears in rendered prose, e.g. "P07/paper.pdf#p4/s3.2/para2".
_LOCATOR_TOKEN = re.compile(r"\S+/\S+#\S+")


def count_words(text: str) -> int:
    """Word count that excludes locator tokens (plan S6)."""
    return len(_LOCATOR_TOKEN.sub(" ", text).split())


class NotRunItem(BaseModel):
    what: str
    reason: str


Status = Literal["verified", "partially_verified", "failed", "could_not_run", "not_applicable"]
Reproduction = Literal["reproduced", "partially_reproduced", "not_reproduced", "could_not_run", "ran_no_comparison",
                       "not_applicable"]


class DataCodeCheck(BaseModel):
    verified: list[str] = []  # finding_ids
    failed: list[str] = []  # finding_ids
    not_run: list[NotRunItem] = []
    # Spec 6.2.6 and 6.3.1 E. Defaults keep dossiers written before X3 readable.
    data_status: Status = "not_applicable"
    code_status: Status = "not_applicable"
    reproduction: Reproduction = "not_applicable"
    limitations: list[str] = []
    files_reviewed: list[str] = []  # supplied code files that were inspected


class ReviewFlag(BaseModel):
    """A source (locator or file) that was marked unreliable after the review ran, and what depends on it."""

    source: str
    reason: str
    marked_at: str
    findings: list[str] = []  # finding ids
    claims: list[str] = []  # claim ids


class Material(BaseModel):
    path: str
    cls: str
    size: int
    status: str = "ok"


class PaperInfo(BaseModel):
    """Section A (spec 6.3.1). Authors and publication details are not extracted from the PDF, so they are absent."""

    title: str | None = None
    materials: list[Material] = []
    review_date: str
    instruction: str = ""
    instruction_source: Literal["text", "voice", "default"] = "default"
    depth: Literal["quick", "standard", "thorough"] = "standard"
    focus: list[str] = []
    tasks_not_run: list[NotRunItem] = []  # agents the plan did not run, with the reason
    replans: list[str] = []  # plan revisions: what failed or came back empty, and what was done instead


class AuthorQuestion(BaseModel):
    question: str
    finding_ids: list[str]


class Recommendation(BaseModel):
    # The rubric allows exactly these four labels. `assessed` is False when nothing could be assessed: the label is then a
    # placeholder (Major revision, low confidence) and the reason says that the review could not judge the paper.
    label: Literal["Accept", "Minor revision", "Major revision", "Reject"]
    assessed: bool = True
    confidence: Level
    drivers: list[str] = []  # finding_ids
    reason: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _read_older_runs(cls, data):
        """Runs written before the four-label rule used "Cannot be determined"; they load as the flagged placeholder."""
        if isinstance(data, dict) and data.get("label") == "Cannot be determined":
            return {**data, "label": "Major revision", "assessed": False}
        return data


class Coverage(BaseModel):
    claims_total: int = 0
    claims_independently_verified: int = 0
    claims_text_only: int = 0
    claims_not_assessable: int = 0
    stat_reports_parsed: int = 0
    stat_reports_checked: int = 0
    data_targets_planned: int = 0
    data_targets_recomputed: int = 0
    scripts_total: int = 0
    scripts_run: int = 0
    scripts_failed_to_run: int = 0

    @property
    def ratio(self) -> float:
        """Headline figure: claims_independently_verified / claims_total (0 when no claims)."""
        return self.claims_independently_verified / self.claims_total if self.claims_total else 0.0


class Dossier(BaseModel):
    paper_id: str
    paper_info: PaperInfo | None = None  # None only for dossiers written before X3
    review_flags: list[ReviewFlag] = []  # sources marked unreliable; their dependents show as needing review
    summary: str  # <= 150 words, validated by code
    claims: list[Claim] = []
    claim_verdicts: list[ClaimVerdict] = []
    data_code_check: DataCodeCheck
    reporting_gaps_documented: list[str] = []  # finding_ids
    reporting_gaps_missing: list[str] = []  # finding_ids
    author_questions: list[AuthorQuestion] = []
    recommendation: Recommendation
    coverage: Coverage
    generated_at: str
    model_versions: dict
    # Why this dossier is degraded (ingest or stage failures); empty for a fully assessed paper.
    assessment_notes: list[str] = []

    @field_validator("summary")
    @classmethod
    def _summary_within_limit(cls, v: str) -> str:
        n = count_words(v)
        if n > SUMMARY_MAX_WORDS:
            raise ValueError(f"summary has {n} words; the limit is {SUMMARY_MAX_WORDS}")
        return v


class Relation(BaseModel):
    relation_id: str  # "R-001"
    type: Literal[
        "conflict", "agreement", "subgroup_difference", "numeric_conflict", "identical_data",
        "overlapping_data", "same_source_cited", "possible_overlap", "lineage",
    ]
    paper_ids: list[str]
    claim_ids: list[str]  # "P02:C03" style
    citations: list[Citation]  # at least one per paper
    method: Literal["hash", "row_overlap", "identifier", "llm_tag", "embedding"]
    confidence: Level
    explanation: str


class CollectionSummary(BaseModel):
    paper_count: int
    recommendation_counts: dict[str, int]
    mean_coverage: float
    conflicting_findings: list[str] = []
    shared_data: list[str] = []
    evidence_needed: list[str] = []
    cross_cutting_issues: list[str] = []
    notes: list[str] = []  # why a section is empty (for example, analysis not run)
    clusters: list[list[str]] = []  # papers that share a data source (one line of evidence each)
