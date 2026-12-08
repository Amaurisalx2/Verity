"""Ask the Auditor (product spec 10.3). Retrieval over a run's stored review, an answer written only from what was
retrieved, and a check that the answer cites nothing the review does not contain. With no model, or when the model's
answer fails the check, the answer is assembled from the records themselves: always grounded, never invented."""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel

from sei.llm.client import LLMClient, LLMError
from sei.llm.prompts import ask as prompt
from sei.llm.schemas import AskOutput
from sei.models import AgentTask, CheckResult, Claim, Dossier, Finding

MAX_RECORDS = 8
MAX_CHARS = 12_000
MAX_ANSWER_WORDS = 200
_WORD = re.compile(r"[a-z0-9]+")
_STOP = set("the a an of to in is are was were be been did do does you your it this that and or for on with what why how which "
            "about any all show me tell i we they there their has have had not no as at by from if so than then".split())
_REF = re.compile(r"\b[A-Za-z0-9_.\-]+:(?:[FUD]-\d{3}|C\d{2}|[a-z_]+(?::[A-Za-z0-9\-]+)?)\b")
_LOCATOR = re.compile(r"[A-Za-z0-9_.\-]+/[^\s#()\[\],;<>&]+#[^\s,;()\[\]<>&]+")


class Record(BaseModel):
    id: str  # "<paper_id>:F-001", "<paper_id>:C02", "<paper_id>:data_code", "collection"
    kind: str
    paper_id: str | None = None
    text: str
    locators: list[str] = []
    claim_ids: list[str] = []  # for findings: the claims they affect


class AskAnswer(BaseModel):
    question: str
    answer: str
    can_answer: bool
    mode: str  # "model": written by the model from the records; "records": assembled from the records
    record_ids: list[str] = []
    finding_ids: list[str] = []
    claim_ids: list[str] = []
    locators: list[str] = []
    missing: str | None = None
    note: str | None = None
    sources: list[Record] = []


@dataclass
class Review:
    records: list[Record] = field(default_factory=list)
    finding_ids: set[str] = field(default_factory=set)
    locators: set[str] = field(default_factory=set)


