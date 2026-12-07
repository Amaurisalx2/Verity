"""Table extraction with two independent extractors (plan S1 step 3).

pdfplumber and PyMuPDF's `find_tables` each read the page. The result with the more consistent
column counts is primary; the other is kept for the parser-agreement guard of S5 and for per-cell
agreement. (The plan names Camelot as the second extractor; PyMuPDF replaces it because Camelot needs
Ghostscript and OpenCV. See PROGRESS.md.)

Coordinates are PyMuPDF page coordinates: points, origin top-left, y grows downward.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from sei.ingest.numbers import parse_numbers
from sei.ingest.units import make_unit
from sei.models import BBox, Locator, SourceUnit
from sei.models.source import ParsedNumber

BBoxT = tuple[float, float, float, float]


@dataclass
class RawTable:
    bbox: BBoxT
    grid: list[list[str]]
    cell_bboxes: list[list[BBoxT | None]]
    extractor: str
    alt_grid: list[list[str]] | None = None
    alt_extractor: str | None = None
    agree: bool | None = None  # None: only one extractor found this table
    cell_agree: list[list[bool]] | None = None
    confidence: float = 0.7
    caption: str | None = None
    table_id: str | None = None


def _norm(s: object) -> str:
    return " ".join(str(s).split()) if s is not None else ""


def _iou(a: BBoxT, b: BBoxT) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _consistency(grid: list[list[str]]) -> float:
    """Fraction of rows whose column count equals the modal column count."""
    if not grid:
        return 0.0
    counts = Counter(len(r) for r in grid)
    return counts.most_common(1)[0][1] / len(grid)


def _filled(grid: list[list[str]]) -> float:
    cells = [c for r in grid for c in r]
    return sum(1 for c in cells if c) / len(cells) if cells else 0.0


def _from_plumber(page) -> list[RawTable]:
    out: list[RawTable] = []
    for t in page.find_tables():
        grid = [[_norm(c) for c in row] for row in t.extract()]
        boxes = [[tuple(c) if c else None for c in row.cells] for row in t.rows]
        out.append(RawTable(bbox=tuple(t.bbox), grid=grid, cell_bboxes=boxes, extractor="pdfplumber"))
    return out


def _from_pymupdf(page) -> list[RawTable]:
    out: list[RawTable] = []
    for t in page.find_tables().tables:
        grid = [[_norm(c) for c in row] for row in t.extract()]
        boxes = [[tuple(c) if c else None for c in row.cells] for row in t.rows]
        out.append(RawTable(bbox=tuple(t.bbox), grid=grid, cell_bboxes=boxes, extractor="pymupdf"))
    return out


def _usable(t: RawTable) -> bool:
    return len(t.grid) >= 2 and max((len(r) for r in t.grid), default=0) >= 2 and _filled(t.grid) >= 0.6


def _merge(a: RawTable, b: RawTable) -> RawTable:
    """a: pdfplumber result, b: PyMuPDF result for the same region."""
    ka = (_consistency(a.grid), sum(1 for r in a.grid for c in r if c))
    kb = (_consistency(b.grid), sum(1 for r in b.grid for c in r if c))
    primary, alt = (b, a) if kb > ka else (a, b)
    primary.alt_grid, primary.alt_extractor = alt.grid, alt.extractor
    same_shape = (len(primary.grid) == len(alt.grid)
                  and all(len(r1) == len(r2) for r1, r2 in zip(primary.grid, alt.grid)))
    if same_shape:
        primary.cell_agree = [[c1 == c2 for c1, c2 in zip(r1, r2)] for r1, r2 in zip(primary.grid, alt.grid)]
        primary.agree = all(all(r) for r in primary.cell_agree)
        primary.confidence = 0.95 if primary.agree else 0.7
    else:
        primary.agree = False
        primary.confidence = 0.6
    return primary


def extract_page_tables(plumber_page, mupdf_page) -> list[RawTable]:
    """Tables on one page. A failure in one extractor degrades to the other, never raises."""
    pl: list[RawTable] = []
    mu: list[RawTable] = []
    try:
        pl = _from_plumber(plumber_page) if plumber_page is not None else []
    except Exception:
        pl = []
    try:
        mu = _from_pymupdf(mupdf_page)
    except Exception:
        mu = []
    pl = [t for t in pl if _usable(t)]
    mu = [t for t in mu if _usable(t)]
    used: set[int] = set()
    result: list[RawTable] = []
    for a in pl:
        best = max(((_iou(a.bbox, b.bbox), i) for i, b in enumerate(mu) if i not in used), default=(0.0, -1))
        if best[0] >= 0.5:
            used.add(best[1])
            result.append(_merge(a, mu[best[1]]))
        else:
            result.append(a)
    result += [b for i, b in enumerate(mu) if i not in used]
    return sorted(result, key=lambda t: (t.bbox[1], t.bbox[0]))


# --- units -----------------------------------------------------------------------------------

_PAIR = re.compile(r"^\s*(?:[-+\u2212]?[\d.,]+)\s*\(\s*(?:[-+\u2212]?[\d.,]+)\s*%?\s*\)\s*$")


def _label_pair(numbers: list[ParsedNumber], value: str, hint: str) -> list[ParsedNumber]:
    """Label 'x (y)' cells as mean/sd or n/pct when the header or row label says which."""
    if len(numbers) < 2 or not _PAIR.match(value):
        return numbers
    h = hint.lower()
    if "mean" in h and "sd" in h:
        labels = ("mean", "sd")
    elif "n (%)" in h or "n(%)" in h:
        labels = ("count", "pct")
    else:
        return numbers
    out = list(numbers)
    out[0] = out[0].model_copy(update={"label": labels[0]})
    second = {"label": labels[1]}
    if labels[1] == "pct":
        second["unit"] = "%"
    out[1] = out[1].model_copy(update=second)
    return out


def _shift(n: ParsedNumber, offset: int) -> ParsedNumber:
    return n.model_copy(update={"span": (n.span[0] + offset, n.span[1] + offset)})


def build_table_units(paper_id: str, file: str, page: int, printed_page: str | None, table_id: str,
                      raw: RawTable, parent_id: str | None, confidence_cap: float = 1.0) -> list[SourceUnit]:
    """One `table` unit plus one `table_cell` unit per non-empty cell. Rows and columns are 1-indexed;
    row 1 is the header row and column 1 holds row labels."""
    base = dict(paper_id=paper_id, file=file, page=page, printed_page=printed_page, table_id=table_id)
    conf = min(raw.confidence, confidence_cap)
    tloc = Locator(kind="table", bboxes=[BBox(page=page, x0=raw.bbox[0], y0=raw.bbox[1],
                                              x1=raw.bbox[2], y1=raw.bbox[3])], **base)
    rows_text = [" | ".join(r) for r in raw.grid]
    text = ("\n".join(([raw.caption] if raw.caption else []) + rows_text))
    structured = {
        "caption": raw.caption, "rows": raw.grid, "n_rows": len(raw.grid),
        "n_cols": max((len(r) for r in raw.grid), default=0), "header_rows": 1,
        "extractor": raw.extractor, "alt_extractor": raw.alt_extractor, "alt_rows": raw.alt_grid,
        "extractors_agree": raw.agree, "vision_transcribed": False,
    }
    units = [make_unit(tloc, "table", text, parent_id=parent_id, structured=structured, confidence=conf,
                       numbers=[])]
    header = raw.grid[0] if raw.grid else []
    dims_ok = (len(raw.cell_bboxes) == len(raw.grid)
               and all(len(a) == len(b) for a, b in zip(raw.cell_bboxes, raw.grid)))
    for ri, row in enumerate(raw.grid, start=1):
        for ci, value in enumerate(row, start=1):
            if not value:
                continue
            if ri > 1 and ci > 1:
                label = row[0] if row else ""
                col = header[ci - 1] if ci - 1 < len(header) else ""
                prefix = f"{label} | {col} | "
            else:
                prefix = ""
            cell_text = prefix + value
            nums = [_shift(n, len(prefix)) for n in _label_pair(parse_numbers(value), value,
                                                                f"{prefix}") ]
            cb = raw.cell_bboxes[ri - 1][ci - 1] if dims_ok else None
            box = cb or raw.bbox
            loc = Locator(kind="table_cell", row=ri, col=ci,
                          bboxes=[BBox(page=page, x0=box[0], y0=box[1], x1=box[2], y1=box[3])], **base)
            agrees = raw.cell_agree[ri - 1][ci - 1] if raw.cell_agree else None
            cell_conf = conf if agrees in (None, True) else min(conf, 0.5)
            alt_value = None
            if raw.alt_grid and ri - 1 < len(raw.alt_grid) and ci - 1 < len(raw.alt_grid[ri - 1]):
                alt_value = raw.alt_grid[ri - 1][ci - 1]
            units.append(make_unit(
                loc, "table_cell", cell_text, parent_id=tloc.canonical, confidence=cell_conf, numbers=nums,
                structured={"value": value, "row_label": row[0], "column_header": header[ci - 1]
                            if ci - 1 < len(header) else "", "alt_value": alt_value,
                            "extractors_agree": agrees, "vision_transcribed": False}))
    return units
