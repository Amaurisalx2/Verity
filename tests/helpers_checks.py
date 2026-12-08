"""Build small SourceIndex objects for the S4a check tests, without a PDF."""

from __future__ import annotations

from sei.checks.view import PaperView
from sei.config import load_config
from sei.ingest.numbers import parse_numbers
from sei.ingest.tables import _label_pair, _shift
from sei.ingest.units import make_unit
from sei.models import Locator, SourceIndex

CFG = load_config()


def _loc(paper_id: str = "T01", **kw) -> Locator:
    return Locator(paper_id=paper_id, file="paper.pdf", **kw)


def index_of(sections: list[tuple[str, str, list[str]]] | None = None,
             tables: list[tuple[str, list[list[str]]]] | None = None, paper_id: str = "T01") -> SourceIndex:
    """`sections`: (token, slug, paragraphs) in order, e.g. ("abstract", "abstract", ["We ..."]).
    `tables`: (table_id, rows) with the first row as header."""
    units = []
    for token, slug, paras in sections or []:
        units.append(make_unit(_loc(paper_id, kind="text", page=1, section=token, para=0), "heading", slug.title(),
                               structured={"slug": slug, "level": 1}))
        for i, text in enumerate(paras, start=1):
            units.append(make_unit(_loc(paper_id, kind="text", page=1, section=token, para=i), "paragraph", text))
    for table_id, rows in tables or []:
        units.append(make_unit(_loc(paper_id, kind="table", page=1, table_id=table_id), "table",
                               "\n".join(" | ".join(r) for r in rows),
                               structured={"caption": f"Table {table_id}.", "rows": rows, "header_rows": 1}))
        header = rows[0]
        for r, row in enumerate(rows, start=1):
            for c, value in enumerate(row, start=1):
                row_label = row[0] if r > 1 else header[0]
                col_header = header[c - 1]
                prefix = f"{row_label} | {col_header} | " if (r > 1 and c > 1) else ""
                text = prefix + value
                nums = [_shift(n, len(prefix)) for n in _label_pair(parse_numbers(value), value, prefix)]
                units.append(make_unit(
                    _loc(paper_id, kind="table_cell", page=1, table_id=table_id, row=r, col=c), "table_cell", text,
                    numbers=nums,
                    structured={"value": value, "row_label": row_label, "column_header": col_header,
                                "alt_value": value, "extractors_agree": True, "vision_transcribed": False}))
    return SourceIndex(paper_id=paper_id, main_pdf="paper.pdf", units=units)


def view_of(**kw) -> PaperView:
    return PaperView(index_of(**kw), CFG)
