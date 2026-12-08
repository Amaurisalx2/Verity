"""Applying review flags to a paper's stored output (product spec 8.3). `review_flags.json` is the source of truth; the
flags are written onto findings, verdicts and the dossier, and the readable dossier files are rendered again. Flagging
never changes a verdict: it marks what must be looked at again."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from sei.dossier.export import write_exports
from sei.dossier.render import render_html, render_markdown
from sei.models import Claim, ClaimVerdict, Dossier, EvidenceGraph, Finding, ReviewFlag
from sei.verify.impact import impact_of


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_flags(paper_dir: Path) -> list[ReviewFlag]:
    try:
        return [ReviewFlag.model_validate(x) for x in _load(paper_dir / "review_flags.json")]
    except (OSError, ValueError):
        return []


def apply_flags(paper_dir: Path) -> list[ReviewFlag]:
    """Recompute dependents of every stored flag against the current findings and rewrite the stored files."""
    flags = read_flags(paper_dir)
    findings = [Finding.model_validate(f) for f in _load(paper_dir / "findings.json")]
    claims = [Claim.model_validate(c) for c in _load(paper_dir / "claims.json")]
    dossier = Dossier.model_validate(_load(paper_dir / "dossier.json"))
    try:
        graph = EvidenceGraph.model_validate(_load(paper_dir / "evidence_graph.json"))
    except (OSError, ValueError):
        graph = None
    for f in findings:
        f.review_flag = None
    verdicts: dict[str, ClaimVerdict] = {v.claim_id: v for v in dossier.claim_verdicts}
    for v in verdicts.values():
        v.needs_review = False
    by_id = {f.finding_id: f for f in findings}
    for flag in flags:
        imp = impact_of(flag.source, findings, claims, graph)
        flag.findings, flag.claims = imp.findings, imp.claims
        for fid in imp.findings:
            by_id[fid].review_flag = (by_id[fid].review_flag + "; " if by_id[fid].review_flag else "") + flag.reason
        for cid in imp.claims:
            if cid in verdicts:
                verdicts[cid].needs_review = True
    dossier.review_flags = flags
    (paper_dir / "review_flags.json").write_text(json.dumps([f.model_dump() for f in flags], indent=2), encoding="utf-8")
    (paper_dir / "findings.json").write_text(json.dumps([f.model_dump(mode="json") for f in findings], indent=2, ensure_ascii=False), encoding="utf-8")
    (paper_dir / "dossier.json").write_text(dossier.model_dump_json(indent=2), encoding="utf-8")
    shown = [f for f in findings if f.status == "verified"]
    (paper_dir / "dossier.md").write_text(render_markdown(dossier, shown), encoding="utf-8")
    (paper_dir / "dossier.html").write_text(render_html(dossier, shown), encoding="utf-8")
    try:
        write_exports(dossier, shown, paper_dir)
    except Exception:  # noqa: BLE001 - the Word and PDF copies are extras
        pass
    return flags


def set_flag(paper_dir: Path, source: str, reason: str) -> ReviewFlag:
    flags = [f for f in read_flags(paper_dir) if f.source != source]
    flags.append(ReviewFlag(source=source, reason=reason.strip()[:300], marked_at=datetime.now(timezone.utc).isoformat(timespec="seconds")))
    (paper_dir / "review_flags.json").write_text(json.dumps([f.model_dump() for f in flags], indent=2), encoding="utf-8")
    return next(f for f in apply_flags(paper_dir) if f.source == source)


def clear_flag(paper_dir: Path, source: str) -> bool:
    flags = read_flags(paper_dir)
    kept = [f for f in flags if f.source != source]
    if len(kept) == len(flags):
        return False
    (paper_dir / "review_flags.json").write_text(json.dumps([f.model_dump() for f in kept], indent=2), encoding="utf-8")
    apply_flags(paper_dir)
    return True
