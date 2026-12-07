"""Sample-size mentions: what the paper says about N, and where (used by K-A01 and K-S05).

Only mentions that code can attribute with confidence are collected: capital `N = x`, an enrolment verb with
a count and a noun ("randomized 60 adults"), a "Total" row of an `n` column, and the sum of the group sizes
in one table. A lower-case `n = x` is a group or subgroup size and is never treated as the total.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sei.checks.view import Cell, PaperView
from sei.models import SourceUnit
from sei.models.source import ParsedNumber

_NOUNS = (r"adults|participants|patients|subjects|individuals|children|people|women|men|students|volunteers|"
          r"respondents|employees|workers|mice|rats|animals|families|households")
_TOTAL_PATTERNS = [
    re.compile(r"\bN\s*=\s*(\d{1,3}(?:,\d{3})+|\d+)"),
    re.compile(rf"\b(?:randomi[sz]ed|enrolled|recruited|analy[sz]ed|included|allocated|assigned)\s+"
               rf"(\d{{1,3}}(?:,\d{{3}})+|\d+)\s+(?:{_NOUNS})\b", re.IGNORECASE),
    re.compile(rf"\btotal of (\d{{1,3}}(?:,\d{{3}})+|\d+)\s+(?:{_NOUNS})\b", re.IGNORECASE),
]
_PER_GROUP = re.compile(r"(\d{1,3}(?:,\d{3})+|\d+)\s+(?:participants\s+|patients\s+|subjects\s+)?"
                        r"(?:per|in each|for each)\s+(?:group|arm|condition)\b", re.IGNORECASE)


@dataclass
class NMention:
    value: int
    unit: SourceUnit | None = None
    num: ParsedNumber | None = None  # the parsed number in `unit` (running text)
    cells: list[Cell] | None = None  # table cells the value comes from
    source: str = "text"  # text | table_total_row | table_sum


def _number_at(unit: SourceUnit, span: tuple[int, int]) -> ParsedNumber | None:
    return next((n for n in unit.numbers if n.span == span), None)


def _int(token: str) -> int:
    return int(token.replace(",", ""))


def total_mentions(view: PaperView) -> list[NMention]:
    out: list[NMention] = []
    for u in view.text_units:
        seen: set[tuple[int, int]] = set()
        for pat in _TOTAL_PATTERNS:
            for m in pat.finditer(u.text):
                span = m.span(1)
                num = _number_at(u, span)
                if num is not None and span not in seen:
                    seen.add(span)
                    out.append(NMention(_int(m.group(1)), unit=u, num=num))
    for t in view.tables:
        group_cells: list[Cell] = []
        for cell in t.data_cells():
            if not re.fullmatch(r"\(?n\)?|n\s*\(.*\)|sample size", cell.column_header.strip(), re.IGNORECASE):
                continue
            if not re.fullmatch(r"\d+", cell.value.strip().replace(",", "")):
                continue
            label = cell.row_label.strip().lower()
            if label in ("total", "overall", "all", "all participants"):
                out.append(NMention(_int(cell.value.strip()), cells=[cell], source="table_total_row"))
            elif label:
                group_cells.append(cell)
        if len(group_cells) >= 2:
            out.append(NMention(sum(_int(c.value.strip()) for c in group_cells), cells=group_cells,
                                source="table_sum"))
    return out


def per_group_mentions(view: PaperView) -> list[NMention]:
    out: list[NMention] = []
    for u in view.text_units:
        for m in _PER_GROUP.finditer(u.text):
            num = _number_at(u, m.span(1))
            if num is not None:
                out.append(NMention(_int(m.group(1)), unit=u, num=num))
    return out


def consensus_total(view: PaperView) -> int | None:
    """The one total N the paper states, or None when it states none or states conflicting ones."""
    values = {m.value for m in total_mentions(view)}
    return next(iter(values)) if len(values) == 1 else None
