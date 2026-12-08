"""Response models of the API. The frontend types are generated from these through the OpenAPI schema."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from sei.models import BBox, Claim, ClaimVerdict, CheckResult, Coverage, Finding, Locator, Relation, CollectionSummary


class StartRunRequest(BaseModel):
    input_path: str
    no_code: bool = False
    no_llm: bool = False
    cheap: bool = False
    papers: list[str] | None = None


class ImpactInfo(BaseModel):
    source: str
    findings: list[str]
    claims: list[str]
    nodes: list[str]


class FlagRequest(BaseModel):
    source: str  # a locator of this paper (a table, a cell, a code range) or a file path
    reason: str


class AskRequest(BaseModel):
    question: str
    paper_id: str | None = None


class Transcript(BaseModel):
    text: str
    provider: str


class ShareInfo(BaseModel):
    share_token: str
    query: str  # append to any GET url of the run, for example /api/runs/<id>/papers?share=<token>


class StartRunResponse(BaseModel):
    run_id: str


class StageState(BaseModel):
    stage: str
    state: Literal["pending", "running", "done", "failed", "skipped"]
    seconds: float | None = None
    detail: dict = {}


class PaperStatus(BaseModel):
    paper_id: str
    state: Literal["pending", "running", "done", "failed"]
    stages: list[StageState]
    recommendation: str | None = None
    confidence: str | None = None
    verified_findings: int | None = None
    discrepancies: int | None = None


class RunInfo(BaseModel):
    run_id: str
    created_at: str
    status: Literal["draft", "queued", "running", "interrupted", "done", "failed"]
    papers: int
    options: dict = {}
    # live: model answers were fetched during this run; cached: some came from the response cache; scripted: recorded or
    # scripted answers (a demo). Shown to the user so precomputed work is never presented as freshly executed (spec 17.3).
    provenance: Literal["live", "cached", "scripted"] = "live"


class RunStatus(BaseModel):
    run: RunInfo
    papers: list[PaperStatus]
    collection_state: Literal["pending", "running", "done", "failed"] = "pending"
    tokens: dict | None = None
    error: str | None = None


class PaperRow(BaseModel):
    paper_id: str
    title: str | None = None
    recommendation: str
    confidence: str
    coverage: Coverage
    coverage_ratio: float
    claims: int
    verdicts: dict[str, int]
    discrepancies: int
    assessment_notes: list[str] = []


class ClaimWithVerdict(BaseModel):
    claim: Claim
    verdict: ClaimVerdict | None = None


class FindingDetail(BaseModel):
    finding: Finding
    checks: list[CheckResult]
    impacted_claims: list[str]
    claims: list[Claim]


class CheckDetail(BaseModel):
    results: list[CheckResult]
    artifacts: dict[str, str]  # relative path -> text (size-capped)


class DataWindow(BaseModel):
    columns: list[str]
    start_row: int  # 1-indexed record number of rows[0]
    rows: list[list[str]]
    total_rows: int


class ResolveResult(BaseModel):
    locator: Locator
    unit_kind: str | None = None
    text: str
    file: str
    page: int | None = None
    page_width: float | None = None
    page_height: float | None = None
    bboxes: list[BBox] = []
    line_start: int | None = None
    line_end: int | None = None
    file_text: str | None = None  # whole code file (size-capped), for the read-only editor
    data: DataWindow | None = None
    data_row: int | None = None
    data_col: str | None = None


class CollectionPayload(BaseModel):
    summary: CollectionSummary
    relations: list[Relation]


class Health(BaseModel):
    status: Literal["ok"]
    models: dict[str, str]
    keys_present: dict[str, bool]
    sandbox_usable: bool
    sandbox_reason: str
    runs_dir: str
    stt_configured: bool = False  # server-side speech-to-text is available (otherwise the browser or typing is used)
    auth_required: bool = False


class RerunResponse(BaseModel):
    job_id: str
    note: str
