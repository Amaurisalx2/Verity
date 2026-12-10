"""S5 step 5, skeptic pass. One skeptic agent per finding, all working in parallel, each tries to show its finding is wrong
and may read more of the paper, search it and consult the deterministic checks first. Every verified finding is challenged:
discrepancies and methodological concerns by the strong model, confirmations by the cheap one. Outcomes: upheld, weakened (one
severity level lower, confidence lowered) or overturned (dropped, kept in the log)."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sei.config import Config
from sei.ingest.index import LocatorNotFound, resolve
from sei.ingest.render import render_region
from sei.ingest.units import make_unit
from sei.agents.context import cap_units
from sei.agents.runtime import Reporter, Workspace, run_agent
from sei.ingest.index import BM25Index
from sei.llm.client import BudgetExceeded, LLMClient, LLMError, LLMImage
from sei.llm.prompts import skeptic as prompt
from sei.llm.schemas import SkepticStep
from sei.models import CheckResult, Finding, SourceIndex, SourceUnit
from sei.verify.confidence import ConfidenceInputs, derive_confidence
from sei.verify.guard import PageBudget

_SEVERITIES = ["info", "low", "medium", "high", "critical"]
_LEVELS = ["low", "medium", "high"]
_MAX_PAGES_PER_FINDING = 2
_WEAKENED_NOTE = " A second review found this less certain than first reported."


_DETERMINISTIC = ("code_recompute", "code_run", "text_comparison")


def needs_skeptic(f: Finding, index: SourceIndex) -> bool:
    """Every verified finding is challenged, except two kinds that a model cannot refute by reading: the record that a script was
    not run, and a confirmation that code recomputed or reproduced (arithmetic and execution are facts, not opinions). A
    discrepancy found by code is still challenged: it may rest on a misread table or a different definition."""
    if f.status != "verified" or f.class_ == "not_run":
        return False
    return not (f.class_ == "confirmation" and f.verification_method in _DETERMINISTIC)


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
                budget: PageBudget, logs_dir: Path | None, notes: list[str], *, checks: list[CheckResult] | None = None,
                report: Reporter | None = None) -> None:
    due = [f for f in findings if needs_skeptic(f, index)]
    if not due:
        return
    if llm is None:
        notes.append(f"The skeptic pass did not run (no model available): {len(due)} finding(s) were not independently "
                     f"re-examined.")
        return
    bm25 = BM25Index(index.units)
    by_check = {c.check_id: c for c in checks or []}
    # page images are taken in this thread, in finding order, because the page budget is shared
    prepared = [(f, cap_units(_units(f, index, paper_root)), _images(f, paper_root, budget, logs_dir, cfg)) for f in due]

    def challenge(item):
        f, units, images = item
        ws = Workspace(index=index, bm25=bm25, checks=lambda: list(by_check.values()))
        ws.show(units)
        own = [by_check[i] for i in f.check_ids if i in by_check]
        tools = {"search": lambda st: ws.search(st.query), "read": lambda st: ws.read(st.unit_id),
                 "checks": lambda st: ws.related_checks(lambda c: c in own) if own else
                 "No deterministic check is attached to this finding."}
        instance = f.ref or f.finding_id or f.title[:24]
        if report:
            report.spawned("skeptic", instance, f"Challenging: {f.title[:80]}")
        serious = f.class_ == "verified_discrepancy" and f.severity in ("high", "critical")
        request = prompt.build(f.statement, units, images, f.paper_id, tier="strong",
                               kind=f.class_.replace("_", " "), effort="high" if serious else "low")
        try:
            final, trace = run_agent(llm, request, SkepticStep, tools, max_steps=cfg.agents.skeptic_steps,
                                     agent="skeptic", instance=instance,
                                     on_step=(lambda n, st: report.step("skeptic", instance, n, st.action,
                                                                        st.query or st.unit_id or st.thought[:80])) if report else None)
        except LLMError as exc:
            if report:
                report.finished("skeptic", instance, "failed", str(exc)[:120], 0)
            raise
        outcome = final.outcome or "upheld"
        if report:
            report.finished("skeptic", instance, outcome, (final.reason or "no reason given")[:140], len(trace))
        return outcome

    failed = 0
    stopped: str | None = None
    with ThreadPoolExecutor(max_workers=max(1, min(len(prepared), cfg.agents.workers))) as pool:
        futures = [pool.submit(challenge, item) for item in prepared]
        for (f, _, _), fut in zip(prepared, futures):
            try:
                apply_outcome(f, fut.result(), index, cfg)
            except BudgetExceeded as exc:
                stopped = str(exc)
            except LLMError:
                failed += 1
    if stopped:
        notes.append(f"The skeptic pass stopped: {stopped}.")
    if failed:
        notes.append(f"The skeptic pass could not review {failed} finding(s) because of model errors.")
