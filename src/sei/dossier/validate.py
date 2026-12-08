"""Final dossier validation (plan S6): the rendered output may only contain validated material."""

from __future__ import annotations

import re

from sei.dossier.render import SECTION_NAMES, render_markdown
from sei.models import Dossier, Finding, count_words

_LOCATOR = re.compile(r"[A-Za-z0-9_.\-]+/[^\s#()\[\],;<>&]+#[^\s,;()\[\]<>&]+")


def validate_dossier(d: Dossier, findings: list[Finding], summary_locators: set[str] | None = None) -> list[str]:
    """Problems found (empty list when the dossier is sound): missing or empty sections, finding ids that do
    not exist, locators in the rendered text that no validated citation backs, an over-long summary."""
    problems: list[str] = []
    md = render_markdown(d, findings)

    titles = re.findall(r"^## \d+\. (.+)$", md, flags=re.M)
    if titles != SECTION_NAMES:
        problems.append(f"sections are {titles}, expected {SECTION_NAMES}")
    for name, body in zip(titles, re.split(r"^## \d+\. .+$", md, flags=re.M)[1:]):
        if not body.replace("---", "").strip():
            problems.append(f"section {name!r} is empty")

    verified = {f.finding_id for f in findings if f.status == "verified"}
    referenced = ([i for v in d.claim_verdicts for i in v.finding_ids] + d.reporting_gaps_documented
                  + d.reporting_gaps_missing + d.recommendation.drivers + d.data_code_check.verified
                  + d.data_code_check.failed + [i for q in d.author_questions for i in q.finding_ids])
    for fid in referenced:
        if fid not in verified:
            problems.append(f"finding id {fid} is referenced but is not a verified finding")

    allowed = {c.locator.canonical for f in findings if f.status == "verified" for c in f.citations}
    allowed |= {loc.canonical for c in d.claims for loc in c.locators}
    allowed |= set(summary_locators or ())
    allowed |= {fl.source for fl in d.review_flags}
    for token in sorted({t.rstrip(".") for t in _LOCATOR.findall(md)}):  # a sentence's full stop is not part of a locator
        if token not in allowed:
            problems.append(f"locator {token} appears in the dossier without a validated citation")

    if count_words(d.summary) > 150:
        problems.append("summary exceeds 150 words")
    return problems
