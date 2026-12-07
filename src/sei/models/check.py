"""CheckResult (plan 5.2)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from .locator import Locator


class CheckResult(BaseModel):
    check_id: str  # "K-007"
    paper_id: str
    check_type: str  # "pvalue_recompute", "grim", "sample_size_consistency", "code_run", ...
    targets: list[Locator]
    reported: dict
    recomputed: dict | None = None
    tolerance: dict | None = None
    outcome: Literal["pass", "fail", "not_applicable", "not_run", "error"]
    reason: str  # always filled; for not_run / error, explains why
    artifacts: list[str] = []
