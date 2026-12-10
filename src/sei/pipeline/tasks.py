"""The task graph of one paper (product spec 6 and 7): which agent does which work, and what it needs first.

    Phase 1 Investigation:           ingest -> claims -> plan
    Phase 2 Evidence & Verification: stat, data, code, method, evidence (parallel) -> guardian
    Phase 3 Dossier Generation:      writers (the dossier itself is assembled by `process_paper`)

Each task runs one existing stage on a private scratch analysis; the guardian merges the scratch results in a fixed
order, so a parallel run produces the same files as the sequential run it replaced."""

from __future__ import annotations

import tempfile
import time
from pathlib import Path

from sei.checks.ingest_checks import ingest_not_run
from sei.agents.runtime import Reporter
from sei.config import Config
from sei.dossier.build import PaperAnalysis
from sei.ingest.index import build_index
from sei.llm.client import BudgetGuard, LLMClient
from sei.models import AgentTask, PaperManifest, ReviewIntent, ReviewPlan, SourceIndex
from sei.pipeline.events import EventSink
from sei.verify.check_findings import findings_from_checks
from sei.verify.refs import candidate_ref
from sei.verify.verification import _initial_severity
from sei.pipeline.lead import build_plan
from sei.pipeline.scheduler import PaperScheduler, TaskResult, TaskSpec
from sei.pipeline.stages import (
    run_check_stage, run_code_checks, run_data_stage, stage_claims, stage_evidence, stage_guardian,
    stage_methodology, stage_writers,
)

# Ingest warnings that a reader of the dossier should see (neutral wording is set where they are raised).
NOTE_CODES = {"pdf_parse_failed", "no_main_pdf", "unreadable_file", "table_extraction_failed", "hidden_text",
              "low_text_page", "page_cap", "figure_region_not_found", "table_without_caption",
              "rotated_text_excluded"}
_PARTIAL_INGEST = {"pdf_parse_failed", "no_main_pdf", "unreadable_file", "table_extraction_failed", "low_text_page",
                   "page_cap", "figure_region_not_found"}
MAX_NOTES = 10
_BAD = {"error", "budget_exceeded", "time_budget_exceeded"}


def _entry(analysis: PaperAnalysis, stage: str) -> dict:
    return next((e for e in analysis.stage_log if e.get("stage") == stage), {})


def _counts(entry: dict) -> dict:
    return {k: v for k, v in entry.items() if k in {"checks", "passed", "failed", "not_run", "not_applicable", "errors",
                                                    "targets", "claims", "candidates", "proposed", "kept", "verified"}}


