"""Context assembly (plan 9.4): which units each agent sees. No agent receives a whole PDF, and only units
of the source index can appear in a prompt."""

from __future__ import annotations

import re

from sei.models import SourceIndex, SourceUnit

_CATEGORY_WORDS = [
    ("abstract", ("abstract", "summary")),
    ("introduction", ("introduction", "background")),
    ("methods", ("method", "material", "participant", "design", "procedure", "statistical", "analysis",
                 "outcome", "measure", "sample", "population")),
    ("results", ("result", "finding")),
    ("discussion", ("discussion", "limitation")),
    ("conclusion", ("conclusion",)),
]
MAX_CLAIM_INPUT_CHARS = 24_000
MIN_CLAIM_CHARS = 1_500  # ... or fewer characters than this (slides give many very short paragraphs)
MIN_CLAIM_PARAGRAPHS = 5  # with no abstract and fewer paragraphs than this, the heading-based selection found too little to read
MAX_UNIT_CHARS = 4_000
MAX_CONTEXT_CHARS = 30_000


def cap_units(units: list[SourceUnit], max_unit_chars: int = MAX_UNIT_CHARS,
              max_total_chars: int = MAX_CONTEXT_CHARS) -> list[SourceUnit]:
    """Copies with bounded text for an agent prompt. The index keeps the full unit, so a citation still resolves."""
    out: list[SourceUnit] = []
    total = 0
    for u in units:
        text = u.text
        if len(text) > max_unit_chars:
            text = text[:max_unit_chars] + "\n[truncated]"
        remaining = max_total_chars - total
        if remaining <= 0:
            break
        if len(text) > remaining:
            text = text[:max(0, remaining - len("\n[truncated]"))] + "\n[truncated]"
        out.append(u if text == u.text else u.model_copy(update={"text": text}))
        total += len(text)
        if total >= max_total_chars:
            break
    return out


def _category_of(slug: str) -> str | None:
    s = slug.lower()
    for cat, words in _CATEGORY_WORDS:
        if any(w in s for w in words):
            return cat
    return None


def section_categories(index: SourceIndex) -> dict[str, str]:
    """Section id -> category (abstract, introduction, methods, results, discussion, conclusion, other).
    A subsection inherits the category of its parent heading when its own title is not recognised."""
    heads = {u.unit_id: u for u in index.units
             if u.kind == "heading" and u.locator.kind == "text" and u.locator.section != "title"}
    cats: dict[str, str] = {}

    def resolve(u: SourceUnit) -> str:
        sec = u.locator.section
        if sec in cats:
            return cats[sec]
        slug = (u.structured or {}).get("slug") or ""
        # Numbered headings are judged by their title; the number itself is not a word.
        cat = _category_of(re.sub(r"^\d+(-\d+)*-?", "", slug)) or _category_of(slug)
        if cat is None and u.parent_id in heads:
            cat = resolve(heads[u.parent_id])
        cats[sec] = cat or "other"
        return cats[sec]

    for u in heads.values():
        resolve(u)
    return cats


def paragraphs_in(index: SourceIndex, categories: set[str]) -> list[SourceUnit]:
    cats = section_categories(index)
    return [u for u in index.units if u.kind == "paragraph" and u.locator.kind == "text"
            and cats.get(u.locator.section or "") in categories]


MAX_RESULTS_PER_SECTION = 100
MAX_RESULTS_CHARS = 12_000


def claim_input_units(index: SourceIndex) -> list[SourceUnit]:
    """Abstract, the last two introduction paragraphs, the first results paragraphs of each section (up to a
    per-section and total quota), and the discussion and conclusion (plan S2)."""
    cats = section_categories(index)
    chosen: list[SourceUnit] = []
    intro = [u for u in paragraphs_in(index, {"introduction"})]
    results_count: dict[str, int] = {}
    results_chars = 0
    for u in index.units:
        if u.kind != "paragraph" or u.locator.kind != "text":
            continue
        cat = cats.get(u.locator.section or "")
        if cat == "abstract" or cat in ("discussion", "conclusion"):
            chosen.append(u)
        elif cat == "results":
            section = u.locator.section or ""
            count = results_count.get(section, 0)
            if count < MAX_RESULTS_PER_SECTION and (count == 0 or results_chars + len(u.text) <= MAX_RESULTS_CHARS):
                results_count[section] = count + 1
                results_chars += len(u.text)
                chosen.append(u)
        elif cat == "introduction" and u in intro[-2:]:
            chosen.append(u)
    if not any(cats.get(u.locator.section or "") == "abstract" for u in chosen) and (
            len(chosen) < MIN_CLAIM_PARAGRAPHS or sum(len(u.text) for u in chosen) < MIN_CLAIM_CHARS):
        # No abstract and almost nothing under results or discussion headings (an essay, a report, slides): read the whole text, evenly spread
        # over the document when it is longer than the limit, so the claims are not drawn from a few stray lines.
        body = [u for u in index.units if u.kind == "paragraph" and u.locator.kind == "text" and len(u.text) >= 12]
        if sum(len(u.text) for u in body) > MAX_CLAIM_INPUT_CHARS:
            keep, total = set(), 0
            step = max(1, round(sum(len(u.text) for u in body) / MAX_CLAIM_INPUT_CHARS))
            for u in body[::step]:
                if total + len(u.text) > MAX_CLAIM_INPUT_CHARS:
                    break
                keep.add(u.unit_id)
                total += len(u.text)
            body = [u for u in body if u.unit_id in keep]
        chosen = body
    out: list[SourceUnit] = []
    total = 0
    for u in chosen:
        if total + len(u.text) > MAX_CLAIM_INPUT_CHARS:
            continue  # one very long paragraph must not cut off the shorter ones after it
        out.append(u)
        total += len(u.text)
    return [u for u in out if not (u.structured or {}).get("instruction_like")]
