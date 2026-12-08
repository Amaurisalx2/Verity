"""S7 shared-data detection (plan 10.1). Code only: file hashes, row overlap and repository identifiers. The
candidate relations carry unvalidated citations; `analyze.py` validates every citation before a relation is
kept. Same-named cohorts (an LLM tag) live in `conflicts.py`."""

from __future__ import annotations

import itertools
import math
import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from sei.checks.data_recompute import PlanRejected, load_dataframe
from sei.checks.evidence import text_evidence
from sei.checks.sample import total_mentions
from sei.checks.view import PaperView
from sei.collection.load import PaperRecord
from sei.config import Config
from sei.models import Citation, Locator, ManifestFile, Relation

# DOIs and URLs are left out on purpose: two papers citing the same article share no data.
_DATA_IDS = {"zenodo": "high", "dryad": "high", "figshare": "high", "osf": "high", "geo": "high",
             "github": "medium", "nct": "medium"}
STRONG = {"identical_data", "overlapping_data", "same_source_cited"}


@dataclass
class _Candidate:
    type: str
    papers: tuple[str, str]
    citations: list[Citation]
    method: str
    confidence: str
    explanation: str
    claim_ids: list[str] = field(default_factory=list)


def _data_files(r: PaperRecord) -> list[ManifestFile]:
    return [f for f in r.pm.files if f.cls == "data" and f.status == "ok" and f.size > 0 and f.sha256]


def data_citation(r: PaperRecord, rel: str, df: pd.DataFrame, row0: int, prefer: list[str] | None = None) -> Citation | None:
    """A citation to one cell of a supplied data file (the validator reads it back from the file)."""
    cols = [c for c in (prefer or []) + list(df.columns) if c in df.columns and "#" not in str(c)]
    for col in cols:
        raw = df.iloc[row0][col]
        numeric = isinstance(raw, (int, float, np.integer, np.floating)) and not isinstance(raw, (bool, np.bool_)) \
            and math.isfinite(float(raw))
        if numeric or prefer is None:
            loc = Locator(paper_id=r.pid, kind="data_cell", file=rel, data_row=row0 + 1, data_col=str(col))
            return Citation(locator=loc, quote=None, values={str(col): float(raw)} if numeric else None,
                            role="context")
    return None


def _load(r: PaperRecord, rel: str, cfg: Config) -> pd.DataFrame | None:
    try:
        df = load_dataframe(r.root / rel)
    except (PlanRejected, OSError, ValueError, UnicodeDecodeError):
        return None
    return df.head(cfg.collection.max_rows).reset_index(drop=True)


def _pairs(records: list[PaperRecord]):
    return itertools.combinations(sorted(records, key=lambda r: r.pid), 2)


def identical_data(records: list[PaperRecord], cfg: Config) -> list[_Candidate]:
    out: list[_Candidate] = []
    for a, b in _pairs(records):
        shared = [(fa, fb) for fa in _data_files(a) for fb in _data_files(b) if fa.sha256 == fb.sha256]
        if not shared:
            continue
        fa, fb = shared[0]
        da, db = _load(a, fa.path, cfg), _load(b, fb.path, cfg)
        cites = [c for c in (data_citation(a, fa.path, da, 0) if da is not None else None,
                             data_citation(b, fb.path, db, 0) if db is not None else None) if c]
        names = ", ".join(f"{x.path} / {y.path}" for x, y in shared[:3])
        out.append(_Candidate(
            "identical_data", (a.pid, b.pid), cites, "hash", "high",
            f"Papers {a.pid} and {b.pid} supply data files with identical content (same SHA-256): {names}. "
            f"They are treated as one source of evidence when judging how independent the studies are."))
    return out


