"""Citation, Finding, ClaimVerdict (plan 5.3)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from .locator import Locator

Level = Literal["high", "medium", "low"]


class Citation(BaseModel):
    locator: Locator
    quote: str | None = None  # exact substring of the unit's text, 200 chars max
    values: dict[str, float] | None = None
    role: Literal["supports", "contradicts", "context", "computation"]


class Validation(BaseModel):
    citation_valid: bool
    entailment: Literal["entailed", "partial", "not_entailed", "skipped"]
    skeptic: Literal["upheld", "weakened", "overturned", "not_run"]


class Guardian(BaseModel):
    """The Evidence Guardian's decision on a finding (product spec 6.2.7, 7.7)."""

    disposition: Literal["accepted", "revised", "downgraded", "rejected"]
    reasons: list[str] = []
    checks: list[str] = []  # the challenges this finding went through


class Finding(BaseModel):
    finding_id: str  # "F-001"
    paper_id: str
    class_: Literal[
        "verified_discrepancy", "confirmation", "methodological_concern", "missing_information", "not_run"
    ]
    section: Literal[
        "evidence_check", "data_code", "reporting_gap_documented", "reporting_gap_missing", "author_question"
    ]
    claim_ids: list[str] = []
    title: str  # <= 12 words
    statement: str  # neutral wording, no intent
    severity: Literal["critical", "high", "medium", "low", "info"]
    citations: list[Citation] = []  # at least one for every class except not_run
    verification_method: Literal[
        "code_recompute", "text_comparison", "code_run", "llm_entailed", "llm_only", "none"
    ]
    check_ids: list[str] = []
    validation: Validation
    confidence: Level  # derived by code (plan section 8)
    status: Literal["verified", "unverified", "dropped"]
    dropped_reason: str | None = None
    ref: str = ""  # stable across the whole review: ties `finding.detected` to the final record (verify/refs.py)
    contributors: list[str] = []  # agents whose work produced or checked the finding
    guardian: Guardian | None = None
    review_flag: str | None = None  # set when a source this finding depends on was marked unreliable (verify/impact.py)
    demoted_reason: str | None = None  # set when the parser-agreement guard turned a discrepancy into a question


class ClaimVerdict(BaseModel):
    claim_id: str
    verdict: Literal["Supported", "Partially supported", "Not supported", "Cannot be assessed"]
    finding_ids: list[str] = []  # every verdict cites findings, never free text
    confidence: Level
    rationale: str  # rendered from findings, <= 80 words
    needs_review: bool = False  # a source this verdict depends on was marked unreliable after the review ran
