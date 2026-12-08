"""Data and code check statuses in the product spec's vocabulary (6.2.6, 6.3.1 E), derived from the recorded checks.
A successful run is never reported as scientific correctness, and a failure to run is never reported as an error in
the paper: `could_not_run` and `failed` are different statuses on purpose."""

from __future__ import annotations

from sei.models import CheckResult
from sei.models.dossier import Reproduction, Status


def _count(checks: list[CheckResult], prefix: str, outcome: str) -> int:
    return sum(c.check_id.startswith(prefix) and c.outcome == outcome for c in checks)


def data_status(checks: list[CheckResult], has_data: bool) -> Status:
    if not has_data:
        return "not_applicable"
    passed, failed = _count(checks, "K-D", "pass"), _count(checks, "K-D", "fail")
    unfinished = _count(checks, "K-D", "not_run") + _count(checks, "K-D", "error")
    if failed:
        return "partially_verified" if passed else "failed"
    if passed:
        return "partially_verified" if unfinished else "verified"
    return "could_not_run"


def _executed(checks: list[CheckResult]) -> int:
    return _count(checks, "K-R01", "pass")


def code_status(checks: list[CheckResult], has_code: bool) -> Status:
    if not has_code:
        return "not_applicable"
    if not _executed(checks):
        return "could_not_run"
    same, differs = _count(checks, "K-R02", "pass"), _count(checks, "K-R02", "fail")
    if differs:
        return "partially_verified" if same else "failed"
    return "partially_verified" if _count(checks, "K-R01", "not_run") else "verified"


def reproduction(checks: list[CheckResult], has_code: bool) -> Reproduction:
    if not has_code:
        return "not_applicable"
    if not _executed(checks):
        return "could_not_run"
    same, differs = _count(checks, "K-R02", "pass"), _count(checks, "K-R02", "fail")
    if same and differs:
        return "partially_reproduced"
    if differs:
        return "not_reproduced"
    if same:
        return "partially_reproduced" if _count(checks, "K-R01", "not_run") else "reproduced"
    return "ran_no_comparison"


def limitations(checks: list[CheckResult], limit: int = 5) -> list[str]:
    out: list[str] = []
    for c in checks:
        if c.check_id in ("K-R01", "K-D01", "K-D02") and c.outcome == "not_run" and c.reason and c.reason not in out:
            out.append(c.reason)
    return out[:limit]
