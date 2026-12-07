"""Locator: a stable address into a paper's source material (plan 5.1).

The canonical string is always generated from the structured fields by
`canonical_string`; it is never hand-written. `parse_locator` is its inverse.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, model_validator

LocatorKind = Literal["text", "table", "table_cell", "figure", "code", "data_cell", "supp_text"]

_TOKEN = r"[A-Za-z0-9_.\-]+"
_PAPER_ID_RE = re.compile(rf"^{_TOKEN}$")
_SECTION_RE = re.compile(rf"^{_TOKEN}$")
_ID_RE = re.compile(rf"^{_TOKEN}$")


class BBox(BaseModel):
    """Page-scoped PDF rectangle, used to draw highlights."""

    page: int
    x0: float
    y0: float
    x1: float
    y1: float


class Locator(BaseModel):
    paper_id: str
    kind: LocatorKind
    file: str  # "paper.pdf" or a path relative to the paper folder, forward slashes
    page: int | None = None  # physical PDF page, 1-indexed
    printed_page: str | None = None  # label printed on the page, if different
    section: str | None = None  # "s3.2" style path
    para: int | None = None
    table_id: str | None = None
    row: int | None = None
    col: int | None = None
    figure_id: str | None = None
    line_start: int | None = None
    line_end: int | None = None
    data_row: int | None = None
    data_col: str | None = None
    bboxes: list[BBox] = []
    canonical: str = ""  # generated; a mismatching value is rejected

    @model_validator(mode="after")
    def _fill_canonical(self) -> "Locator":
        expected = canonical_string(self)
        if self.canonical and self.canonical != expected:
            raise ValueError(f"canonical {self.canonical!r} does not match fields ({expected!r})")
        self.canonical = expected
        return self


def _require(cond: bool, message: str) -> None:
    if not cond:
        raise ValueError(message)


def canonical_string(loc: Locator) -> str:
    """Generate the canonical string form from the structured fields."""
    _require(bool(_PAPER_ID_RE.match(loc.paper_id)), f"invalid paper_id {loc.paper_id!r}")
    _require(bool(loc.file) and "#" not in loc.file and not loc.file.startswith("/"),
             f"invalid file {loc.file!r}")
    _require(".." not in loc.file.split("/") and "\\" not in loc.file, f"invalid file {loc.file!r}")
    head = f"{loc.paper_id}/{loc.file}"
    k = loc.kind
    if k == "text":
        _require(loc.page is not None and loc.section is not None and loc.para is not None,
                 "text locator needs page, section, para")
        _require(bool(_SECTION_RE.match(loc.section)), f"invalid section {loc.section!r}")
        return f"{head}#p{loc.page}/{loc.section}/para{loc.para}"
    if k == "supp_text":
        _require(loc.page is not None and loc.para is not None, "supp_text locator needs page, para")
        return f"{head}#p{loc.page}/para{loc.para}"
    if k in ("table", "table_cell"):
        _require(loc.page is not None and loc.table_id is not None, "table locator needs page, table_id")
        _require(bool(_ID_RE.match(loc.table_id)), f"invalid table_id {loc.table_id!r}")
        base = f"{head}#p{loc.page}/table{loc.table_id}"
        if k == "table":
            return base
        _require(loc.row is not None and loc.col is not None, "table_cell locator needs row, col")
        return f"{base}/r{loc.row}c{loc.col}"
    if k == "figure":
        _require(loc.page is not None and loc.figure_id is not None, "figure locator needs page, figure_id")
        _require(bool(_ID_RE.match(loc.figure_id)), f"invalid figure_id {loc.figure_id!r}")
        return f"{head}#p{loc.page}/fig{loc.figure_id}"
    if k == "code":
        _require(loc.line_start is not None and loc.line_end is not None, "code locator needs line range")
        _require(1 <= loc.line_start <= loc.line_end, "code line range must be 1-indexed and ordered")
        return f"{head}#L{loc.line_start}-{loc.line_end}"
    if k == "data_cell":
        _require(loc.data_row is not None and bool(loc.data_col), "data_cell locator needs data_row, data_col")
        return f"{head}#r{loc.data_row}/{loc.data_col}"
    raise ValueError(f"unknown locator kind {k!r}")  # pragma: no cover


_RE_TEXT = re.compile(rf"^p(\d+)/({_TOKEN})/para(\d+)$")
_RE_SUPP = re.compile(r"^p(\d+)/para(\d+)$")
_RE_CELL = re.compile(rf"^p(\d+)/table({_TOKEN})/r(\d+)c(\d+)$")
_RE_TABLE = re.compile(rf"^p(\d+)/table({_TOKEN})$")
_RE_FIG = re.compile(rf"^p(\d+)/fig({_TOKEN})$")
_RE_CODE = re.compile(r"^L(\d+)-(\d+)$")
_RE_DATA = re.compile(r"^r(\d+)/(.+)$")


def parse_locator(text: str) -> Locator:
    """Inverse of `canonical_string`. Raises ValueError on anything malformed."""
    if text.count("#") != 1:
        raise ValueError(f"locator must contain exactly one '#': {text!r}")
    path, frag = text.split("#")
    paper_id, sep, file = path.partition("/")
    if not sep or not file:
        raise ValueError(f"locator needs '<paper>/<file>': {text!r}")
    base = {"paper_id": paper_id, "file": file}
    if m := _RE_CODE.match(frag):
        loc = Locator(kind="code", line_start=int(m[1]), line_end=int(m[2]), **base)
    elif m := _RE_DATA.match(frag):
        loc = Locator(kind="data_cell", data_row=int(m[1]), data_col=m[2], **base)
    elif m := _RE_CELL.match(frag):
        loc = Locator(kind="table_cell", page=int(m[1]), table_id=m[2], row=int(m[3]), col=int(m[4]), **base)
    elif m := _RE_TEXT.match(frag):
        loc = Locator(kind="text", page=int(m[1]), section=m[2], para=int(m[3]), **base)
    elif m := _RE_SUPP.match(frag):
        loc = Locator(kind="supp_text", page=int(m[1]), para=int(m[2]), **base)
    elif m := _RE_TABLE.match(frag):
        loc = Locator(kind="table", page=int(m[1]), table_id=m[2], **base)
    elif m := _RE_FIG.match(frag):
        loc = Locator(kind="figure", page=int(m[1]), figure_id=m[2], **base)
    else:
        raise ValueError(f"unrecognized locator fragment {frag!r}")
    if loc.canonical != text:
        raise ValueError(f"locator is not in canonical form: {text!r} (expected {loc.canonical!r})")
    return loc
