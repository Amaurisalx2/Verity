"""Investigations: a review that is set up before it starts (product spec 4.3, 6.1.1, 9.2).

A draft is a run directory with `status.json` = draft, an `input/<paper_id>/` tree and `files.json`. Files are added
one by one, each is classified and probed, and anything that cannot be used is listed with the reason: nothing is
dropped silently. `start` hands the draft's input folder to the same pipeline as every other run, with the user's
instruction. The run directory is the investigation: its id is the investigation id and its `events.jsonl` is the
persisted event stream."""

from __future__ import annotations

import json
import re
import shutil
import zipfile
from pathlib import Path
from typing import Literal

import pymupdf
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from sei.api.manager import RunManager, _now, read_status, safe_upload_name, write_status
from sei.api.store import check_id
from sei.config import Config
from sei.ingest.archives import ArchiveError, extract_archive
from sei.ingest.intake import classify, _is_archive
from sei.pipeline.events import EventSink

_PAPER_ID = re.compile(r"[^A-Za-z0-9_.\-]")
MAX_FILES = 500
Role = Literal["paper", "supplement"]


class InvestigationFile(BaseModel):
    file_id: str
    name: str
    paper_id: str | None  # None until the user assigns a supplement to a paper
    role: Role
    size: int
    kind: str  # paper_pdf, supp_pdf, data, code, environment, readme, archive, other
    status: Literal["accepted", "unreadable", "unsupported", "unassigned"]
    detail: str = ""  # what the probe found, or the reason for a status other than accepted


class CreateInvestigation(BaseModel):
    name: str | None = None


class StartInvestigation(BaseModel):
    instruction: str = ""
    instruction_source: Literal["text", "voice"] = "text"
    no_code: bool = False
    no_llm: bool = False
    cheap: bool = False


class AssignFile(BaseModel):
    paper_id: str


class TaskView(BaseModel):
    task_id: str
    agent: str
    key: str
    stage: str
    phase: str
    title: str
    status: str
    depends_on: list[str] = []
    outputs: dict = {}
    checks_run: list[str] = []
    errors: list[str] = []
    limitations: list[str] = []
    reason: str | None = None
    seconds: float | None = None


class PaperState(BaseModel):
    paper_id: str
    files: list[InvestigationFile] = []
    plan: dict | None = None
    tasks: list[TaskView] = []


class InvestigationState(BaseModel):
    investigation_id: str
    status: str
    created_at: str = ""
    instruction: str = ""
    instruction_source: str = "text"
    intent: dict | None = None
    options: dict = {}
    papers: list[PaperState] = []
    unassigned: list[InvestigationFile] = []
    last_seq: int = 0
    error: str | None = None


def clean_paper_id(raw: str) -> str:
    return _PAPER_ID.sub("_", raw).strip("._") or "paper"


def _probe(path: Path, kind: str) -> tuple[Literal["accepted", "unreadable"], str]:
    """Open the file the way ingestion will, so a user learns about a problem at upload and not after the run."""
    try:
        if path.suffix.lower() == ".pdf":
            with pymupdf.open(path) as doc:
                if doc.needs_pass:
                    return "unreadable", "the PDF is password protected"
                return "accepted", f"{doc.page_count} page(s)"
        if kind == "data":
            if path.suffix.lower() == ".json":
                json.loads(path.read_text(encoding="utf-8"))
                return "accepted", "valid JSON"
            import pandas as pd

            if path.suffix.lower() == ".xlsx":
                sheets = pd.ExcelFile(path).sheet_names
                return "accepted", f"{len(sheets)} sheet(s)"
            head = pd.read_csv(path, nrows=5, sep=None, engine="python")
            return "accepted", f"{len(head.columns)} column(s)"
        if kind == "archive":
            if path.suffix.lower() == ".zip":
                with zipfile.ZipFile(path) as z:
                    return "accepted", f"zip archive with {len(z.infolist())} entries, extracted when the review starts"
            return "accepted", "archive, extracted when the review starts"
        if kind == "code":
            return "accepted", f"{len(path.read_bytes().splitlines())} line(s)"
        return "accepted", ""
    except Exception as exc:  # noqa: BLE001 - any failure to open the file is the finding
        msg = re.sub(r"[A-Za-z]:[\\/][^\s'\"]+|(?:/[^\s'\"/]+){2,}", path.name, str(exc))  # never reveal server paths
        return "unreadable", f"could not be read: {type(exc).__name__}: {msg[:120]}"