def _read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _paper_records(run_dir: Path, pid: str) -> tuple[list[Record], set[str], set[str]]:
    p = run_dir / "papers" / pid
    recs: list[Record] = []
    ids: set[str] = set()
    locs: set[str] = set()
    d_raw = _read(p / "dossier.json")
    dossier = Dossier.model_validate(d_raw) if d_raw else None
    claims = [Claim.model_validate(c) for c in (_read(p / "claims.json") or [])]
    findings = [Finding.model_validate(f) for f in (_read(p / "findings.json") or [])]
    checks = [CheckResult.model_validate(c) for c in (_read(p / "checks.json") or [])]
    tasks = [AgentTask.model_validate(t) for t in (_read(p / "tasks.json") or [])]
    verdicts = {v.claim_id: v for v in dossier.claim_verdicts} if dossier else {}

    for c in claims:
        v = verdicts.get(c.claim_id)
        text = f"Claim {c.claim_id} ({c.kind}): {c.text}"
        if v:
            text += f" Verdict: {v.verdict}{" (only partly supported)" if v.partial else ""}, confidence {v.confidence}. {v.rationale}"
        l = [x.canonical for x in c.locators]
        locs |= set(l)
        recs.append(Record(id=f"{pid}:{c.claim_id}", kind="claim", paper_id=pid, text=text, locators=l))
    for f in findings:
        l = [c.locator.canonical for c in f.citations]
        if f.status == "verified":
            locs |= set(l)
        ids.add(f"{pid}:{f.finding_id}")
        g = f.guardian
        text = (f"Finding {f.finding_id} [{f.class_.replace('_', ' ')}; severity {f.severity}; {f.status}; verified by "
                f"{f.verification_method.replace('_', ' ')}; confidence {f.confidence}] {f.title}. {f.statement}")
        if g:
            text += f" Evidence Guardian: {g.disposition}" + (f" ({'; '.join(g.reasons)})" if g.reasons else "") + "."
        if f.claim_ids:
            text += f" Affects: {', '.join(f.claim_ids)}."
        recs.append(Record(id=f"{pid}:{f.finding_id}", kind="finding", paper_id=pid, text=text, locators=l,
                           claim_ids=list(f.claim_ids)))
    for c in checks:
        if c.outcome in ("fail", "not_run") or c.check_id in ("K-R01", "K-R02"):
            recs.append(Record(id=f"{pid}:check:{c.check_id}", kind="check", paper_id=pid,
                               text=f"Check {c.check_id} ({c.check_type}): {c.outcome}. {c.reason}"))
    for t in tasks:
        extra = f" Reason: {t.reason}." if t.reason else ""
        extra += f" Limitations: {'; '.join(t.limitations[:3])}." if t.limitations else ""
        extra += f" Errors: {'; '.join(t.errors)}." if t.errors else ""
        recs.append(Record(id=f"{pid}:task:{t.key}", kind="task", paper_id=pid,
                           text=f"Task '{t.title}' by the {t.agent.replace('_', ' ')}: {t.status}.{extra}"))
    if dossier:
        dc = dossier.data_code_check
        recs.append(Record(id=f"{pid}:data_code", kind="data_code", paper_id=pid, text=(
            f"Data and code check. Dataset: {dc.data_status.replace('_', ' ')}. Code: {dc.code_status.replace('_', ' ')}. "
            f"Reproduction attempt: {dc.reproduction.replace('_', ' ')}. Not run: "
            + ("; ".join(f"{n.what}: {n.reason}" for n in dc.not_run) or "nothing")
            + ". Limitations: " + ("; ".join(dc.limitations) or "none recorded") + ".")))
        r = dossier.recommendation
        recs.append(Record(id=f"{pid}:recommendation", kind="recommendation", paper_id=pid,
                           text=f"Recommendation: {r.label} (confidence {r.confidence}). {r.reason or ''} Driving findings: "
                                f"{', '.join(r.drivers) or 'none'}."))
        cov = dossier.coverage
        recs.append(Record(id=f"{pid}:coverage", kind="coverage", paper_id=pid, text=(
            f"Verification coverage: {cov.claims_independently_verified} of {cov.claims_total} claims independently verified, "
            f"{cov.claims_text_only} on text evidence only, {cov.claims_not_assessable} not assessable.")))
        if dossier.author_questions:
            recs.append(Record(id=f"{pid}:questions", kind="questions", paper_id=pid, text="Questions for the authors: "
                               + " ".join(f"({q.finding_ids and ', '.join(q.finding_ids)}) {q.question}" for q in dossier.author_questions)))
        if dossier.assessment_notes:
            recs.append(Record(id=f"{pid}:notes", kind="notes", paper_id=pid,
                               text="Assessment notes: " + " ".join(dossier.assessment_notes)))
        if dossier.paper_info:
            pi = dossier.paper_info
            recs.append(Record(id=f"{pid}:scope", kind="scope", paper_id=pid, text=(
                f"Scope of the review: instruction '{pi.instruction or 'none'}', depth {pi.depth}. Steps not run: "
                + ("; ".join(f"{n.what}: {n.reason}" for n in pi.tasks_not_run) or "none") + ".")))
    return recs, ids, locs


def load_review(run_dir: Path, paper_id: str | None = None) -> Review:
    papers = [paper_id] if paper_id else sorted(x.name for x in (run_dir / "papers").iterdir()) if (run_dir / "papers").is_dir() else []
    rv = Review()
    for pid in papers:
        recs, ids, locs = _paper_records(run_dir, pid)
        rv.records += recs
        rv.finding_ids |= ids
        rv.locators |= locs
    coll = _read(run_dir / "collection" / "summary.json")
    if coll and not paper_id:
        parts = [f"{k.replace('_', ' ')}: {'; '.join(v)}" for k, v in coll.items()
                 if isinstance(v, list) and v and all(isinstance(x, str) for x in v)]
        if parts:
            rv.records.append(Record(id="collection", kind="collection", text="Collection summary. " + " ".join(parts)))
    return rv


