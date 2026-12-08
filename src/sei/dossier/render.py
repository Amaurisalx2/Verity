"""Dossier JSON -> Markdown / HTML (plan S6). Rendering never calls an LLM.

Both formats are produced from one list of blocks so they cannot drift apart. Every required
section is always present; an empty section carries an explicit sentence saying why.
"""

from __future__ import annotations

import html
import re
from typing import Literal

from sei.models import Dossier, Finding

SECTION_NAMES = [
    "Summary", "Main claims", "Evidence check", "Data and code check", "Reporting gaps",
    "Questions for the authors", "Recommendation",
]

FOOTER = (
    "This review is automated. Each finding is marked with how it was verified (code recomputation, "
    "text comparison, code execution, or model judgment). Findings are discrepancies in the reported "
    "material, not determinations about the authors."
)

Block = tuple[Literal["p", "ul", "h3"], "str | list[str]"]


def _why(d: Dossier) -> str:
    return " ".join(d.assessment_notes) if d.assessment_notes else ""


def _empty(what: str, d: Dossier) -> str:
    """Explicit text for an empty list: what ran, and what could not run (never a bare 'none')."""
    if not d.claim_verdicts:
        return "Not assessed: no checks were completed for this paper."
    return (f"{what} by the checks that could be run. Checks that need a language model, or that were skipped, "
            f"are listed in the assessment notes, so absence here is not evidence of absence.")


def _finding_line(f: Finding) -> str:
    cites = ", ".join(c.locator.canonical for c in f.citations) or "no citation (not run)"
    return (f"{f.finding_id} [{f.severity}; {f.verification_method}; confidence {f.confidence}] "
            f"{f.statement} ({cites})")


def build_sections(d: Dossier, findings: list[Finding]) -> list[tuple[str, list[Block]]]:
    by_id = {f.finding_id: f for f in findings}

    def lines(ids: list[str]) -> list[str]:
        return [_finding_line(by_id[i]) if i in by_id else i for i in ids]

    why = _why(d)
    sections: list[tuple[str, list[Block]]] = []

    sections.append(("Summary", [("p", d.summary)]))

    if d.claims:
        items = [f"{c.claim_id} ({c.kind}): {c.text} [{', '.join(l.canonical for l in c.locators)}]"
                 for c in d.claims]
        sections.append(("Main claims", [("ul", items)]))
    else:
        sections.append(("Main claims", [("p", "No claims were extracted for this paper. " + why)]))

    if d.claim_verdicts:
        items = []
        for v in d.claim_verdicts:
            items.append(f"{v.claim_id}: {v.verdict} (confidence {v.confidence}). {v.rationale}")
            items += [f"\u21b3 {line}" for line in lines(v.finding_ids)]
        sections.append(("Evidence check", [("ul", items)]))
    else:
        sections.append(("Evidence check", [
            ("p", "No claim could be assessed: every claim is Cannot be assessed because no evidence "
                  "check was completed. " + why)]))

    dc = d.data_code_check
    dc_blocks: list[Block] = []
    if dc.verified:
        dc_blocks += [("h3", "Verified"), ("ul", lines(dc.verified))]
    if dc.failed:
        dc_blocks += [("h3", "Failed"), ("ul", lines(dc.failed))]
    if dc.not_run:
        dc_blocks += [("h3", "Could not be run"), ("ul", [f"{n.what}: {n.reason}" for n in dc.not_run])]
    if not dc_blocks:
        dc_blocks = [("p", "No data or code were supplied, so no data or code checks apply.")]
    sections.append(("Data and code check", dc_blocks))

    gaps: list[Block] = [("h3", "Documented problems")]
    gaps.append(("ul", lines(d.reporting_gaps_documented)) if d.reporting_gaps_documented else
                ("p", _empty("No documented problems were identified", d)))
    gaps.append(("h3", "Missing information"))
    gaps.append(("ul", lines(d.reporting_gaps_missing)) if d.reporting_gaps_missing else
                ("p", _empty("No missing information was identified", d)))
    sections.append(("Reporting gaps", gaps))

    if d.author_questions:
        sections.append(("Questions for the authors", [("ul", [
            f"{q.question} (from {', '.join(q.finding_ids)})" for q in d.author_questions])]))
    else:
        sections.append(("Questions for the authors", [
            ("p", "Not assessed: no checks were completed, so no questions were generated."
             if not d.claim_verdicts else
             "No questions for the authors were generated, because no finding or gap supports one.")]))

    r = d.recommendation
    rec = [("p", f"{r.label} (confidence: {r.confidence}).")]
    rec.append(("p", "Driving findings: " + (", ".join(r.drivers) if r.drivers else "none.")))
    if r.reason:
        rec.append(("p", r.reason))
    c = d.coverage
    rec.append(("p", f"Verification coverage: {c.claims_independently_verified} of {c.claims_total} claims "
                     f"independently verified; {c.stat_reports_checked} of {c.stat_reports_parsed} statistical "
                     f"reports recomputed; {c.data_targets_recomputed} of {c.data_targets_planned} data targets "
                     f"recomputed; {c.scripts_run} of {c.scripts_total} scripts run "
                     f"({c.scripts_failed_to_run} failed to run)."))
    sections.append(("Recommendation", rec))
    return sections


