"""S1 assembly: SourceIndex for one paper, locator resolution, retrieval index, identifiers (plan S1).

`resolve` is the single way a locator becomes text and highlight boxes. Code ranges and data cells are read
from the paper folder on demand; every other kind is looked up among the indexed units.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from pathlib import Path

import pandas as pd
from pydantic import BaseModel

from sei.config import Config
from sei.ingest.pdf import PdfResult, parse_pdf
from sei.ingest.supplements import index_code_file, profile_data_file
from sei.ingest.worker import parse_pdf_isolated
from sei.models import (
    BBox, Identifier, IngestWarning, Locator, PaperManifest, SourceIndex, SourceUnit, parse_locator,
)


class LocatorNotFound(LookupError):
    """The locator does not resolve to anything in this paper."""


class Resolved(BaseModel):
    locator: Locator
    text: str
    bboxes: list[BBox]
    unit: SourceUnit | None = None


# --- identifiers -----------------------------------------------------------------------------

_DOI = re.compile(r"\b10\.\d{4,9}/[^\s\"<>]+", re.IGNORECASE)
_PATTERNS: list[tuple[str, re.Pattern[str], bool]] = [
    # (type, regex, group-1-is-the-value)
    ("zenodo", re.compile(r"zenodo\.org/(?:records?|deposit)/(\d+)", re.IGNORECASE), True),
    ("zenodo", re.compile(r"10\.5281/zenodo\.(\d+)", re.IGNORECASE), True),
    ("dryad", re.compile(r"\b(10\.5061/dryad\.[\w.]+|datadryad\.org/\S+)", re.IGNORECASE), True),
    ("figshare", re.compile(r"\b(10\.6084/m9\.figshare\.[\w.]+|figshare\.com/\S+)", re.IGNORECASE), True),
    ("osf", re.compile(r"osf\.io/([a-z0-9]{5})\b", re.IGNORECASE), True),
    ("geo", re.compile(r"\b(G(?:SE|DS|SM)\d{3,})\b"), True),
    ("github", re.compile(r"\b(github\.com/[\w.\-]+/[\w.\-]+)", re.IGNORECASE), True),
    ("nct", re.compile(r"\b(NCT\d{8})\b"), True),
]


def _trim(value: str) -> str:
    return value.rstrip(".,;:)]}'\"")


def extract_identifiers(references: list[str], statements: list[tuple[str, str]],
                        body: list[tuple[str, str]] | None = None) -> list[Identifier]:
    """DOIs, repository accessions and trial IDs from the reference list and availability statements. Repository
    addresses (not DOIs) are also taken from the rest of the text, because many papers name their data in the methods."""
    sources = [("references", r) for r in references] + statements
    seen: set[tuple[str, str]] = set()
    out: list[Identifier] = []

    def add(kind: str, value: str, where: str) -> None:
        value = value.upper() if kind in ("geo", "nct") else value.lower()
        if (kind, value) not in seen:
            seen.add((kind, value))
            out.append(Identifier(type=kind, value=value, where=where))  # type: ignore[arg-type]

    for where, text in sources:
        for m in _DOI.finditer(text):
            add("doi", _trim(m.group(0)), where)
        for kind, rx, _ in _PATTERNS:
            for m in rx.finditer(text):
                add(kind, _trim(m.group(1)), where)
    for where, text in body or []:
        for kind, rx, _ in _PATTERNS:
            if kind != "nct":
                for m in rx.finditer(text):
                    add(kind, _trim(m.group(1)), where)
    return out


# --- retrieval -------------------------------------------------------------------------------

_TOKEN = re.compile(r"[a-z0-9]+")


class BM25Index:
    """Plain BM25 over unit text (plan 9.4). Built in memory from a SourceIndex's units."""

    def __init__(self, units: list[SourceUnit], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self._units = units
        self._tf: list[Counter] = [Counter(_TOKEN.findall(u.text.lower())) for u in units]
        self._len = [sum(c.values()) for c in self._tf]
        self._avg = (sum(self._len) / len(units)) if units else 0.0
        df: Counter = Counter()
        for c in self._tf:
            df.update(c.keys())
        n = len(units)
        self._idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}

    def search(self, query: str, k: int = 15, kinds: set[str] | None = None) -> list[tuple[str, float]]:
        terms = _TOKEN.findall(query.lower())
        scored: list[tuple[str, float]] = []
        for u, tf, ln in zip(self._units, self._tf, self._len):
            if kinds is not None and u.kind not in kinds:
                continue
            if (u.structured or {}).get("instruction_like"):
                continue
            s = 0.0
            for t in terms:
                f = tf.get(t, 0)
                if f:
                    s += self._idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * ln / (self._avg or 1)))
            if s > 0:
                scored.append((u.unit_id, s))
        scored.sort(key=lambda x: -x[1])
        return scored[:k]


# --- assembly --------------------------------------------------------------------------------

def _safe_file(root: Path, rel: str) -> Path:
    base = root.resolve()
    p = (base / rel).resolve()
    if not p.is_relative_to(base) or not p.is_file():
        raise LocatorNotFound(f"file not available in the paper folder: {rel}")
    return p