def unpack_papers(archive: Path, dest: Path, cfg: Config) -> list[Path]:
    """Extract an archive of papers: a PDF at the root makes the archive one paper named after it; otherwise each
    top-level folder is a paper (a single wrapper folder around them is unwrapped)."""
    tmp = dest.with_name(dest.name + "_x")
    extract_archive(archive, tmp, cfg)
    entries = [e for e in tmp.iterdir()]
    if any(tmp.glob("*.pdf")):
        target = dest / clean_paper_id(archive.stem.split(".")[0])
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(tmp), str(target))
        return [target]
    root = entries[0] if len(entries) == 1 and entries[0].is_dir() and not any(entries[0].glob("*.pdf")) else tmp
    out = []
    dest.mkdir(parents=True, exist_ok=True)
    for e in sorted(root.iterdir()):
        if e.is_dir():
            target = dest / clean_paper_id(e.name)
            shutil.move(str(e), str(target))
            out.append(target)
    shutil.rmtree(tmp, ignore_errors=True)
    return out


class InvestigationService:
    def __init__(self, runs_dir: Path, cfg: Config, manager: RunManager):
        self.runs_dir, self.cfg, self.manager = runs_dir, cfg, manager

    # -- helpers ------------------------------------------------------------------------------------------------

    def dir(self, inv_id: str) -> Path:
        d = self.runs_dir / check_id(inv_id, "investigation")
        if not ((d / "status.json").is_file() or (d / "manifest.json").is_file()):  # a run made by the CLI has no status file
            raise HTTPException(404, "unknown investigation")
        return d

    def files(self, d: Path) -> list[InvestigationFile]:
        try:
            return [InvestigationFile.model_validate(x) for x in json.loads((d / "files.json").read_text(encoding="utf-8"))]
        except (OSError, ValueError):
            return []

    def _save(self, d: Path, files: list[InvestigationFile]) -> None:
        (d / "files.json").write_text(json.dumps([f.model_dump() for f in files], indent=2), encoding="utf-8")

    def _sink(self, d: Path) -> EventSink:
        return EventSink(d / "events.jsonl", d.name)

    def _draft(self, d: Path) -> None:
        if read_status(d).get("status") != "draft":
            raise HTTPException(409, "this investigation has already started; files can no longer be changed")

    # -- lifecycle ----------------------------------------------------------------------------------------------

    def create(self, name: str | None) -> str:
        inv_id = self.manager.new_run_id()
        d = self.runs_dir / inv_id
        (d / "input").mkdir(parents=True)
        write_status(d, "draft", created_at=_now(), name=name or "")
        self._save(d, [])
        self._sink(d).emit("investigation.created", investigation=inv_id, status="draft")
        return inv_id

    def add(self, inv_id: str, name: str, data_path: Path, paper_id: str | None, role: str) -> list[InvestigationFile]:
        d = self.dir(inv_id)
        self._draft(d)
        files = self.files(d)
        if len(files) >= MAX_FILES:
            raise HTTPException(413, f"an investigation holds at most {MAX_FILES} files")
        sink = self._sink(d)
        safe = safe_upload_name(name)
        size = data_path.stat().st_size
        kind = "archive" if _is_archive(safe) else classify(safe, False)
        is_pdf = safe.lower().endswith(".pdf")
        if paper_id:
            paper_id = clean_paper_id(paper_id)
        added: list[InvestigationFile] = []

        def record(**kw) -> InvestigationFile:
            f = InvestigationFile(file_id=f"f{len(files) + len(added) + 1:03d}", name=safe, size=size, **kw)
            added.append(f)
            sink.emit("document.uploaded", investigation=inv_id, file=f.model_dump())
            return f

        if kind == "other" and not is_pdf:
            record(paper_id=paper_id, role="supplement", kind="other", status="unsupported",
                   detail="this file type is not analysed; it was not stored")
        elif kind == "archive" and not paper_id:
            named = data_path.with_name(f"{data_path.stem}_{safe}")  # extraction decides the format from the name
            shutil.copy2(data_path, named)
            try:
                papers = unpack_papers(named, d / "input", self.cfg)
            except (ArchiveError, zipfile.BadZipFile, OSError) as exc:
                record(paper_id=None, role="paper", kind="archive", status="unreadable", detail=f"the archive was rejected: {exc}")
            else:
                n = sum(1 for p in papers for x in p.rglob("*") if x.is_file())
                record(paper_id=None, role="paper", kind="archive", status="accepted",
                       detail=f"extracted {n} file(s) into {len(papers)} paper(s): {', '.join(p.name for p in papers)}")
            finally:
                named.unlink(missing_ok=True)
        else:
            existing = sorted(p.name for p in (d / "input").iterdir() if p.is_dir())
            target = paper_id
            actual_role: Role = "paper" if role == "paper" or (role == "auto" and is_pdf and not paper_id) else "supplement"
            if is_pdf and role == "auto" and paper_id and paper_id in existing:
                actual_role = "supplement"  # a second PDF for a paper that already exists is its supplement
            if target is None and actual_role == "paper":
                target = clean_paper_id(Path(safe).stem)
            if target is None and len(existing) == 1:
                target = existing[0]  # one paper so far: its supplements need no choice
            if target is None:
                record(paper_id=None, role="supplement", kind=kind, status="unassigned",
                       detail="choose which paper this file belongs to")
                (d / "input" / "_unassigned").mkdir(exist_ok=True)
                shutil.copy2(data_path, d / "input" / "_unassigned" / f"{len(files) + len(added):03d}_{safe}")
            else:
                dest = d / "input" / target
                dest.mkdir(parents=True, exist_ok=True)
                out = dest / safe
                if out.exists():
                    out = dest / f"{out.stem}_{len(files) + len(added) + 1}{out.suffix}"
                shutil.copy2(data_path, out)
                status, detail = _probe(out, kind)
                k = "paper_pdf" if is_pdf and actual_role == "paper" else ("supp_pdf" if is_pdf else kind)
                record(paper_id=target, role=actual_role, kind=k, status=status, detail=detail)
        self._save(d, files + added)
        return added

    def assign(self, inv_id: str, file_id: str, paper_id: str) -> InvestigationFile:
        d = self.dir(inv_id)
        self._draft(d)
        files = self.files(d)
        f = next((x for x in files if x.file_id == file_id), None)
        if f is None or f.status != "unassigned":
            raise HTTPException(404, "no such unassigned file")
        pid = clean_paper_id(paper_id)
        src = next(iter(sorted((d / "input" / "_unassigned").glob(f"*_{f.name}"))), None)
        if src is None:
            raise HTTPException(404, "the stored file is missing")
        dest = d / "input" / pid
        dest.mkdir(parents=True, exist_ok=True)
        out = dest / f.name
        shutil.move(str(src), str(out))
        f.paper_id = pid
        f.status, f.detail = _probe(out, f.kind)
        self._save(d, files)
        return f

    def state(self, inv_id: str) -> InvestigationState:
        d = self.dir(inv_id)
        st = read_status(d)
        files = self.files(d)
        events = d / "events.jsonl"
        last = sum(1 for x in events.read_text(encoding="utf-8").splitlines() if x.strip()) if events.is_file() else 0
        intent = None
        try:
            intent = json.loads((d / "intent.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        ids = {f.paper_id for f in files if f.paper_id}
        if (d / "input").is_dir():
            ids |= {p.name for p in (d / "input").iterdir() if p.is_dir() and p.name != "_unassigned"}
        if (d / "papers").is_dir():
            ids |= {p.name for p in (d / "papers").iterdir()}
        papers = []
        for pid in sorted(i for i in ids if i):
            plan = tasks = None
            pdir = d / "papers" / pid
            try:
                plan = json.loads((pdir / "plan.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
            try:
                tasks = [TaskView.model_validate(t) for t in json.loads((pdir / "tasks.json").read_text(encoding="utf-8"))]
            except (OSError, ValueError):
                tasks = []
            papers.append(PaperState(paper_id=pid, files=[f for f in files if f.paper_id == pid], plan=plan, tasks=tasks))
        opts = st.get("options", {})
        return InvestigationState(
            investigation_id=d.name, status=st.get("status", "done"), created_at=st.get("created_at", ""),
            instruction=opts.get("instruction", st.get("instruction", "")),
            instruction_source=opts.get("instruction_source", "text"), intent=intent, options=opts, papers=papers,
            unassigned=[f for f in files if f.status == "unassigned"], last_seq=last, error=st.get("error"))

    def start(self, inv_id: str, req: StartInvestigation) -> None:
        d = self.dir(inv_id)
        self._draft(d)
        files = self.files(d)
        if any(f.status == "unassigned" for f in files):
            raise HTTPException(409, "some files are not assigned to a paper yet")
        papers = [p for p in (d / "input").iterdir() if p.is_dir() and p.name != "_unassigned" and any(p.rglob("*"))]
        if not papers:
            raise HTTPException(409, "add at least one paper before starting")
        options = {"no_code": req.no_code, "no_llm": req.no_llm, "cheap": req.cheap, "fetch": True}
        if req.instruction.strip():
            options["instruction"] = req.instruction.strip()[:4000]
            options["instruction_source"] = req.instruction_source
        self.manager.start_existing(inv_id, d / "input", options)


def build_router(svc: InvestigationService, max_bytes: int) -> APIRouter:
    r = APIRouter(prefix="/api/investigations", tags=["investigations"])

    @r.post("", response_model=dict)
    def create(req: CreateInvestigation):
        return {"investigation_id": svc.create(req.name)}

    @r.post("/{inv_id}/files", response_model=list[InvestigationFile])
    async def add_files(inv_id: str, files: list[UploadFile] = File(...), paper_id: str = Form(""), role: str = Form("auto")):
        if role not in ("auto", "paper", "supplement"):
            raise HTTPException(400, "role must be auto, paper or supplement")
        out: list[InvestigationFile] = []
        tmp_dir = svc.runs_dir / "uploads" / "_tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        for up in files:
            tmp = tmp_dir / f"{svc.manager.new_run_id()}.part"
            size = 0
            try:
                with tmp.open("wb") as fh:
                    while chunk := await up.read(1 << 20):
                        size += len(chunk)
                        if size > max_bytes:
                            raise HTTPException(413, f"{up.filename}: exceeds the upload size limit")
                        fh.write(chunk)
                out += svc.add(inv_id, up.filename or "upload", tmp, paper_id or None, role)
            finally:
                tmp.unlink(missing_ok=True)
        return out

    @r.patch("/{inv_id}/files/{file_id}", response_model=InvestigationFile)
    def assign(inv_id: str, file_id: str, req: AssignFile):
        return svc.assign(inv_id, file_id, req.paper_id)

    @r.get("/{inv_id}", response_model=InvestigationState)
    def state(inv_id: str):
        return svc.state(inv_id)

    @r.post("/{inv_id}/start", response_model=InvestigationState)
    def start(inv_id: str, req: StartInvestigation):
        svc.start(inv_id, req)
        return svc.state(inv_id)

    return r
