"""Lead Investigator (spec 7.1): interprets the request and plans which tasks run for each paper.

The plan only ever removes work for a stated reason: an input is missing, a model is unavailable, or the user
explicitly asked to leave something out. Emphasis ("focus") never switches a check off."""

from __future__ import annotations

import re

from sei.llm.client import LLMClient, LLMError
from sei.llm.prompts import instruction as prompt
from sei.llm.schemas import InstructionOutput
from sei.models import PaperManifest, PlannedTask, ReviewIntent, ReviewPlan, SourceIndex

_FOCUS = {
    "statistics": r"statistic|p-?value|confidence interval|significan|effect size",
    "methodology": r"methodolog|study design|sampling|\bbias|confound|\bcausal",
    "data": r"dataset|\bdata\b|csv|spreadsheet|inconsisten",
    "reproducibility": r"reproduc|\bcode\b|script|re-?run",
    "claims": r"\bclaims?\b|conclusion",
    "collection": r"compar|across (the )?papers|collection|together",
}
_SKIP_AREAS = {
    "reproducibility": r"code|reproduc\w*|running|scripts?",
    "data": r"data|dataset",
    "statistical": r"statistic\w*|stats",
    "methodology": r"methodolog\w*|study design",
}
_NEGATION = r"(?:skip|don'?t|do not|without|no need (?:to|for)|leave out|ignore)\s+(?:\w+\s+){0,3}?"


def keyword_intent(text: str) -> ReviewIntent:
    low = text.lower()
    depth = "thorough" if re.search(r"thorough|detailed|in[- ]depth|comprehensive", low) else (
        "quick" if re.search(r"\bquick|\bbrief|\bfast\b|skim", low) else "standard")
    skip = [a for a, pat in _SKIP_AREAS.items() if re.search(_NEGATION + r"(?:the\s+)?(?:" + pat + r")", low)]
    skipped_focus = {{"reproducibility": "reproducibility", "statistical": "statistics", "data": "data",
                      "methodology": "methodology"}[a] for a in skip}
    focus = [f for f, pat in _FOCUS.items() if re.search(pat, low) and f not in skipped_focus]
    return ReviewIntent(depth=depth, focus=focus, skip=skip, interpreted_by="keywords")  # type: ignore[arg-type]


def interpret_instruction(text: str | None, source: str, llm: LLMClient | None) -> ReviewIntent:
    """Structured intent from the user's request; a keyword reading when no model is available or it fails."""
    text = (text or "").strip()
    if not text:
        return ReviewIntent()
    base = keyword_intent(text)
    intent = base
    if llm is not None:
        try:
            out = llm.complete(prompt.build(text), InstructionOutput)
            intent = ReviewIntent(depth=out.depth, focus=list(out.focus), skip=list(out.skip),
                                  clarification=(out.clarification or None), interpreted_by="model")
        except LLMError:
            intent = base
    intent.instruction = text
    intent.source = "voice" if source == "voice" else "text"
    return intent


def build_plan(pm: PaperManifest, index: SourceIndex | None, intent: ReviewIntent, claims_found: int,
               options: dict, llm_available: bool) -> ReviewPlan:
    """Decide, per verification task, whether it runs and why not when it does not."""
    has_data = bool(index and any(p.error is None for p in index.data_profiles))
    has_code = any(f.cls == "code" for f in pm.files)
    tasks: list[PlannedTask] = []

    def add(key, agent, action="run", reason=None):
        tasks.append(PlannedTask(key=key, agent=agent, action=action, reason=reason))

    skipped = "left out at the user's request"
    add("stat", "statistical", *(("skip", skipped) if "statistical" in intent.skip else ()))
    if "data" in intent.skip:
        add("data", "data", "skip", skipped)
    elif not has_data:
        add("data", "data", "not_applicable", "no readable data file was supplied")
    else:
        add("data", "data")
    if "reproducibility" in intent.skip:
        add("code", "reproducibility", "skip", skipped)
    elif not has_code:
        add("code", "reproducibility", "not_applicable", "no code was supplied")
    else:
        add("code", "reproducibility", reason="execution disabled (--no-code); static review only" if options.get("no_code") else None)
    for key, agent in (("method", "methodology"), ("evidence", "research")):
        if agent == "methodology" and "methodology" in intent.skip:
            add(key, agent, "skip", skipped)
        elif agent == "methodology" and intent.depth == "quick":
            add(key, agent, "skip", "a quick review was requested")
        elif not llm_available:
            add(key, agent, "blocked", "no language model is available (--no-llm)")
        elif claims_found == 0:
            add(key, agent, "blocked", "no claims were extracted to assess")
        else:
            add(key, agent)
    add("guardian", "evidence_guardian")
    if not llm_available or claims_found == 0:
        add("writers", "dossier_writer", "blocked", "no claims were assessed, so no summary can be written")
    else:
        add("writers", "dossier_writer")
    return ReviewPlan(paper_id=pm.paper_id, intent=intent, claims_found=claims_found, tasks=tasks)
