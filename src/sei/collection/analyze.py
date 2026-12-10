"""S7 orchestration (plan 10): load the finished papers, find relations, validate every citation, aggregate gaps,
write `collection/relations.json`, `summary.json`, `summary.md` (and `claim_tags.json` when a model tagged claims).

Failure policy (invariant 10): any failing step is recorded as a note and the summary is still complete. A relation
is kept only if it cites at least one validated locator in each of its papers (plan 10.2)."""

from __future__ import annotations

import json
from pathlib import Path

from sei.collection.conflicts import Tagging, cohort_candidates, conflict_candidates, tag_papers
from sei.collection.data_relations import _Candidate, clusters as make_clusters, relation_candidates
from sei.collection.gaps import cross_cutting, evidence_needed
from sei.collection.load import PaperRecord, load_records
from sei.collection.summary import build_collection_summary, render_collection_markdown, validate_collection
from sei.config import Config
from sei.grounding import numbers_grounded
from sei.ingest.index import resolve
from sei.llm.client import LLMClient
from sei.models import CollectionSummary, Dossier, PaperManifest, Relation
from sei.verify.validator import validate_citation

_ORDER = ["identical_data", "overlapping_data", "same_source_cited", "numeric_conflict", "conflict",
          "subgroup_difference", "possible_overlap", "agreement", "lineage"]


def _validate(cand: _Candidate, by_pid: dict[str, PaperRecord], cfg: Config) -> tuple[Relation | None, str | None]:
    """The relation with validated citations, or None and the reason. Needs a valid citation in every paper."""
    kept, covered = [], set()
    for c in cand.citations:
        r = by_pid.get(c.locator.paper_id)
        if r is None:
            continue
        res = validate_citation(c, r.index, r.root, cfg)
        if res.valid:
            kept.append(res.citation)
            covered.add(r.pid)
    if covered != set(cand.papers):
        missing = sorted(set(cand.papers) - covered)
        return None, f"{cand.type} between {' and '.join(cand.papers)} dropped: no validated citation in {', '.join(missing)}"
    sources: list[str] = []
    for c in kept:
        r = by_pid.get(c.locator.paper_id)
        if r is not None:
            try:
                sources.append(resolve(r.index, r.root, c.locator).text)
            except Exception:  # noqa: BLE001 - a citation that cannot be read again is not evidence
                continue
    if cand.method == "llm_tag" and sources and not numbers_grounded(cand.explanation, " ".join(sources), ignore_ids=True):
        return None, (f"{cand.type} between {' and '.join(cand.papers)} dropped: its explanation contains a number "
                      f"absent from the cited units")
    rel = Relation(relation_id="", type=cand.type, paper_ids=list(cand.papers), claim_ids=cand.claim_ids,  # type: ignore[arg-type]
                   citations=kept, method=cand.method, confidence=cand.confidence,  # type: ignore[arg-type]
                   explanation=cand.explanation)
    return rel, None


def analyze_collection(run_dir: Path, papers: list[PaperManifest], dossiers: list[Dossier], cfg: Config,
                       llm: LLMClient | None) -> tuple[CollectionSummary, list[Relation]]:
    notes: list[str] = []
    records, load_notes = load_records(run_dir, papers)
    notes += load_notes
    by_pid = {r.pid: r for r in records}
    candidates: list[_Candidate] = []
    tagging: Tagging | None = None
    conflicts_ran = False

    try:
        candidates += relation_candidates(records, cfg)
    except Exception as exc:  # noqa: BLE001 - invariant 10
        notes.append(f"Shared-data detection failed: {type(exc).__name__}: {exc}")

    if llm is None:
        notes.append("Claim comparison and cohort matching were skipped because no language model was available.")
    elif len(records) >= 2:
        try:
            tagging = tag_papers(records, llm)
            notes += tagging.notes
            have_strong = {c.papers for c in candidates if c.type in ("identical_data", "overlapping_data", "same_source_cited")}
            candidates += [c for c in cohort_candidates(tagging) if c.papers not in have_strong]
            candidates += conflict_candidates(tagging, llm, cfg, notes)
            conflicts_ran = bool(tagging.claims)
        except Exception as exc:  # noqa: BLE001
            notes.append(f"Cross-paper claim comparison failed: {type(exc).__name__}: {exc}")

    relations: list[Relation] = []
    for cand in sorted(candidates, key=lambda c: (_ORDER.index(c.type), c.papers)):
        rel, why = _validate(cand, by_pid, cfg)
        if rel is None:
            notes.append(why or "a relation was dropped")
            continue
        rel.relation_id = f"R-{len(relations) + 1:03d}"
        relations.append(rel)

    groups = make_clusters([r.pid for r in records], relations)
    needed = evidence_needed(records, relations, groups, cfg, tagging)
    cross = cross_cutting(records)
    summary = build_collection_summary(
        records, relations, groups, needed, cross, cfg, conflicts_ran=conflicts_ran,
        compared_claims=len(tagging.claims) if tagging else 0, notes=notes)
    problems = validate_collection(summary, relations, records, cfg)
    if problems:  # should not happen: everything rendered is validated; surface it rather than hide it
        summary.notes.append("Collection summary validation reported: " + "; ".join(problems[:5]))

    coll = run_dir / "collection"
    coll.mkdir(parents=True, exist_ok=True)
    (coll / "relations.json").write_text(json.dumps([r.model_dump(mode="json") for r in relations], indent=2,
                                                    ensure_ascii=False), encoding="utf-8")
    (coll / "summary.json").write_text(summary.model_dump_json(indent=2), encoding="utf-8")
    (coll / "summary.md").write_text(render_collection_markdown(summary), encoding="utf-8")
    if tagging and tagging.raw:
        (coll / "claim_tags.json").write_text(json.dumps(tagging.raw, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary, relations
