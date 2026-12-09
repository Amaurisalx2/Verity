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

from sei.collection.summary import SECTIONS as COLLECTION_SECTIONS
from sei.config import Config, load_config
from sei.dossier.render import SECTION_NAMES, build_sections
from sei.models import Citation, Dossier, Finding, Locator, SourceIndex, count_words, parse_locator
from sei.verify.validator import validate_citation

DEFAULT_REPORT = Path(__file__).resolve().parent / "report.json"
SUMMARY_MAX_WORDS = 150
COLLECTION_SUMMARY_MAX_WORDS = 600
DATA_REUSE_TYPES = {"identical_data", "overlapping_data", "same_source_cited"}
DISCREPANCY_CLASSES = ("verified_discrepancy", "methodological_concern")
ALARM_SEVERITIES = ("medium", "high", "critical")
TARGETS = {
    "citation_validity": 1.0, "recall_deterministic": 0.90, "locator_accuracy": 0.95,
    "false_alarm_rate": 0.05, "unrunnable_code_discrepancies": 0, "discrepancies_on_concern_papers": 0, "calibration_high": 0.95,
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
    """Identical canonical locator, or one is a table and the other a cell (or table) of that same table, or
    both are code locators of the same file with intersecting line ranges."""
    if found.canonical == expected:
        return True
    exp = parse_locator(expected)
    if found.kind == "code" and exp.kind == "code":
        return (found.paper_id == exp.paper_id and found.file == exp.file
                and found.line_start <= exp.line_end and exp.line_start <= found.line_end)
    key = _table_key(found)
    return key is not None and key == _table_key(exp) and "table" in (found.kind, exp.kind)


def _overlaps_any(f: Finding, expected: list[str]) -> bool:
    return any(locators_overlap(c.locator, e) for c in f.citations for e in expected)


def _is_detection_candidate(f: Finding, gt: dict) -> bool:
    """Expected class and, when the injection names one, expected check (methodological concerns have none)."""
    return (f.class_ == gt["expected_class"] and f.status == "verified"
            and (not gt.get("expected_check_id") or gt["expected_check_id"] in f.check_ids))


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
        self.checks: list[dict] = []
        checks_path = self.dir / "checks.json"
        if checks_path.is_file():
            try:
                self.checks = [c for c in _load(checks_path) if isinstance(c, dict)]
            except Exception:  # noqa: BLE001 - an unreadable checks.json only means no sandbox evidence
                self.errors.append("checks.json unreadable")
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


def _sandbox_unavailable(p: _Paper) -> bool:
    """The run recorded that the code runner could not execute this paper's script (no Docker or image).

    The category is stored in `reported`, not always in the neutral reason text (see checks/code_runner.py).
    """
    for c in p.checks:
        if c.get("check_id") != "K-R01":
            continue
        if str((c.get("reported") or {}).get("category") or "") == "sandbox_unavailable":
            return True
        if "sandbox_unavailable" in str(c.get("reason") or ""):
            return True
    return False


def _sandbox(papers: list[_Paper], no_code: bool) -> dict:
    needing = [p for p in papers if p.gt.get("requires_docker")]
    return {"no_code": no_code, "papers_requiring_docker": len(needing),
            "unavailable": [p.pid for p in needing if _sandbox_unavailable(p)]}


_EXECUTION_CHECKS = {"K-R01", "K-R02"}  # checks that cannot run without the sandbox; K-C05 is static


def _recall(papers: list[_Paper], no_llm: bool, no_code: bool = False) -> tuple[dict, dict, list[dict]]:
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
        if gt.get("requires_docker") and (no_code or (
                _sandbox_unavailable(p) and gt.get("expected_check_id") in _EXECUTION_CHECKS)):
            skipped.append({"paper_id": p.pid, "injection_type": gt.get("injection_type"),
                            "reason": "code execution disabled or sandbox unavailable"})
            continue
        if not (gt.get("expected_class") and (gt.get("expected_check_id")
                                              or gt["expected_class"] == "methodological_concern")):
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


DETERMINISTIC_TYPES = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10}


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
    reported = [p.pid for p in cases if any(f.class_ == "not_run" and f.status == "verified"
                                            and "K-R01" in f.check_ids for f in p.findings)]
    return {"cases": len(cases), "discrepancies": len(bad) if cases else None, "papers": bad,
            "not_run_reported": len(reported) if cases else None, "not_run_papers": reported}


