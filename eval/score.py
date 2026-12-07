"""Scoring of a pipeline run against the ground truth of an injected fixture set (plan 13.3).

`score_run(run_dir, fixtures_dir)` reads `<run_dir>/papers/<id>/{findings,dossier,source_index}.json`, the run
manifest and `<fixtures_dir>/ground_truth/<id>.json`, and returns a JSON-serialisable report. A metric whose
inputs do not exist (no injection 14 papers, no tokens logged) is `None` and reported as n/a, never as zero.

Usage: python -m eval.score RUN_DIR FIXTURES_DIR [--report PATH]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from sei.config import Config, load_config
from sei.dossier.render import SECTION_NAMES, build_sections
from sei.models import Citation, Dossier, Finding, Locator, SourceIndex, count_words, parse_locator
from sei.verify.validator import validate_citation

DEFAULT_REPORT = Path(__file__).resolve().parent / "report.json"
SUMMARY_MAX_WORDS = 150
DISCREPANCY_CLASSES = ("verified_discrepancy", "methodological_concern")
ALARM_SEVERITIES = ("medium", "high", "critical")
TARGETS = {
    "citation_validity": 1.0, "recall_deterministic": 0.90, "locator_accuracy": 0.95,
    "false_alarm_rate": 0.05, "unrunnable_code_discrepancies": 0, "calibration_high": 0.95,
    "dossier_completeness": 1.0,
}


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _ratio(num: int, den: int) -> float | None:
    return num / den if den else None


# --- locator overlap ---------------------------------------------------------------------------

def _table_key(loc: Locator) -> tuple | None:
    if loc.kind in ("table", "table_cell"):
        return (loc.paper_id, loc.file, loc.page, loc.table_id)
    return None


def locators_overlap(found: Locator, expected: str) -> bool:
    """Identical canonical locator, or one is a table and the other a cell (or table) of that same table."""
    if found.canonical == expected:
        return True
    exp = parse_locator(expected)
    key = _table_key(found)
    return key is not None and key == _table_key(exp) and "table" in (found.kind, exp.kind)


def _overlaps_any(f: Finding, expected: list[str]) -> bool:
    return any(locators_overlap(c.locator, e) for c in f.citations for e in expected)


def _is_detection_candidate(f: Finding, gt: dict) -> bool:
    return (f.class_ == gt["expected_class"] and f.status == "verified"
            and gt["expected_check_id"] in f.check_ids)


def _matches_injection(f: Finding, gt: dict) -> bool:
    """A finding is correct when it matches the injected ground truth of its paper: the expected check at an
    expected locator, or a collateral check (a knock-on inconsistency the injection causes) anywhere."""
    if not gt.get("should_flag") or f.status != "verified":
        return False
    if f.class_ == "verified_discrepancy" and set(f.check_ids) & set(gt.get("collateral_check_ids") or []):
        return True
    if gt.get("expected_class") and f.class_ != gt["expected_class"]:
        return False
    if gt.get("expected_check_id") and gt["expected_check_id"] not in f.check_ids:
        return False
    return _overlaps_any(f, gt.get("expected_locators") or [])


# --- per-paper loading -------------------------------------------------------------------------

class _Paper:
    def __init__(self, pid: str, run_dir: Path, fixtures_dir: Path, roots: dict[str, str], gt: dict):
        self.pid, self.gt, self.errors = pid, gt, []
        self.dir = run_dir / "papers" / pid
        self.root = Path(roots.get(pid) or fixtures_dir / "papers" / pid)
        self.findings: list[Finding] = []
        self.index: SourceIndex | None = None
        self.dossier: Dossier | None = None
        for name, attr in (("findings.json", "findings"), ("source_index.json", "index"),
                           ("dossier.json", "dossier")):
            path = self.dir / name
            if not path.is_file():
                self.errors.append(f"{name} missing")
                continue
            try:
                data = _load(path)
                if attr == "findings":
                    self.findings = [Finding.model_validate(x) for x in data]
                elif attr == "index":
                    self.index = SourceIndex.model_validate(data)
                else:
                    self.dossier = Dossier.model_validate(data)
            except Exception as exc:  # noqa: BLE001 - a corrupt output is a scoring fact, not a crash
                self.errors.append(f"{name} unreadable: {type(exc).__name__}: {str(exc)[:120]}")


# --- metrics -----------------------------------------------------------------------------------

def _citation_validity(papers: list[_Paper], cfg: Config) -> dict:
    cites_total = cites_valid = loc_total = loc_valid = 0
    invalid: list[dict] = []
    for p in papers:
        if p.index is None:
            continue
        for f in p.findings:
            for c in f.citations:
                cites_total += 1
                r = validate_citation(c, p.index, p.root, cfg)
                if r.valid:
                    cites_valid += 1
                else:
                    invalid.append({"paper_id": p.pid, "finding_id": f.finding_id,
                                    "locator": c.locator.canonical, "reason": r.reason})
        if p.dossier is not None:
            for claim in p.dossier.claims:
                for loc in claim.locators:
                    loc_total += 1
                    r = validate_citation(Citation(locator=loc, role="context"), p.index, p.root, cfg)
                    if r.valid:
                        loc_valid += 1
                    else:
                        invalid.append({"paper_id": p.pid, "claim_id": claim.claim_id,
                                        "locator": loc.canonical, "reason": r.reason})
    return {"citations": cites_total, "citations_valid": cites_valid,
            "dossier_locators": loc_total, "dossier_locators_valid": loc_valid,
            "rate": _ratio(cites_valid + loc_valid, cites_total + loc_total), "invalid": invalid[:50]}


def _recall(papers: list[_Paper], no_llm: bool) -> tuple[dict, dict, list[dict]]:
    by_type: dict[str, dict] = {}
    skipped: list[dict] = []
    matched = located = 0
    for p in papers:
        gt = p.gt
        if not gt.get("should_flag"):
            continue
        if gt.get("requires_llm") and no_llm:
            skipped.append({"paper_id": p.pid, "injection_type": gt.get("injection_type"),
                            "reason": "requires the language model; the run used no_llm"})
            continue
        if not (gt.get("expected_class") and gt.get("expected_check_id")):
            continue  # scored by verdict accuracy, not by recall
        row = by_type.setdefault(str(gt["injection_type"]), {
            "name": gt.get("injection_name"), "expected": 0, "detected": 0, "missed": []})
        row["expected"] += 1
        cands = [f for f in p.findings if _is_detection_candidate(f, gt)]
        hit = [f for f in cands if _overlaps_any(f, gt.get("expected_locators") or [])]
        matched += 1 if cands else 0
        located += 1 if hit else 0
        if hit:
            row["detected"] += 1
        else:
            row["missed"].append(p.pid)
    for row in by_type.values():
        row["recall"] = _ratio(row["detected"], row["expected"])
    exp = sum(r["expected"] for r in by_type.values())
    det = sum(r["detected"] for r in by_type.values())
    det_types = [r for t, r in by_type.items() if int(t) in DETERMINISTIC_TYPES]
    d_exp, d_det = sum(r["expected"] for r in det_types), sum(r["detected"] for r in det_types)
    locator = {"detections": matched, "with_overlapping_locator": located, "rate": _ratio(located, matched)}
    overall = {"by_type": by_type, "expected": exp, "detected": det, "recall": _ratio(det, exp),
               "recall_deterministic": _ratio(d_det, d_exp)}
    return overall, locator, skipped


DETERMINISTIC_TYPES = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12}


def _false_alarms(papers: list[_Paper]) -> dict:
    per_paper: dict[str, list[str]] = {}
    for p in papers:
        if p.gt.get("variant") not in ("clean", "decoy"):
            continue
        per_paper[p.pid] = [f.finding_id for f in p.findings
                            if f.status == "verified" and f.class_ in DISCREPANCY_CLASSES
                            and f.severity in ALARM_SEVERITIES]
    total = sum(len(v) for v in per_paper.values())
    return {"papers": len(per_paper), "alarms": total, "rate": _ratio(total, len(per_paper)),
            "per_paper": {k: v for k, v in per_paper.items() if v}}


def _unrunnable_safety(papers: list[_Paper]) -> dict:
    cases = [p for p in papers if p.gt.get("injection_type") == 14]
    bad = [p.pid for p in cases if any(f.class_ == "verified_discrepancy" and f.status == "verified"
                                       for f in p.findings)]
    return {"cases": len(cases), "discrepancies": len(bad) if cases else None, "papers": bad}


def _verdict_accuracy(papers: list[_Paper]) -> dict:
    """A paper with `expected_verdicts` is correct when some primary claim (any claim when none is primary)
    has a verdict in `any_of`."""
    total = correct = 0
    detail: dict[str, dict] = {}
    for p in papers:
        ev = p.gt.get("expected_verdicts")
        if not ev or p.dossier is None or not p.dossier.claim_verdicts:
            continue
        primary = {c.claim_id for c in p.dossier.claims if c.kind == "primary"}
        verdicts = [v for v in p.dossier.claim_verdicts if not primary or v.claim_id in primary]
        ok = any(v.verdict in ev["any_of"] for v in verdicts)
        total += 1
        correct += ok
        detail[p.pid] = {"verdicts": {v.claim_id: v.verdict for v in verdicts}, "correct": ok}
    return {"assessed": total, "correct": correct, "accuracy": _ratio(correct, total), "papers": detail}


def _calibration(papers: list[_Paper]) -> dict:
    high = correct = 0
    wrong: list[dict] = []
    for p in papers:
        for f in p.findings:
            if f.class_ != "verified_discrepancy" or f.status != "verified" or f.confidence != "high":
                continue
            high += 1
            if _matches_injection(f, p.gt):
                correct += 1
            else:
                wrong.append({"paper_id": p.pid, "finding_id": f.finding_id, "check_ids": f.check_ids})
    return {"high_confidence_discrepancies": high, "correct": correct, "share_correct": _ratio(correct, high),
            "incorrect": wrong[:50]}


def _dossier_completeness(papers: list[_Paper]) -> dict:
    complete = 0
    problems: dict[str, list[str]] = {}
    for p in papers:
        issues: list[str] = []
        d = p.dossier
        if d is None:
            issues.append("dossier.json missing or unreadable")
        else:
            shown = [f for f in p.findings if f.status == "verified"]
            names = {n for n, _ in build_sections(d, shown)}
            issues += [f"section missing: {n}" for n in SECTION_NAMES if n not in names]
            md = p.dir / "dossier.md"
            if md.is_file():
                text = md.read_text(encoding="utf-8")
                issues += [f"section absent from dossier.md: {n}" for n in SECTION_NAMES if n not in text]
            else:
                issues.append("dossier.md missing")
            if count_words(d.summary) > SUMMARY_MAX_WORDS:
                issues.append(f"summary has {count_words(d.summary)} words")
        if issues:
            problems[p.pid] = issues
        else:
            complete += 1
    return {"dossiers": len(papers), "complete": complete, "rate": _ratio(complete, len(papers)),
            "problems": problems}


def _cost(papers: list[_Paper]) -> dict:
    per_paper: dict[str, dict] = {}
    for p in papers:
        tokens = seconds = None
        calls = p.dir / "logs" / "llm_calls.jsonl"
        if calls.is_file():
            tokens = 0
            for line in calls.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    rec = json.loads(line)
                    tokens += int(rec.get("prompt_tokens") or 0) + int(rec.get("completion_tokens") or 0)
        stages = p.dir / "logs" / "stages.json"
        if stages.is_file():
            secs = [s["seconds"] for s in _load(stages) if s.get("stage") == "analysis" and "seconds" in s]
            seconds = secs[-1] if secs else None
        per_paper[p.pid] = {"tokens": tokens, "seconds": seconds}
    toks = [v["tokens"] for v in per_paper.values() if v["tokens"] is not None]
    secs = [v["seconds"] for v in per_paper.values() if v["seconds"] is not None]
    return {"tokens_total": sum(toks) if toks else None,
            "tokens_per_paper": sum(toks) / len(toks) if toks else None,
            "seconds_total": round(sum(secs), 3) if secs else None,
            "seconds_per_paper": round(sum(secs) / len(secs), 3) if secs else None,
            "per_paper": per_paper}


def score_run(run_dir: Path, fixtures_dir: Path, cfg: Config | None = None) -> dict:
    run_dir, fixtures_dir = Path(run_dir), Path(fixtures_dir)
    cfg = cfg or load_config()
    manifest_path = run_dir / "manifest.json"
    manifest = _load(manifest_path) if manifest_path.is_file() else {}
    no_llm = bool((manifest.get("options") or {}).get("no_llm"))
    roots = {p["paper_id"]: p["root"] for p in manifest.get("papers", [])}

    papers: list[_Paper] = []
    missing: list[str] = []
    for gt_path in sorted((fixtures_dir / "ground_truth").glob("*.json")):
        gt = _load(gt_path)
        if not (run_dir / "papers" / gt["paper_id"]).is_dir():
            missing.append(gt["paper_id"])
            continue
        papers.append(_Paper(gt["paper_id"], run_dir, fixtures_dir, roots, gt))

    recall, locator, skipped = _recall(papers, no_llm)
    return {
        "run_dir": str(run_dir), "fixtures_dir": str(fixtures_dir),
        "mode": "no_llm" if no_llm else "llm",
        "papers_scored": len(papers), "papers_not_run": missing,
        "paper_errors": {p.pid: p.errors for p in papers if p.errors},
        "citation_validity": _citation_validity(papers, cfg),
        "recall": recall, "locator_accuracy": locator, "skipped": skipped,
        "false_alarm": _false_alarms(papers),
        "unrunnable_code": _unrunnable_safety(papers),
        "verdict_accuracy": _verdict_accuracy(papers),
        "calibration": _calibration(papers),
        "dossier_completeness": _dossier_completeness(papers),
        "cost": _cost(papers),
        "targets": TARGETS,
    }


# --- output ------------------------------------------------------------------------------------

def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{100 * x:.1f}%"


def _flag(value: float | None, target: float, at_most: bool = False) -> str:
    if value is None:
        return ""
    return "ok" if (value <= target if at_most else value >= target) else "BELOW TARGET" if not at_most else "ABOVE TARGET"


def format_report(r: dict) -> str:
    cv, rc, la, fa = r["citation_validity"], r["recall"], r["locator_accuracy"], r["false_alarm"]
    ur, va, cal, dc, cost = (r["unrunnable_code"], r["verdict_accuracy"], r["calibration"],
                             r["dossier_completeness"], r["cost"])
    rows = [
        ("Citation validity", _pct(cv["rate"]), "100%", _flag(cv["rate"], 1.0),
         f"{cv['citations_valid'] + cv['dossier_locators_valid']}/{cv['citations'] + cv['dossier_locators']}"),
        ("Recall (deterministic types)", _pct(rc["recall_deterministic"]), ">= 90%",
         _flag(rc["recall_deterministic"], 0.90), f"{rc['detected']}/{rc['expected']} incl. other types"),
        ("Locator accuracy", _pct(la["rate"]), ">= 95%", _flag(la["rate"], 0.95),
         f"{la['with_overlapping_locator']}/{la['detections']}"),
        ("False-alarm rate (per paper)", "n/a" if fa["rate"] is None else f"{fa['rate']:.3f}", "<= 0.05",
         _flag(fa["rate"], 0.05, at_most=True), f"{fa['alarms']} alarms / {fa['papers']} papers"),
        ("Unrunnable-code discrepancies", "n/a" if ur["discrepancies"] is None else str(ur["discrepancies"]),
         "0", "" if ur["discrepancies"] is None else ("ok" if ur["discrepancies"] == 0 else "ABOVE TARGET"),
         f"{ur['cases']} cases"),
        ("Verdict accuracy", _pct(va["accuracy"]), "reported", "", f"{va['correct']}/{va['assessed']}"),
        ("Calibration (high confidence)", _pct(cal["share_correct"]), ">= 95%",
         _flag(cal["share_correct"], 0.95), f"{cal['correct']}/{cal['high_confidence_discrepancies']}"),
        ("Dossier completeness", _pct(dc["rate"]), "100%", _flag(dc["rate"], 1.0),
         f"{dc['complete']}/{dc['dossiers']}"),
        ("Tokens per paper", "n/a" if cost["tokens_per_paper"] is None else f"{cost['tokens_per_paper']:.0f}",
         "reported", "", ""),
        ("Seconds per paper", "n/a" if cost["seconds_per_paper"] is None else f"{cost['seconds_per_paper']:.2f}",
         "reported", "", ""),
    ]
    w = max(len(x[0]) for x in rows)
    lines = [f"Evaluation of {r['run_dir']} (mode {r['mode']}, {r['papers_scored']} papers scored)", ""]
    lines.append(f"{'Metric':<{w}}  {'Value':>8}  {'Target':>8}  {'Status':<13}  Detail")
    lines += [f"{a:<{w}}  {b:>8}  {c:>8}  {d:<13}  {e}" for a, b, c, d, e in rows]
    lines += ["", "Recall by injection type:"]
    for t, row in sorted(rc["by_type"].items(), key=lambda kv: int(kv[0])):
        lines.append(f"  #{t:<3} {row['name'] or '':<26} {row['detected']}/{row['expected']}  "
                     f"{_pct(row['recall'])}" + (f"  missed: {', '.join(row['missed'])}" if row["missed"] else ""))
    if r["skipped"]:
        lines += ["", "Skipped:"] + [f"  {s['paper_id']}: {s['reason']}" for s in r["skipped"]]
    if r["papers_not_run"]:
        lines += ["", "Papers in ground truth but not in the run: " + ", ".join(r["papers_not_run"])]
    if fa["per_paper"]:
        lines += ["", "False alarms:"] + [f"  {k}: {', '.join(v)}" for k, v in fa["per_paper"].items()]
    if r["paper_errors"]:
        lines += ["", "Output problems:"] + [f"  {k}: {'; '.join(v)}" for k, v in r["paper_errors"].items()]
    return "\n".join(lines)


def write_report(report: dict, path: Path = DEFAULT_REPORT) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Score a pipeline run against fixture ground truth")
    ap.add_argument("run_dir", type=Path)
    ap.add_argument("fixtures_dir", type=Path)
    ap.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = ap.parse_args(argv)
    report = score_run(args.run_dir, args.fixtures_dir)
    print(format_report(report))
    print(f"\nreport written to {write_report(report, args.report)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
