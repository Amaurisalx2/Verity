"""SourceUnit, source index and intake manifest records (plan 5.1, S0, S1)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, PrivateAttr, model_validator

from .locator import Locator

UnitKind = Literal[
    "paragraph", "heading", "caption", "table", "table_cell", "figure", "code_block", "data_cell"
]


class ParsedNumber(BaseModel):
    value: float
    raw: str  # the numeric token exactly as written; text[span[0]:span[1]] == raw
    unit: str | None = None  # "%" for percentages
    span: tuple[int, int]  # character offsets into the unit text
    # Added in M1 (needed by the S4a checks and the rounding rule of plan 7.1):
    label: str | None = None  # "p", "t", "F", "chi2", "z", "r", "n", "df", "ci_low", "ci_high", "mean", "sd", ...
    comparator: Literal["=", "<", ">", "<=", ">="] | None = None  # from "p < .05"
    decimals: int | None = None  # digits after the decimal mark as written (0 for integers)
    df: list[float] = []  # degrees of freedom of a test statistic: t(28) -> [28], F(2, 57) -> [2, 57]


class SourceUnit(BaseModel):
    unit_id: str  # == locator.canonical
    locator: Locator
    kind: UnitKind
    text: str  # exact extracted text; for figures, the vision transcription (M2+)
    numbers: list[ParsedNumber] = []
    parent_id: str | None = None
    structured: dict | None = None
    content_hash: str
    extraction_confidence: float

    @model_validator(mode="after")
    def _unit_id_matches_locator(self) -> "SourceUnit":
        if self.unit_id != self.locator.canonical:
            raise ValueError("unit_id must equal locator.canonical")
        return self


class IngestWarning(BaseModel):
    code: str  # e.g. "hidden_text", "table_extraction_failed", "low_text_page", "instruction_like_text"
    message: str  # neutral wording
    file: str | None = None
    page: int | None = None


class Identifier(BaseModel):
    type: Literal["doi", "zenodo", "dryad", "figshare", "osf", "geo", "github", "nct", "url"]
    value: str
    where: str  # "references" or the unit_id it was found in


class ColumnProfile(BaseModel):
    name: str
    dtype: str
    missing: int


class DataProfile(BaseModel):
    path: str  # relative to the paper folder
    sha256: str
    rows: int | None = None
    columns: list[ColumnProfile] = []
    duplicate_rows: int | None = None
    error: str | None = None  # set when the file could not be profiled


class SourceIndex(BaseModel):
    """Contents of source_index.json: everything the rest of the system can cite."""

    paper_id: str
    main_pdf: str | None = None
    page_counts: dict[str, int] = {}  # pdf path -> pages indexed
    units: list[SourceUnit] = []
    references: list[str] = []  # raw reference-list entries, excluded from evidence units
    identifiers: list[Identifier] = []
    data_profiles: list[DataProfile] = []
    ingest_warnings: list[IngestWarning] = []
    _by_id: dict[str, SourceUnit] | None = PrivateAttr(default=None)

    def get_unit(self, unit_id: str) -> SourceUnit | None:
        """O(1) lookup by unit id (built on first use; do not mutate `units` afterwards)."""
        if self._by_id is None:
            self._by_id = {u.unit_id: u for u in self.units}
        return self._by_id.get(unit_id)


FileClass = Literal["paper_pdf", "supp_pdf", "data", "code", "environment", "readme", "archive", "other"]


class ManifestFile(BaseModel):
    path: str  # relative to the paper folder, forward slashes
    cls: FileClass
    size: int
    sha256: str | None  # None only when the file is unreadable
    status: Literal["ok", "unreadable"] = "ok"
    reason: str | None = None


class PaperManifest(BaseModel):
    paper_id: str
    root: str  # absolute path that locator paths are relative to (an input folder or a staged copy)
    main_pdf: str | None  # relative path of the main PDF, if one was found
    files: list[ManifestFile]
    warnings: list[str] = []


class RunManifest(BaseModel):
    run_id: str
    created_at: str
    input_dir: str
    options: dict
    papers: list[PaperManifest]
    warnings: list[str] = []
