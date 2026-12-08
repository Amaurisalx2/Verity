"""Read access to the run directories. Every identifier from a URL is validated before it touches a path."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException

from sei.models import Claim, ClaimVerdict, Dossier, EvidenceGraph, Finding, PaperManifest, RunManifest, SourceIndex

_ID = re.compile(r"^[A-Za-z0-9_.\-]+$")
MAX_TEXT_BYTES = 200_000


def check_id(value: str, what: str) -> str:
    if not _ID.match(value) or value in (".", ".."):
        raise HTTPException(404, f"unknown {what}")
    return value


@lru_cache(maxsize=64)
def _load_json(path: str, mtime: float):  # noqa: ARG001 - mtime keys the cache
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_json(path: Path):
    try:
        return _load_json(str(path), path.stat().st_mtime)
    except (OSError, ValueError) as exc:
        raise HTTPException(404, f"{path.name} is not available") from exc


class RunStore:
    def __init__(self, runs_dir: Path):
        self.runs_dir = runs_dir.resolve()

    def run_dir(self, run_id: str) -> Path:
        d = self.runs_dir / check_id(run_id, "run")
        if not (d / "manifest.json").is_file():
            raise HTTPException(404, "unknown run")
        return d

    def paper_dir(self, run_id: str, paper_id: str) -> Path:
        d = self.run_dir(run_id) / "papers" / check_id(paper_id, "paper")
        if not d.is_dir():
            raise HTTPException(404, "unknown paper")
        return d

    def manifest(self, run_id: str) -> RunManifest:
        return RunManifest.model_validate(load_json(self.run_dir(run_id) / "manifest.json"))

    def paper_manifest(self, run_id: str, paper_id: str) -> PaperManifest:
        for p in self.manifest(run_id).papers:
            if p.paper_id == paper_id:
                return p
        raise HTTPException(404, "unknown paper")

    def dossier(self, run_id: str, paper_id: str) -> Dossier:
        return Dossier.model_validate(load_json(self.paper_dir(run_id, paper_id) / "dossier.json"))

    def findings(self, run_id: str, paper_id: str) -> list[Finding]:
        return [Finding.model_validate(f) for f in load_json(self.paper_dir(run_id, paper_id) / "findings.json")]

    def claims(self, run_id: str, paper_id: str) -> list[Claim]:
        return [Claim.model_validate(c) for c in load_json(self.paper_dir(run_id, paper_id) / "claims.json")]

    def graph(self, run_id: str, paper_id: str) -> EvidenceGraph:
        return EvidenceGraph.model_validate(load_json(self.paper_dir(run_id, paper_id) / "evidence_graph.json"))

    def index(self, run_id: str, paper_id: str) -> SourceIndex:
        return SourceIndex.model_validate(load_json(self.paper_dir(run_id, paper_id) / "source_index.json"))

    def verdicts(self, run_id: str, paper_id: str) -> dict[str, ClaimVerdict]:
        return {v.claim_id: v for v in self.dossier(run_id, paper_id).claim_verdicts}

    def manifest_file(self, run_id: str, paper_id: str, rel: str) -> Path:
        """A file of the paper that is listed in its manifest, resolved inside the paper root; else 404."""
        pm = self.paper_manifest(run_id, paper_id)
        norm = rel.replace("\\", "/")
        if norm not in {f.path for f in pm.files}:
            raise HTTPException(404, "file is not in the paper's manifest")
        root = Path(pm.root).resolve()
        p = (root / norm).resolve()
        if not p.is_relative_to(root) or not p.is_file():
            raise HTTPException(404, "file is not available")
        return p
