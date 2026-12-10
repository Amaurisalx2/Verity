"""S6 prose writers (cheap tier): the summary and the questions for the authors. Prose fields only; every
sentence is tied to a validated unit or finding, and word limits are enforced by code (plan S6)."""

from __future__ import annotations

from dataclasses import dataclass, field

from sei.agents.context import paragraphs_in
from sei.config import Config
from sei.grounding import numbers_grounded
from sei.llm.client import LLMClient, LLMError
from sei.llm.prompts import question as question_prompt
from sei.llm.prompts import summary as summary_prompt
from sei.llm.schemas import QuestionOutput, SummaryOutput
from sei.models import AuthorQuestion, Claim, Finding, SourceIndex, count_words

_SEV = {"critical": 4, "high": 3, "medium": 2, "low": 1, "info": 0}
_ISSUE_CLASSES = {"verified_discrepancy", "methodological_concern", "missing_information"}


@dataclass
class SummaryResult:
    text: str
    locators: set[str] = field(default_factory=set)  # unit ids cited in the text
    notes: list[str] = field(default_factory=list)


def template_summary(claims: list[Claim], limit: int) -> SummaryResult:
    """Deterministic fallback when the summary model fails: one cited sentence per primary claim, within the limit."""
    if not claims:
        return SummaryResult(text="No claims could be extracted from the paper text.", notes=["summary_template: no claims"])
    chosen = [c for c in claims if c.kind == "primary"] or claims
    sentences: list[str] = []
    total = 0
    for c in chosen:
        text = c.text.strip().rstrip(".")
        loc = c.locators[0].canonical if c.locators else ""
        sentence = f"The paper claims that {text}. {loc}".strip()
        n = count_words(sentence)
        if total + n > limit:
            break
        sentences.append(sentence)
        total += n
    if not sentences:
        return SummaryResult(text="The paper's claims are listed below.", notes=["summary_template: word limit"])
    return SummaryResult(text=" ".join(sentences), locators={c.locators[0].canonical for c in chosen if c.locators},
                         notes=["summary_template: the model summary was unavailable"])


def write_summary(claims: list[Claim], index: SourceIndex, llm: LLMClient, cfg: Config, paper_id: str) -> SummaryResult:
    """At most `dossier.summary_max_words` words (locators excluded). Raises LLMError subclasses."""
    limit = cfg.dossier.summary_max_words
    units = paragraphs_in(index, {"abstract"})
    if not units:  # no abstract: fall back to the units the claims were taken from
        units = [u for c in claims for u in [index.get_unit(l.canonical) for l in c.locators] if u]
    allowed = {u.unit_id: u for u in units}
    sentences: list[tuple[str, str]] = []
    for attempt in range(3):  # first try, then up to two regenerations with a tighter limit
        out = llm.complete(summary_prompt.build(claims, units, limit, paper_id, tighter=attempt > 0), SummaryOutput)
        sentences = [(s.text.strip(), s.unit_id) for s in out.sentences if s.unit_id in allowed and s.text.strip()]
        if sum(count_words(t) for t, _ in sentences) <= limit:
            break
    notes: list[str] = []
    ungrounded = [s for s in sentences if not numbers_grounded(s[0], allowed[s[1]].text)]
    grounded = [s for s in sentences if s not in ungrounded]
    if ungrounded:
        notes.append(f"{len(ungrounded)} summary sentence(s) were dropped because they cited numbers absent from the "
                     f"cited unit.")
    total = 0
    kept: list[tuple[str, str]] = []
    for text, uid in grounded:
        n = count_words(text)
        if total + n > limit:
            break
        total += n
        kept.append((text, uid))
    if len(kept) < len(grounded):
        notes.append(f"The summary was shortened to fit the {limit}-word limit.")
    if not kept and grounded:  # the first sentence alone is too long: cut it at the word limit
        words = grounded[0][0].split()[:limit]
        kept = [(" ".join(words), grounded[0][1])]
    return SummaryResult(text=" ".join(f"{t} {u}" for t, u in kept), locators={u for _, u in kept}, notes=notes)


def write_questions(findings: list[Finding], llm: LLMClient, cfg: Config, paper_id: str) -> list[AuthorQuestion]:
    """One question per discrepancy, concern or missing-information finding, ranked by severity, at most
    `dossier.max_author_questions`. A model failure falls back to a neutral template."""
    issues = sorted((f for f in findings if f.status == "verified" and f.class_ in _ISSUE_CLASSES),
                    key=lambda f: (-_SEV[f.severity], f.finding_id))[:cfg.dossier.max_author_questions]
    questions: list[AuthorQuestion] = []
    for f in issues:
        cites = ", ".join(c.locator.canonical for c in f.citations)
        try:
            q = llm.complete(question_prompt.build(f.statement, cites, paper_id), QuestionOutput).question.strip()
        except LLMError:
            q = f"Could you clarify the following point? {f.statement}"
        source = f.statement + " " + " ".join(c.quote or "" for c in f.citations)
        if not numbers_grounded(q, source):
            q = f"Could you clarify the following point? {f.statement}"
        if not q.endswith("?"):
            q += "?"
        questions.append(AuthorQuestion(question=q, finding_ids=[f.finding_id]))
    return questions
