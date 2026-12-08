"""S7 conflicting findings (plan 10.2). The strong model tags every claim, confirms which cross-paper claim pairs
address the same hypothesis, and classifies each detected difference; code pairs candidates, detects the
conflict itself (directions or significance differ) and checks every unit id the model cites."""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field

from sei.agents.methodology import audit_units
from sei.collection.data_relations import _Candidate
from sei.collection.load import PaperRecord
from sei.config import Config
from sei.llm.client import BudgetExceeded, LLMClient, LLMError
from sei.llm.prompts import collection as prompt
from sei.llm.schemas import (
    ClaimTag, CohortTag, ConflictOutput, HypothesisOutput, PaperTags,
)
from sei.models import Citation, Claim, SourceUnit

_STOP = {"the", "a", "an", "of", "in", "on", "and", "or", "to", "with", "for", "by", "at", "from", "among", "after"}
_COHORT_STOP = {"study", "cohort", "trial", "the", "registry", "dataset", "data", "sample"}
_WORD = re.compile(r"[a-z0-9]+")
_ACCUSATORY = re.compile(r"\b(fraud\w*|fabricat\w*|falsif\w*|misconduct|deliberate\w*|intentional\w*|manipulat\w*|"
                         r"mislead\w*|dishonest\w*|error|mistake\w*|wrong|incorrect)\b", re.IGNORECASE)
_BATCH = 15
_DIR_TEXT = {"positive": "a higher or better outcome with the exposure", "negative": "a lower or worse outcome with the exposure",
             "null": "no difference"}


@dataclass
class TaggedClaim:
    record: PaperRecord
    claim: Claim
    tag: ClaimTag

    @property
    def key(self) -> str:
        return f"{self.record.pid}:{self.claim.claim_id}"

    @property
    def words(self) -> set[str]:
        return {w for w in _WORD.findall(f"{self.tag.exposure} {self.tag.outcome}".lower()) if w not in _STOP}


@dataclass
class Tagging:
    claims: list[TaggedClaim] = field(default_factory=list)
    cohorts: dict[str, list[tuple[str, CohortTag, SourceUnit]]] = field(default_factory=dict)  # normalised name -> ...
    populations: dict[str, set[str]] = field(default_factory=dict)  # normalised population -> paper ids
    notes: list[str] = field(default_factory=list)
    raw: dict[str, dict] = field(default_factory=dict)


def _norm_cohort(name: str) -> str:
    return " ".join(w for w in _WORD.findall(name.lower()) if w not in _COHORT_STOP)


def tag_papers(records: list[PaperRecord], llm: LLMClient) -> Tagging:
    out = Tagging()
    for r in records:
        if not r.dossier.claims:
            continue
        units = audit_units(r.index)
        try:
            tags: PaperTags = llm.complete(prompt.tag(r.dossier.claims, units, r.pid), PaperTags)
        except BudgetExceeded as exc:
            out.notes.append(f"Claim tagging stopped: {exc}.")
            break
        except LLMError as exc:
            out.notes.append(f"Paper {r.pid} could not be tagged for the cross-paper comparison: {exc}")
            continue
        claims = {c.claim_id: c for c in r.dossier.claims}
        shown = {u.unit_id: u for u in units}
        out.raw[r.pid] = tags.model_dump()
        for t in tags.claims:
            if t.claim_id in claims:
                out.claims.append(TaggedClaim(r, claims[t.claim_id], t))
                pop = " ".join(_WORD.findall(t.population.lower()))
                if pop:
                    out.populations.setdefault(pop, set()).add(r.pid)
        for c in tags.cohorts:
            unit = shown.get(c.unit_id)
            name = _norm_cohort(c.name)
            if unit is not None and len(name) >= 2:
                out.cohorts.setdefault(name, []).append((r.pid, c, unit))
    return out


def _claim_citation(tc: TaggedClaim) -> Citation:
    loc = tc.claim.locators[0]
    return Citation(locator=loc, quote=tc.claim.text if len(tc.claim.text) <= 200 else None, role="context")


def cohort_candidates(tagging: Tagging) -> list[_Candidate]:
    out: list[_Candidate] = []
    for name, entries in sorted(tagging.cohorts.items()):
        first: dict[str, tuple[CohortTag, SourceUnit]] = {}
        for pid, tag, unit in entries:
            first.setdefault(pid, (tag, unit))
        for a, b in itertools.combinations(sorted(first), 2):
            cites = [Citation(locator=first[p][1].locator, quote=first[p][0].quote, role="context") for p in (a, b)]
            out.append(_Candidate(
                "possible_overlap", (a, b), cites, "llm_tag", "medium",
                f"Papers {a} and {b} both analyse a cohort or dataset named '{name}'. Whether they use the same "
                f"participants is not established; this is reported as a possible overlap only."))
    return out


def _direction(tc: TaggedClaim) -> str:
    return tc.tag.direction


def detect(a: TaggedClaim, b: TaggedClaim) -> str | None:
    """'direction', 'significance', 'agreement' or None, from the tags (code, not the model)."""
    da, db = _direction(a), _direction(b)
    if "unclear" in (da, db):
        return None
    if da != db:
        return "direction"
    sa, sb = a.tag.significant, b.tag.significant
    if sa is not None and sb is not None and sa != sb:
        return "significance"
    return "agreement"


def _describe(tc: TaggedClaim) -> str:
    sig = {True: ", reported as significant", False: ", reported as not significant", None: ""}[tc.tag.significant]
    return f"{tc.key} reports {_DIR_TEXT.get(tc.tag.direction, tc.tag.direction)}{sig}"


