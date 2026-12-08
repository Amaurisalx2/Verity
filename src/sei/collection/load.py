"""Reads what S7 needs from a finished run directory (plan 10: 'reads all claims, evidence graphs, findings,
data profiles and reference lists'). A paper whose files are missing or unreadable is skipped with a note."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from sei.models import Dossier, Finding, PaperManifest, SourceIndex


@dataclass
class PaperRecord:
    pid: str
    root: Path  # the paper folder that locators are relative to
    pm: PaperManifest
    index: SourceIndex
    dossier: Dossier
    findings: list[Finding]

    @property
    def verified(self) -> list[Finding]:
        return [f for f in self.findings if f.status == "verified"]


def load_records(run_dir: Path, papers: list[PaperManifest]) -> tuple[list[PaperRecord], list[str]]:
    records: list[PaperRecord] = []
    notes: list[str] = []
    for pm in papers:
        d = run_dir / "papers" / pm.paper_id
        try:
            index = SourceIndex.model_validate_json((d / "source_index.json").read_text(encoding="utf-8"))
            dossier = Dossier.model_validate_json((d / "dossier.json").read_text(encoding="utf-8"))
            findings = [Finding.model_validate(f) for f in json.loads((d / "findings.json").read_text(encoding="utf-8"))]
        except (OSError, ValueError) as exc:
            notes.append(f"Paper {pm.paper_id} was left out of the collection analysis: {type(exc).__name__}.")
            continue
        records.append(PaperRecord(pm.paper_id, Path(pm.root), pm, index, dossier, findings))
    return records, notes
