"""Stable finding references. A finding is announced when it is first detected and settled later by the Evidence
Guardian; the `ref` is what ties the two events (and the final record) together. It is computed from what the finding
is about at creation time (class, claims, checks, cited locators, title), so later edits to the statement, severity or
status do not change it."""

from __future__ import annotations

import hashlib

from sei.models import Finding


def finding_ref(paper_id: str, class_: str, claim_ids: list[str], check_ids: list[str], locators: list[str],
                title: str) -> str:
    key = "|".join([paper_id, class_, ",".join(sorted(claim_ids)), ",".join(sorted(check_ids)),
                    ",".join(sorted(locators)), title])
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def stamp_ref(f: Finding) -> Finding:
    f.ref = finding_ref(f.paper_id, f.class_, f.claim_ids, f.check_ids, [c.locator.canonical for c in f.citations], f.title)
    return f


def candidate_ref(paper_id: str, claim_id: str, relation: str, locator: str, title: str) -> str:
    """The ref the finding made from a model-proposed evidence candidate will get (verify_candidates)."""
    cls = "verified_discrepancy" if relation == "contradicted_by" else "confirmation"
    return finding_ref(paper_id, cls, [claim_id], [], [locator], title or "Evidence relates to the claim")