def render_markdown(d: Dossier, findings: list[Finding]) -> str:
    out = [f"# Dossier: {d.paper_id}", ""]
    for i, (name, blocks) in enumerate(build_sections(d, findings), start=1):
        out += [f"## {i}. {name}", ""]
        for kind, content in blocks:
            if kind == "p":
                out += [content, ""]
            elif kind == "h3":
                out += [f"### {content}", ""]
            else:
                out += [f"- {item}" for item in content] + [""]
    out += ["---", f"*{FOOTER}*", ""]
    return "\n".join(out)


_LOCATOR = re.compile(r"[A-Za-z0-9_.\-]+/[^\s#()\[\],;<>&]+#[^\s,;()\[\]<>&]+")


def _cite_html(text: str) -> str:
    """Escape paper-derived text and wrap every locator in a span the viewer turns into a highlight link."""
    out, last = [], 0
    for m in _LOCATOR.finditer(text):
        out.append(html.escape(text[last:m.start()]))
        loc = html.escape(m.group(0), quote=True)
        out.append(f'<span class="cite" data-locator="{loc}">{loc}</span>')
        last = m.end()
    out.append(html.escape(text[last:]))
    return "".join(out)


def _page_ref(loc) -> str:
    if loc.kind == "code":
        return f"{loc.file}, lines {loc.line_start} to {loc.line_end}"
    if loc.kind == "data_cell":
        return f"{loc.file}, record {loc.data_row}, column {loc.data_col}"
    return f"{loc.file}, page {loc.page}" if loc.page is not None else loc.file


def _evidence_appendix(d: Dossier, findings: list[Finding]) -> str:
    """Every citation of a verified finding with its page reference and quote, so the file stands alone
    (plan 12.7): a reader can check each statement against the source without the viewer."""
    e = html.escape
    rows = []
    for f in findings:
        if f.status != "verified":
            continue
        for c in f.citations:
            vals = ", ".join(f"{k} = {v:g}" for k, v in (c.values or {}).items())
            rows.append(
                f"<tr><td>{e(f.finding_id)}</td><td>{e(c.role)}</td><td><span class=\"cite\" data-locator=\"{e(c.locator.canonical, quote=True)}\">"
                f"{e(c.locator.canonical)}</span></td><td>{e(_page_ref(c.locator))}</td>"
                f"<td>{e(c.quote or '')}</td><td>{e(vals)}</td></tr>")
    claim_rows = [f"<tr><td>{e(c.claim_id)}</td><td>{e(', '.join(l.canonical for l in c.locators))}</td>"
                  f"<td>{e(', '.join(_page_ref(l) for l in c.locators))}</td><td>{e(c.text)}</td></tr>" for c in d.claims]
    out = ['<section id="evidence-appendix"><h2>Appendix: cited evidence</h2>']
    out.append("<h3>Claims</h3>" + ("<table><tr><th>Claim</th><th>Locator</th><th>Source</th><th>Text</th></tr>"
                                    + "".join(claim_rows) + "</table>" if claim_rows else "<p>No claims were extracted.</p>"))
    out.append("<h3>Citations of verified findings</h3>" + (
        "<table><tr><th>Finding</th><th>Role</th><th>Locator</th><th>Source</th><th>Quote</th><th>Values</th></tr>"
        + "".join(rows) + "</table>" if rows else "<p>No verified finding cites the source.</p>"))
    out.append("</section>")
    return "".join(out)


def render_html(d: Dossier, findings: list[Finding]) -> str:
    e = html.escape
    out = [
        "<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">',
        f"<title>Dossier: {e(d.paper_id)}</title></head><body>", f"<h1>Dossier: {e(d.paper_id)}</h1>",
    ]
    for i, (name, blocks) in enumerate(build_sections(d, findings), start=1):
        out.append(f'<section id="sec-{i}"><h2>{i}. {e(name)}</h2>')
        for kind, content in blocks:
            if kind == "p":
                out.append(f"<p>{_cite_html(content)}</p>")
            elif kind == "h3":
                out.append(f"<h3>{e(content)}</h3>")
            else:
                out.append("<ul>" + "".join(f"<li>{_cite_html(item)}</li>" for item in content) + "</ul>")
        out.append("</section>")
    out.append(_evidence_appendix(d, findings))
    out += [f"<footer><em>{e(FOOTER)}</em></footer>", "</body></html>", ""]
    return "\n".join(out)
