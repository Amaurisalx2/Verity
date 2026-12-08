"""S5 step 4, parser-agreement guard (plan S5).

A discrepancy that depends on a table cell is only asserted when the cell was read the same way by both table
extractors. When they disagree the cell is re-read from the page image by the vision model; if that reading does
not confirm the value the finding relied on, the discrepancy is demoted to a question for the authors, because
the parse may be at fault. Without a model the disagreement alone demotes it.
"""

from __future__ import annotations

import re
from pathlib import Path

from sei.ingest.render import render_region
from sei.llm.client import BudgetExceeded, LLMClient, LLMError
from sei.llm.prompts import vision_cell as prompt
from sei.llm.schemas import VisionCellOutput
from sei.models import Finding, SourceIndex, SourceUnit


class PageBudget:
    """Pages that may still be sent to a vision model for one paper (config budgets.max_vision_pages_per_paper)."""

    def __init__(self, pages: int):
        self.left = pages

    def take(self) -> bool:
        if self.left <= 0:
            return False
        self.left -= 1
        return True


def norm_cell(text: str | None) -> str:
    return re.sub(r"\s+", "", (text or "").replace("\u2212", "-").replace(",", "")).lower()


def cell_disagreement(unit: SourceUnit) -> bool:
    st = unit.structured or {}
    alt = st.get("alt_value")
    return st.get("extractors_agree") is False or (alt is not None and norm_cell(alt) != norm_cell(st.get("value")))


def _reread(unit: SourceUnit, paper_root: Path, llm: LLMClient, budget: PageBudget, logs_dir: Path | None,
            paper_id: str) -> VisionCellOutput | None:
    loc = unit.locator
    if loc.page is None or not loc.bboxes or logs_dir is None or not budget.take():
        return None
    st = unit.structured or {}
    name = f"cell_{re.sub(r'[^A-Za-z0-9]+', '_', loc.canonical)}.png"
    image = render_region(paper_root / loc.file, loc.page, logs_dir / "vision" / name, loc.bboxes[0], dpi=200)
    return llm.complete(prompt.build(str(st.get("row_label", "")), str(st.get("column_header", "")), image, paper_id),
                        VisionCellOutput)


def _demote(f: Finding, unit: SourceUnit, why: str) -> None:
    f.demoted_reason = "parser_disagreement"
    f.class_ = "missing_information"
    f.section = "author_question"
    f.severity = "low"
    f.verification_method = "none"
    f.confidence = "low"
    f.title = "Table value could not be read consistently"
    f.statement = (f"The table cell {unit.unit_id} was not read the same way by the review's parsers ({why}), so a "
                   f"possible inconsistency involving it is raised as a question rather than asserted. "
                   f"Observation: {f.statement}")


def parser_guard(findings: list[Finding], index: SourceIndex, paper_root: Path, llm: LLMClient | None,
                 budget: PageBudget, logs_dir: Path | None, notes: list[str]) -> None:
    """Demote in place every verified discrepancy that rests on a table cell the parsers disagree about."""
    llm_down = False
    for f in findings:
        if f.status != "verified" or f.class_ != "verified_discrepancy":
            continue
        for cite in f.citations:
            unit = index.get_unit(cite.locator.canonical) if cite.locator.kind == "table_cell" else None
            if unit is None or not cell_disagreement(unit):
                continue
            confirmed = False
            if llm is not None and not llm_down:
                try:
                    out = _reread(unit, paper_root, llm, budget, logs_dir, f.paper_id)
                    confirmed = bool(out and out.legible and norm_cell(out.value) == norm_cell(
                        (unit.structured or {}).get("value")))
                except BudgetExceeded as exc:
                    llm_down = True
                    notes.append(f"Table cells could not be re-read from the page image: {exc}.")
                except (LLMError, ValueError, OSError):
                    pass
            if not confirmed:
                _demote(f, unit, "re-reading the page image did not confirm the value" if llm is not None
                        else "no model was available to re-read the page image")
                notes.append(f"A possible discrepancy involving {unit.unit_id} was demoted to a question: the "
                             f"table extractors disagree and the value could not be confirmed.")
                break
