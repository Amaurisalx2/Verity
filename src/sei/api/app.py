"""FastAPI application (plan 11.1): a thin layer over the files and the SQLite mirror written by the pipeline."""

from __future__ import annotations

import hashlib
import io
import json
import mimetypes
import os
import re
import shutil
import time
import zipfile
from functools import lru_cache
from pathlib import Path

import pandas as pd
import pymupdf
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from sei.api import schemas as S
from sei.api.db import PaperRow as PaperDb, STAGE_ORDER, index_run, make_engine, query_findings
from sei.api.investigations import InvestigationService, build_router as build_investigations_router
from sei.pipeline.events import EventSink
from sei.agents.ask import AskAnswer, ask
from sei.dossier.flags import clear_flag, read_flags, set_flag
from sei.verify.impact import impact_of
from sei.api.security import make_auth_middleware, new_share_token, share_token_of
from sei.api.voice import MAX_AUDIO_BYTES, SttError, SttSettings, transcribe
from sei.api.manager import STAGES, RunManager, read_status, safe_upload_name, write_status
from sei.api.store import MAX_TEXT_BYTES, RunStore, check_id, load_json
from sei.checks.code_runner import sandbox_status
from sei.config import Config, load_config
from sei.ingest.archives import ArchiveError, extract_archive
from sei.ingest.index import LocatorNotFound, resolve
from sei.ingest.render import render_region
from sei.models import (
    ReviewFlag,
    CheckResult, CollectionSummary, Coverage, Dossier, EvidenceGraph, Finding, Relation, parse_locator,
)
from sei.verify.graph import impacted_claims

mimetypes.add_type("text/javascript", ".mjs")  # the pdf.js worker is an .mjs file; Windows maps it to text/plain

_MEDIA = {".pdf": "application/pdf", ".csv": "text/plain; charset=utf-8", ".tsv": "text/plain; charset=utf-8",
          ".txt": "text/plain; charset=utf-8", ".py": "text/plain; charset=utf-8", ".r": "text/plain; charset=utf-8",
          ".json": "application/json", ".md": "text/plain; charset=utf-8"}
_STAGE_FOR_EVENT = {"S5-guard-skeptic": "S5"}
_DOSSIER_CSP = "default-src 'none'; style-src 'unsafe-inline'; img-src data:"


@lru_cache(maxsize=256)
def _page_size(pdf: str, page: int, mtime: float) -> tuple[float, float] | None:  # noqa: ARG001
    try:
        with pymupdf.open(pdf) as doc:
            r = doc[page - 1].rect
            return float(r.width), float(r.height)
    except Exception:  # noqa: BLE001 - unreadable PDF: no page size, the viewer shows an error state
        return None


def _read_events(path: Path) -> list[dict]:
    out: list[dict] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    except OSError:
        pass
    return out