def run_paper_tasks(pm: PaperManifest, cfg: Config, options: dict, llm: LLMClient | None, logs_dir: Path | None,
                    sink: EventSink, intent: ReviewIntent, paper_dir: Path | None) -> PaperAnalysis:
    started = time.monotonic()
    deadline = started + cfg.budgets.paper_wall_seconds
    if llm is not None:
        llm = BudgetGuard(llm, lambda: time.monotonic() > deadline)
    logs_dir = logs_dir or Path(tempfile.mkdtemp(prefix="sei-logs-"))
    root = Path(pm.root)
    report = Reporter(sink, pm.paper_id)
    st: dict = {"scratch": {}, "claims": [], "candidates": [], "edges": [], "concerns": [], "plan": None}

    def scratch(key: str) -> PaperAnalysis:
        s = PaperAnalysis(index=st["index"], deadline=deadline)
        st["scratch"][key] = s
        return s

    def planned(key: str):
        plan: ReviewPlan = st["plan"]
        return next((p for p in plan.tasks if p.key == key), None)

    def gate(key: str) -> TaskResult | None:
        """The Lead Investigator's decision for this task, when it is anything other than 'run'."""
        p = planned(key)
        if p is not None and p.action != "run":
            return TaskResult("not_applicable" if p.action in ("skip", "not_applicable") else "blocked", reason=p.reason)
        return None

    announced: set[str] = set()

    def detect(ref: str, agent: str, *, class_: str, title: str, statement: str, severity: str, claim_ids: list[str],
               locators: list[str]) -> None:
        """Publish a finding the moment an agent has it. It stays 'needs verification' until the guardian decides."""
        if ref in announced:
            return
        announced.add(ref)
        sink.emit("finding.detected", paper_id=pm.paper_id, ref=ref, agent=agent, class_=class_, title=title,
                  statement=statement, severity=severity, claim_ids=claim_ids, locators=locators,
                  status="needs_verification")

    def detect_from_checks(s: PaperAnalysis, agent: str) -> None:
        for f in findings_from_checks(s.checks, st["claims"], st["index"], root, cfg):
            if f.class_ != "confirmation" and f.status != "dropped":
                detect(f.ref, agent, class_=f.class_, title=f.title, statement=f.statement, severity=f.severity,
                       claim_ids=f.claim_ids, locators=[c.locator.canonical for c in f.citations])

    def gate_claims() -> TaskResult | None:
        if llm is None:
            return TaskResult("blocked", reason="no language model is available (--no-llm)")
        return None

    def gate_for(key: str, needs_claims: bool = False):
        def check() -> TaskResult | None:
            if (g := gate(key)) is not None:
                return g
            if needs_claims and not st["claims"]:
                return TaskResult("blocked", reason="no claims were extracted to assess")
            return None
        return check

    # -- phase 1 -------------------------------------------------------------------------------------------------

    def t_ingest(task: AgentTask) -> TaskResult:
        nonlocal root
        isolated = bool(options.get("isolated_ingest", True))
        notice = None if isolated else (
            "PDF parsing ran in-process (isolated_ingest=False): a malformed PDF can exhaust memory or crash the run.")
        sink.emit("document.parsing.started", paper_id=pm.paper_id, files=len(pm.files))
        index = build_index(pm, cfg, isolated=isolated)
        fetch_notes: list[str] = []
        if options.get("fetch") and not options.get("no_fetch"):
            from sei.ingest.fetch import adopt_fetched, fetch_resources

            work = (paper_dir or Path(tempfile.mkdtemp(prefix="sei-fetch-")))
            has = lambda cls: any(f.cls == cls and f.status == "ok" for f in pm.files)  # noqa: E731
            try:
                rep = fetch_resources(index.identifiers, work / "fetched", cfg, want_data=not has("data"), want_code=not has("code"))
                fetch_notes = rep.notes
                if rep.files:
                    adopt_fetched(pm, work / "fetched", work / "material", cfg)
                    root = Path(pm.root)
                    index = build_index(pm, cfg, isolated=isolated)
            except Exception as exc:  # noqa: BLE001 - a failed download must not stop the review
                fetch_notes = [f"Fetching the data and code the paper cites failed: {type(exc).__name__}: {exc}"]
        st["index"] = index
        notes = ([notice] if notice else []) + fetch_notes + [f"Ingest: {w.message}" for w in index.ingest_warnings
                                                              if w.code in NOTE_CODES]
        if len(notes) > MAX_NOTES:
            notes = notes[:MAX_NOTES] + [f"Ingest: {len(notes) - MAX_NOTES} more ingest notes are in source_index.json"]
        analysis = PaperAnalysis(index=index, notes=notes, deadline=deadline)
        st["analysis"] = analysis
        partial = sorted({w.code for w in index.ingest_warnings if w.code in _PARTIAL_INGEST})
        outputs = {"units": len(index.units), "pages": sum(index.page_counts.values()),
                   "warnings": len(index.ingest_warnings), "files": len(pm.files)}
        sink.emit("document.parsed", paper_id=pm.paper_id, **outputs, quality=("partial" if partial else "full"),
                  limitations=partial, isolation=("in-process" if notice else "isolated"), notice=notice)
        return TaskResult("partial" if partial else "completed", outputs=outputs,
                          limitations=[n for n in notes if "Ingest:" in n][:3])

    def t_claims(task: AgentTask) -> TaskResult:
        s = scratch("claims")
        cr = stage_claims(st["index"], pm.paper_id, cfg, llm, s, report)
        entry = _entry(s, "S2")
        if cr is None:
            bad = entry.get("status") in _BAD
            return TaskResult("failed" if bad else "partial", limitations=list(s.notes),
                              reason=("claim extraction did not complete" if bad else "no claim could be extracted"))
        st["cr"], st["claims"] = cr, cr.claims
        for c in cr.claims:
            sink.emit("claim.extracted", paper_id=pm.paper_id, claim_id=c.claim_id, text=c.text, kind=c.kind,
                      quantitative=c.quantitative)
        return TaskResult(outputs={"claims": len(cr.claims), "dropped": len(cr.dropped)}, checks_run=["claim extraction"])

    def t_plan(task: AgentTask) -> TaskResult:
        plan = build_plan(pm, st.get("index"), intent, len(st["claims"]), options, llm is not None)
        st["plan"] = plan
        if paper_dir is not None:
            paper_dir.mkdir(parents=True, exist_ok=True)
            (paper_dir / "plan.json").write_text(plan.model_dump_json(indent=2), encoding="utf-8")
        sink.emit("investigation.plan.created", paper_id=pm.paper_id, claims=plan.claims_found,
                  depth=intent.depth, focus=intent.focus,
                  tasks=[{"key": p.key, "agent": p.agent, "action": p.action, "reason": p.reason} for p in plan.tasks])
        return TaskResult(outputs={"tasks": len(plan.tasks), "run": sum(p.action == "run" for p in plan.tasks),
                                   "not_run": sum(p.action != "run" for p in plan.tasks)})

    # -- phase 2 -------------------------------------------------------------------------------------------------

    def check_result(key: str, stage: str, s: PaperAnalysis, label: str) -> TaskResult:
        e = _entry(s, stage)
        if not e:
            return TaskResult("not_applicable", reason="nothing to check")
        failed = e.get("status") == "error"
        partial = bool(e.get("status_detail")) or bool(s.notes) and not failed
        sink.emit("verification.completed", paper_id=pm.paper_id, agent=task_agent[key], check=label,
                  **_counts(e))
        return TaskResult("failed" if failed else ("partial" if partial else "completed"), outputs=_counts(e),
                          checks_run=[label], limitations=list(s.notes), errors=([e["error"]] if failed else []),
                          reason=("the checks raised an error" if failed else None))

    task_agent = {"stat": "statistical", "data": "data", "code": "reproducibility"}

    def t_stat(task: AgentTask) -> TaskResult:
        s = scratch("stat")
        sink.emit("verification.started", paper_id=pm.paper_id, agent="statistical", check="statistical and arithmetic checks")
        run_check_stage(st["index"], cfg, s)
        detect_from_checks(s, "statistical")
        return check_result("stat", "S4a", s, "statistical and arithmetic checks")

    def t_data(task: AgentTask) -> TaskResult:
        s = scratch("data")
        sink.emit("verification.started", paper_id=pm.paper_id, agent="data", check="data integrity and recomputation")
        run_data_stage(st["index"], root, cfg, llm, s)
        detect_from_checks(s, "data")
        return check_result("data", "S4b", s, "data integrity and recomputation")

    def t_code(task: AgentTask) -> TaskResult:
        s = scratch("code")
        sink.emit("verification.started", paper_id=pm.paper_id, agent="reproducibility", check="code review and execution")
        run_code_checks(pm, st["index"], cfg, llm, logs_dir, options, s)
        detect_from_checks(s, "reproducibility")
        return check_result("code", "S4c", s, "code review and execution")

    def t_method(task: AgentTask) -> TaskResult:
        s = scratch("method")
        st["concerns"] = stage_methodology(st["index"], st["claims"], pm.paper_id, root, cfg, llm, s, report)
        for f in st["concerns"]:
            detect(f.ref, "methodology", class_=f.class_, title=f.title, statement=f.statement, severity=f.severity,
                   claim_ids=f.claim_ids, locators=[c.locator.canonical for c in f.citations])
        e = _entry(s, "S4d")
        bad = e.get("status") in _BAD
        return TaskResult("failed" if bad else "completed", outputs=_counts(e), checks_run=["methodology audit"],
                          limitations=list(s.notes), reason=("the audit did not complete" if bad else None))

    def t_evidence(task: AgentTask) -> TaskResult:
        s = scratch("evidence")

        def mapped(claim, er):
            sink.emit("evidence.mapped", paper_id=pm.paper_id, claim_id=claim.claim_id, edges=len(er.edges))
            for cand in er.candidates:
                if cand.relation != "supported_by":
                    detect(candidate_ref(pm.paper_id, cand.claim_id, cand.relation, cand.unit.locator.canonical, cand.title),
                           "research", class_="verified_discrepancy" if cand.relation == "contradicted_by" else "confirmation",
                           title=cand.title or "Evidence relates to the claim", statement=cand.statement, severity=_initial_severity(cand.relation, claim),
                           claim_ids=[cand.claim_id], locators=[cand.unit.locator.canonical])

        def known_checks():
            return [c for k in ("stat", "data") if k in st["scratch"] for c in st["scratch"][k].checks]

        st["candidates"], st["edges"] = stage_evidence(st["index"], st["claims"], cfg, llm, s, on_claim=mapped,
                                                       checks=known_checks, report=report)
        return TaskResult("partial" if s.notes else "completed", outputs=_counts(_entry(s, "S3")),
                          checks_run=["claim to evidence mapping"], limitations=list(s.notes))

    def t_guardian(task: AgentTask) -> TaskResult:
        analysis: PaperAnalysis = st["analysis"]
        sc = st["scratch"]
        order = [k for k in ("stat", "data", "code", "claims", "method", "evidence") if k in sc]
        analysis.checks = ((sc["stat"].checks if "stat" in sc else []) + ingest_not_run(st["index"])
                           + (sc["data"].checks if "data" in sc else []) + (sc["code"].checks if "code" in sc else []))
        for k in order[:3]:
            analysis.notes += sc[k].notes
        if llm is None:
            analysis.notes.append("Language-model stages were skipped (--no-llm): no claims were extracted or assessed.")
        for k in order[3:]:
            analysis.notes += sc[k].notes
        for k in order:
            analysis.stage_log += sc[k].stage_log
            analysis.replans += sc[k].replans
            analysis.agent_traces.update(sc[k].agent_traces)
        analysis.plan = st["plan"]
        analysis.claims = list(st["claims"])
        analysis.edges = list(st["edges"])
        if (g := planned("guardian")) is not None and g.action != "run":
            return TaskResult("blocked", reason=g.reason)
        sink.emit("verification.started", paper_id=pm.paper_id, agent="evidence_guardian",
                  check="citation validation, challenge and merge of findings")
        stage_guardian(st["index"], pm.paper_id, root, cfg, llm, logs_dir, analysis, st["claims"],
                       st["candidates"], st["concerns"], report)
        settle_findings(analysis.findings)
        verified = sum(f.status == "verified" for f in analysis.findings)
        out = {"findings": len(analysis.findings), "verified": verified,
               "dropped": sum(f.status == "dropped" for f in analysis.findings)}
        sink.emit("verification.completed", paper_id=pm.paper_id, agent="evidence_guardian",
                  check="citation validation, challenge and merge of findings", **out)
        return TaskResult(outputs=out, checks_run=["citation validation", "parser agreement", "skeptic pass"])

    def settle_findings(findings) -> None:
        """One terminal event per finding, and per announced finding that did not survive into the review."""
        final: set[str] = set()
        for f in findings:
            n = 1
            base = f.ref
            while f.ref in final:  # two findings can be identical in what the ref hashes (for example dropped concerns)
                n += 1
                f.ref = f"{base}-{n}"
            final.add(f.ref)
            if f.ref not in announced:  # first seen here (for example a confirmation): announce it before settling it
                detect(f.ref, f.contributors[0] if f.contributors else "research", class_=f.class_, title=f.title,
                       statement=f.statement, severity=f.severity, claim_ids=f.claim_ids,
                       locators=[c.locator.canonical for c in f.citations])
            g = f.guardian
            kind = ("finding.rejected" if g.disposition == "rejected" else
                    "finding.verified" if g.disposition == "accepted" else "finding.revised")
            sink.emit(kind, paper_id=pm.paper_id, ref=f.ref, finding_id=f.finding_id, class_=f.class_, title=f.title,
                      severity=f.severity, confidence=f.confidence, status=f.status, claim_ids=f.claim_ids,
                      disposition=g.disposition, reasons=g.reasons, checks=g.checks, contributors=f.contributors,
                      locators=[c.locator.canonical for c in f.citations])
        for ref in sorted(announced - final):
            sink.emit("finding.rejected", paper_id=pm.paper_id, ref=ref, finding_id=None, disposition="rejected",
                      reasons=["it was not carried into the review after validation and merging"], checks=[],
                      contributors=["evidence_guardian"])

    def t_writers(task: AgentTask) -> TaskResult:
        analysis = st["analysis"]
        before = len(analysis.notes)
        stage_writers(st["index"], pm.paper_id, cfg, llm, analysis, st["claims"])
        return TaskResult("partial" if len(analysis.notes) > before else "completed",
                          outputs={"questions": len(analysis.author_questions), "summary_words": len((analysis.summary_text or "").split())},
                          checks_run=["author questions", "summary"])

    specs = [
        TaskSpec("ingest", "research", "S1", "investigation", "Parse and index the paper and its files", t_ingest),
        TaskSpec("claims", "research", "S2", "investigation", "Extract the central claims", t_claims, requires=("ingest",), gate=gate_claims),
        TaskSpec("plan", "lead_investigator", "S0", "investigation", "Plan the review", t_plan, after=("claims",)),
        TaskSpec("stat", "statistical", "S4a", "verification", "Check statistics and arithmetic", t_stat, requires=("ingest",), after=("plan",), gate=gate_for("stat")),
        TaskSpec("data", "data", "S4b", "verification", "Inspect data and recompute reported values", t_data, requires=("ingest",), after=("plan",), gate=gate_for("data")),
        TaskSpec("code", "reproducibility", "S4c", "verification", "Review and run the supplied code", t_code, requires=("ingest",), after=("plan",), gate=gate_for("code")),
        TaskSpec("method", "methodology", "S4d", "verification", "Audit methodology", t_method, requires=("ingest", "claims"), after=("plan",), gate=gate_for("method", True)),
        TaskSpec("evidence", "research", "S3", "verification", "Investigate each claim (one agent per claim)", t_evidence, requires=("ingest", "claims"),
                 after=("plan", "stat", "data"), gate=gate_for("evidence", True)),
        TaskSpec("guardian", "evidence_guardian", "S5", "verification", "Validate, challenge and merge findings", t_guardian,
                 requires=("ingest",), after=("stat", "data", "code", "method", "evidence")),
        TaskSpec("writers", "dossier_writer", "S6", "dossier", "Write the summary and author questions", t_writers, requires=("guardian",), gate=gate_for("writers")),
    ]
    tasks = PaperScheduler(pm.paper_id, sink, (paper_dir / "tasks.json") if paper_dir else None,
                              max_workers=int(options.get("task_workers", 4))).run(specs)
    ingest = tasks[f"{pm.paper_id}:ingest"]
    if ingest.status == "failed":
        raise RuntimeError(ingest.errors[0] if ingest.errors else "ingestion failed")
    analysis = st["analysis"]
    analysis.deadline = deadline
    return analysis