# -- retrieval -------------------------------------------------------------------------------------------------


def _tokens(text: str) -> list[str]:
    return [w for w in _WORD.findall(text.lower()) if w not in _STOP and len(w) > 1]


def _stem(w: str) -> str:
    return w[:-1] if w.endswith("s") and len(w) > 3 else w


def _bm25(query: list[str], docs: list[list[str]], k1: float = 1.4, b: float = 0.75) -> list[float]:
    n = len(docs)
    avg = sum(map(len, docs)) / n if n else 1
    df = Counter(t for d in docs for t in set(d))
    scores = []
    for d in docs:
        tf = Counter(d)
        s = 0.0
        for t in query:
            if t in tf:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(d) / avg))
        scores.append(s)
    return scores


_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "main": 1, "primary": 1}


def _mandatory(question: str, records: list[Record]) -> list[Record]:
    """Records a question of a known shape needs whatever its wording: the review's own statuses and notes."""
    q = question.lower()
    out: list[Record] = []

    def kinds(*ks):
        out.extend(r for r in records if r.kind in ks)

    if re.search(r"\breproduc\w*|\bre-?run\b|\bexecut\w*|\brun\b|\bcode\b|\bscripts?\b", q):
        kinds("data_code")
        out.extend(r for r in records if r.kind == "task" and r.id.endswith(":task:code"))
        out.extend(r for r in records if r.kind == "check" and ":check:K-R" in r.id)
    if re.search(r"\buncertain\w*|\bunsure\b|\bconfiden\w*|\bnot sure\b|\bstill open\b|\bdoubt\w*", q):
        kinds("coverage", "notes")
        out.extend(r for r in records if r.kind == "finding" and ("downgraded" in r.text or "unverified" in r.text
                                                                   or "confidence low" in r.text))
    if re.search(r"\bauthors?\b|\bclarif\w*|\bquestions?\b", q):
        kinds("questions")
    if re.search(r"\brecommend\w*|\baccept\w*|\breject\w*|\brevision\b|\boverall\b|\bverdicts?\b", q):
        kinds("recommendation")
    if re.search(r"\bskip\w*|\bnot run\b|\bdid not\b|\bdidn't\b|\blimit\w*|\bmissing\b|\bunable\b|\bcould not\b|\bcouldn't\b|\bscope\b", q):
        kinds("scope", "notes")
        out.extend(r for r in records if r.kind == "task" and ("blocked" in r.text or "failed" in r.text or "not applicable" in r.text))
    for m in re.finditer(r"\b(?:([A-Za-z0-9_.\-]+):)?([FUD]-\d{3}|C\d{2})\b", question):
        out.extend(r for r in records if r.id.split(":")[-1] == m.group(2) and (not m.group(1) or r.paper_id == m.group(1)))
    for m in re.finditer(r"\b(first|second|third|fourth|fifth|sixth|main|primary)\s+(?:central\s+|main\s+)?claim\b|\bclaim\s+(\d+)\b", q):
        n = int(m.group(2)) if m.group(2) else _ORDINALS[m.group(1)]
        claims = [r for r in records if r.kind == "claim"]
        if 1 <= n <= len(claims):
            c = claims[n - 1]
            out.append(c)
            out.extend(r for r in records if r.kind == "finding" and r.paper_id == c.paper_id and c.id.split(":")[-1] in r.claim_ids)
    return out


def retrieve(question: str, records: list[Record], k: int = MAX_RECORDS) -> list[Record]:
    chosen: dict[str, Record] = {}
    for r in _mandatory(question, records):
        chosen.setdefault(r.id, r)
    query = [_stem(t) for t in _tokens(question)]
    if query and records:
        docs = [[_stem(t) for t in _tokens(r.text)] for r in records]
        ranked = sorted(zip(_bm25(query, docs), records), key=lambda x: -x[0])
        for score, r in ranked:
            if score <= 0 or len(chosen) >= k + len(_mandatory(question, records)):
                break
            chosen.setdefault(r.id, r)
    out, size = [], 0
    for r in chosen.values():
        if size + len(r.text) > MAX_CHARS and out:
            break
        out.append(r)
        size += len(r.text)
    return out