def candidate_pairs(tagging: Tagging, cfg: Config) -> list[tuple[TaggedClaim, TaggedClaim]]:
    """Each claim is paired with its best-matching claim in every other paper (most similar exposure and outcome
    words), so one hypothesis gives one pair rather than every combination of near-identical claims."""
    best: dict[tuple[str, str], tuple[float, TaggedClaim, TaggedClaim]] = {}
    for a, b in itertools.permutations(tagging.claims, 2):
        if a.record.pid == b.record.pid or not a.words or not b.words:
            continue
        j = len(a.words & b.words) / len(a.words | b.words)
        key = (a.key, b.record.pid)
        if j >= cfg.collection.hypothesis_min_jaccard and (key not in best or j > best[key][0]):
            best[key] = (j, a, b)
    seen: set[frozenset[str]] = set()
    pairs = []
    for j, a, b in sorted(best.values(), key=lambda p: (-p[0], p[1].key, p[2].key)):
        pair_key = frozenset((a.key, b.key))
        if pair_key not in seen:
            seen.add(pair_key)
            pairs.append((a, b) if a.key < b.key else (b, a))
    return pairs[:cfg.collection.max_hypothesis_pairs]


def _render(pairs: list[tuple[TaggedClaim, TaggedClaim]]) -> str:
    def one(tc: TaggedClaim) -> str:
        t = tc.tag
        return (f'{tc.key}: "{tc.claim.text}" [exposure: {t.exposure}; outcome: {t.outcome}; population: '
                f"{t.population}; direction: {t.direction}; significant: {t.significant}]")
    return "\n".join(f"{i}. {one(a)}\n   {one(b)}" for i, (a, b) in enumerate(pairs))


def _context_units(a: TaggedClaim, b: TaggedClaim) -> list[SourceUnit]:
    out: list[SourceUnit] = []
    for tc in (a, b):
        for loc in tc.claim.locators:
            u = tc.record.index.get_unit(loc.canonical)
            if u is not None:
                out.append(u)
        out += audit_units(tc.record.index)[:6]
    seen, uniq = set(), []
    for u in out:
        if u.unit_id not in seen:
            seen.add(u.unit_id)
            uniq.append(u)
    return uniq


def conflict_candidates(tagging: Tagging, llm: LLMClient, cfg: Config, notes: list[str]) -> list[_Candidate]:
    pairs = candidate_pairs(tagging, cfg)
    if not pairs:
        return []
    confirmed: list[tuple[TaggedClaim, TaggedClaim]] = []
    try:
        for i in range(0, len(pairs), _BATCH):
            chunk = pairs[i:i + _BATCH]
            out = llm.complete(prompt.hypothesis(_render(chunk)), HypothesisOutput)
            ok = {p.pair for p in out.pairs if p.same_hypothesis}
            confirmed += [pr for k, pr in enumerate(chunk) if k in ok]
    except LLMError as exc:
        notes.append(f"Cross-paper hypothesis matching failed: {exc}")
        return []
    results: list[_Candidate] = []
    to_classify = []
    for a, b in confirmed:
        kind = detect(a, b)
        if kind == "agreement":
            results.append(_Candidate(
                "agreement", (a.record.pid, b.record.pid), [_claim_citation(a), _claim_citation(b)], "llm_tag", "medium",
                f"{a.key} and {b.key} address the same hypothesis ({a.tag.exposure} and {a.tag.outcome}) and report "
                f"the same direction.", [a.key, b.key]))
        elif kind:
            to_classify.append((a, b, kind))
    classes: dict[int, tuple[str, list]] = {}
    if to_classify:
        try:
            for i in range(0, len(to_classify), _BATCH):
                chunk = to_classify[i:i + _BATCH]
                units = {u.unit_id: u for a, b, _ in chunk for u in _context_units(a, b)}
                out = llm.complete(prompt.conflict(_render([(a, b) for a, b, _ in chunk]), list(units.values())),
                                   ConflictOutput)
                for item in out.items:
                    if 0 <= item.pair < len(chunk):
                        valid = [d for d in item.differences if d.unit_ids and all(u in units for u in d.unit_ids)
                                 and not _ACCUSATORY.search(d.description)]
                        classes[i + item.pair] = (item.kind, [(d, [units[u] for u in d.unit_ids]) for d in valid])
        except LLMError as exc:
            notes.append(f"Classification of cross-paper differences failed: {exc}; they are listed as unclassified.")
    for k, (a, b, kind) in enumerate(to_classify):
        cls, diffs = classes.get(k, ("direct", []))
        explained = cls == "explained" and bool(diffs)
        what = "different directions" if kind == "direction" else "different significance"
        text = (f"{a.key} and {b.key} address the same hypothesis ({a.tag.exposure} and {a.tag.outcome}) but report "
                f"{what}: {_describe(a)}; {_describe(b)}.")
        cites = [_claim_citation(a), _claim_citation(b)]
        if explained:
            text += " The papers document differences that may explain this: " + "; ".join(
                f"{d.aspect}: {d.description.strip()[:160]}" for d, _ in diffs[:3]) + "."
            cites += [Citation(locator=us[0].locator, quote=None, role="context") for _, us in diffs[:3]]
        else:
            text += " No documented difference between the studies was found that explains it."
        results.append(_Candidate(
            "subgroup_difference" if explained else "conflict", (a.record.pid, b.record.pid), cites, "llm_tag",
            "medium", text, [a.key, b.key]))
    return results
