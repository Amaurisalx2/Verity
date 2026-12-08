"""K-I01: tables and figures the parser could not extract become `not_run` results, never silent omissions
(plan S1 'Failure behavior'). No check can use such a table; its numbers remain in the paragraph text."""

from __future__ import annotations

import re

from sei.models import CheckResult, SourceIndex

_CODES = {"table_extraction_failed", "figure_region_not_found"}
_WHAT = re.compile(r"^(Table \S+|Figure \S+)", re.IGNORECASE)


def ingest_not_run(index: SourceIndex) -> list[CheckResult]:
    out: list[CheckResult] = []
    for w in index.ingest_warnings:
        if w.code not in _CODES:
            continue
        m = _WHAT.search(w.message) or re.search(r"(Figure \S+)", w.message)
        what = f"{m.group(1)} (page {w.page})" if m and w.page is not None else (m.group(1) if m else "a table or figure")
        kind = "table" if w.code == "table_extraction_failed" else "figure"
        out.append(CheckResult(
            check_id="K-I01", paper_id=index.paper_id, check_type="ingest", targets=[],
            reported={"what": what, "file": w.file, "page": w.page, "kind": kind}, outcome="not_run",
            reason=f"{what} could not be extracted from the PDF as a {kind}, so no check could use it. "
                   f"This does not indicate an error in the reported results."))
    return out
