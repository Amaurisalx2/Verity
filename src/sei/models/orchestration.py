"""Investigation, plan and task records (product spec 6.1.1, 7.1, 7.9, 11.3).

Every task has an owner, status, inputs, outputs and dependencies. `AgentTask` is what the viewer's agent roster and
inspector show, so a field here is a field a user can see: nothing is invented for display."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

AgentName = Literal[
    "lead_investigator", "research", "methodology", "statistical", "data", "reproducibility", "evidence_guardian",
    "dossier_writer",
]
TaskStatus = Literal["queued", "working", "completed", "partial", "failed", "blocked", "not_applicable", "needs_review"]
Phase = Literal["investigation", "verification", "dossier"]
FocusArea = Literal["statistics", "methodology", "data", "reproducibility", "claims", "collection"]
Depth = Literal["quick", "standard", "thorough"]

AGENTS: dict[str, dict[str, str]] = {
    "lead_investigator": {"name": "Lead Investigator", "phase": "investigation",
                          "responsibility": "Interprets the request, plans the review and coordinates the other agents."},
    "research": {"name": "Research Agent", "phase": "investigation",
                 "responsibility": "Reads the paper, extracts the central claims and maps each to its evidence."},
    "methodology": {"name": "Methodology Auditor", "phase": "verification",
                    "responsibility": "Assesses study design and methodological reporting against the claims."},
    "statistical": {"name": "Statistical Auditor", "phase": "verification",
                    "responsibility": "Recomputes reported statistics and checks numerical consistency."},
    "data": {"name": "Data Auditor", "phase": "verification",
             "responsibility": "Inspects supplied datasets and recomputes reported values from them."},
    "reproducibility": {"name": "Reproducibility Agent", "phase": "verification",
                        "responsibility": "Reviews supplied code and runs it in an isolated sandbox."},
    "evidence_guardian": {"name": "Evidence Guardian", "phase": "verification",
                          "responsibility": "Validates citations, challenges findings and decides what is reported."},
    "dossier_writer": {"name": "Dossier Writer", "phase": "dossier",
                       "responsibility": "Writes the dossier from the validated findings."},
}


class AgentTask(BaseModel):
    task_id: str  # "<paper_id>:<key>"
    paper_id: str
    agent: AgentName
    key: str  # ingest, claims, plan, stat, data, code, method, evidence, guardian, writers
    stage: str  # the pipeline stage label shown in the stage matrix (S1, S2, S3, S4a ...)
    phase: Phase
    title: str
    status: TaskStatus = "queued"
    depends_on: list[str] = Field(default_factory=list)  # task ids
    inputs: list[str] = Field(default_factory=list)
    outputs: dict[str, Any] = Field(default_factory=dict)
    checks_run: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    reason: str | None = None  # why a task was blocked, skipped or not applicable
    started_at: float | None = None
    finished_at: float | None = None
    seconds: float | None = None


class ReviewIntent(BaseModel):
    """What the user asked for, in structured form (spec 6.1.1)."""

    instruction: str = ""
    source: Literal["text", "voice", "default"] = "default"
    depth: Depth = "standard"
    focus: list[FocusArea] = Field(default_factory=list)  # emphasis only; every applicable check still runs
    skip: list[AgentName] = Field(default_factory=list)  # only on an explicit request such as "skip the code"
    clarification: str | None = None  # a question worth asking before starting, when the request is ambiguous
    interpreted_by: Literal["model", "keywords", "default"] = "default"


class PlannedTask(BaseModel):
    key: str
    agent: AgentName
    action: Literal["run", "skip", "blocked", "not_applicable"]
    reason: str | None = None


class ReviewPlan(BaseModel):
    paper_id: str
    intent: ReviewIntent
    claims_found: int = 0
    tasks: list[PlannedTask] = Field(default_factory=list)