def overlapping_data(records: list[PaperRecord], cfg: Config, skip: set[tuple[str, str]]) -> list[_Candidate]:
    c = cfg.collection
    out: list[_Candidate] = []
    for a, b in _pairs(records):
        if (a.pid, b.pid) in skip:
            continue
        best: tuple[float, _Candidate] | None = None
        for fa in _data_files(a):
            for fb in _data_files(b):
                if fa.sha256 == fb.sha256:
                    continue
                da, db = _load(a, fa.path, cfg), _load(b, fb.path, cfg)
                if da is None or db is None:
                    continue
                ca, cb = set(map(str, da.columns)), set(map(str, db.columns))
                union = ca | cb
                shared = sorted(ca & cb)
                if not union or len(ca & cb) / len(union) < c.column_jaccard_min or len(shared) < c.min_shared_columns:
                    continue
                ha = pd.util.hash_pandas_object(da[shared].astype(str), index=False)
                hb = pd.util.hash_pandas_object(db[shared].astype(str), index=False)
                first_a, first_b = {}, {}
                for i, h in enumerate(ha):
                    first_a.setdefault(int(h), i)
                for i, h in enumerate(hb):
                    first_b.setdefault(int(h), i)
                common = sorted(set(first_a) & set(first_b))
                frac = len(common) / min(len(first_a), len(first_b)) if first_a and first_b else 0.0
                if len(common) < c.min_overlap_rows or frac < c.row_overlap_min:
                    continue
                h0 = common[0]
                cites = [x for x in (data_citation(a, fa.path, da, first_a[h0], shared),
                                     data_citation(b, fb.path, db, first_b[h0], shared)) if x]
                cand = _Candidate(
                    "overlapping_data", (a.pid, b.pid), cites, "row_overlap", "high" if frac >= 0.8 else "medium",
                    f"Papers {a.pid} ({fa.path}) and {b.pid} ({fb.path}) share {len(shared)} columns and "
                    f"{len(common)} identical rows ({frac:.0%} of the smaller file).")
                if best is None or frac > best[0]:
                    best = (frac, cand)
        if best:
            out.append(best[1])
    return out


def _find_quote(text: str, value: str) -> str | None:
    m = re.search(re.escape(value), text, re.IGNORECASE)
    return text[m.start():m.end()] if m else None


def same_source_cited(records: list[PaperRecord]) -> list[_Candidate]:
    ids: dict[tuple[str, str], dict[str, Citation]] = {}
    for r in records:
        for ident in r.index.identifiers:
            if ident.type not in _DATA_IDS or ident.where == "references":
                continue
            unit = r.index.get_unit(ident.where)
            if unit is None:
                continue
            ids.setdefault((ident.type, ident.value.lower()), {}).setdefault(
                r.pid, Citation(locator=unit.locator, quote=_find_quote(unit.text, ident.value), role="context"))
    out: list[_Candidate] = []
    for (typ, value), per_paper in sorted(ids.items()):
        for a, b in itertools.combinations(sorted(per_paper), 2):
            out.append(_Candidate(
                "same_source_cited", (a, b), [per_paper[a], per_paper[b]], "identifier", _DATA_IDS[typ],
                f"Papers {a} and {b} both name the {typ} source {value} for their data or materials."))
    return out


def numeric_conflicts(records: list[PaperRecord], cfg: Config, linked: dict[tuple[str, str], _Candidate]
                      ) -> list[_Candidate]:
    """The same quantity reported with different values by two papers that share data (plan 10.2 step 5):
    here the total sample size. Different subsets can explain it, so confidence is low."""
    by_pid = {r.pid: r for r in records}
    out: list[_Candidate] = []
    for (a, b), rel in sorted(linked.items()):
        if rel.type not in ("identical_data", "overlapping_data"):
            continue
        cites, totals = [], []
        for pid in (a, b):
            r = by_pid[pid]
            view = PaperView(r.index, cfg)
            vals = {m.value for m in total_mentions(view)}
            m = next((m for m in total_mentions(view) if m.unit is not None and m.num is not None), None)
            if len(vals) != 1 or m is None:
                break
            e = text_evidence(m.unit, {"n": m.num})
            cites.append(Citation(locator=m.unit.locator, quote=e["quote"], values=e["values"], role="context"))
            totals.append(next(iter(vals)))
        else:
            if totals[0] != totals[1]:
                out.append(_Candidate(
                    "numeric_conflict", (a, b), cites, rel.method, "low",
                    f"Papers {a} and {b} share data but report different total sample sizes "
                    f"({totals[0]} and {totals[1]}); different subsets of the data could explain this."))
    return out


def relation_candidates(records: list[PaperRecord], cfg: Config) -> list[_Candidate]:
    ident = identical_data(records, cfg)
    skip = {c.papers for c in ident}
    over = overlapping_data(records, cfg, skip)
    src = same_source_cited(records)
    out = ident + over + src
    best: dict[tuple[str, str], _Candidate] = {}
    for c in ident + over:
        best.setdefault(c.papers, c)
    return out + numeric_conflicts(records, cfg, best)


def clusters(papers: list[str], relations: list[Relation]) -> list[list[str]]:
    """Papers connected by a strong data relation, as sorted groups of two or more."""
    parent = {p: p for p in papers}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for r in relations:
        if r.type in STRONG and len(r.paper_ids) >= 2:
            for p in r.paper_ids[1:]:
                if p in parent and r.paper_ids[0] in parent:
                    parent[find(p)] = find(r.paper_ids[0])
    groups: dict[str, list[str]] = {}
    for p in papers:
        groups.setdefault(find(p), []).append(p)
    return sorted(sorted(g) for g in groups.values() if len(g) > 1)