def create_app(runs_dir: Path, cfg: Config | None = None, input_roots: list[Path] | None = None,
               llm_factory=None, web_dist: Path | None = None, token: str | None = None, stt_transport=None,
               database_url: str | None = None) -> FastAPI:
    cfg = cfg or load_config()
    runs_dir = Path(runs_dir)
    runs_dir.mkdir(parents=True, exist_ok=True)
    store = RunStore(runs_dir)
    engine = make_engine(database_url or os.environ.get("DATABASE_URL") or runs_dir / "sei.db")
    token = token if token is not None else (os.environ.get("VERITY_TOKEN") or None)
    stt = SttSettings.from_env()
    manager = RunManager(runs_dir, cfg, engine, llm_factory=llm_factory)
    manager.recover()
    investigations = InvestigationService(runs_dir, cfg, manager)
    roots = [r.resolve() for r in (input_roots if input_roots is not None else [Path.cwd()])]
    app = FastAPI(title="Scientific Evidence Intelligence", version="0.1.0")
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                       allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["*"])
    app.middleware("http")(make_auth_middleware(token, runs_dir))
    app.include_router(build_investigations_router(investigations, cfg.ingest.max_archive_bytes))
    sandbox_cache: dict[str, tuple[float, tuple[bool, str]]] = {}

    def indexed(run_id: str) -> None:
        """Make sure the SQLite mirror has this run (CLI runs and runs started before a restart)."""
        d = store.run_dir(run_id)
        with Session(engine) as s:
            have = s.scalars(select(PaperDb).where(PaperDb.run_id == run_id)).first() is not None
        if not have and read_status(d).get("status", "done") == "done":
            index_run(engine, d, "done")

    # --- health and runs ---------------------------------------------------------------------------------

    @app.get("/api/health", response_model=S.Health)
    def health():
        cached = sandbox_cache.get("s")
        if cached is None or time.time() - cached[0] > 30:
            cached = (time.time(), sandbox_status(cfg.sandbox))
            sandbox_cache["s"] = cached
        ok, why = cached[1]
        return S.Health(
            status="ok", models={"cheap": cfg.models.cheap.name, "strong": cfg.models.strong.name},
            keys_present={m.api_key_env: bool(os.environ.get(m.api_key_env)) for m in (cfg.models.cheap, cfg.models.strong)},
            sandbox_usable=ok, sandbox_reason=why, runs_dir=str(runs_dir),
            stt_configured=stt.configured, auth_required=token is not None)

    def _run_info(d: Path) -> S.RunInfo:
        st = read_status(d)
        try:
            m = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
            created, papers, options = m.get("created_at", ""), len(m.get("papers", [])), m.get("options", {})
        except (OSError, ValueError):
            created, papers, options = st.get("created_at", ""), 0, st.get("options", {})
        provenance = "scripted" if options.get("provenance") == "scripted" else "live"
        try:
            usage = json.loads((d / "llm_usage.json").read_text(encoding="utf-8"))
            if provenance == "live" and usage.get("cache_hits", 0) > 0:
                provenance = "cached"
        except (OSError, ValueError):
            pass
        return S.RunInfo(run_id=d.name, created_at=created or st.get("created_at", ""), status=st.get("status", "done"),
                         papers=papers, options=options, provenance=provenance)

    @app.post("/api/voice/transcribe", response_model=S.Transcript, tags=["voice"])
    async def voice_transcribe(audio: UploadFile = File(...), investigation_id: str = Form("")):
        if not stt.configured:
            raise HTTPException(503, "no speech-to-text provider is configured; use the browser's recognition or type")
        data = await audio.read(MAX_AUDIO_BYTES + 1)
        if len(data) > MAX_AUDIO_BYTES:
            raise HTTPException(413, "the recording is too large")
        try:
            text = transcribe(data, audio.filename or "speech.webm", audio.content_type or "", stt, stt_transport)
        except SttError as exc:
            raise HTTPException(502, str(exc)) from exc
        if investigation_id:
            d = runs_dir / check_id(investigation_id, "investigation")
            if (d / "status.json").is_file():
                EventSink(d / "events.jsonl", d.name).emit("voice.transcribed", investigation=d.name, text=text)
        return S.Transcript(text=text, provider=stt.model)

    def _flag_source(paper_id: str, source: str) -> str:
        source = source.strip()
        if not source or len(source) > 300 or not source.startswith(paper_id + "/"):
            raise HTTPException(400, f"source must be a locator or file of paper {paper_id} (it starts with '{paper_id}/')")
        return source

    @app.get("/api/runs/{run_id}/papers/{paper_id}/impact", response_model=S.ImpactInfo, tags=["impact"])
    def paper_impact(run_id: str, paper_id: str, source: str):
        """What depends on a source: the findings and claims that would need review if it were unreliable."""
        source = _flag_source(paper_id, source)
        imp = impact_of(source, store.findings(run_id, paper_id), store.claims(run_id, paper_id), store.graph(run_id, paper_id))
        return S.ImpactInfo(source=imp.source, findings=imp.findings, claims=imp.claims, nodes=imp.nodes)

    @app.get("/api/runs/{run_id}/papers/{paper_id}/flags", response_model=list[ReviewFlag], tags=["impact"])
    def list_flags(run_id: str, paper_id: str):
        return read_flags(store.paper_dir(run_id, paper_id))

    @app.post("/api/runs/{run_id}/papers/{paper_id}/flags", response_model=ReviewFlag, tags=["impact"])
    def add_flag(run_id: str, paper_id: str, req: S.FlagRequest):
        """Mark a source unreliable: dependent findings and verdicts show as needing review and the dossier is rendered again."""
        source = _flag_source(paper_id, req.source)
        if not req.reason.strip():
            raise HTTPException(400, "give a reason")
        d = store.paper_dir(run_id, paper_id)
        with manager._lock:
            flag = set_flag(d, source, req.reason)
        EventSink(d.parent.parent / "events.jsonl", run_id).emit(
            "source.flagged", paper_id=paper_id, source=source, reason=flag.reason, findings=flag.findings, claims=flag.claims)
        return flag

    @app.delete("/api/runs/{run_id}/papers/{paper_id}/flags", status_code=204, tags=["impact"])
    def remove_flag(run_id: str, paper_id: str, source: str):
        d = store.paper_dir(run_id, paper_id)
        with manager._lock:
            if not clear_flag(d, source.strip()):
                raise HTTPException(404, "no such flag")
        EventSink(d.parent.parent / "events.jsonl", run_id).emit("source.unflagged", paper_id=paper_id, source=source)

    @app.post("/api/runs/{run_id}/ask", response_model=AskAnswer, tags=["ask"])
    def ask_the_auditor(run_id: str, req: S.AskRequest):
        """Answer a question from the stored review only; every answer is logged to `ask.jsonl` for audit."""
        d = runs_dir / check_id(run_id, "run")
        if not (d / "manifest.json").is_file():
            raise HTTPException(404, "unknown run")
        if not req.question.strip() or len(req.question) > 1000:
            raise HTTPException(400, "the question must be between 1 and 1000 characters")
        if req.paper_id is not None:
            check_id(req.paper_id, "paper")
            if not (d / "papers" / req.paper_id).is_dir():
                raise HTTPException(404, "unknown paper")
        try:
            llm = manager.ask_llm(d)
        except Exception:  # noqa: BLE001 - no usable model: the answer comes from the records
            llm = None
        answer = ask(req.question, d, req.paper_id, llm)
        with (d / "ask.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": time.time(), "paper_id": req.paper_id, **answer.model_dump(exclude={"sources"})},
                                ensure_ascii=False) + "\n")
        return answer

    @app.post("/api/runs/{run_id}/share", response_model=S.ShareInfo)
    def share_run(run_id: str):
        d = runs_dir / check_id(run_id, "run")
        if not (d / "status.json").is_file() and not (d / "manifest.json").is_file():
            raise HTTPException(404, "unknown run")
        tok = share_token_of(runs_dir, run_id) or new_share_token()
        write_status(d, read_status(d).get("status", "done"), share_token=tok)
        return S.ShareInfo(share_token=tok, query=f"share={tok}")

    @app.delete("/api/runs/{run_id}/share", status_code=204)
    def unshare_run(run_id: str):
        d = runs_dir / check_id(run_id, "run")
        if (d / "status.json").is_file() or (d / "manifest.json").is_file():
            write_status(d, read_status(d).get("status", "done"), share_token=None)

    @app.post("/api/runs/{run_id}/resume", response_model=S.StartRunResponse)
    def resume_run(run_id: str):
        d = runs_dir / check_id(run_id, "run")
        if not (d / "status.json").is_file():
            raise HTTPException(404, "unknown run")
        try:
            manager.resume(run_id)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return S.StartRunResponse(run_id=run_id)

    @app.get("/api/runs", response_model=list[S.RunInfo])
    def list_runs():
        dirs = [d for d in runs_dir.iterdir() if d.is_dir() and ((d / "manifest.json").is_file() or (d / "status.json").is_file())]
        return sorted((_run_info(d) for d in dirs), key=lambda r: r.created_at, reverse=True)

    def _start(input_dir: Path, options: dict) -> S.StartRunResponse:
        return S.StartRunResponse(run_id=manager.start(input_dir, options))

    @app.post("/api/runs", response_model=S.StartRunResponse)
    def start_run(req: S.StartRunRequest):
        path = Path(req.input_path).expanduser().resolve()
        if not path.is_dir():
            raise HTTPException(400, "input_path is not a folder on the server")
        if not any(path == r or path.is_relative_to(r) for r in roots):
            raise HTTPException(403, "input_path is outside the folders this server may read")
        return _start(path, {"no_code": req.no_code, "no_llm": req.no_llm, "cheap": req.cheap, "papers": req.papers,
                             "fetch": True})

    @app.post("/api/runs/upload", response_model=S.StartRunResponse)
    async def upload_run(file: UploadFile = File(...), no_code: bool = Form(False), no_llm: bool = Form(False),
                         cheap: bool = Form(False), papers: str = Form("")):
        up = runs_dir / "uploads" / manager.new_run_id()
        up.mkdir(parents=True)
        archive = up / safe_upload_name(file.filename or "upload.zip")
        size = 0
        with archive.open("wb") as fh:
            while chunk := await file.read(1 << 20):
                size += len(chunk)
                if size > cfg.ingest.max_archive_bytes:
                    shutil.rmtree(up, ignore_errors=True)
                    raise HTTPException(413, "upload exceeds the archive size limit")
                fh.write(chunk)
        dest = up / "papers"
        try:
            extract_archive(archive, dest, cfg)
        except ArchiveError as exc:
            shutil.rmtree(up, ignore_errors=True)
            raise HTTPException(400, f"the archive was rejected: {exc}") from exc
        entries = list(dest.iterdir())
        if any(dest.glob("*.pdf")):
            # a PDF at the archive root: the archive is ONE paper, whose folder is named after the archive
            one = dest.with_name("one_paper") / (re.sub(r"[^A-Za-z0-9_.\-]", "_", archive.stem) or "paper")
            one.parent.mkdir()
            shutil.move(str(dest), str(one))
            input_dir = one.parent
        else:
            # one wrapper folder around the paper folders is unwrapped; a folder that holds a PDF is itself a paper
            input_dir = (entries[0] if len(entries) == 1 and entries[0].is_dir()
                         and not any(entries[0].glob("*.pdf")) else dest)
        return _start(input_dir, {"no_code": no_code, "no_llm": no_llm, "cheap": cheap, "fetch": True,
                                  "papers": [p for p in papers.split(",") if p] or None})

    # --- run status and events ----------------------------------------------------------------------------

    def _paper_stage_states(events: list[dict], paper_id: str, finished: bool, logs: Path) -> S.PaperStatus:
        started: set[str] = set()
        done: dict[str, dict] = {}
        paper_state = "pending"
        info: dict = {}
        for e in events:
            if e.get("paper_id") != paper_id:
                continue
            t = e["type"]
            if t == "paper.started":
                paper_state = "running"
            elif t == "agent.started":
                started.add(e["stage"])
            elif t in ("agent.completed", "agent.failed", "agent.skipped"):
                done[e["stage"]] = e
            elif t == "dossier.generated":
                info = e
            elif t == "paper.finished":
                paper_state = "done"
        if paper_state != "done" and not events and logs.is_file():  # a run made by the CLI: use the stage log
            try:
                for e in json.loads(logs.read_text(encoding="utf-8")):
                    if "seconds" in e:
                        done[_STAGE_FOR_EVENT.get(e["stage"], e["stage"])] = {**e, "type": "stage_finished"}
                paper_state = "done"
            except (OSError, ValueError):
                pass
        stages = []
        for st in STAGE_ORDER:
            e = done.get(st)
            if e is not None:
                state = ("failed" if e.get("type") == "agent.failed" or e.get("status") in ("error", "budget_exceeded", "planner_error")
                         or "error" in e else "skipped" if e.get("type") == "agent.skipped" else "done")
                detail = {k: v for k, v in e.items() if k in ("outputs", "reason", "errors", "title", "agent", "task_id")}
                stages.append(S.StageState(stage=st, state=state, seconds=e.get("seconds"), detail=detail))
            elif st in started and paper_state != "done":
                stages.append(S.StageState(stage=st, state="running"))
            else:
                stages.append(S.StageState(stage=st, state="skipped" if paper_state == "done" else "pending"))
        return S.PaperStatus(
            paper_id=paper_id, state=paper_state, stages=stages, recommendation=info.get("recommendation"),
            confidence=info.get("confidence"), verified_findings=info.get("verified_findings"),
            discrepancies=info.get("discrepancies"))  # type: ignore[arg-type]

    @app.get("/api/runs/{run_id}", response_model=S.RunStatus)
    def run_status(run_id: str):
        d = runs_dir / check_id(run_id, "run")
        if not d.is_dir() or not ((d / "manifest.json").is_file() or (d / "status.json").is_file()):
            raise HTTPException(404, "unknown run")
        info = _run_info(d)
        st = read_status(d)
        events = _read_events(d / "events.jsonl")
        papers: list[S.PaperStatus] = []
        if (d / "manifest.json").is_file():
            for p in store.manifest(run_id).papers:
                papers.append(_paper_stage_states(events, p.paper_id, info.status == "done",
                                                  d / "papers" / p.paper_id / "logs" / "stages.json"))
        coll = "done" if (d / "collection" / "summary.json").is_file() else (
            "running" if any(e["type"] == "collection.started" for e in events) else "pending")
        usage = None
        try:
            usage = json.loads((d / "llm_usage.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        return S.RunStatus(run=info, papers=papers, collection_state=coll, tokens=usage, error=st.get("error"))  # type: ignore[arg-type]

    @app.get("/api/runs/{run_id}/events")
    def run_events(run_id: str, request: Request, after: int = Query(0, ge=0), replay: bool = False,
                   speed: float = Query(1.0, ge=0.25, le=1000.0)):
        """Server-sent events. `after` (or the `Last-Event-ID` header of a reconnecting client) skips events already seen."""
        try:
            after = max(after, int(request.headers.get("last-event-id", 0)))
        except ValueError:
            pass
        d = runs_dir / check_id(run_id, "run")
        if not d.is_dir():
            raise HTTPException(404, "unknown run")

        def replayed():
            """The stored events again at their original pace (each gap capped at 2 s, divided by `speed`), announced
            by a first event that says this is precomputed work (spec 17.3)."""
            events = [e for e in _read_events(d / "events.jsonl") if e.get("seq", 0) > after]
            yield "data: " + json.dumps({"seq": 0, "type": "replay.started", "precomputed": True, "events": len(events)}) + "\n\n"
            prev = None
            for e in events:
                if prev is not None and isinstance(e.get("ts"), (int, float)):
                    time.sleep(min(max(e["ts"] - prev, 0.0), 2.0) / speed)
                prev = e.get("ts", prev)
                yield f"id: {e.get('seq', 0)}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n"
            yield 'event: end\ndata: {}\n\n'

        def stream():
            path, offset, idle = d / "events.jsonl", 0, 0.0
            while True:
                chunk = b""
                if path.is_file():
                    with path.open("rb") as fh:
                        fh.seek(offset)
                        chunk = fh.read()
                    complete = chunk[: chunk.rfind(b"\n") + 1]
                    offset += len(complete)
                    for line in complete.decode("utf-8").splitlines():
                        try:
                            seq = json.loads(line).get("seq", 0)
                        except ValueError:
                            continue
                        if seq <= after:
                            continue
                        yield f"id: {seq}\ndata: {line}\n\n"
                        idle = 0.0
                if read_status(d).get("status", "done") in ("done", "failed", "interrupted") and not chunk:
                    yield 'event: end\ndata: {}\n\n'
                    return
                time.sleep(0.3)
                idle += 0.3
                if idle >= 15:
                    yield ": keepalive\n\n"
                    idle = 0.0

        return StreamingResponse(replayed() if replay else stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache"})

    # --- papers ------------------------------------------------------------------------------------------------

    def _title(run_id: str, paper_id: str) -> str | None:
        try:
            idx = store.index(run_id, paper_id)
        except HTTPException:
            return None
        return next((u.text for u in idx.units if u.kind == "heading" and (u.structured or {}).get("title")), None)

    @app.get("/api/runs/{run_id}/papers", response_model=list[S.PaperRow])
    def list_papers(run_id: str, sort: str = Query("paper_id", pattern="^(paper_id|discrepancies|coverage)$")):
        indexed(run_id)
        with Session(engine) as s:
            rows = s.scalars(select(PaperDb).where(PaperDb.run_id == run_id)).all()
        key = {"paper_id": lambda r: r.paper_id, "discrepancies": lambda r: (-r.discrepancies, r.paper_id),
               "coverage": lambda r: (r.coverage_ratio, r.paper_id)}[sort]
        out = []
        for r in sorted(rows, key=key):
            dossier = store.dossier(run_id, r.paper_id)
            out.append(S.PaperRow(
                paper_id=r.paper_id, title=_title(run_id, r.paper_id), recommendation=r.recommendation,
                confidence=r.confidence, coverage=Coverage.model_validate_json(r.coverage), coverage_ratio=r.coverage_ratio,
                claims=r.claims, verdicts={"Verified": r.supported, "Contradicted": r.not_supported,
                                           "Cannot be assessed": r.partial + r.not_assessed},
                discrepancies=r.discrepancies, assessment_notes=dossier.assessment_notes))
        return out

    @app.get("/api/runs/{run_id}/papers/{paper_id}/dossier", response_model=Dossier)
    def get_dossier(run_id: str, paper_id: str):
        return store.dossier(run_id, paper_id)

    @app.get("/api/runs/{run_id}/papers/{paper_id}/claims", response_model=list[S.ClaimWithVerdict])
    def get_claims(run_id: str, paper_id: str):
        verdicts = store.verdicts(run_id, paper_id)
        return [S.ClaimWithVerdict(claim=c, verdict=verdicts.get(c.claim_id)) for c in store.claims(run_id, paper_id)]

    @app.get("/api/runs/{run_id}/papers/{paper_id}/findings", response_model=list[Finding])
    def get_findings(run_id: str, paper_id: str, class_: str | None = Query(None, alias="class"),
                     severity: str | None = None, claim_id: str | None = None, status: str | None = None):
        indexed(run_id)
        store.paper_dir(run_id, paper_id)
        ids = query_findings(engine, run_id, paper_id, cls=class_, severity=severity, status=status, claim_id=claim_id)
        by_id = {f.finding_id: f for f in store.findings(run_id, paper_id)}
        return [by_id[i] for i in ids if i in by_id]

    @app.get("/api/runs/{run_id}/papers/{paper_id}/findings/{finding_id}", response_model=S.FindingDetail)
    def get_finding(run_id: str, paper_id: str, finding_id: str):
        finding = next((f for f in store.findings(run_id, paper_id) if f.finding_id == finding_id), None)
        if finding is None:
            raise HTTPException(404, "unknown finding")
        cited = {c.locator.canonical for c in finding.citations}
        all_checks = [CheckResult.model_validate(c) for c in load_json(store.paper_dir(run_id, paper_id) / "checks.json")]
        mine = [c for c in all_checks if c.check_id in finding.check_ids]
        narrowed = [c for c in mine if cited & {t.canonical for t in c.targets}]
        graph = store.graph(run_id, paper_id)
        impacted = set(finding.claim_ids)
        for node in cited:
            impacted |= impacted_claims(graph, node)
        claims = [c for c in store.claims(run_id, paper_id) if c.claim_id in impacted]
        return S.FindingDetail(finding=finding, checks=narrowed or mine, impacted_claims=sorted(impacted), claims=claims)

    @app.get("/api/runs/{run_id}/papers/{paper_id}/graph", response_model=EvidenceGraph)
    def get_graph(run_id: str, paper_id: str):
        return store.graph(run_id, paper_id)

    @app.get("/api/runs/{run_id}/papers/{paper_id}/checks", response_model=list[CheckResult])
    def get_checks(run_id: str, paper_id: str):
        return [CheckResult.model_validate(c) for c in load_json(store.paper_dir(run_id, paper_id) / "checks.json")]

    @app.get("/api/runs/{run_id}/papers/{paper_id}/checks/{check_id_}", response_model=S.CheckDetail)
    def get_check(run_id: str, paper_id: str, check_id_: str):
        pdir = store.paper_dir(run_id, paper_id)
        results = [CheckResult.model_validate(c) for c in load_json(pdir / "checks.json")
                   if c["check_id"] == check_id(check_id_, "check")]
        if not results:
            raise HTTPException(404, "unknown check")
        artifacts: dict[str, str] = {}
        for r in results:
            for rel in r.artifacts:
                p = (pdir / rel).resolve()
                if p.is_relative_to(pdir.resolve()) and p.is_file() and rel not in artifacts:
                    artifacts[rel] = p.read_bytes()[:MAX_TEXT_BYTES].decode("utf-8", errors="replace")
        return S.CheckDetail(results=results, artifacts=artifacts)

    # --- resolving citations -------------------------------------------------------------------------------------

    def _data_window(path: Path, row: int | None, offset: int | None, limit: int) -> S.DataWindow:
        try:
            df = (pd.read_csv(path, dtype=str, keep_default_na=False, nrows=500_000) if path.suffix.lower() == ".csv"
                  else pd.read_csv(path, sep="\t", dtype=str, keep_default_na=False, nrows=500_000)
                  if path.suffix.lower() == ".tsv" else pd.read_excel(path, dtype=str).fillna(""))
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(422, f"the data file could not be read: {type(exc).__name__}") from exc
        start = max(0, (offset if offset is not None else (row or 1) - 1 - limit // 2))
        window = df.iloc[start:start + limit]
        return S.DataWindow(columns=[str(c) for c in df.columns], start_row=start + 1,
                            rows=window.astype(str).values.tolist(), total_rows=int(len(df)))

    @app.get("/api/resolve", response_model=S.ResolveResult)
    def resolve_locator(run_id: str, locator: str):
        try:
            loc = parse_locator(locator)
        except ValueError as exc:
            raise HTTPException(400, f"not a canonical locator: {exc}") from exc
        pm = store.paper_manifest(run_id, loc.paper_id)
        index = store.index(run_id, loc.paper_id)
        try:
            r = resolve(index, Path(pm.root), loc)
        except LocatorNotFound as exc:
            raise HTTPException(404, f"the locator does not resolve: {exc}") from exc
        out = S.ResolveResult(locator=r.locator, unit_kind=r.unit.kind if r.unit else None, text=r.text,
                              file=loc.file, page=loc.page, bboxes=r.bboxes, line_start=loc.line_start,
                              line_end=loc.line_end, data_row=loc.data_row, data_col=loc.data_col)
        path = Path(pm.root) / loc.file
        if loc.page is not None and loc.file.lower().endswith(".pdf") and path.is_file():
            size = _page_size(str(path), loc.page, path.stat().st_mtime)
            if size:
                out.page_width, out.page_height = size
        if loc.kind == "code":
            out.file_text = store.manifest_file(run_id, loc.paper_id, loc.file).read_bytes()[:MAX_TEXT_BYTES].decode(
                "utf-8", errors="replace")
        if loc.kind == "data_cell":
            out.data = _data_window(store.manifest_file(run_id, loc.paper_id, loc.file), loc.data_row, None, 200)
        return out

    @app.get("/api/runs/{run_id}/papers/{paper_id}/data", response_model=S.DataWindow)
    def data_rows(run_id: str, paper_id: str, path: str, offset: int = Query(0, ge=0), limit: int = Query(200, ge=1, le=1000)):
        return _data_window(store.manifest_file(run_id, paper_id, path), None, offset, limit)

    @app.get("/api/runs/{run_id}/papers/{paper_id}/page/{n}.png")
    def page_png(run_id: str, paper_id: str, n: int, dpi: int = Query(110, ge=50, le=300), file: str | None = None):
        pm = store.paper_manifest(run_id, paper_id)
        rel = file or pm.main_pdf
        if not rel or not rel.lower().endswith(".pdf"):
            raise HTTPException(404, "no PDF for this paper")
        pdf = store.manifest_file(run_id, paper_id, rel)
        key = hashlib.sha256(f"{rel}|{n}|{dpi}|{pdf.stat().st_mtime}".encode()).hexdigest()[:20]
        out = store.run_dir(run_id) / "cache" / "pages" / f"{paper_id}_{key}.png"
        if not out.is_file():
            try:
                render_region(pdf, n, out, None, dpi=dpi)
            except ValueError as exc:
                raise HTTPException(404, str(exc)) from exc
        return FileResponse(out, media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})

    @app.get("/api/runs/{run_id}/papers/{paper_id}/file")
    def paper_file(run_id: str, paper_id: str, path: str):
        p = store.manifest_file(run_id, paper_id, path)
        media = _MEDIA.get(p.suffix.lower(), "application/octet-stream")
        return FileResponse(p, media_type=media, headers={"X-Content-Type-Options": "nosniff",
                                                          "Content-Disposition": "inline"})

    # --- collection, downloads, export ---------------------------------------------------------------------------

    @app.get("/api/runs/{run_id}/collection", response_model=S.CollectionPayload)
    def collection(run_id: str):
        d = store.run_dir(run_id) / "collection"
        return S.CollectionPayload(
            summary=CollectionSummary.model_validate(load_json(d / "summary.json")),
            relations=[Relation.model_validate(r) for r in load_json(d / "relations.json")])

    @app.get("/api/runs/{run_id}/papers/{paper_id}/dossier.md")
    def dossier_md(run_id: str, paper_id: str):
        p = store.paper_dir(run_id, paper_id) / "dossier.md"
        return FileResponse(p, media_type="text/markdown; charset=utf-8", filename=f"{paper_id}-dossier.md")

    @app.get("/api/runs/{run_id}/papers/{paper_id}/dossier.html")
    def dossier_html(run_id: str, paper_id: str):
        p = store.paper_dir(run_id, paper_id) / "dossier.html"
        return FileResponse(p, media_type="text/html; charset=utf-8", filename=f"{paper_id}-dossier.html",
                            headers={"Content-Security-Policy": _DOSSIER_CSP, "X-Content-Type-Options": "nosniff"})

    _DOC_TYPES = {"pdf": "application/pdf",
                  "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}

    @app.get("/api/runs/{run_id}/papers/{paper_id}/dossier.{ext}")
    def dossier_document(run_id: str, paper_id: str, ext: str):
        if ext not in _DOC_TYPES:
            raise HTTPException(404, "unknown dossier format")
        p = store.paper_dir(run_id, paper_id) / f"dossier.{ext}"
        if not p.is_file():
            raise HTTPException(404, "this dossier has no Word or PDF copy yet; run the paper again")
        return FileResponse(p, media_type=_DOC_TYPES[ext], filename=f"{paper_id}-dossier.{ext}")

    @app.get("/api/runs/{run_id}/collection/summary.{ext}")
    def collection_document(run_id: str, ext: str):
        if ext not in _DOC_TYPES:
            raise HTTPException(404, "unknown format")
        p = store.run_dir(run_id) / "collection" / f"summary.{ext}"
        if not p.is_file():
            raise HTTPException(404, "no collection summary document for this run")
        return FileResponse(p, media_type=_DOC_TYPES[ext], filename=f"{run_id}-collection-summary.{ext}")

    @app.get("/api/runs/{run_id}/export.zip")
    def export_zip(run_id: str):
        d = store.run_dir(run_id)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for rel in ["manifest.json", "collection/summary.json", "collection/summary.md", "collection/summary.pdf",
                        "collection/summary.docx", "collection/relations.json"]:
                if (d / rel).is_file():
                    z.write(d / rel, rel)
            for pdir in sorted((d / "papers").iterdir()) if (d / "papers").is_dir() else []:
                for name in ["dossier.json", "dossier.md", "dossier.html", "dossier.pdf", "dossier.docx", "findings.json", "claims.json", "checks.json",
                             "evidence_graph.json"]:
                    if (pdir / name).is_file():
                        z.write(pdir / name, f"papers/{pdir.name}/{name}")
        buf.seek(0)
        return StreamingResponse(buf, media_type="application/zip",
                                 headers={"Content-Disposition": f'attachment; filename="{run_id}-export.zip"'})

    @app.post("/api/runs/{run_id}/papers/{paper_id}/stages/{stage}/rerun", response_model=S.RerunResponse)
    def rerun(run_id: str, paper_id: str, stage: str):
        store.paper_manifest(run_id, paper_id)
        if stage not in STAGES:
            raise HTTPException(404, f"unknown stage {stage!r}")
        job = manager.rerun_paper(run_id, paper_id, stage)
        return S.RerunResponse(job_id=job, note=(
            "The paper is re-run end to end; model answers come from the response cache, so no tokens are spent "
            "again for unchanged inputs. Re-executing a single stage on its own is not implemented."))

    # --- the built viewer ---------------------------------------------------------------------------------------

    dist = web_dist or Path(__file__).resolve().parents[3] / "web" / "dist"

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str, request: Request):
        if full_path.startswith("api/"):
            raise HTTPException(404, "not found")
        if not (dist / "index.html").is_file():
            return JSONResponse({"detail": "The viewer is not built. Run `npm install && npm run build` in web/."},
                                status_code=404)
        target = (dist / full_path).resolve()
        if full_path and target.is_file() and target.is_relative_to(dist.resolve()):
            return FileResponse(target)
        return FileResponse(dist / "index.html")

    app.state.store, app.state.manager, app.state.engine = store, manager, engine
    return app
