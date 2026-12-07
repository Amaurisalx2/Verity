"""Supplement indexing (plan S1 step 7): code files into line-ranged units, data files into profiles.

Data cells are not materialised as units; `resolve` reads them on demand. Supplementary PDFs go through
the same PDF path as the main paper (ingest/pdf.py).
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pandas as pd

from sei.ingest.units import make_unit
from sei.models import Locator, SourceUnit
from sei.models.source import ColumnProfile, DataProfile, IngestWarning

_R_FUNC = re.compile(r"^\s*(?P<name>[A-Za-z_.][\w.]*)\s*(?:<-|=)\s*function\s*\(")


def _code_unit(paper_id: str, rel: str, lines: list[str], start: int, end: int, *, type_: str,
               name: str | None, language: str) -> SourceUnit:
    loc = Locator(paper_id=paper_id, kind="code", file=rel, line_start=start, line_end=end)
    return make_unit(loc, "code_block", "\n".join(lines[start - 1:end]),
                     structured={"type": type_, "name": name, "language": language})


def _attach_comments(lines: list[str], start: int) -> int:
    """Extend `start` upward over comment-only lines that sit directly above it (no blank line between)."""
    while start > 1 and lines[start - 2].lstrip().startswith("#"):
        start -= 1
    return start


def _blank_blocks(lines: list[str], lo: int, hi: int) -> list[tuple[int, int]]:
    """Maximal runs of non-blank lines within [lo, hi] (1-indexed, inclusive)."""
    blocks, start = [], None
    for i in range(lo, hi + 1):
        if lines[i - 1].strip():
            start = i if start is None else start
        elif start is not None:
            blocks.append((start, i - 1))
            start = None
    if start is not None:
        blocks.append((start, hi))
    return blocks


def _python_units(paper_id: str, rel: str, lines: list[str], tree: ast.Module) -> list[SourceUnit]:
    units: list[SourceUnit] = []
    run: tuple[int, int] | None = None

    def flush() -> None:
        nonlocal run
        if run:
            units.append(_code_unit(paper_id, rel, lines, run[0], run[1], type_="module", name=None,
                                    language="python"))
            run = None

    for node in tree.body:
        start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
        end = node.end_lineno or node.lineno
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            flush()
            start = _attach_comments(lines, start)
            kind = "class" if isinstance(node, ast.ClassDef) else "function"
            units.append(_code_unit(paper_id, rel, lines, start, end, type_=kind, name=node.name,
                                    language="python"))
        else:
            run = (start, end) if run is None else (run[0], end)
    flush()
    return units


def _r_function_end(lines: list[str], start: int) -> int | None:
    depth, seen = 0, False
    for i in range(start, len(lines) + 1):
        text = re.sub(r"#.*$", "", re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', '""', lines[i - 1]))
        for ch in text:
            if ch == "{":
                depth, seen = depth + 1, True
            elif ch == "}":
                depth -= 1
        if seen and depth <= 0:
            return i
    return None


def _r_units(paper_id: str, rel: str, lines: list[str], language: str) -> tuple[list[SourceUnit], list[IngestWarning]]:
    units: list[SourceUnit] = []
    warnings: list[IngestWarning] = []
    covered_to = 0
    for i, line in enumerate(lines, start=1):
        if i <= covered_to:
            continue
        m = _R_FUNC.match(line)
        if not m:
            continue
        end = _r_function_end(lines, i)
        if end is None:
            warnings.append(IngestWarning(code="code_parse_fallback", file=rel,
                                          message=f"could not find the end of function {m['name']}; "
                                                  f"indexed to the end of the file"))
            end = len(lines)
        for lo, hi in _blank_blocks(lines, covered_to + 1, i - 1):
            units.append(_code_unit(paper_id, rel, lines, lo, hi, type_="block", name=None, language=language))
        units.append(_code_unit(paper_id, rel, lines, i, end, type_="function", name=m["name"], language=language))
        covered_to = end
    for lo, hi in _blank_blocks(lines, covered_to + 1, len(lines)):
        units.append(_code_unit(paper_id, rel, lines, lo, hi, type_="block", name=None, language=language))
    return units, warnings


def index_code_file(paper_id: str, rel: str, text: str) -> tuple[list[SourceUnit], list[IngestWarning]]:
    """Split one code file into units with true 1-indexed line ranges."""
    ext = rel.rsplit(".", 1)[-1].lower() if "." in rel.rsplit("/", 1)[-1] else ""
    if ext == "ipynb":
        return [], [IngestWarning(
            code="notebook_not_indexed", file=rel,
            message="notebooks are not indexed because line numbers in the JSON file do not match cells")]
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    if not lines:
        return [], []
    if ext == "py":
        try:
            return _python_units(paper_id, rel, lines, ast.parse(text)), []
        except SyntaxError as exc:
            warn = IngestWarning(code="code_parse_fallback", file=rel,
                                 message=f"Python syntax error at line {exc.lineno}; indexed by blank-line blocks")
            return [_code_unit(paper_id, rel, lines, lo, hi, type_="block", name=None, language="python")
                    for lo, hi in _blank_blocks(lines, 1, len(lines))], [warn]
    if ext == "r":
        return _r_units(paper_id, rel, lines, "r")
    return [_code_unit(paper_id, rel, lines, lo, hi, type_="block", name=None, language=ext or "text")
            for lo, hi in _blank_blocks(lines, 1, len(lines))], []


def profile_data_file(root: Path, rel: str, sha256: str) -> DataProfile:
    """Columns, dtypes, row count, missing values, duplicate rows. Never raises."""
    path = root / rel
    ext = rel.rsplit(".", 1)[-1].lower()
    try:
        if ext == "csv":
            df = pd.read_csv(path)
        elif ext == "tsv":
            df = pd.read_csv(path, sep="\t")
        elif ext == "xlsx":
            df = pd.read_excel(path)
        elif ext == "json":
            df = pd.read_json(path)
        else:
            return DataProfile(path=rel, sha256=sha256, error=f"unsupported data type .{ext}")
        return DataProfile(
            path=rel, sha256=sha256, rows=int(len(df)),
            columns=[ColumnProfile(name=str(c), dtype=str(df[c].dtype), missing=int(df[c].isna().sum()))
                     for c in df.columns],
            duplicate_rows=int(df.duplicated().sum()),
        )
    except Exception as exc:  # untrusted input: any parser failure is data, not a crash
        return DataProfile(path=rel, sha256=sha256, error=f"{type(exc).__name__}: {exc}"[:300])
