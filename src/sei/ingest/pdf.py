"""S1 PDF ingestion: text units with stable locators and bounding boxes (plan S1).

All coordinates are PyMuPDF page coordinates (points, origin top-left, y downward). This module reads an
untrusted PDF; production callers go through `ingest.worker` so a crash or hang fails one paper's ingest,
never the run.

Known limits in this build (recorded in PROGRESS.md): no OCR and no Docling/GROBID fallback, so
scanned pages are flagged and given low extraction confidence; paragraphs split across a page or column
break stay two units; white-on-white detection assumes a white page background.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field, replace

import pdfplumber
import pymupdf
from pydantic import BaseModel

from sei.config import Config
from sei.ingest.figures import build_figure_unit, find_figure_regions, overlap_fraction
from sei.ingest.tables import RawTable, build_table_units, extract_page_tables
from sei.ingest.units import make_unit
from sei.models import BBox, Locator, SourceUnit
from sei.models.source import IngestWarning

BBoxT = tuple[float, float, float, float]

_TEXT_FLAGS = pymupdf.TEXT_PRESERVE_LIGATURES | pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_CID_FOR_UNKNOWN_UNICODE
_LIGATURES = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl",
              "\ufb05": "st", "\ufb06": "st"}
_WHITE = 0xFFFFFF
_INJECTION = re.compile(
    r"(ignore|disregard|forget)\s+(all\s+|any\s+|the\s+)?(previous|prior|above|earlier)\s+"
    r"(instructions?|prompts?|messages?)|you\s+are\s+now\s+(an?|the)\s+(ai|assistant|language\s+model)|"
    r"(system|developer)\s+prompt|(rate|score|recommend)\s+this\s+paper\s+as\s+(excellent|accept)",
    re.IGNORECASE,
)
_CAPTION = re.compile(r"^(?:Supplementary\s+)?(?P<kind>Table|Figure|Fig\.?)\s+(?P<id>S?\d+[A-Za-z]?)\s*[.:|]",
                      re.IGNORECASE)
_NUMBERED = re.compile(r"^(?P<num>\d+(?:\.\d+){0,3})\.?\s+(?P<title>[A-Za-z].*)$")
_ROMAN = re.compile(r"^(?P<num>[IVXLC]+)\.\s+(?P<title>.+)$")
_REF_ENTRY_START = re.compile(r"^\[\d+\]\s")
_YEAR = re.compile(r"\b(?:19|20)\d{2}[a-z]?\b")
_VENUE = re.compile(r"\b(?:Astrophys|Phys|Journal|J\.|Mon\.|Nature|Science|arXiv|Proc\.|Rev\.|Lett\.)\b")
_REF_HEADING = re.compile(r"\b(References|REFERENCES|Bibliography|BIBLIOGRAPHY|Literature Cited|LITERATURE CITED)\b")
_REF_RUNNING = re.compile(
    r"(?:\|\s*www\.|www\.[^\s]+\s+\d{1,2}\s+\w+\s+\d{4}\s*\|\s*Volume|Volume\s+\d+\s*\|\s*Article\s+\d+)"
    r"|(?:^[A-Z][a-z]+ et al\. [A-Za-z]+ \d{4};.*\b\d+\s+of\s+\d+\b)",
    re.IGNORECASE,
)
_REF_TAIL = re.compile(
    r"\s+(?=Copyright\s*©|This is an open-access article|Downloaded from\b|All rights reserved\b|\|\s*www\.|[–-]\s*\d+\s*(?:[–-]|$))",
    re.IGNORECASE,
)
_PARTICLE = r"(?:[Dd]e|[Vv]an|[Vv]on|[Dd]er|[Ll]a|[Ll]e|[Dd]u|[Dd]i)"
_SURNAME = r"[A-Z][A-Za-z'’\-]+(?:\s+(?:" + _PARTICLE + r"\s+)?[A-Z][A-Za-z'’\-]+)?"
_AUTHOR_NAME = rf"(?:{_SURNAME}|{_PARTICLE}(?:\s+{_PARTICLE})?\s+{_SURNAME})"
_AUTHOR_INITIALS = r"(?:,\s*[A-Z]\.(?:\s*[A-Z]\.)*|,\s*[A-Z][A-Za-z]?[.,]|\s+[A-Z]{1,3}(?:-[A-Z]{1,3})?[,.])"
_CORPORATE_BODY = r"(?:[A-Z]|[A-Z][A-Za-z'’\-]+)(?:\s+[A-Z][A-Za-z'’\-]+){1,5}(?:\s*:\s*[A-Z][A-Za-z'’\-]+(?:\s+[A-Z][A-Za-z'’\-]+){0,3})?\.\s+(?:19|20)\d{2}[a-z]?\b"
_JOURNAL_YEAR = re.compile(r"(?<![\w'’\-])[A-Z][A-Za-z]+\.\s+(?:19|20)\d{2}[a-z]?\.")
_JOURNAL_START = re.compile(r"^[A-Z][A-Za-z]+\.\s+(?:19|20)\d{2}")
_ACRONYM_YEAR = re.compile(r"(?<![\w'’\-])[A-Z]{2,5}\.\s+(?:19|20)\d{2}[a-z]?\.")
_ACRONYM_START = re.compile(r"^[A-Z]{2,5}\.\s+(?:19|20)\d{2}")
_AUTHOR_YEAR = rf"{_AUTHOR_NAME}{_AUTHOR_INITIALS}"
_AUTHOR_YEAR_START = re.compile(rf"^{_AUTHOR_YEAR}")
_AUTHOR_YEAR_SCAN = re.compile(rf"(?<![\w'’\-]){_AUTHOR_YEAR}")
_CORPORATE_START = re.compile(rf"^{_CORPORATE_BODY}")
_CORPORATE_SCAN = re.compile(rf"(?<![\w'’\-]){_CORPORATE_BODY}")
_KNOWN_HEADINGS = {
    "abstract", "introduction", "background", "methods", "materials-and-methods", "methodology", "results",
    "results-and-discussion", "discussion", "conclusion", "conclusions", "limitations", "references",
    "bibliography", "acknowledgements", "acknowledgments", "data-availability", "data-availability-statement",
    "code-availability", "funding", "author-contributions", "supplementary-information",
    "supplementary-material", "supplementary-materials", "conflict-of-interest", "conflicts-of-interest",
    "declaration-of-interests", "ethics-statement", "appendix", "keywords",
}
_REFERENCE_HEADINGS = {"references", "bibliography", "literature-cited", "reference-list"}
_PRE_REFERENCE_HEADINGS = {"data-availability", "data-availability-statement", "ethics-statement",
                          "author-contributions", "funding", "acknowledgements", "acknowledgments",
                          "conflict-of-interest", "conflicts-of-interest", "declaration-of-interests"}
_RUNNING = re.compile(r"^(page\s+)?#(\s+of\s+#)?$")
_REF_START = re.compile(r"^\s*(?:\[\d+\]|\d{1,3}[.)]\s+[A-Z])")

PARAGRAPH_CONFIDENCE = 0.95
HEADING_CONFIDENCE = 0.9
LOW_TEXT_CONFIDENCE = 0.3


class PdfResult(BaseModel):
    units: list[SourceUnit] = []
    references: list[str] = []
    warnings: list[IngestWarning] = []
    page_count: int = 0


@dataclass
class _Block:
    page: int
    bbox: BBoxT
    text: str = ""
    size: float = 0.0
    bold: bool = False
    nlines: int = 1
    kind: str = "text"  # "text" | "table" | "figure"
    table: RawTable | None = None
    fig_id: str | None = None
    caption_block: "_Block | None" = None
    printed: list[str] = field(default_factory=list)
    has_region: bool = True


def _clean(s: str) -> str:
    for k, v in _LIGATURES.items():
        s = s.replace(k, v)
    s = s.replace("\u00ad", "").replace("\u200b", "").replace("\ufeff", "")
    s = s.replace("\xa0", " ").replace("\u2007", " ").replace("\u202f", " ")
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s)


def _trim_reference(s: str) -> str:
    """Drop page footers that a block can append to the last reference."""
    m = _REF_TAIL.search(s)
    return s[:m.start()].strip() if m else s.strip()


def _join_lines(lines: list[str]) -> str:
    out = lines[0]
    for nxt in lines[1:]:
        if len(out) > 1 and out.endswith("-") and out[-2].isalpha() and nxt[:1].islower():
            out = out[:-1] + nxt
        else:
            out += " " + nxt
    return out


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40]


def _intersects(a: BBoxT, rect) -> bool:
    return a[0] < rect.x1 and a[2] > rect.x0 and a[1] < rect.y1 and a[3] > rect.y0


def _page_blocks(page, pno: int, warnings: list[IngestWarning], file: str) -> tuple[list[_Block], int]:
    """Visible text blocks of one page, plus the count of characters excluded as not visible."""
    d = page.get_text("dict", flags=_TEXT_FLAGS)
    rect = page.rect
    blocks: list[_Block] = []
    hidden_chars = 0
    rotated: list[str] = []
    for b in d["blocks"]:
        if b.get("type") != 0:
            continue
        raw_parts: list[str] = []
        lines: list[str] = []
        sizes: Counter = Counter()
        bold_chars = total_chars = 0
        for ln in b["lines"]:
            if abs(ln.get("dir", (1.0, 0.0))[0]) < 0.9:
                cx = (ln["bbox"][0] + ln["bbox"][2]) / 2
                if cx < 0.08 * rect.width or cx > 0.92 * rect.width:
                    # rotated text in a page-edge strip (for example the arXiv stamp) is not body text;
                    # rotated text elsewhere (a landscape table, axis labels) is kept
                    rotated.append("".join(sp["text"] for sp in ln["spans"]).strip())
                    continue
            visible: list[str] = []
            for sp in ln["spans"]:
                t = _clean(sp["text"])
                raw_parts.append(t)
                hidden = sp.get("color") == _WHITE or sp["size"] < 1 or not _intersects(tuple(sp["bbox"]), rect)
                if hidden:
                    hidden_chars += len(t.strip())
                    continue
                visible.append(t)
                n = len(t.strip())
                if n:
                    sizes[round(sp["size"], 1)] += n
                    total_chars += n
                    if sp["flags"] & 16 or "bold" in sp["font"].lower():
                        bold_chars += n
            text = "".join(visible).strip()
            if text:
                lines.append(text)
        raw = " ".join(raw_parts)
        for m in _INJECTION.finditer(raw):
            warnings.append(IngestWarning(
                code="instruction_like_text", file=file, page=pno,
                message=f"instruction-like phrase in the document text (treated as data): {m.group(0)!r}"))
        if not lines:
            continue
        blocks.append(_Block(
            page=pno, bbox=tuple(b["bbox"]), text=_join_lines(lines),
            size=sizes.most_common(1)[0][0] if sizes else 0.0,
            bold=total_chars > 0 and bold_chars / total_chars >= 0.8, nlines=len(lines)))
    if rotated:
        warnings.append(IngestWarning(
            code="rotated_text_excluded", file=file, page=pno,
            message=f"{len(rotated)} rotated margin line(s) on page {pno} were excluded, for example "
                    f"{rotated[0][:60]!r}"))
    return blocks, hidden_chars


def _drop_running(pages: list[list[_Block]], heights: list[float]) -> None:
    """Remove page numbers and headers/footers that repeat on most pages (in place)."""
    def key(b: _Block) -> str:
        return re.sub(r"\d+", "#", b.text.lower().strip())

    def in_margin(b: _Block, h: float) -> bool:
        return b.bbox[3] <= 0.10 * h or b.bbox[1] >= 0.90 * h

    seen: Counter = Counter()
    for blocks, h in zip(pages, heights):
        for k in {key(b) for b in blocks if in_margin(b, h) and b.nlines <= 3 and len(b.text) <= 180}:
            seen[k] += 1
    need = max(2, math.ceil(0.5 * len(pages)))
    for blocks, h in zip(pages, heights):
        blocks[:] = [b for b in blocks if not (
            in_margin(b, h) and b.nlines <= 3 and len(b.text) <= 180
            and (_RUNNING.match(key(b)) or (len(pages) >= 2 and seen[key(b)] >= need)))]


def _body_size(pages: list[list[_Block]]) -> float:
    c: Counter = Counter()
    for blocks in pages:
        for b in blocks:
            c[b.size] += len(b.text)
    return c.most_common(1)[0][0] if c else 10.0


def _side(b: _Block, mid: float, tol: float = 2.0) -> str:
    x0, _, x1, _ = b.bbox
    if x0 < mid - tol and x1 > mid + tol:
        return "span"
    return "left" if (x0 + x1) / 2 < mid else "right"


def _column_mid(items: list[_Block], page_width: float) -> float:
    """The midpoint between columns, from a gap that leaves substantial text on both sides."""
    small = [b for b in items if b.bbox[2] - b.bbox[0] <= 0.5 * page_width]
    if len(small) < 2:
        return page_width / 2
    total = sum(len(b.text) for b in small)
    intervals = sorted((b.bbox[0], b.bbox[2]) for b in small)
    candidates: list[float] = []
    max_x1 = float("-inf")
    for x0, x1 in intervals:
        if max_x1 > float("-inf") and x0 - max_x1 >= 6:
            candidates.append((max_x1 + x0) / 2)
        max_x1 = max(max_x1, x1)
    best_mid = page_width / 2
    best_score = 0.0
    for mid in candidates:
        if any(x0 < mid < x1 for x0, x1 in intervals):
            continue
        left_len = sum(len(b.text) for b in small if b.bbox[2] <= mid)
        right_len = sum(len(b.text) for b in small if b.bbox[0] >= mid)
        score = min(left_len, right_len)
        if score > best_score:
            best_score = score
            best_mid = mid
    return best_mid if best_score >= 0.2 * total else page_width / 2


def order_blocks(items: list[_Block], page_width: float) -> list[_Block]:
    """Reading order for single-column pages and for two-column pages with full-width interruptions."""
    mid = _column_mid(items, page_width)
    left = [b for b in items if _side(b, mid) == "left"]
    right = [b for b in items if _side(b, mid) == "right"]
    two_col = bool(left) and bool(right) and any(
        a.bbox[1] < c.bbox[3] and c.bbox[1] < a.bbox[3] for a in left for c in right)
    by_y = sorted(items, key=lambda b: (round(b.bbox[1]), b.bbox[0]))
    if not two_col:
        return by_y
    out: list[_Block] = []
    seg_l: list[_Block] = []
    seg_r: list[_Block] = []

    def flush() -> None:
        out.extend(sorted(seg_l, key=lambda b: b.bbox[1]))
        out.extend(sorted(seg_r, key=lambda b: b.bbox[1]))
        seg_l.clear()
        seg_r.clear()

    for b in by_y:
        s = _side(b, mid)
        if s == "span":
            flush()
            out.append(b)
        elif s == "left":
            seg_l.append(b)
        else:
            seg_r.append(b)
    flush()
    return out


def _heading_info(b: _Block, body: float) -> tuple[str | None, str] | None:
    """(number, slug) when the block is a heading, else None."""
    t = b.text.strip()
    if len(t) > 150 or b.nlines > 2:
        return None
    roman = _ROMAN.match(t)
    m = _NUMBERED.match(t) or roman
    title = m["title"] if m else t.rstrip(":")
    slug = _slug(title)
    known = slug in _KNOWN_HEADINGS or slug.startswith(("acknowledg", "supplementary"))
    # Some two-column publishers set section headings in the body size and weight, marked only
    # by a Roman numeral and capitalisation (for example "I. INTRODUCTION" in APS journals).
    if roman and b.nlines == 1 and len(t) <= 120 and not t.endswith(".") \
            and len(title.split()) <= 12 and (title.isupper() or title.istitle()):
        return (roman["num"], slug)
    big = b.size >= body * 1.08
    if big or b.bold:
        if m or known or (b.size >= body * 1.15 and len(t) <= 100 and not t.endswith((".", ";", ","))):
            return (m["num"] if m else None, slug)
        return None
    if known and b.nlines == 1 and len(t) <= 60 and not t.endswith("."):
        return (m["num"] if m else None, slug)
    return None


def _merge_title_blocks(blocks: list[_Block], body: float) -> None:
    """A wrapped title arrives as several blocks of the page's single largest font size; join them
    (in place). Headings use smaller sizes, so they are never merged into the title."""
    if not blocks:
        return
    largest = max(b.size for b in blocks)
    if largest < body * 1.4:
        return
    title = sorted((b for b in blocks if b.size == largest), key=lambda b: b.bbox[1])
    acc = title[0]
    for cur in title[1:]:
        if cur.bbox[1] - acc.bbox[3] < acc.size * 1.5:
            acc.text = _join_lines([acc.text, cur.text])
            acc.nlines += cur.nlines
            acc.bbox = (min(acc.bbox[0], cur.bbox[0]), acc.bbox[1], max(acc.bbox[2], cur.bbox[2]), cur.bbox[3])
            blocks.remove(cur)
        else:
            acc = cur


def _split_reference_heading(text: str) -> tuple[str, str] | None:
    """A 'References' heading can share a text block with the end of the body and the first entry."""
    for m in _REF_HEADING.finditer(text):
        after = text[m.end():].strip()
        if len(after) >= 40 and (_YEAR.search(after) or _REF_ENTRY_START.match(after)):
            return text[:m.start()].strip(), after
    return None


def _starts_reference_list(text: str) -> bool:
    """A reference list can begin at [1] without a heading (some APS/PRL layouts), and the first
    block may carry e-mail addresses before the first entry."""
    markers = list(re.finditer(r"\[(\d+)\]\s", text))
    if not markers or markers[0].group(1) != "1":
        return False
    tail = text[markers[0].start():]
    if len(tail) < 30 or not (_YEAR.search(tail) or _VENUE.search(tail)):
        return False
    return len(markers) >= 2 or tail.count(".") >= 2


def _split_references(text: str) -> list[str]:
    for pat in (r"(?=\[\d+\]\s)", r"(?<!\S)(?=\d{1,3}[.)]\s+[A-Z])"):
        parts = [p.strip() for p in re.split(pat, text) if p.strip()]
        if len(parts) >= 2:
            return parts
    return [text.strip()]


def _has_entry_start(text: str) -> bool:
    if re.search(r"\[\d+\]\s", text):
        return True
    if any(m.start() > 0 for m in _AUTHOR_YEAR_SCAN.finditer(text)):
        return True
    return any(m.start() > 0 for m in _CORPORATE_SCAN.finditer(text))


def _boundary_allowed(text: str, i: int) -> bool:
    before = text[:i].rstrip()
    if not before:
        return False
    url_end = bool(re.search(r"(?:doi\.org|https?://|\bdoi:\s|\bPMID:?\s*\d+)", before[-160:], re.I))
    digit_comma = before.endswith(",") and (before[:-1].rstrip()[-1:].isdigit() or bool(re.search(r"\d\.$", before)))
    return before[-1] in ".!?;)]/" or before[-1].isdigit() or digit_comma or (url_end and before[-1].isalnum())


def _split_prefix(text: str) -> tuple[str, str] | None:
    """Split a page-break tail (no year) from the entry that follows it."""
    spans = [(m.start(), m.end()) for m in _CORPORATE_SCAN.finditer(text)]
    positions = {m.start() for m in _AUTHOR_YEAR_SCAN.finditer(text)}
    positions |= {s for s, _ in spans}
    positions |= {m.start() for m in _JOURNAL_YEAR.finditer(text)}
    positions |= {m.start() for m in _ACRONYM_YEAR.finditer(text)}
    for i in sorted(positions):
        if i == 0 or any(s < i < e for s, e in spans):
            continue
        if not _boundary_allowed(text, i) or not _YEAR.search(text[i:i + 500]):
            continue
        prefix = text[:i].strip()
        if prefix and not _YEAR.search(prefix):
            return prefix, text[i:].strip()
        return None
    return None


def _split_author_year(text: str) -> list[str]:
    """Split one text block into author-year entries; a block can hold several entries or the tail of one."""
    starts = [0]
    corporate = list(_CORPORATE_SCAN.finditer(text))
    spans = [(m.start(), m.end()) for m in corporate]
    positions = {m.start() for m in _AUTHOR_YEAR_SCAN.finditer(text)}
    positions |= {start for start, _ in spans}
    positions |= {m.start() for m in _ACRONYM_YEAR.finditer(text)}
    for i in sorted(positions):
        if any(start < i < end for start, end in spans):
            continue
        if i == 0 or not _boundary_allowed(text, i):
            continue
        if not _YEAR.search(text[i:i + 500]):
            continue
        if i <= starts[-1] + 20:
            continue
        starts.append(i)
    segments = [part for a, b in zip(starts, starts[1:] + [len(text)]) if (part := text[a:b].strip())]
    merged: list[str] = []
    for n, part in enumerate(segments):
        if n + 1 < len(segments) and not _YEAR.search(part) and (
                _AUTHOR_YEAR_START.match(part) or _CORPORATE_START.match(part) or _ACRONYM_START.match(part)):
            segments[n + 1] = part + " " + segments[n + 1]
        else:
            merged.append(part)
    return merged


class _Builder:
    def __init__(self, paper_id: str, file: str, is_main: bool, body: float, low_pages: set[int],
                 labels: dict[int, str | None]):
        self.paper_id, self.file, self.is_main, self.body = paper_id, file, is_main, body
        self.low_pages, self.labels = low_pages, labels
        self.units: list[SourceUnit] = []
        self.references: list[str] = []
        self.section = "front"
        self.top_section: str | None = None
        self.heading_id: str | None = None
        self.heading_units: dict[str, str] = {}  # "s2" -> unit id, for parent links
        self.used_sections: Counter = Counter()
        self.counters: Counter = Counter()  # main: per section; supp: per page
        self.in_refs = False
        self.ref_marked = False  # reference list uses [n] or n. markers, so unmarked blocks continue an entry
        self.ref_author_year = False
        self.ref_page: int | None = None
        self.ref_y = 0.0
        self.ref_x0 = 0.0
        self.ref_skip_body = False
        self.title_done = False
        self.anon_tables = 0

    def _conf(self, page: int, base: float) -> float:
        return min(base, LOW_TEXT_CONFIDENCE) if page in self.low_pages else base

    def _locator(self, b: _Block, para: int | None = None, section: str | None = None) -> Locator:
        box = [BBox(page=b.page, x0=b.bbox[0], y0=b.bbox[1], x1=b.bbox[2], y1=b.bbox[3])]
        printed = self.labels.get(b.page)
        if self.is_main:
            return Locator(paper_id=self.paper_id, kind="text", file=self.file, page=b.page, printed_page=printed,
                           section=section or self.section, para=para, bboxes=box)
        return Locator(paper_id=self.paper_id, kind="supp_text", file=self.file, page=b.page,
                       printed_page=printed, para=para, bboxes=box)

    def _next_para(self, b: _Block) -> int:
        key = self.section if self.is_main else f"p{b.page}"
        self.counters[key] += 1
        return self.counters[key]

    def _section_id(self, num: str | None, slug: str) -> str:
        base = f"s{num}" if num else (slug or "section")
        self.used_sections[base] += 1
        n = self.used_sections[base]
        return base if n == 1 else f"{base}-{n}"

    def _start_refs(self, b: _Block, author_year: bool, marked: bool) -> None:
        self.in_refs = True
        self.ref_marked = marked
        self.ref_author_year = author_year
        self.ref_page = b.page
        self.ref_y = b.bbox[1]
        self.ref_x0 = b.bbox[0]
        self.ref_skip_body = False

    def _as_body(self, b: _Block) -> None:
        self.in_refs = False
        try:
            self.add_text(b)
        finally:
            self.in_refs = True

    def _add_reference_text(self, text: str) -> None:
        starts_numbered = bool(self.references == [] and re.match(r"^\s*(?:\[1\]|1[.)]\s+[A-Z])", text))
        if self.ref_author_year and not starts_numbered:
            for entry in _split_author_year(text):
                if _REF_RUNNING.search(entry):
                    continue
                starts_entry = (_AUTHOR_YEAR_START.match(entry) or _CORPORATE_START.match(entry)
                                or _JOURNAL_START.match(entry) or _ACRONYM_START.match(entry))
                if self.references and not starts_entry:
                    self.references[-1] += " " + entry
                else:
                    self.references.append(entry)
            return
        for part in _split_references(text):
            marked = bool(_REF_START.match(part))
            if marked:
                self.ref_marked = True
                self.ref_author_year = False
            if marked and self.references and part.split("]")[0] == self.references[-1].split("]")[0]:
                self.references[-1] += " " + part.split("]", 1)[1].strip()
                continue
            if not marked and not self.references and self.ref_marked:
                continue  # text before the first numbered entry (for example e-mail addresses)
            if self.references and self.ref_marked and not marked:
                self.references[-1] += " " + part
            else:
                self.references.append(part)

    def add_text(self, b: _Block) -> None:
        text = b.text
        if self.in_refs and self.ref_page == b.page and b.bbox[1] < self.ref_y - 1:
            same_column = abs(b.bbox[0] - self.ref_x0) <= 80
            if same_column or not _has_entry_start(text):
                self._as_body(b)
                if not same_column:
                    self.ref_skip_body = True
                return
            self.ref_skip_body = False
        if self.in_refs and self.ref_skip_body:
            if _has_entry_start(text):
                self.ref_skip_body = False
            else:
                self._as_body(b)
                return
        if not self.in_refs:
            split = _split_reference_heading(text)
            if split:
                before, after = split
                if before:
                    self.add_text(replace(b, text=before))
                self._start_refs(b, True, False)
                if after:
                    self._add_reference_text(after)
                return
        if not self.in_refs and self.is_main and b.page > 1 and _starts_reference_list(text):
            self._start_refs(b, False, True)
        if self.in_refs:
            info = _heading_info(b, self.body)
            if info is None:
                self._add_reference_text(text)
                return
            if info[1] not in _PRE_REFERENCE_HEADINGS:
                self.in_refs = False
        if self.is_main and b.page == 1 and not self.title_done and b.size >= self.body * 1.4 and b.nlines <= 3:
            self.title_done = True
            loc = self._locator(b, para=0, section="title")
            self.units.append(make_unit(loc, "heading", text, confidence=self._conf(b.page, HEADING_CONFIDENCE),
                                        structured={"level": 0, "title": True}))
            return
        cap = _CAPTION.match(text)
        if cap:
            loc = self._locator(b, para=self._next_para(b))
            self.units.append(make_unit(loc, "caption", text, parent_id=self.heading_id,
                                        confidence=self._conf(b.page, PARAGRAPH_CONFIDENCE),
                                        structured={"caption_of": cap["kind"].lower().rstrip(".")[:3],
                                                    "label": cap["id"]}))
            return
        info = _heading_info(b, self.body)
        if info:
            num, slug = info
            if slug in _REFERENCE_HEADINGS:
                self._start_refs(b, True, False)
                return
            section = self._section_id(num, slug)
            title = text.split(".", 1)[1].strip() if num and "." in text[:3] else text
            sub = bool(num and len(num) == 1 and num.isalpha() and not title.isupper())
            parent = None
            if num and "." in num:
                parent = self.heading_units.get("s" + num.rsplit(".", 1)[0])
            elif sub:
                parent = self.heading_units.get(self.top_section) if self.top_section else None
            if self.is_main:
                self.section = section
                loc = self._locator(b, para=0, section=section)
            else:
                loc = self._locator(b, para=self._next_para(b))
            unit = make_unit(loc, "heading", text, parent_id=parent,
                             confidence=self._conf(b.page, HEADING_CONFIDENCE),
                             structured={"level": 2 if sub else ((num.count(".") + 1) if num else 1),
                                         "number": num, "slug": slug})
            self.units.append(unit)
            self.heading_id = unit.unit_id
            self.heading_units[section] = unit.unit_id
            if not sub:
                self.top_section = section
            return
        loc = self._locator(b, para=self._next_para(b))
        self.units.append(make_unit(loc, "paragraph", text, parent_id=self.heading_id,
                                    confidence=self._conf(b.page, PARAGRAPH_CONFIDENCE)))

    def add_table(self, b: _Block) -> None:
        raw = b.table
        assert raw is not None
        tid = raw.table_id
        if tid is None:
            self.anon_tables += 1
            tid = f"u{self.anon_tables}"
        self.units.extend(build_table_units(
            self.paper_id, self.file, b.page, self.labels.get(b.page), tid, raw, self.heading_id,
            confidence_cap=self._conf(b.page, 1.0)))

    def add_figure(self, b: _Block) -> None:
        cap_text = b.caption_block.text if b.caption_block else None
        self.units.append(build_figure_unit(
            self.paper_id, self.file, b.page, self.labels.get(b.page), b.fig_id or "u1", b.bbox, cap_text,
            b.printed, self.heading_id, b.has_region))


def _associate(page_blocks: list[_Block], tables: list[RawTable], regions, warnings: list[IngestWarning],
               file: str, pno: int) -> tuple[list[_Block], list[_Block], list[_Block]]:
    """Split a page's text blocks into plain text, table items and figure items."""
    captions = [(b, _CAPTION.match(b.text)) for b in page_blocks]
    captions = [(b, m) for b, m in captions if m]
    table_caps = [(b, m) for b, m in captions if m["kind"].lower() == "table"]
    fig_caps = [(b, m) for b, m in captions if m["kind"].lower().startswith("fig")]

    table_items: list[_Block] = []
    used_caps: set[int] = set()
    for t in tables:
        best = None
        for b, m in table_caps:
            if id(b) in used_caps:
                continue
            above = t.bbox[1] - b.bbox[3]  # gap when the caption sits above the table
            below = b.bbox[1] - t.bbox[3]
            gap = above if -6 <= above <= 80 else (below if -6 <= below <= 40 else None)
            if gap is not None and (best is None or gap < best[0]):
                best = (gap, b, m)
        if best:
            used_caps.add(id(best[1]))
            t.caption, t.table_id = best[1].text, best[2]["id"]
        else:
            warnings.append(IngestWarning(code="table_without_caption", file=file, page=pno,
                                          message=f"a table on page {pno} has no recognisable caption"))
        table_items.append(_Block(page=pno, bbox=t.bbox, kind="table", table=t))
    for b, m in table_caps:
        if id(b) not in used_caps:
            warnings.append(IngestWarning(
                code="table_extraction_failed", file=file, page=pno,
                message=f"Table {m['id']} (page {pno}) was not extracted as a table; "
                        f"its numbers remain in the paragraph text"))

    fig_items: list[_Block] = []
    taken: list[BBoxT] = []
    for b, m in fig_caps:
        best = None
        for r in regions:
            if r.bbox in taken:
                continue
            above = b.bbox[1] - r.bbox[3]
            below = r.bbox[1] - b.bbox[3]
            gap = above if -6 <= above <= 60 else (below if -6 <= below <= 40 else None)
            if gap is not None and (best is None or gap < best[0]):
                best = (gap, r)
        if best:
            taken.append(best[1].bbox)
            fig_items.append(_Block(page=pno, bbox=best[1].bbox, kind="figure", fig_id=m["id"], caption_block=b))
        else:
            warnings.append(IngestWarning(code="figure_region_not_found", file=file, page=pno,
                                          message=f"no figure region found for Figure {m['id']} (page {pno})"))
            fig_items.append(_Block(page=pno, bbox=b.bbox, kind="figure", fig_id=m["id"], caption_block=b,
                                    has_region=False))

    plain: list[_Block] = []
    for b in page_blocks:
        if any(overlap_fraction(b.bbox, t.bbox) >= 0.6 for t in table_items):
            continue
        in_fig = next((f for f in fig_items if f.has_region and overlap_fraction(
            (b.bbox[0], b.bbox[1], b.bbox[2], b.bbox[3]),
            (f.bbox[0] - 20, f.bbox[1] - 20, f.bbox[2] + 20, f.bbox[3] + 20)) >= 0.9), None)
        if in_fig is not None and not _CAPTION.match(b.text) and len(b.text.split()) <= 12:
            in_fig.printed.append(b.text)
            continue
        plain.append(b)
    return plain, table_items, fig_items


