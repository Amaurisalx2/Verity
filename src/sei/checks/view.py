"""PaperView: the parsed material the deterministic checks work on (plan section 7).

Built once per paper from the source index. It never calls a model and never guesses: a table cell is only
treated as a group summary when its row or column resolves to a stated sample size.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sei.config import Config
from sei.models import SourceIndex, SourceUnit
from sei.models.source import ParsedNumber

STAT_LABELS = {"t", "F", "chi2", "z", "r"}

_DECIMALS = re.compile(r"\.(\d+)")
_MEAN_SD_VAL = re.compile(r"^\s*([-+]?\d*\.?\d+)\s*(?:\(\s*(\d*\.?\d+)\s*\)|±\s*(\d*\.?\d+))\s*$")
_CNT_PCT_VAL = re.compile(r"^\s*(\d+)\s*\(\s*(\d*\.?\d+)\s*(%?)\s*\)\s*$")
_N_HEADER = re.compile(r"^\(?n\)?$|^n\s*\(.*\)$|^sample size$|^no\.? of (participants|subjects)$|^participants$",
                       re.IGNORECASE)
_GROUP_WORDS = re.compile(r"\b(group|arm|condition|cohort)\b", re.IGNORECASE)
_EXCLUSION = re.compile(r"\bexclu(?:ded|sions?|sion criteria)\b|dropped out|drop-?outs?|attrition|lost to follow|"
                        r"withdr[ae]w|withdrawn|missing data|did not complete|were not analy[sz]ed|"
                        r"complete[- ]case|per[- ]protocol", re.IGNORECASE)
_ONE_SIDED = re.compile(r"\bone[- ]?(?:sided|tailed)\b|\b1[- ]tailed\b|\bdirectional hypothesis\b", re.IGNORECASE)
_ALPHA = re.compile(r"(?:\balpha|α)\s*(?:level\s*)?(?:=|of|:|was set (?:at|to))?\s*(0?\.\d+)|"
                    r"significance level (?:of|was set (?:at|to)|at)\s*(0?\.\d+)", re.IGNORECASE)


def norm_label(label: str) -> str:
    return re.sub(r"\s+", " ", _GROUP_WORDS.sub("", label.lower()).strip(" :")).strip()


def decimals_of(token: str) -> int:
    m = _DECIMALS.search(token)
    return len(m.group(1)) if m else 0


@dataclass
class Num:
    """A number read from a table cell value."""
    value: float
    decimals: int
    raw: str


@dataclass
class Cell:
    unit: SourceUnit
    row: int
    col: int
    value: str
    row_label: str
    column_header: str
    is_header: bool


@dataclass
class Table:
    table_id: str
    page: int
    unit: SourceUnit | None
    caption: str
    header_rows: int
    cells: dict[tuple[int, int], Cell] = field(default_factory=dict)

    def data_cells(self) -> list[Cell]:
        return [c for c in self.cells.values() if not c.is_header]

    def row(self, r: int) -> list[Cell]:
        return sorted((c for (rr, _), c in self.cells.items() if rr == r), key=lambda c: c.col)


@dataclass
class StatReport:
    unit: SourceUnit
    stat: ParsedNumber
    p: ParsedNumber | None


@dataclass
class Summary:
    """Mean and SD of one group on one outcome, with the sample size that goes with it."""
    cell: Cell
    group: str
    outcome: str
    n: int
    n_cells: list[Cell]
    mean: Num
    sd: Num


def _num(token: str) -> Num:
    return Num(value=float(token), decimals=decimals_of(token), raw=token)


def cell_mean_sd(cell: Cell) -> tuple[Num, Num] | None:
    """(mean, sd) when the cell reads 'x (y)' or 'x ± y' and its labels say mean/SD."""
    m = _MEAN_SD_VAL.match(cell.value)
    if not m:
        return None
    hint = f"{cell.column_header} {cell.row_label}"
    if not re.search(r"\bmean\b|\bm\b|\bsd\b|±|\bs\.d\.", hint, re.IGNORECASE):
        return None
    if re.search(r"%|\bn\b", cell.column_header, re.IGNORECASE) and "mean" not in hint.lower():
        return None
    return _num(m.group(1)), _num(m.group(2) or m.group(3))


def cell_count_pct(cell: Cell) -> tuple[Num, Num] | None:
    """(count, percentage) for cells like '22 (73.3%)'."""
    m = _CNT_PCT_VAL.match(cell.value)
    if not m:
        return None
    hint = f"{cell.column_header} {cell.row_label}"
    if not (m.group(3) or "%" in hint):
        return None
    return _num(m.group(1)), _num(m.group(2))


def cell_int(cell: Cell) -> int | None:
    v = cell.value.strip().replace(",", "")
    return int(v) if re.fullmatch(r"\d+", v) else None


class PaperView:
    def __init__(self, index: SourceIndex, cfg: Config):
        self.index, self.cfg = index, cfg
        self.units = [u for u in index.units if u.locator.kind not in ("code", "data_cell")]
        self.text_units = [u for u in self.units if u.kind in ("paragraph", "caption")]
        self.full_text = "\n".join(u.text for u in self.text_units)
        self.section_slug = {u.locator.section: str((u.structured or {}).get("slug") or "")
                             for u in index.units if u.kind == "heading" and u.locator.section}
        self.tables = self._build_tables()
        self.alpha_source = self._alpha_source()
        self.alpha = self._alpha()
        self.has_exclusions = bool(_EXCLUSION.search(self.full_text))
        self.one_sided_stated = bool(_ONE_SIDED.search(self.full_text))
        self.group_n = self._group_n()
        self.summaries = self._summaries()
        self.stats = self._stats()

    # -- construction ---------------------------------------------------------------------------

    def _alpha_source(self) -> tuple[SourceUnit, ParsedNumber] | None:
        """The unit and number where the paper states its significance level, if it does."""
        for u in self.text_units:
            m = _ALPHA.search(u.text)
            if not m:
                continue
            g = 1 if m.group(1) else 2
            n = next((x for x in u.numbers if x.span == m.span(g)), None)
            if n is not None and 0 < n.value < 1:
                return u, n
        return None

    def _alpha(self) -> float:
        if self.alpha_source is not None:
            return self.alpha_source[1].value
        return self.cfg.checks.default_alpha

    def _build_tables(self) -> list[Table]:
        tables: dict[tuple[int, str], Table] = {}
        for u in self.units:
            if u.kind == "table":
                st = u.structured or {}
                tables[(u.locator.page or 0, u.locator.table_id or "")] = Table(
                    table_id=u.locator.table_id or "", page=u.locator.page or 0, unit=u,
                    caption=str(st.get("caption") or ""), header_rows=int(st.get("header_rows") or 1))
        for u in self.units:
            if u.kind != "table_cell":
                continue
            key = (u.locator.page or 0, u.locator.table_id or "")
            t = tables.setdefault(key, Table(table_id=key[1], page=key[0], unit=None, caption="", header_rows=1))
            st = u.structured or {}
            r, c = u.locator.row or 0, u.locator.col or 0
            t.cells[(r, c)] = Cell(unit=u, row=r, col=c, value=str(st.get("value", u.text)),
                                   row_label=str(st.get("row_label", "")),
                                   column_header=str(st.get("column_header", "")), is_header=r <= t.header_rows)
        return list(tables.values())

    def _group_n(self) -> dict[str, list[tuple[int, Cell]]]:
        reg: dict[str, list[tuple[int, Cell]]] = {}
        for t in self.tables:
            for cell in t.data_cells():
                if not _N_HEADER.match(cell.column_header.strip()):
                    continue
                n = cell_int(cell)
                label = norm_label(cell.row_label)
                if n is None or not label or label in ("total", "overall", "all", "all participants"):
                    continue
                reg.setdefault(label, []).append((n, cell))
        return reg

    def resolve_n(self, label: str) -> tuple[int, list[Cell]] | None:
        """Sample size of a named group when every table that states it agrees; otherwise None."""
        entries = self.group_n.get(norm_label(label))
        if not entries or len({n for n, _ in entries}) != 1:
            return None
        return entries[0][0], [c for _, c in entries[:1]]

    def _summaries(self) -> list[Summary]:
        out: list[Summary] = []
        for t in self.tables:
            for cell in t.data_cells():
                ms = cell_mean_sd(cell)
                if ms is None:
                    continue
                # Rows as groups: the sample size sits in the same row or is stated for the row label.
                n_cell = next((c for c in t.row(cell.row) if _N_HEADER.match(c.column_header.strip())
                               and cell_int(c) is not None), None)
                if n_cell is not None:
                    out.append(Summary(cell, cell.row_label, cell.column_header, cell_int(n_cell) or 0,
                                       [n_cell], *ms))
                    continue
                for group, outcome in ((cell.row_label, cell.column_header), (cell.column_header, cell.row_label)):
                    res = self.resolve_n(group)
                    if res:
                        out.append(Summary(cell, group, outcome, res[0], res[1], *ms))
                        break
        return out

    def _stats(self) -> list[StatReport]:
        out: list[StatReport] = []
        for u in self.units:
            if u.kind not in ("paragraph", "caption", "table_cell"):
                continue
            nums = u.numbers
            for i, n in enumerate(nums):
                if n.label not in STAT_LABELS:
                    continue
                p = None
                for m in nums[i + 1:]:
                    if m.label in STAT_LABELS:
                        break
                    if m.label == "p" and m.span[0] - n.span[1] <= 80:
                        p = m
                        break
                out.append(StatReport(u, n, p))
        return out

    # -- helpers --------------------------------------------------------------------------------

    def slug_of(self, unit: SourceUnit) -> str:
        """Slug of the section a text unit belongs to ('abstract', 'results', ...), or ''."""
        return self.section_slug.get(unit.locator.section or "", "")

    def sentence_around(self, unit: SourceUnit, start: int, end: int) -> tuple[int, int]:
        """Character range of the sentence of `unit` containing [start, end)."""
        text = unit.text
        s = max((text.rfind(sep, 0, start) for sep in (". ", "? ", "! ", "\n")), default=-1)
        e_candidates = [text.find(sep, end) for sep in (". ", "? ", "! ", "\n")]
        e_candidates = [x for x in e_candidates if x != -1]
        return (s + 2 if s != -1 else 0), (min(e_candidates) + 1 if e_candidates else len(text))
