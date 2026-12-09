"""Per-paper orchestration and run output tree (plan 3.4, 4.1).

Invariant 10: the pipeline never aborts a paper. Any exception in analysis becomes a note on a
complete, degraded dossier.
"""

from __future__ import annotations

import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from sei.collection.analyze import analyze_collection
from sei.collection.summary import render_collection_markdown
from sei.config import Config, load_config
from sei.dossier.build import PaperAnalysis, build_dossier
from sei.dossier.flags import apply_flags
from sei.dossier.export import write_collection_exports, write_exports
from sei.dossier.render import render_html, render_markdown
from sei.dossier.validate import validate_dossier
from sei.ingest.intake import intake
from sei.llm.client import LLMClient
from sei.llm.provider import OpenAICompatClient, TokenLedger
from sei.models import CollectionSummary, Dossier, EvidenceGraph, PaperManifest, ReviewIntent, RunManifest, SourceIndex
from sei.pipeline.events import EventSink
from sei.pipeline.jobs import InProcessJobRunner
from sei.pipeline.lead import interpret_instruction
from sei.pipeline.tasks import run_paper_tasks

# Stages that exist in this build. Later milestones move stages from pending to implemented.
STAGES_IMPLEMENTED = ["S0", "S1", "S2", "S3", "S4a", "S4b", "S4c", "S4d", "S5", "S6", "S7"]
STAGES_PENDING: list[str] = []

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
                  logs_dir: Path | None = None, sink: EventSink | None = None, *, intent: ReviewIntent | None = None,
                  paper_dir: Path | None = None) -> PaperAnalysis:
    """Run the paper's task graph (ingest, claims, plan, parallel verification, guardian, writers)."""
    return run_paper_tasks(pm, cfg, options, llm, logs_dir, sink or EventSink(), intent or ReviewIntent(), paper_dir)


def process_paper(pm: PaperManifest, run_dir: Path, cfg: Config, options: dict, clock=_now,
                  llm: LLMClient | None = None, sink: EventSink | None = None,
                  intent: ReviewIntent | None = None) -> Dossier:
    sink = sink or EventSink()
    sink.emit("paper.started", paper_id=pm.paper_id)
    paper_dir = run_dir / "papers" / pm.paper_id
    logs = paper_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    stage_log: list[dict] = [{"stage": s, "status": "implemented"} for s in STAGES_IMPLEMENTED]
    stage_log += [{"stage": s, "status": "not_implemented"} for s in STAGES_PENDING]

    t0 = time.monotonic()
    try:
        analysis = analyze_paper(pm, cfg, options, llm, logs, sink, intent=intent, paper_dir=paper_dir)
    except Exception as exc:  # invariant 10: degrade, never abort the paper
        analysis = PaperAnalysis(notes=[f"Analysis failed with {type(exc).__name__}: {exc}"])
        stage_log.append({"stage": "analysis", "status": "error", "error": f"{type(exc).__name__}: {exc}"})
    stage_log.append({"stage": "analysis", "seconds": round(time.monotonic() - t0, 3)})
    stage_log += analysis.stage_log

    for note in pm.warnings:
        analysis.notes.append(f"Intake warning: {note}")
    dossier = build_dossier(pm, analysis, cfg, clock(), intent)
    problems = validate_dossier(dossier, analysis.findings, analysis.summary_locators)
    if problems:  # should not happen: everything rendered is validated; surface it rather than hide it
        dossier.assessment_notes.append("Dossier validation reported: " + "; ".join(problems[:5]))
        stage_log.append({"stage": "dossier_validation", "status": "problems", "problems": problems})

    _dump(paper_dir / "source_index.json", analysis.index or SourceIndex(paper_id=pm.paper_id))
    (paper_dir / "agents.json").write_text(json.dumps(
        {"replans": analysis.replans, "agents": analysis.agent_traces}, indent=2, ensure_ascii=False), encoding="utf-8")
    _dump(paper_dir / "claims.json", analysis.claims)
    _dump(paper_dir / "evidence_graph.json", analysis.graph or EvidenceGraph(paper_id=pm.paper_id))
    _dump(paper_dir / "checks.json", analysis.checks)
    _dump(paper_dir / "findings.json", analysis.findings)
    _dump(paper_dir / "dossier.json", dossier)
    shown = [f for f in analysis.findings if f.status == "verified"]
    (paper_dir / "dossier.md").write_text(render_markdown(dossier, shown), encoding="utf-8")
    (paper_dir / "dossier.html").write_text(render_html(dossier, shown), encoding="utf-8")
    try:
        write_exports(dossier, shown, paper_dir)
    except Exception as exc:  # noqa: BLE001 - the Word and PDF copies are extras; the dossier itself is already written
        stage_log.append({"stage": "document_export", "status": "error", "error": f"{type(exc).__name__}: {exc}"})
    (logs / "stages.json").write_text(json.dumps(stage_log, indent=2, ensure_ascii=False), encoding="utf-8")
    if (paper_dir / "review_flags.json").is_file():  # a rerun keeps what the user flagged
        apply_flags(paper_dir)
    sink.emit("dossier.generated", paper_id=pm.paper_id, recommendation=dossier.recommendation.label,
              confidence=dossier.recommendation.confidence,
              verified_findings=sum(f.status == "verified" for f in analysis.findings),
              discrepancies=sum(f.status == "verified" and f.class_ == "verified_discrepancy" for f in analysis.findings))
    sink.emit("paper.finished", paper_id=pm.paper_id)
    return dossier


