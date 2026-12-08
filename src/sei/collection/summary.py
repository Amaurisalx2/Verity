"""S7 collection summary (plan 10.5): a header table and four sections, within a word limit, in which every
statement names paper ids with locators or finding ids. The text is assembled from validated relations and
aggregates by code, then checked by `validate_collection` (the same locator rule as the dossier validator)."""

from __future__ import annotations

import re
from collections import Counter

from sei.collection.load import PaperRecord
from sei.config import Config
from sei.models import CollectionSummary, Relation, count_words

SECTIONS = ["Conflicting findings", "Shared data and independence", "Evidence still needed",
            "Cross-cutting reporting issues"]
_LOCATOR = re.compile(r"[A-Za-z0-9_.\-]+/[^\s#()\[\],;<>&]+#[^\s,;()\[\]<>&]+")
_FINDING_REF = re.compile(r"\b([A-Za-z0-9_.\-]+):([FUD]-\d{3})\b")
_DATA_TYPES = ("identical_data", "overlapping_data", "same_source_cited", "possible_overlap")
_CONFLICT_TYPES = ("conflict", "subgroup_difference", "numeric_conflict")
_MAX_LOCATORS = 4


def _sources(rel: Relation) -> str:
    seen: list[str] = []
    for c in rel.citations:
        if c.locator.canonical not in seen:
            seen.append(c.locator.canonical)
    return "; ".join(seen[:_MAX_LOCATORS])


def _line(rel: Relation) -> str:
    return (f"{rel.relation_id} ({rel.type.replace('_', ' ')}, confidence {rel.confidence}; papers "
            f"{', '.join(rel.paper_ids)}): {rel.explanation} Sources: {_sources(rel)}.")


def build_collection_summary(records: list[PaperRecord], relations: list[Relation], clusters: list[list[str]],
                             needed: list[str], cross: list[str], cfg: Config, *, conflicts_ran: bool,
                             compared_claims: int, notes: list[str]) -> CollectionSummary:
    counts = Counter(r.dossier.recommendation.label for r in records)
    mean_cov = sum(r.dossier.coverage.ratio for r in records) / len(records) if records else 0.0

    conflicts = [_line(r) for r in relations if r.type in _CONFLICT_TYPES]
    if not conflicts:
        conflicts = [f"No conflicting findings were detected among the {compared_claims} claims that could be compared."
                     if conflicts_ran else
                     "Not evaluated: comparing claims across papers needs a language model (the run used --no-llm "
                     "or no model was available)."]
    data = [_line(r) for r in relations if r.type in _DATA_TYPES]
    data += [f"Papers {', '.join(c)} are treated as one source of evidence because they share data." for c in clusters]
    if not data:
        data = ["No shared data were detected by file hash, row overlap or repository identifier among "
                f"{len(records)} papers. Overlap that none of these signals can show is not excluded."]
    cross_items = cross or ["No issue recurring across papers was found in the verified findings."]
    needed_items = needed or ["No further evidence is requested beyond what each dossier lists."]

    sections = [conflicts, data, needed_items, cross_items]
    limit = cfg.dossier.collection_summary_max_words
    frame = CollectionSummary(paper_count=len(records), recommendation_counts=dict(sorted(counts.items())),
                              mean_coverage=round(mean_cov, 4), notes=notes + ["x " * 12])
    used = count_words(render_collection_markdown(frame)) + 6  # header, titles and notes count toward the limit
    # (the shortening note and the omitted-items line add a few words; 'limit - 15' leaves room for them)
    fitted: list[list[str]] = []
    cut = 0
    for items in sections:
        keep = []
        for it in items:
            w = count_words(it)
            if used + w <= limit - 15:
                keep.append(it)
                used += w
            else:
                cut += 1
        fitted.append(keep)
    if cut:
        # the shortened items remain in relations.json and in the dossiers
        fitted[-1].append(f"{cut} further item(s) are omitted here to respect the word limit; see relations.json.")
        notes = notes + [f"The summary was shortened by {cut} item(s) to fit the {limit}-word limit."]
    return CollectionSummary(
        paper_count=len(records), recommendation_counts=dict(sorted(counts.items())), mean_coverage=round(mean_cov, 4),
        conflicting_findings=fitted[0], shared_data=fitted[1], evidence_needed=fitted[2], cross_cutting_issues=fitted[3],
        notes=notes, clusters=clusters)


def render_collection_markdown(s: CollectionSummary) -> str:
    out = ["# Collection summary", "",
           "| Papers | Mean verification coverage | Recommendations |", "| --- | --- | --- |",
           f"| {s.paper_count} | {s.mean_coverage:.2f} | "
           f"{', '.join(f'{k}: {v}' for k, v in s.recommendation_counts.items()) or 'none'} |", ""]
    content = [s.conflicting_findings, s.shared_data, s.evidence_needed, s.cross_cutting_issues]
    for i, (name, items) in enumerate(zip(SECTIONS, content), start=1):
        out += [f"## {i}. {name}", ""]
        out += [f"- {x}" for x in items] if items else ["Not assessed."]
        out.append("")
    if s.notes:
        out += ["## Notes", ""] + [f"- {n}" for n in s.notes] + [""]
    return "\n".join(out)


def validate_collection(s: CollectionSummary, relations: list[Relation], records: list[PaperRecord],
                        cfg: Config) -> list[str]:
    """Problems found (empty when sound): a locator no relation backs, a finding reference that is not a verified
    finding of that paper, a missing section, or too many words."""
    problems: list[str] = []
    md = render_collection_markdown(s)
    titles = re.findall(r"^## \d+\. (.+)$", md, flags=re.M)
    if titles != SECTIONS:
        problems.append(f"sections are {titles}, expected {SECTIONS}")
    allowed = {c.locator.canonical for r in relations for c in r.citations}
    for token in sorted({t.rstrip(".") for t in _LOCATOR.findall(md)}):  # a sentence's full stop is not part of a locator
        if token not in allowed:
            problems.append(f"locator {token} appears in the summary without a validated relation citation")
    verified = {r.pid: {f.finding_id for f in r.verified} for r in records}
    for pid, fid in sorted(set(_FINDING_REF.findall(md))):
        if fid not in verified.get(pid, set()):
            problems.append(f"{pid}:{fid} is cited but is not a verified finding of that paper")
    if count_words(md) > cfg.dossier.collection_summary_max_words:
        problems.append("summary exceeds the word limit")
    return problems