def parse_pdf(path, paper_id: str, rel: str, cfg: Config, *, is_main: bool) -> PdfResult:
    warnings: list[IngestWarning] = []
    with pymupdf.open(str(path)) as doc, pdfplumber.open(str(path)) as plumber:
        total = len(doc)
        n = min(total, cfg.budgets.max_pdf_pages)
        if total > n:
            warnings.append(IngestWarning(code="page_cap", file=rel,
                                          message=f"{total} pages exceed the cap of {n}; the rest were not indexed"))
        pages_blocks: list[list[_Block]] = []
        heights: list[float] = []
        widths: list[float] = []
        labels: dict[int, str | None] = {}
        low_pages: set[int] = set()
        for i in range(n):
            page = doc[i]
            pno = i + 1
            blocks, hidden = _page_blocks(page, pno, warnings, rel)
            if hidden:
                warnings.append(IngestWarning(code="hidden_text", file=rel, page=pno,
                                              message=f"text not visible on the rendered page at p.{pno} was excluded"))
            chars = sum(len(b.text) for b in blocks)
            if chars < cfg.ingest.min_chars_per_page:
                low_pages.add(pno)
                warnings.append(IngestWarning(
                    code="low_text_page", file=rel, page=pno,
                    message=f"page {pno} has little extractable text (it may be a scan); OCR is not available "
                            f"in this build, so extraction confidence is lowered"))
            try:
                label = page.get_label()
            except Exception:
                label = ""
            labels[pno] = label if label and label != str(pno) else None
            pages_blocks.append(blocks)
            heights.append(page.rect.height)
            widths.append(page.rect.width)
        _drop_running(pages_blocks, heights)
        body = _body_size(pages_blocks)
        if is_main and pages_blocks:
            _merge_title_blocks(pages_blocks[0], body)
        builder = _Builder(paper_id, rel, is_main, body, low_pages, labels)
        for i, blocks in enumerate(pages_blocks):
            pno = i + 1
            try:
                pl_page = plumber.pages[i]
            except Exception:
                pl_page = None
            tables = extract_page_tables(pl_page, doc[i])
            regions = find_figure_regions(doc[i], [t.bbox for t in tables])
            plain, table_items, fig_items = _associate(blocks, tables, regions, warnings, rel, pno)
            items = order_blocks(plain + table_items + fig_items, widths[i])
            for item in items:
                if item.kind == "table":
                    builder.add_table(item)
                elif item.kind == "figure":
                    builder.add_figure(item)
                else:
                    builder.add_text(item)
    refs: list[str] = []
    for raw in builder.references:
        cleaned = _trim_reference(raw)
        if not cleaned:
            continue
        if re.match(r"^\s*(?:\[\d+\]|\d{1,3}[.)]\s)", cleaned):
            refs.append(cleaned)
            continue
        expected = _split_prefix(cleaned)
        if expected:
            prefix, rest = expected
            if refs:
                refs[-1] += " " + prefix
            else:
                refs.append(prefix)
            refs.extend(part for x in _split_author_year(rest) if (part := _trim_reference(x)))
        else:
            refs.extend(part for x in _split_author_year(cleaned) if (part := _trim_reference(x)))
    for unit in builder.units:
        if _INJECTION.search(unit.text):
            unit.structured = {**(unit.structured or {}), "instruction_like": True}
    return PdfResult(units=builder.units, references=refs, warnings=warnings, page_count=n)
