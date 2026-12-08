"""Per-paper orchestration and run output tree (plan 3.4, 4.1).

Invariant 10: the pipeline never aborts a paper. Any exception in analysis becomes a note on a
complete, degraded dossier.
"""

from __future__ import annotations

import json
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from sei.collection.analyze import analyze_collection
from sei.collection.summary import render_collection_markdown
from sei.config import Config, load_config
from sei.dossier.build import PaperAnalysis, build_dossier
from sei.dossier.render import render_html, render_markdown
from sei.dossier.validate import validate_dossier
from sei.checks.ingest_checks import ingest_not_run
from sei.ingest.index import build_index
from sei.ingest.intake import intake
from sei.llm.client import BudgetGuard, LLMClient
from sei.llm.provider import OpenAICompatClient, TokenLedger
from sei.models import CollectionSummary, Dossier, EvidenceGraph, PaperManifest, RunManifest, SourceIndex
from sei.pipeline.events import EventSink, StageLog
from sei.pipeline.jobs import InProcessJobRunner
from sei.pipeline.stages import combine_findings, run_check_stage, run_code_checks, run_data_stage, run_llm_stages

# Stages that exist in this build. Later milestones move stages from pending to implemented.
STAGES_IMPLEMENTED = ["S0", "S1", "S2", "S3", "S4a", "S4b", "S4c", "S4d", "S5", "S6", "S7"]
STAGES_PENDING: list[str] = []

# Ingest warnings that a reader of the dossier should see (neutral wording is set where they are raised).
_NOTE_CODES = {"pdf_parse_failed", "no_main_pdf", "unreadable_file", "table_extraction_failed", "hidden_text",
               "low_text_page", "page_cap", "figure_region_not_found", "table_without_caption",
               "rotated_text_excluded"}
