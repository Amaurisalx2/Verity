"""Per-paper orchestration and run output tree (plan 3.4, 4.1).

Invariant 10: the pipeline never aborts a paper. Any exception in analysis becomes a note on a
complete, degraded dossier.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from sei.collection.summary import build_collection_summary, render_collection_markdown
from sei.config import Config, load_config
from sei.dossier.build import PaperAnalysis, build_dossier
from sei.dossier.render import render_html, render_markdown
from sei.ingest.index import build_index
from sei.ingest.intake import intake
from sei.models import Dossier, EvidenceGraph, PaperManifest, RunManifest, SourceIndex
from sei.pipeline.jobs import InProcessJobRunner

# Stages that exist in this build. Later milestones move stages from pending to implemented.
STAGES_IMPLEMENTED = ["S0", "S1"]
STAGES_PENDING = ["S2", "S3", "S4a", "S4b", "S4c", "S4d", "S5"]

# Ingest warnings that a reader of the dossier should see (neutral wording is set where they are raised).
_NOTE_CODES = {"pdf_parse_failed", "no_main_pdf", "unreadable_file", "table_extraction_failed", "hidden_text",
               "low_text_page", "page_cap", "figure_region_not_found", "table_without_caption"}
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


def analyze_paper(pm: PaperManifest, cfg: Config, options: dict) -> PaperAnalysis:
    """Run the analysis stages for one paper: S1 (ingest and index) in this build. Later stages are
    recorded as not implemented rather than silently skipped."""
    index = build_index(pm, cfg, isolated=options.get("isolated_ingest", True))
    notes = [f"Ingest: {w.message}" for w in index.ingest_warnings if w.code in _NOTE_CODES]
    if len(notes) > _MAX_NOTES:
        notes = notes[:_MAX_NOTES] + [f"Ingest: {len(notes) - _MAX_NOTES} more ingest notes are in source_index.json"]
    notes.append("Claim extraction, evidence mapping, checks and verification (S2 to S5) are not implemented "
                 "in this build.")
    return PaperAnalysis(index=index, notes=notes)


def process_paper(pm: PaperManifest, run_dir: Path, cfg: Config, options: dict, clock=_now) -> Dossier:
    paper_dir = run_dir / "papers" / pm.paper_id
    logs = paper_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    stage_log: list[dict] = [{"stage": s, "status": "done"} for s in STAGES_IMPLEMENTED]
    stage_log += [{"stage": s, "status": "not_implemented"} for s in STAGES_PENDING]

    t0 = time.monotonic()
    try:
        analysis = analyze_paper(pm, cfg, options)
    except Exception as exc:  # invariant 10: degrade, never abort the paper
        analysis = PaperAnalysis(notes=[f"Analysis failed with {type(exc).__name__}: {exc}"])
        stage_log.append({"stage": "analysis", "status": "error", "error": f"{type(exc).__name__}: {exc}"})
    stage_log.append({"stage": "analysis", "seconds": round(time.monotonic() - t0, 3)})

    for note in pm.warnings:
        analysis.notes.append(f"Intake warning: {note}")
    dossier = build_dossier(pm, analysis, cfg, clock())

    _dump(paper_dir / "source_index.json", analysis.index or SourceIndex(paper_id=pm.paper_id))
    _dump(paper_dir / "claims.json", analysis.claims)
    _dump(paper_dir / "evidence_graph.json", analysis.graph or EvidenceGraph(paper_id=pm.paper_id))
    _dump(paper_dir / "checks.json", analysis.checks)
    _dump(paper_dir / "findings.json", analysis.findings)
    _dump(paper_dir / "dossier.json", dossier)
    (paper_dir / "dossier.md").write_text(render_markdown(dossier, analysis.findings), encoding="utf-8")
    (paper_dir / "dossier.html").write_text(render_html(dossier, analysis.findings), encoding="utf-8")
    (logs / "stages.json").write_text(json.dumps(stage_log, indent=2), encoding="utf-8")
    return dossier


def run_pipeline(input_dir: Path, out_dir: Path, options: dict | None = None, cfg: Config | None = None,
                 run_id: str | None = None, clock=_now) -> Path:
    """Run every paper in input_dir and write runs/<run_id>/. Returns the run directory."""
    cfg = cfg or load_config()
    options = dict(options or {})
    run_id = run_id or datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    run_dir = out_dir / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    only = options.get("papers") or None
    papers, warnings = intake(input_dir, cfg, only, work_dir=run_dir / "staged")
    manifest = RunManifest(run_id=run_id, created_at=clock(), input_dir=str(input_dir.resolve()),
                           options=options, papers=papers, warnings=warnings)
    _dump(run_dir / "manifest.json", manifest)

    runner = InProcessJobRunner(max_workers=min(4, max(1, len(papers))))
    try:
        job_ids = [runner.submit(process_paper, pm, run_dir, cfg, options, clock) for pm in papers]
        dossiers = [runner.result(j) for j in job_ids]
    finally:
        runner.shutdown()

    summary, relations = build_collection_summary(dossiers)
    coll = run_dir / "collection"
    coll.mkdir(parents=True, exist_ok=True)
    _dump(coll / "summary.json", summary)
    _dump(coll / "relations.json", relations)
    (coll / "summary.md").write_text(render_collection_markdown(summary), encoding="utf-8")
    return run_dir
