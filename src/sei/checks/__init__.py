"""S4a: statistical and arithmetic checks (plan 7.2). `run_stat_checks` is the only entry point."""

from __future__ import annotations

from sei.checks.arith_checks import ARITH_CHECKS
from sei.checks.stat_checks import STAT_CHECKS
from sei.checks.view import PaperView
from sei.config import Config
from sei.models import CheckResult, SourceIndex


def run_stat_checks(index: SourceIndex, cfg: Config) -> list[CheckResult]:
    """Every K-S and K-A check on one paper's source index, in a stable order.

    A check that raises is recorded as an `error` result naming the check; it never aborts the paper
    (invariant 10) and never turns into a finding.
    """
    view = PaperView(index, cfg)
    results: list[CheckResult] = []
    for fn in [*STAT_CHECKS, *ARITH_CHECKS]:
        try:
            results.extend(fn(view))
        except Exception as exc:  # noqa: BLE001
            cid = fn.__name__.upper().replace("_", "-", 1).replace("_", "")
            results.append(CheckResult(
                check_id=cid, paper_id=index.paper_id, check_type="internal_error", targets=[], reported={},
                outcome="error", reason=f"{type(exc).__name__}: {exc}"))
    return results
