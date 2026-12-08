"""Starting runs and re-running papers from the API (plan 11.2). Work goes through the `JobRunner` interface;
progress is published as events in `runs/<id>/events.jsonl`; `status.json` holds the run state."""

from __future__ import annotations

import json
import re
import secrets
import threading
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.engine import Engine

from sei.api.db import index_run
from sei.collection.analyze import analyze_collection
from sei.config import Config
from sei.llm.client import LLMClient
from sei.llm.provider import TokenLedger
from sei.models import Dossier, RunManifest
from sei.pipeline.events import EventSink
from sei.pipeline.jobs import InProcessJobRunner, JobRunner
from sei.pipeline.runner import make_llm_client, process_paper, run_pipeline

STAGES = {"S1", "S2", "S3", "S4a", "S4b", "S4c", "S4d", "S5", "S6", "S7"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def write_status(run_dir: Path, status: str, **extra) -> None:
    path = run_dir / "status.json"
    current: dict = {}
    if path.is_file():
        try:
            current = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            current = {}
    current.update({"status": status, **extra})
    path.write_text(json.dumps(current, indent=2), encoding="utf-8")


def read_status(run_dir: Path) -> dict:
    try:
        return json.loads((run_dir / "status.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"status": "done"}  # a run made by the CLI has no status file: it finished


class RunManager:
    def __init__(self, runs_dir: Path, cfg: Config, engine: Engine, jobs: JobRunner | None = None,
                 llm_factory=None):
        self.runs_dir, self.cfg, self.engine = runs_dir, cfg, engine
        self.jobs = jobs or InProcessJobRunner(max_workers=2)
        self._llm_factory = llm_factory  # tests inject a scripted client: (options, run_dir) -> LLMClient | None
        self._lock = threading.Lock()

    def new_run_id(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)

    def _llm(self, options: dict, run_dir: Path) -> LLMClient | None:
        if options.get("no_llm"):
            return None
        if self._llm_factory is not None:
            return self._llm_factory(options, run_dir)
        return make_llm_client(self.cfg, options, run_dir, TokenLedger(self.cfg.budgets.tokens_per_paper,
                                                                       self.cfg.budgets.tokens_per_run))

    def start(self, input_dir: Path, options: dict) -> str:
        run_id = self.new_run_id()
        run_dir = self.runs_dir / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        write_status(run_dir, "queued", created_at=_now(), options=options, input_dir=str(input_dir))
        self.jobs.submit(self._run, input_dir, run_id, options)
        return run_id

    def _run(self, input_dir: Path, run_id: str, options: dict) -> None:
        run_dir = self.runs_dir / run_id
        sink = EventSink(run_dir / "events.jsonl")
        write_status(run_dir, "running", started_at=_now())
        sink.emit("run_started", run_id=run_id)
        try:
            llm = self._llm(options, run_dir)
            run_pipeline(input_dir, self.runs_dir, options, self.cfg, run_id=run_id, llm=llm, sink=sink)
        except Exception as exc:  # noqa: BLE001 - the run is marked failed; the API keeps serving
            write_status(run_dir, "failed", finished_at=_now(), error=f"{type(exc).__name__}: {exc}"[:500])
            sink.emit("run_finished", run_id=run_id, status="failed")
            return
        write_status(run_dir, "done", finished_at=_now())
        sink.emit("run_finished", run_id=run_id, status="done")
        index_run(self.engine, run_dir, "done")

    def rerun_paper(self, run_id: str, paper_id: str, stage: str) -> str:
        return self.jobs.submit(self._rerun, run_id, paper_id, stage)

    def _rerun(self, run_id: str, paper_id: str, stage: str) -> None:
        run_dir = self.runs_dir / run_id
        sink = EventSink(run_dir / "events.jsonl")
        manifest = RunManifest.model_validate_json((run_dir / "manifest.json").read_text(encoding="utf-8"))
        pm = next(p for p in manifest.papers if p.paper_id == paper_id)
        options = {**manifest.options, "isolated_ingest": manifest.options.get("isolated_ingest", True)}
        sink.emit("rerun_started", paper_id=paper_id, stage=stage)
        with self._lock:  # one rewrite of a run's files at a time
            llm = self._llm(options, run_dir)
            process_paper(pm, run_dir, self.cfg, options, llm=llm, sink=sink)
            dossiers = [Dossier.model_validate_json((run_dir / "papers" / p.paper_id / "dossier.json").read_text(
                encoding="utf-8")) for p in manifest.papers if (run_dir / "papers" / p.paper_id / "dossier.json").is_file()]
            analyze_collection(run_dir, manifest.papers, dossiers, self.cfg, llm)
            index_run(self.engine, run_dir, read_status(run_dir).get("status", "done"))
        sink.emit("rerun_finished", paper_id=paper_id, stage=stage)


_SAFE_NAME = re.compile(r"[^A-Za-z0-9_.\-]")


def safe_upload_name(name: str) -> str:
    return _SAFE_NAME.sub("_", Path(name).name) or "upload"