_MAX_NOTES = 10


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _dump(path: Path, model_or_list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(model_or_list, list):
        data = [m.model_dump(mode="json") for m in model_or_list]
    else:
        data = model_or_list.model_dump(mode="json")
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def make_llm_client(cfg: Config, options: dict, run_dir: Path, ledger: TokenLedger) -> LLMClient:
    """Provider-backed client: disk cache, per-paper call logs, shared budget ledger. `--cheap` forces the
    cheap tier for every call."""
    return OpenAICompatClient(
        cfg, ledger=ledger, cache_dir=Path(cfg.cache.llm_dir),
        log_dir_for=lambda pid: (run_dir / "papers" / pid / "logs") if pid else None,
        force_tier="cheap" if options.get("cheap") else None)


def analyze_paper(pm: PaperManifest, cfg: Config, options: dict, llm: LLMClient | None = None,
                  logs_dir: Path | None = None, sink: EventSink | None = None) -> PaperAnalysis:
    """S1 (ingest and index), then the language-model stages unless `--no-llm`."""
    sink = sink or EventSink()
    started = time.monotonic()
    sink.emit("stage_started", paper_id=pm.paper_id, stage="S1")
    index = build_index(pm, cfg, isolated=options.get("isolated_ingest", True))
    notes = [f"Ingest: {w.message}" for w in index.ingest_warnings if w.code in _NOTE_CODES]
    if len(notes) > _MAX_NOTES:
        notes = notes[:_MAX_NOTES] + [f"Ingest: {len(notes) - _MAX_NOTES} more ingest notes are in source_index.json"]
    analysis = PaperAnalysis(index=index, notes=notes, deadline=started + cfg.budgets.paper_wall_seconds)
    analysis.stage_log = StageLog(sink, pm.paper_id)
    if llm is not None:
        llm = BudgetGuard(llm, analysis.expired)
    sink.emit("stage_finished", paper_id=pm.paper_id, stage="S1", status="done",
              units=len(index.units), seconds=0.0)
    sink.emit("stage_started", paper_id=pm.paper_id, stage="S4a")
    run_check_stage(index, cfg, analysis)
    analysis.checks += ingest_not_run(index)
    sink.emit("stage_started", paper_id=pm.paper_id, stage="S4b")
    run_data_stage(index, Path(pm.root), cfg, llm, analysis)
    sink.emit("stage_started", paper_id=pm.paper_id, stage="S4c")
    logs_dir = logs_dir or Path(tempfile.mkdtemp(prefix="sei-logs-"))
    run_code_checks(pm, index, cfg, llm, logs_dir, options, analysis)
    if llm is None:
        notes.append("Language-model stages were skipped (--no-llm): no claims were extracted or assessed.")
        combine_findings(index, Path(pm.root), cfg, analysis, [], [], None, logs_dir)
    else:
        sink.emit("stage_started", paper_id=pm.paper_id, stage="S2")
        run_llm_stages(index, pm.paper_id, Path(pm.root), cfg, llm, logs_dir, analysis)
    return analysis


def process_paper(pm: PaperManifest, run_dir: Path, cfg: Config, options: dict, clock=_now,
                  llm: LLMClient | None = None, sink: EventSink | None = None) -> Dossier:
    sink = sink or EventSink()
    sink.emit("paper_started", paper_id=pm.paper_id)
    paper_dir = run_dir / "papers" / pm.paper_id
    logs = paper_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    stage_log: list[dict] = [{"stage": s, "status": "implemented"} for s in STAGES_IMPLEMENTED]
    stage_log += [{"stage": s, "status": "not_implemented"} for s in STAGES_PENDING]

    t0 = time.monotonic()
    try:
        analysis = analyze_paper(pm, cfg, options, llm, logs, sink)
    except Exception as exc:  # invariant 10: degrade, never abort the paper
        analysis = PaperAnalysis(notes=[f"Analysis failed with {type(exc).__name__}: {exc}"])
        stage_log.append({"stage": "analysis", "status": "error", "error": f"{type(exc).__name__}: {exc}"})
    stage_log.append({"stage": "analysis", "seconds": round(time.monotonic() - t0, 3)})
    stage_log += analysis.stage_log

    for note in pm.warnings:
        analysis.notes.append(f"Intake warning: {note}")
    dossier = build_dossier(pm, analysis, cfg, clock())
    problems = validate_dossier(dossier, analysis.findings, analysis.summary_locators)
    if problems:  # should not happen: everything rendered is validated; surface it rather than hide it
        dossier.assessment_notes.append("Dossier validation reported: " + "; ".join(problems[:5]))
        stage_log.append({"stage": "dossier_validation", "status": "problems", "problems": problems})

    _dump(paper_dir / "source_index.json", analysis.index or SourceIndex(paper_id=pm.paper_id))
    _dump(paper_dir / "claims.json", analysis.claims)
    _dump(paper_dir / "evidence_graph.json", analysis.graph or EvidenceGraph(paper_id=pm.paper_id))
    _dump(paper_dir / "checks.json", analysis.checks)
    _dump(paper_dir / "findings.json", analysis.findings)
    _dump(paper_dir / "dossier.json", dossier)
    shown = [f for f in analysis.findings if f.status == "verified"]
    (paper_dir / "dossier.md").write_text(render_markdown(dossier, shown), encoding="utf-8")
    (paper_dir / "dossier.html").write_text(render_html(dossier, shown), encoding="utf-8")
    (logs / "stages.json").write_text(json.dumps(stage_log, indent=2, ensure_ascii=False), encoding="utf-8")
    sink.emit("paper_finished", paper_id=pm.paper_id, recommendation=dossier.recommendation.label,
              confidence=dossier.recommendation.confidence,
              verified_findings=sum(f.status == "verified" for f in analysis.findings),
              discrepancies=sum(f.status == "verified" and f.class_ == "verified_discrepancy" for f in analysis.findings))
    return dossier


STAGE_NAMES = {"S1", "S2", "S3", "S4a", "S4b", "S4c", "S4d", "S5", "S6", "S7"}


def rerun_paper(run_dir: Path, paper_id: str, cfg: Config, llm: LLMClient | None, sink: EventSink | None = None) -> Dossier:
    """Re-run one paper of a finished run end to end and refresh the collection analysis. Model answers come from the
    response cache, so unchanged inputs spend no tokens; re-executing a single stage on its own is not implemented."""
    manifest = RunManifest.model_validate_json((run_dir / "manifest.json").read_text(encoding="utf-8"))
    pm = next(p for p in manifest.papers if p.paper_id == paper_id)
    dossier = process_paper(pm, run_dir, cfg, dict(manifest.options), llm=llm, sink=sink)
    dossiers = [Dossier.model_validate_json((run_dir / "papers" / p.paper_id / "dossier.json").read_text(encoding="utf-8"))
                for p in manifest.papers if (run_dir / "papers" / p.paper_id / "dossier.json").is_file()]
    analyze_collection(run_dir, manifest.papers, dossiers, cfg, llm)
    return dossier


def run_pipeline(input_dir: Path, out_dir: Path, options: dict | None = None, cfg: Config | None = None,
                 run_id: str | None = None, clock=_now, llm: LLMClient | None = None,
                 sink: EventSink | None = None) -> Path:
    """Run every paper in input_dir and write runs/<run_id>/. Returns the run directory.

    `llm` injects a client (tests use the scripted mock); otherwise a provider client is built unless
    `options["no_llm"]` is set."""
    cfg = cfg or load_config()
    options = dict(options or {})
    run_id = run_id or datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    run_dir = out_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    sink = sink or EventSink()

    only = options.get("papers") or None
    papers, warnings = intake(input_dir, cfg, only, work_dir=run_dir / "staged")
    manifest = RunManifest(run_id=run_id, created_at=clock(), input_dir=str(input_dir.resolve()),
                           options=options, papers=papers, warnings=warnings)
    _dump(run_dir / "manifest.json", manifest)

    ledger = TokenLedger(cfg.budgets.tokens_per_paper, cfg.budgets.tokens_per_run)
    if llm is None and not options.get("no_llm"):
        llm = make_llm_client(cfg, options, run_dir, ledger)

    runner = InProcessJobRunner(max_workers=min(4, max(1, len(papers))))
    try:
        job_ids = [runner.submit(process_paper, pm, run_dir, cfg, options, clock, llm, sink) for pm in papers]
        dossiers = [runner.result(j) for j in job_ids]
    finally:
        runner.shutdown()

    (run_dir / "llm_usage.json").write_text(json.dumps({
        "calls": ledger.calls, "cache_hits": ledger.cache_hits, "tokens_used": ledger.run_used,
        "by_model": ledger.by_model}, indent=2), encoding="utf-8")
    coll = run_dir / "collection"
    coll.mkdir(parents=True, exist_ok=True)
    sink.emit("stage_started", paper_id=None, stage="S7")
    try:
        analyze_collection(run_dir, papers, dossiers, cfg, llm)
    except Exception as exc:  # noqa: BLE001 - invariant 10: the collection files always exist
        counts = Counter(d.recommendation.label for d in dossiers)
        summary = CollectionSummary(
            paper_count=len(dossiers), recommendation_counts=dict(sorted(counts.items())),
            mean_coverage=round(sum(d.coverage.ratio for d in dossiers) / len(dossiers), 4) if dossiers else 0.0,
            notes=[f"Collection analysis failed: {type(exc).__name__}: {exc}"])
        _dump(coll / "summary.json", summary)
        _dump(coll / "relations.json", [])
        (coll / "summary.md").write_text(render_collection_markdown(summary), encoding="utf-8")
    return run_dir
