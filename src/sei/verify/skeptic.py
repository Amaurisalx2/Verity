"""S5 step 5, skeptic pass (plan S5, 9.5). A second strong-tier call with a different prompt tries to show a
finding is wrong. Run only for discrepancies of severity high or critical and for discrepancies that rest on
vision-transcribed values. Outcomes: upheld, weakened (one severity level lower, confidence lowered) or
overturned (dropped, kept in the log)."""

from __future__ import annotations

import re
from pathlib import Path

from sei.config import Config
from sei.ingest.index import LocatorNotFound, resolve
from sei.ingest.render import render_region
from sei.ingest.units import make_unit
from sei.llm.client import BudgetExceeded, LLMClient, LLMError, LLMImage
from sei.llm.prompts import skeptic as prompt
from sei.llm.schemas import SkepticOutput
from sei.models import Finding, SourceIndex, SourceUnit
from sei.verify.confidence import ConfidenceInputs, derive_confidence
from sei.verify.guard import PageBudget

_SEVERITIES = ["info", "low", "medium", "high", "critical"]
_LEVELS = ["low", "medium", "high"]
_MAX_PAGES_PER_FINDING = 2
_WEAKENED_NOTE = " A second review found this less certain than first reported."


def needs_skeptic(f: Finding, index: SourceIndex) -> bool:
    if f.status != "verified" or f.class_ != "verified_discrepancy":
        return False
    if f.severity in ("high", "critical"):
        return True
    return any((u := index.get_unit(c.locator.canonical)) is not None
               and (u.structured or {}).get("vision_transcribed") for c in f.citations)


def _units(f: Finding, index: SourceIndex, paper_root: Path) -> list[SourceUnit]:
    out: list[SourceUnit] = []
    for c in f.citations:
        try:
            r = resolve(index, paper_root, c.locator)
        except LocatorNotFound:
            continue
        out.append(r.unit or make_unit(r.locator, "code_block" if r.locator.kind == "code" else "paragraph", r.text))
    return out


def _images(f: Finding, paper_root: Path, budget: PageBudget, logs_dir: Path | None, cfg: Config) -> list[LLMImage]:
    if logs_dir is None or not (cfg.models.strong.supports_images or cfg.models.cheap.supports_images):
        return []
    pages: list[tuple[str, int]] = []
    for c in f.citations:
        loc = c.locator
        if loc.page is not None and loc.kind != "code" and (loc.file, loc.page) not in pages:
            pages.append((loc.file, loc.page))
    images = []
    for file, page in pages[:_MAX_PAGES_PER_FINDING]:
        if not budget.take():
            break
        out = logs_dir / "vision" / f"page_{re.sub(r'[^A-Za-z0-9]+', '_', file)}_{page}.png"
        try:
            images.append(render_region(paper_root / file, page, out, None, dpi=110))
        except (ValueError, OSError):
            continue
    return images


def apply_outcome(f: Finding, outcome: str, index: SourceIndex, cfg: Config) -> None:
    f.validation.skeptic = outcome  # type: ignore[assignment]
    if outcome == "overturned":
        f.status, f.dropped_reason = "dropped", "skeptic_overturned"
        return
    if outcome == "weakened":
        f.severity = _SEVERITIES[max(0, _SEVERITIES.index(f.severity) - 1)]  # type: ignore[assignment]
        f.statement += _WEAKENED_NOTE
    if f.verification_method in ("llm_entailed", "llm_only"):
        low = any((u := index.get_unit(c.locator.canonical)) is not None
                  and u.extraction_confidence < cfg.ingest.extraction_confidence_threshold for c in f.citations)
        f.confidence = derive_confidence(ConfidenceInputs(
            method=f.verification_method, severity=f.severity, skeptic=outcome, low_extraction=low)) or "low"  # type: ignore[arg-type]
    elif outcome == "weakened":
        f.confidence = _LEVELS[max(0, _LEVELS.index(f.confidence) - 1)]  # type: ignore[assignment]


def run_skeptic(findings: list[Finding], index: SourceIndex, paper_root: Path, llm: LLMClient | None, cfg: Config,
                budget: PageBudget, logs_dir: Path | None, notes: list[str]) -> None:
    due = [f for f in findings if needs_skeptic(f, index)]
    if not due:
        return
    if llm is None:
        notes.append(f"The skeptic pass did not run (no model available): {len(due)} high-severity finding(s) were "
                     f"not independently re-examined.")
        return
    failed = 0
    for f in due:
        try:
            units = _units(f, index, paper_root)
            out = llm.complete(prompt.build(f.statement, units, _images(f, paper_root, budget, logs_dir, cfg),
                                            f.paper_id), SkepticOutput)
        except BudgetExceeded as exc:
            notes.append(f"The skeptic pass stopped: {exc}.")
            return
        except LLMError:
            failed += 1
            continue
        apply_outcome(f, out.outcome, index, cfg)
    if failed:
        notes.append(f"The skeptic pass could not review {failed} finding(s) because of model errors.")