def _read_text(path: Path) -> str:
    return path.read_bytes().decode("utf-8", errors="replace")


def build_index(pm: PaperManifest, cfg: Config, *, isolated: bool = True) -> SourceIndex:
    """Index every readable file of one paper. A failing file adds a warning and never aborts the paper."""
    root = Path(pm.root)
    idx = SourceIndex(paper_id=pm.paper_id, main_pdf=pm.main_pdf)
    units: list[SourceUnit] = []
    refs: list[str] = []
    warnings: list[IngestWarning] = []
    parse = parse_pdf_isolated if isolated else parse_pdf

    if pm.main_pdf is None:
        warnings.append(IngestWarning(code="no_main_pdf", message="no main PDF was found in the paper folder"))

    for f in pm.files:
        if f.status != "ok":
            warnings.append(IngestWarning(code="unreadable_file", file=f.path,
                                          message=f"{f.path} was not read: {f.reason}"))
            continue
        if f.cls in ("paper_pdf", "supp_pdf"):
            try:
                res: PdfResult = parse(root / f.path, pm.paper_id, f.path, cfg, is_main=f.cls == "paper_pdf")
            except Exception as exc:  # noqa: BLE001 - any parser failure (including WorkerError) is data
                warnings.append(IngestWarning(code="pdf_parse_failed", file=f.path,
                                              message=f"{f.path} could not be parsed: {str(exc)[:300]}"))
                continue
            units += res.units
            refs += res.references
            warnings += res.warnings
            idx.page_counts[f.path] = res.page_count
        elif f.cls == "code":
            try:
                code_units, code_warnings = index_code_file(pm.paper_id, f.path, _read_text(root / f.path))
            except OSError as exc:
                warnings.append(IngestWarning(code="unreadable_file", file=f.path, message=str(exc)))
                continue
            units += code_units
            warnings += code_warnings
        elif f.cls == "data" and f.sha256:
            idx.data_profiles.append(profile_data_file(root, f.path, f.sha256))

    statements = [(u.unit_id, u.text) for u in units
                  if u.kind in ("paragraph", "caption") and u.locator.section
                  and u.locator.section.startswith(("data-availability", "code-availability"))]
    idx.units = units
    idx.references = refs
    body = [(u.unit_id, u.text) for u in units if u.kind in ("paragraph", "caption") and u.locator.kind != "code"]
    idx.identifiers = extract_identifiers(refs, statements, body)
    idx.ingest_warnings = warnings
    return idx


# --- resolve ---------------------------------------------------------------------------------

def _data_cell(path: Path, row: int, col: str) -> str:
    ext = path.suffix.lower()
    try:
        df = (pd.read_csv(path, dtype=str, keep_default_na=False) if ext == ".csv"
              else pd.read_csv(path, sep="\t", dtype=str, keep_default_na=False) if ext == ".tsv"
              else pd.read_excel(path, dtype=str).fillna("") if ext == ".xlsx"
              else pd.read_json(path, dtype=False).astype(str))
    except Exception as exc:  # noqa: BLE001
        raise LocatorNotFound(f"data file unreadable: {exc}") from exc
    if col not in df.columns:
        raise LocatorNotFound(f"no column {col!r} in {path.name}")
    if not 1 <= row <= len(df):
        raise LocatorNotFound(f"row {row} outside 1..{len(df)} in {path.name}")
    return str(df[col].iloc[row - 1])


def resolve(index: SourceIndex, paper_root: Path, locator: Locator | str) -> Resolved:
    """Text and highlight boxes for a locator. Data rows are 1-indexed record numbers (header excluded).

    Raises LocatorNotFound when the locator addresses nothing that exists in this paper."""
    try:
        loc = parse_locator(locator) if isinstance(locator, str) else locator
    except ValueError as exc:
        raise LocatorNotFound(str(exc)) from exc
    if loc.paper_id != index.paper_id:
        raise LocatorNotFound(f"locator belongs to paper {loc.paper_id}, not {index.paper_id}")
    if loc.kind == "code":
        path = _safe_file(paper_root, loc.file)
        lines = _read_text(path).split("\n")
        if lines and lines[-1] == "":
            lines.pop()
        s, e = loc.line_start, loc.line_end
        if e > len(lines):
            raise LocatorNotFound(f"lines {s}-{e} beyond the {len(lines)} lines of {loc.file}")
        return Resolved(locator=loc, text="\n".join(lines[s - 1:e]), bboxes=[])
    if loc.kind == "data_cell":
        path = _safe_file(paper_root, loc.file)
        return Resolved(locator=loc, text=_data_cell(path, loc.data_row, loc.data_col), bboxes=[])
    unit = index.get_unit(loc.canonical)
    if unit is None:
        raise LocatorNotFound(f"no unit {loc.canonical}")
    return Resolved(locator=unit.locator, text=unit.text, bboxes=unit.locator.bboxes, unit=unit)
