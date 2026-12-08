"""Citation, Finding, ClaimVerdict (plan 5.3)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, model_validator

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


VERDICT_OF_DETAIL = {"Supported": "Verified", "Partially supported": "Cannot be assessed", "Not supported": "Contradicted",
                     "Cannot be assessed": "Cannot be assessed"}
DETAIL_OF_VERDICT = {"Verified": "Supported", "Contradicted": "Not supported", "Cannot be assessed": "Cannot be assessed"}


class ClaimVerdict(BaseModel):
    """`verdict` is the label the hackathon rubric uses (Verified, Contradicted, Cannot be assessed). `detail` keeps the finer
    grade the recommendation rule works from: "Partially supported" is reported as Cannot be assessed (only partly supported), never as Verified."""

    claim_id: str
    verdict: Literal["Verified", "Contradicted", "Cannot be assessed"]
    detail: Literal["Supported", "Partially supported", "Not supported", "Cannot be assessed"]
    finding_ids: list[str] = []  # every verdict cites findings, never free text
    confidence: Level
    rationale: str  # rendered from findings, <= 80 words
    needs_review: bool = False  # a source this verdict depends on was marked unreliable after the review ran

    @model_validator(mode="before")
    @classmethod
    def _fill_label_and_grade(cls, data):
        """Accept either the grade ("Supported") or the label ("Verified") and derive the other."""
        if isinstance(data, dict) and "verdict" in data:
            v = data["verdict"]
            if v in VERDICT_OF_DETAIL and "detail" not in data:
                data = {**data, "detail": v, "verdict": VERDICT_OF_DETAIL[v]}
            elif v in DETAIL_OF_VERDICT and "detail" not in data:
                data = {**data, "detail": DETAIL_OF_VERDICT[v]}
        return data

    @property
    def partial(self) -> bool:
        return self.detail == "Partially supported"