def _concern_papers(papers: list[_Paper]) -> dict:
    """Verified discrepancies on papers whose injection is a methodological concern (never a discrepancy)."""
    cases = [p for p in papers if p.gt.get("expected_class") == "methodological_concern"]
    bad = {p.pid: [f.finding_id for f in p.findings
                   if f.class_ == "verified_discrepancy" and f.status == "verified"] for p in cases}
    bad = {k: v for k, v in bad.items() if v}
    return {"cases": len(cases), "discrepancies": sum(len(v) for v in bad.values()) if cases else None,
            "papers": bad}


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
        ok = any(v.detail in ev["any_of"] for v in verdicts)
        total += 1
        correct += ok
        detail[p.pid] = {"verdicts": {v.claim_id: v.detail for v in verdicts}, "correct": ok}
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


# --- collection scenarios ----------------------------------------------------------------------

def _relation_paper_ids(rel: dict) -> set[str]:
    return set(rel.get("paper_ids") or [])


def _cited_paper_ids(rel: dict) -> set[str]:
    ids: set[str] = set()
    for c in rel.get("citations") or []:
        loc = c.get("locator") or {}
        pid = loc.get("paper_id") or str(loc.get("canonical", "")).split("/", 1)[0]
        if pid:
            ids.add(pid)
    return ids


def _violates(rel: dict, entry: dict) -> bool:
    if rel.get("type") not in entry["types"]:
        return False
    papers, listed = _relation_paper_ids(rel), set(entry["paper_ids"])
    return bool(papers & listed) if entry.get("match", "any") == "any" else bool(papers) and papers <= listed


def score_collection(run_dir: Path, scenario_dir: Path) -> dict:
    """Score `<run_dir>/collection/*` against `<scenario_dir>/ground_truth/collection.json` (one scenario)."""
    run_dir, scenario_dir = Path(run_dir), Path(scenario_dir)
    gt = _load(scenario_dir / "ground_truth" / "collection.json")
    out: dict = {"scenario": gt["scenario"], "requires_llm": bool(gt.get("requires_llm")), "skipped": None}
    manifest_path = run_dir / "manifest.json"
    options = (_load(manifest_path) if manifest_path.is_file() else {}).get("options") or {}
    if out["requires_llm"] and options.get("no_llm"):
        out["skipped"] = "requires the language model; the run used no_llm"
        return out
    errors: list[str] = []
    coll = run_dir / "collection"
    relations: list[dict] = []
    if (coll / "relations.json").is_file():
        try:
            relations = [r for r in _load(coll / "relations.json") if isinstance(r, dict)]
        except Exception as exc:  # noqa: BLE001 - a corrupt output is a scoring fact, not a crash
            errors.append(f"relations.json unreadable: {type(exc).__name__}")
    else:
        errors.append("relations.json missing")

    expected = gt.get("expected_relations") or []
    found, missed = 0, []
    for e in expected:
        hit = any(r.get("type") == e["type"] and _relation_paper_ids(r) == set(e["paper_ids"]) for r in relations)
        if hit:
            found += 1
        else:
            missed.append({"type": e["type"], "paper_ids": e["paper_ids"]})
    spurious = []
    for r in relations:
        is_expected = any(r.get("type") == e["type"] and _relation_paper_ids(r) == set(e["paper_ids"])
                          for e in expected)
        forbidden = any(_violates(r, f) for f in gt.get("forbidden") or [])
        if forbidden or (r.get("type") in DATA_REUSE_TYPES and not is_expected):
            spurious.append(r.get("relation_id") or f"{r.get('type')}:{sorted(_relation_paper_ids(r))}")
    covered = [r for r in relations if _relation_paper_ids(r) and _relation_paper_ids(r) <= _cited_paper_ids(r)]
    uncovered = [r.get("relation_id") for r in relations if r not in covered]

    summary_words, missing_sections = None, list(COLLECTION_SECTIONS)
    if (coll / "summary.md").is_file() and (coll / "summary.json").is_file():
        text = (coll / "summary.md").read_text(encoding="utf-8")
        summary_words = count_words(text)
        missing_sections = [n for n in COLLECTION_SECTIONS if n not in text]
    else:
        errors.append("summary.md or summary.json missing")
    out.update({
        "expected": len(expected), "found": found, "missed": missed,
        "recall": _ratio(found, len(expected)),
        "relations": len(relations), "spurious": len(spurious), "spurious_ids": spurious,
        "citation_covered": len(covered), "citation_uncovered": uncovered,
        "summary_words": summary_words, "missing_sections": missing_sections,
        "summary_ok": summary_words is not None and summary_words <= COLLECTION_SUMMARY_MAX_WORDS
        and not missing_sections,
        "errors": errors,
    })
    return out


