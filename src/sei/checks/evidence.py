"""Evidence entries and CheckResult construction shared by all deterministic checks.

A check names exactly the source units and numbers it used. `reported["evidence"]` lists them as
`{locator, quote, values}`; the finding builder turns each entry into a citation that the validator re-checks.
"""

from __future__ import annotations

from sei.checks.view import Cell, PaperView
from sei.models import CheckResult, SourceUnit, parse_locator
from sei.models.source import ParsedNumber

MAX_QUOTE = 190  # below the validator's 200-character limit


def fmt_p_value(p: float) -> str:
    """'< .001' or '.028', for text that states a p-value as a bare value."""
    return "< .001" if p < 0.001 else f"{p:.3f}".lstrip("0")


def _snap_left(text: str, left: int, start: int) -> int:
    if left <= 0:
        return 0
    if text[left - 1].isspace():
        return left
    j = text.find(" ", left, start)
    return j + 1 if j != -1 else start


def span_quote(text: str, spans: list[tuple[int, int]]) -> str:
    """An exact substring of `text` covering all spans, with a little left context, at most MAX_QUOTE long."""
    start, end = min(s for s, _ in spans), max(e for _, e in spans)
    while end < len(text) and text[end] in ")]%":
        end += 1
    left = _snap_left(text, max(0, start - 24), start)
    if end - left > MAX_QUOTE:
        left = _snap_left(text, end - MAX_QUOTE, end)
    return text[left:end].strip()


def text_evidence(unit: SourceUnit, named: dict[str, ParsedNumber]) -> dict:
    """Evidence from running text: a quote spanning the named numbers and their values."""
    return {"locator": unit.unit_id, "quote": span_quote(unit.text, [n.span for n in named.values()]),
            "values": {k: n.value for k, n in named.items()}}


def cell_evidence(cell: Cell, values: dict[str, float]) -> dict:
    """Evidence from a table cell: the cell value as printed."""
    return {"locator": cell.unit.unit_id, "quote": cell.value.strip(), "values": values}


def make_result(view: PaperView, check_id: str, check_type: str, evidence: list[dict], outcome: str, reason: str,
                reported: dict | None = None, recomputed: dict | None = None, tolerance: dict | None = None
                ) -> CheckResult:
    targets, seen = [], set()
    for e in evidence:
        if e["locator"] not in seen:
            seen.add(e["locator"])
            unit = view.index.get_unit(e["locator"])
            targets.append(unit.locator if unit is not None else parse_locator(e["locator"]))
    return CheckResult(
        check_id=check_id, paper_id=view.index.paper_id, check_type=check_type, targets=targets,
        reported={**(reported or {}), "evidence": evidence}, recomputed=recomputed, tolerance=tolerance,
        outcome=outcome, reason=reason)  # type: ignore[arg-type]