STAGE_NAMES = {"S1", "S2", "S3", "S4a", "S4b", "S4c", "S4d", "S5", "S6", "S7"}


def _load_intent(run_dir: Path) -> ReviewIntent:
    path = run_dir / "intent.json"
    return ReviewIntent.model_validate_json(path.read_text(encoding="utf-8")) if path.is_file() else ReviewIntent()


def rerun_paper(run_dir: Path, paper_id: str, cfg: Config, llm: LLMClient | None, sink: EventSink | None = None) -> Dossier:
    """Re-run one paper of a finished run end to end and refresh the collection analysis. Model answers come from the
    response cache, so unchanged inputs spend no tokens; re-executing a single stage on its own is not implemented."""
    manifest = RunManifest.model_validate_json((run_dir / "manifest.json").read_text(encoding="utf-8"))
    pm = next(p for p in manifest.papers if p.paper_id == paper_id)
    intent = _load_intent(run_dir)
    dossier = process_paper(pm, run_dir, cfg, dict(manifest.options), llm=llm, sink=sink, intent=intent)
    dossiers = [Dossier.model_validate_json((run_dir / "papers" / p.paper_id / "dossier.json").read_text(encoding="utf-8"))
                for p in manifest.papers if (run_dir / "papers" / p.paper_id / "dossier.json").is_file()]
    analyze_collection(run_dir, manifest.papers, dossiers, cfg, llm)
    return dossier


def _paper_seconds(run_dir: Path, paper_id: str) -> float | None:
    """Wall seconds the paper's analysis took, from its stage log (None when the log is missing)."""
    try:
        log = json.loads((run_dir / "papers" / paper_id / "logs" / "stages.json").read_text(encoding="utf-8"))
        return next((e["seconds"] for e in log if e.get("stage") == "analysis" and "seconds" in e), None)
    except (OSError, ValueError):
        return None


def run_pipeline(input_dir: Path, out_dir: Path, options: dict | None = None, cfg: Config | None = None,
                 run_id: str | None = None, clock=_now, llm: LLMClient | None = None,
                 sink: EventSink | None = None) -> Path:
    """Run every paper in input_dir and write runs/<run_id>/. Returns the run directory.

    `llm` injects a client (tests use the scripted mock); otherwise a provider client is built unless
    `options["no_llm"]` is set."""
    cfg = cfg or load_config()
    started_at = time.monotonic()
    options = dict(options or {})
    run_id = run_id or datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    run_dir = out_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    own_sink = sink is None
    if own_sink:  # a caller that supplies a sink has already announced the investigation
        sink = EventSink(run_dir / "events.jsonl", run_id)
        sink.emit("investigation.created", run_id=run_id)

    only = options.get("papers") or None
    papers, warnings = intake(input_dir, cfg, only, work_dir=run_dir / "staged")
    manifest = RunManifest(run_id=run_id, created_at=clock(), input_dir=str(input_dir.resolve()),
                           options=options, papers=papers, warnings=warnings)
    _dump(run_dir / "manifest.json", manifest)

    ledger = TokenLedger(cfg.budgets.tokens_per_paper, cfg.budgets.tokens_per_run)
    if llm is None and not options.get("no_llm"):
        llm = make_llm_client(cfg, options, run_dir, ledger)
    elif isinstance(getattr(llm, "ledger", None), TokenLedger):
        ledger = llm.ledger  # a client made by the caller (the web server) counts its own tokens; report those

    intent = interpret_instruction(options.get("instruction"), options.get("instruction_source", "text"), llm)
    (run_dir / "intent.json").write_text(intent.model_dump_json(indent=2), encoding="utf-8")
    sink.emit("investigation.intent", instruction=intent.instruction, source=intent.source, depth=intent.depth,
              focus=intent.focus, skip=intent.skip, clarification=intent.clarification,
              interpreted_by=intent.interpreted_by, papers=[p.paper_id for p in papers])
    runner = InProcessJobRunner(max_workers=min(4, max(1, len(papers))))
    try:
        job_ids = [runner.submit(process_paper, pm, run_dir, cfg, options, clock, llm, sink, intent) for pm in papers]
        dossiers = [runner.result(j) for j in job_ids]
    finally:
        runner.shutdown()

    (run_dir / "llm_usage.json").write_text(json.dumps({
        "calls": ledger.calls, "cache_hits": ledger.cache_hits, "tokens_used": ledger.run_used,
        "by_model": ledger.by_model, "cost_usd": round(ledger.cost_usd, 6),
        "wall_seconds": round(time.monotonic() - started_at, 1),
        "by_paper": {pm.paper_id: {"tokens": ledger.used(pm.paper_id), "cost_usd": round(ledger.paper_cost(pm.paper_id), 6),
                                   "seconds": _paper_seconds(run_dir, pm.paper_id)} for pm in papers}}, indent=2),
        encoding="utf-8")
    coll = run_dir / "collection"
    coll.mkdir(parents=True, exist_ok=True)
    sink.emit("collection.started", papers=len(dossiers))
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
    try:
        write_collection_exports(CollectionSummary.model_validate_json((coll / "summary.json").read_text(encoding="utf-8")), [], coll)
    except Exception:  # noqa: BLE001 - extras only
        pass
    sink.emit("collection.completed", papers=len(dossiers))
    if own_sink:
        sink.emit("investigation.completed", run_id=run_id, status="done")
    return run_dir