def aggregate_collection(results: list[dict]) -> dict:
    """Combine `score_collection` results; skipped scenarios are listed and left out of every rate."""
    scored = [r for r in results if not r.get("skipped")]
    exp, fnd = sum(r["expected"] for r in scored), sum(r["found"] for r in scored)
    rels, cov = sum(r["relations"] for r in scored), sum(r["citation_covered"] for r in scored)
    return {
        "scenarios": {r["scenario"]: r for r in results},
        "skipped": [{"scenario": r["scenario"], "reason": r["skipped"]} for r in results if r.get("skipped")],
        "expected": exp, "found": fnd, "recall": _ratio(fnd, exp),
        "spurious": sum(r["spurious"] for r in scored) if scored else None,
        "relations": rels, "citation_covered": cov, "citation_coverage": _ratio(cov, rels),
        "summaries": len(scored), "summaries_ok": sum(1 for r in scored if r["summary_ok"]),
    }


def score_run(run_dir: Path, fixtures_dir: Path, cfg: Config | None = None) -> dict:
    run_dir, fixtures_dir = Path(run_dir), Path(fixtures_dir)
    cfg = cfg or load_config()
    manifest_path = run_dir / "manifest.json"
    manifest = _load(manifest_path) if manifest_path.is_file() else {}
    no_llm = bool((manifest.get("options") or {}).get("no_llm"))
    no_code = bool((manifest.get("options") or {}).get("no_code"))
    roots = {p["paper_id"]: p["root"] for p in manifest.get("papers", [])}

    papers: list[_Paper] = []
    missing: list[str] = []
    for gt_path in sorted((fixtures_dir / "ground_truth").glob("*.json")):
        gt = _load(gt_path)
        if not (run_dir / "papers" / gt["paper_id"]).is_dir():
            missing.append(gt["paper_id"])
            continue
        papers.append(_Paper(gt["paper_id"], run_dir, fixtures_dir, roots, gt))

    recall, locator, skipped = _recall(papers, no_llm, no_code)
    return {
        "run_dir": str(run_dir), "fixtures_dir": str(fixtures_dir),
        "mode": "no_llm" if no_llm else "llm",
        "papers_scored": len(papers), "papers_not_run": missing,
        "paper_errors": {p.pid: p.errors for p in papers if p.errors},
        "citation_validity": _citation_validity(papers, cfg),
        "recall": recall, "locator_accuracy": locator, "skipped": skipped,
        "false_alarm": _false_alarms(papers),
        "unrunnable_code": _unrunnable_safety(papers),
        "sandbox": _sandbox(papers, no_code),
        "concern_papers": _concern_papers(papers),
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
    cp = r["concern_papers"]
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
         f"{ur['cases']} cases, {ur['not_run_reported']}/{ur['cases']} reported as not_run"
         if ur["cases"] else "0 cases"),
        ("Discrepancies on concern papers", "n/a" if cp["discrepancies"] is None else str(cp["discrepancies"]),
         "0", "" if cp["discrepancies"] is None else ("ok" if cp["discrepancies"] == 0 else "ABOVE TARGET"),
         f"{cp['cases']} cases"),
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
    col = r.get("collection")
    if col:
        done = col["summaries"]
        rows += [
            ("Collection relation recall", _pct(col["recall"]), "reported", "", f"{col['found']}/{col['expected']}"),
            ("Spurious relations (target 0)", "n/a" if col["spurious"] is None else str(col["spurious"]), "0",
             "" if col["spurious"] is None else ("ok" if col["spurious"] == 0 else "ABOVE TARGET"),
             f"{col['relations']} relations"),
            ("Relation citation coverage (target 100%)", _pct(col["citation_coverage"]), "100%",
             _flag(col["citation_coverage"], 1.0), f"{col['citation_covered']}/{col['relations']}"),
            ("Collection summary within limit", f"{col['summaries_ok']}/{done}" if done else "n/a",
             f"<= {COLLECTION_SUMMARY_MAX_WORDS} words", "" if not done else
             ("ok" if col["summaries_ok"] == done else "BELOW TARGET"), ""),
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
    if col and col["skipped"]:
        lines += ["", "Skipped collection scenarios:"] + [f"  {x['scenario']}: {x['reason']}" for x in col["skipped"]]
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
