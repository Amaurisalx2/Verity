"""Live real-paper run and metrics for Phase 2 (plan F2).

Runs the pipeline on the PDFs named in `eval/real/manifest.json`, verifies their SHA256, then writes
`eval/real/report.json` with per-paper verdicts, citations, findings, tokens, time and the externally
sourced expected-finding triage. Expected findings are matched by keywords only: a human confirms every hit.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from sei.config import load_config
from sei.envfile import load_dotenv
from sei.pipeline.runner import run_pipeline


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _norm(text: str) -> str:
    return re.sub(r"\W+", " ", text.lower()).strip()


def _load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def validate_pdfs(manifest: dict, pdf_dir: Path) -> list[str]:
    problems: list[str] = []
    for p in manifest["papers"]:
        path = pdf_dir / f"{p['paper_id']}.pdf"
        if not path.is_file():
            problems.append(f"{p['paper_id']}: missing {path}")
            continue
        got = sha256(path)
        if got != p["sha256"]:
            problems.append(f"{p['paper_id']}: sha256 {got} != manifest {p['sha256']}")
    return problems


def _extraction_note(f: dict) -> bool:
    return "could not be extracted from the PDF as a figure" in (f.get("statement") or "")


def score(run_dir: Path, expected: dict, controls: list[str]) -> dict:
    run_manifest = _load_json(run_dir / "manifest.json", {})
    usage = _load_json(run_dir / "llm_usage.json", {})
    papers: dict = {}
    for pm in run_manifest.get("papers", []):
        pid = pm["paper_id"]
        paper_dir = run_dir / "papers" / pid
        dossier = _load_json(paper_dir / "dossier.json", {})
        findings = _load_json(paper_dir / "findings.json", [])
        claims = _load_json(paper_dir / "claims.json", [])
        verdicts = dossier.get("claim_verdicts", [])
        verified = [f for f in findings if f.get("status") == "verified"]
        citations = [c for f in verified for c in f.get("citations", [])]
        valid = [c for f in verified if (f.get("validation") or {}).get("citation_valid") for c in f.get("citations", [])]
        exp = expected.get("papers", {}).get(pid, [])
        hits = []
        for item in exp:
            words = [w for w in item.get("keywords", []) if w]
            hit = any(_norm(w) in _norm(f.get("statement", "")) for f in verified for w in words)
            hits.append({"id": item["id"], "keyword_hit": hit, "pending_human_confirmation": True})
        papers[pid] = {
            "claims": len(claims),
            "claim_verdicts": len(verdicts),
            "cannot_be_assessed": sum(1 for v in verdicts if v.get("verdict") == "Cannot be assessed"),
            "verdict_counts": {k: sum(1 for v in verdicts if v.get("verdict") == k) for k in
                              ("Supported", "Partially supported", "Contradicted", "Cannot be assessed")},
            "verified_findings": len(verified),
            "finding_classes": {k: sum(1 for f in verified if f.get("class_") == k) for k in
                               ("verified_discrepancy", "methodological_concern", "reproducibility_issue",
                                "data_integrity", "citation_issue")},
            "citations": len(citations),
            "valid_citations": len(valid),
            "citation_validity": round(len(valid) / len(citations), 4) if citations else None,
            "coverage": (round((dossier.get("coverage") or {}).get("claims_independently_verified", 0)
                                  / max(1, len(claims)), 4)),
            "recommendation": (dossier.get("recommendation") or {}).get("label"),
            "confidence": (dossier.get("recommendation") or {}).get("confidence"),
            "expected_findings": hits,
            "tokens": (usage.get("by_paper", {}).get(pid) or {}).get("tokens"),
            "seconds": (usage.get("by_paper", {}).get(pid) or {}).get("seconds"),
            "control": pid in controls,
        }
    total_citations = sum(p["citations"] for p in papers.values())
    total_valid = sum(p["valid_citations"] for p in papers.values())
    control_findings = [
        {"paper_id": pid, "finding_id": f.get("finding_id"), "statement": f.get("statement")}
        for pid, p in papers.items() if p["control"]
        for f in _load_json(run_dir / "papers" / pid / "findings.json", []) if f.get("status") == "verified"
        and not _extraction_note(f)
    ]
    control_extraction_notes = [
        {"paper_id": pid, "finding_id": f.get("finding_id"), "statement": f.get("statement")}
        for pid, p in papers.items() if p["control"]
        for f in _load_json(run_dir / "papers" / pid / "findings.json", []) if f.get("status") == "verified"
        and _extraction_note(f)
    ]
    return {
        "date": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mode": "live",
        "run_dir": str(run_dir),
        "run_id": run_manifest.get("run_id"),
        "options": run_manifest.get("options"),
        "totals": {
            "papers": len(papers),
            "claims": sum(p["claims"] for p in papers.values()),
            "verified_findings": sum(p["verified_findings"] for p in papers.values()),
            "citations": total_citations,
            "valid_citations": total_valid,
            "citation_validity": round(total_valid / total_citations, 4) if total_citations else None,
            "tokens": usage.get("tokens_used"),
            "cost_usd": usage.get("cost_usd"),
            "wall_seconds": usage.get("wall_seconds"),
        },
        "papers": papers,
        "control_paper_findings_pending_triage": control_findings,
        "control_extraction_notes": control_extraction_notes,
        "not_measured": [
            "expected-finding recall is a keyword triage, not a human-confirmed semantic match",
            "false-alarm rate is not established: findings on control papers need human triage",
            "locator precision beyond the validator's exact/normalised match is not measured",
            "confidence calibration is reported as counts, not a calibration curve",
            "injection types I03, I09, I11, I15 and Docker/model-dependent cases are not measured",
            "14 Docker tests were skipped because no daemon is available",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdfs", default="runs/real_pdfs")
    ap.add_argument("--out", default="runs/real_live")
    ap.add_argument("--manifest", default="eval/real/manifest.json")
    ap.add_argument("--labels", default="eval/real/labels")
    ap.add_argument("--expected", default="eval/real/expected_findings.json")
    ap.add_argument("--report", default="eval/real/report.json")
    ap.add_argument("--papers", default="")
    ap.add_argument("--controls", default="plos_one,frontiers_psych,mdpi_cancers")
    ap.add_argument("--paper-tokens", type=int, default=250000)
    ap.add_argument("--run-tokens", type=int, default=1500000)
    ap.add_argument("--wall-seconds", type=int, default=900)
    ap.add_argument("--no-code", action="store_true")
    ap.add_argument("--cheap", action="store_true")
    ap.add_argument("--skip-run", action="store_true")
    args = ap.parse_args(argv)

    load_dotenv(Path(".env"))
    manifest = _load_json(Path(args.manifest), {})
    problems = validate_pdfs(manifest, Path(args.pdfs))
    if problems:
        print("manifest validation failed:", *problems, sep="\n  ", file=sys.stderr)
        return 2
    ids = [p["paper_id"] for p in manifest["papers"]]
    selected = [x for x in args.papers.split(",") if x] or ids
    cfg = load_config()
    cfg.budgets.tokens_per_paper = args.paper_tokens
    cfg.budgets.tokens_per_run = args.run_tokens
    cfg.budgets.paper_wall_seconds = args.wall_seconds
    options = {"papers": selected, "no_code": args.no_code, "fetch": True, "cheap": args.cheap}
    if args.skip_run:
        run_dir = Path(args.out)
    else:
        run_dir = run_pipeline(Path(args.pdfs), Path(args.out), options, cfg)
    report = score(run_dir, _load_json(Path(args.expected), {}),
                   [x for x in args.controls.split(",") if x])
    Path(args.report).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report["totals"], indent=2))
    print("report:", args.report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
