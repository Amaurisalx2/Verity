"""S7 evidence gaps and cross-cutting issues (plan 10.4). Code aggregates the dossiers; every statement names the
papers and finding ids it comes from, and nothing here calls a model."""

from __future__ import annotations

from collections import defaultdict

from sei.checks.sample import consensus_total
from sei.checks.view import PaperView
from sei.collection.conflicts import Tagging
from sei.collection.load import PaperRecord
from sei.config import Config
from sei.models import Relation

_MAX_IDS = 4
_CHECK_LABELS = {
    "K-S": "a reported statistic that does not match its own inputs", "K-A": "inconsistent numbers within the paper",
    "K-D": "a reported value that does not match the supplied data", "K-R": "code output that differs from the paper",
    "K-C": "code that cannot be reproduced as supplied",
}


def _ids(items: list[str]) -> str:
    shown = items[:_MAX_IDS]
    return ", ".join(shown) + (f" and {len(items) - _MAX_IDS} more" if len(items) > _MAX_IDS else "")


def _fid(r: PaperRecord, fid: str) -> str:
    return f"{r.pid}:{fid}"


def evidence_needed(records: list[PaperRecord], relations: list[Relation], clusters: list[list[str]], cfg: Config,
                    tagging: Tagging | None) -> list[str]:
    out: list[str] = []
    no_data = [r.pid for r in records if not any(f.cls == "data" for f in r.pm.files)]
    if no_data:
        out.append(f"Papers without supplied data cannot be recomputed: {_ids(no_data)}. Their data are needed.")
    no_code = [r.pid for r in records if r.dossier.coverage.scripts_total == 0]
    not_run = [r for r in records if r.dossier.coverage.scripts_total and r.dossier.coverage.scripts_run == 0]
    if no_code:
        out.append(f"Papers without supplied analysis code: {_ids(no_code)}. Code is needed to reproduce their results.")
    for r in not_run:
        items = [f"{r.pid}: {n.what}" for n in r.dossier.data_code_check.not_run][:_MAX_IDS]
        out.append(f"The supplied code of {r.pid} could not be executed in the review environment ({_ids(items) or 'see its dossier'}); "
                   f"this does not indicate an error in the reported results.")
    small = []
    for r in records:
        n = consensus_total(PaperView(r.index, cfg))
        if n is not None and n < cfg.collection.small_sample_n:
            small.append(f"{r.pid} (N = {n})")
    if small:
        out.append(f"Small samples (fewer than {cfg.collection.small_sample_n} participants): {_ids(small)}. "
                   f"Larger independent samples are needed.")
    for cl in clusters:
        out.append(f"Papers {', '.join(cl)} share one data source, so they count as a single line of evidence; "
                   f"replication on an independent population is needed.")
    for rel in relations:
        if rel.type in ("conflict", "subgroup_difference"):
            out.append(f"{rel.relation_id}: papers {', '.join(rel.paper_ids)} report different results for the same "
                       f"hypothesis; a study that resolves the difference is needed.")
    if tagging and tagging.populations:
        once = sorted(p for p, papers in tagging.populations.items() if len(papers) == 1)
        if len(tagging.populations) > 1 and once:
            papers = sorted({next(iter(tagging.populations[p])) for p in once})
            out.append(f"{len(once)} population(s) are studied by one paper only ({_ids(papers)}), so they are not "
                       f"replicated in the collection; see claim_tags.json for the tagged terms.")
    return out


def cross_cutting(records: list[PaperRecord]) -> list[str]:
    by_group: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for r in records:
        for f in r.verified:
            if f.class_ in ("verified_discrepancy", "missing_information") and f.check_ids:
                prefix = f.check_ids[0][:3]
                if prefix in _CHECK_LABELS:
                    by_group[prefix][r.pid].append(_fid(r, f.finding_id))
    out = []
    for prefix, label in _CHECK_LABELS.items():
        per_paper = by_group.get(prefix)
        if per_paper:
            ids = [i for ids in per_paper.values() for i in ids]
            out.append(f"{len(per_paper)} of {len(records)} papers show {label} ({_ids(ids)}).")
    low_cov = [r.pid for r in records if r.dossier.coverage.claims_total and r.dossier.coverage.claims_independently_verified == 0]
    if low_cov:
        out.append(f"No claim could be independently verified by code in {_ids(low_cov)}; their verdicts rest on the "
                   f"paper's own text.")
    concerns = [_fid(r, f.finding_id) for r in records for f in r.verified if f.class_ == "methodological_concern"]
    if concerns:
        out.append(f"Methodological concerns were raised as potential limitations ({_ids(concerns)}).")
    return out
