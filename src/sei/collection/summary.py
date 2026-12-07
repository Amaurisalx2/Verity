"""S7 collection summary (plan 10.5). M0 writes the required file set and the required section
structure from the dossiers; relation detection (shared data, conflicts, gaps) arrives in M7, and the
summary says so explicitly instead of leaving sections empty."""

from __future__ import annotations

from collections import Counter

from sei.models import CollectionSummary, Dossier, Relation

SECTIONS = ["Conflicting findings", "Shared data and independence", "Evidence still needed",
            "Cross-cutting reporting issues"]

_NOT_EVALUATED = "Not evaluated in this build: collection-level analysis is implemented in milestone M7."


def build_collection_summary(dossiers: list[Dossier]) -> tuple[CollectionSummary, list[Relation]]:
    counts = Counter(d.recommendation.label for d in dossiers)
    mean_cov = sum(d.coverage.ratio for d in dossiers) / len(dossiers) if dossiers else 0.0
    summary = CollectionSummary(
        paper_count=len(dossiers), recommendation_counts=dict(sorted(counts.items())),
        mean_coverage=round(mean_cov, 4),
        notes=[_NOT_EVALUATED],
    )
    return summary, []


def render_collection_markdown(s: CollectionSummary) -> str:
    out = ["# Collection summary", "",
           "| Papers | Mean verification coverage | Recommendations |", "| --- | --- | --- |",
           f"| {s.paper_count} | {s.mean_coverage:.2f} | "
           f"{', '.join(f'{k}: {v}' for k, v in s.recommendation_counts.items()) or 'none'} |", ""]
    content = [s.conflicting_findings, s.shared_data, s.evidence_needed, s.cross_cutting_issues]
    for i, (name, items) in enumerate(zip(SECTIONS, content), start=1):
        out += [f"## {i}. {name}", ""]
        out += [f"- {x}" for x in items] if items else [" ".join(s.notes)]
        out.append("")
    return "\n".join(out)