# -- answering -------------------------------------------------------------------------------------------------


def render_records(records: list[Record]) -> str:
    return "\n".join(f'<record id="{r.id}" kind="{r.kind}">\n{r.text.replace("</record>", "< /record>")}\n</record>' for r in records)


def _check_answer(out: AskOutput, given: list[Record], review: Review) -> str | None:
    """Why the model's answer cannot be used, or None when everything it cites exists in the review."""
    ids = {r.id for r in given}
    if not out.answer.strip():
        return "the answer was empty"
    if len(out.answer.split()) > MAX_ANSWER_WORDS:
        return "the answer was too long"
    if out.can_answer and not out.record_ids:
        return "the answer cited no record"
    for rid in out.record_ids:
        if rid not in ids:
            return f"the answer cited {rid}, which is not a record it was given"
    known = review.finding_ids | {r.id for r in review.records}
    for ref in _REF.findall(out.answer):
        if ref not in known:
            return f"the answer mentions {ref}, which is not in the review"
    bare = {i.split(":")[-1] for i in review.finding_ids}
    for ref in re.findall(r"\b[FUD]-\d{3}\b", out.answer):
        if ref not in bare:
            return f"the answer mentions {ref}, which is not a finding of the review"
    for loc in (m.rstrip(".") for m in _LOCATOR.findall(out.answer)):
        if loc not in review.locators:
            return f"the answer mentions the location {loc}, which no validated citation backs"
    return None


def _from_records(question: str, given: list[Record], missing_msg: str | None = None) -> AskAnswer:
    if not given:
        return AskAnswer(question=question, can_answer=False, mode="records", answer=(
            "The review does not contain anything that answers this."),
            missing=missing_msg or "A finding, claim or check that addresses the question; none of the stored records matches it.")
    lines = [f"- {r.text}" for r in given[:5]]
    return AskAnswer(question=question, can_answer=True, mode="records",
                     answer="The review records the following about this:\n" + "\n".join(lines),
                     record_ids=[r.id for r in given[:5]])


def _finish(a: AskAnswer, given: list[Record]) -> AskAnswer:
    used = {r.id: r for r in given}
    a.sources = [used[i] for i in a.record_ids if i in used]
    a.finding_ids = [r.id for r in a.sources if r.kind == "finding"]
    a.claim_ids = [r.id for r in a.sources if r.kind == "claim"]
    locs: list[str] = []
    for r in a.sources:
        locs += [l for l in r.locators if l not in locs]
    a.locators = locs
    return a


def ask(question: str, run_dir: Path, paper_id: str | None, llm: LLMClient | None) -> AskAnswer:
    question = question.strip()
    review = load_review(run_dir, paper_id)
    given = retrieve(question, review.records)
    if not review.records:
        return AskAnswer(question=question, can_answer=False, mode="records",
                         answer="This investigation has no stored review yet.", missing="A finished review of at least one paper.")
    if llm is None or not given:
        a = _from_records(question, given)
        a.note = None if given else "No stored record matches the question."
        return _finish(a, given)
    try:
        out = llm.complete(prompt.build(question, render_records(given)), AskOutput)
    except LLMError as exc:
        a = _from_records(question, given)
        a.note = f"The language model was unavailable ({type(exc).__name__}), so this answer is assembled from the stored records."
        return _finish(a, given)
    why = _check_answer(out, given, review)
    if why:
        a = _from_records(question, given)
        a.note = f"The model's answer was not used because {why}; this answer is assembled from the stored records."
        return _finish(a, given)
    return _finish(AskAnswer(question=question, answer=out.answer.strip(), can_answer=out.can_answer, mode="model",
                             record_ids=list(dict.fromkeys(out.record_ids)), missing=out.missing), given)
