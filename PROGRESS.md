# PROGRESS

## Current milestone

**M1 (ingestion and index): done.** M0 done before it. Next: M2 (end-to-end MVP: claims, evidence mapping,
validator, entailment, dossier writer). M2 is blocked on the model, API and budget answers (open questions below).

Verified after the last edit: `pytest` (200 tests, offline, about 17 s) passes. M1 acceptance (plan 15.1) holds on the
fixture: every unit has a valid locator and a bounding box (or a code line range), table cells are extracted
(Table 1 and Table 2, 9 cells each), number-parsing tests pass, and `resolve(locator)` returns the unit text and
boxes for every unit. A smoke run of the parser on one real two-column arXiv paper (not committed) gave 15 pages,
about 460 units, a correct heading tree and 40 merged references in 8 s; see "Known limits".

## Evaluation metrics (latest `sei eval`)

Not available. `sei eval` and `eval/score.py` arrive in M3; the harness starts scoring at M3.

## What exists

M0: models (plan section 5), `config/default.yaml` + typed loader, `sei.llm.client` (mock only), runner, dossier
renderers, collection stub, `eval/synth.py` clean paper generator, CLI (`sei run`; `stage`/`serve`/`eval` exit 2).

M1 adds, under `src/sei/ingest/`:

- `numbers.py`: `parse_numbers`. Every number with value, raw, unit, span; labelled p (with comparator), t, F, chi2, z, r,
  n, df, CI level and bounds, mean/SD, plus-minus pairs, SD/SE/OR/HR/d/g/beta/AUC, percentages. Unicode minus, thousands
  separators, decimal commas, leading-dot decimals. `ParsedNumber` gained `label`, `comparator`, `decimals`, `df`.
- `pdf.py`: PyMuPDF text blocks, reading order (one and two columns, full-width interruptions), heading and title
  detection, section ids (`s3.2`, or a slug for unnumbered headings), paragraph numbering per section (per page for
  supplements), captions, running headers and page numbers dropped, rotated text skipped, hidden text (white, under 1 pt,
  off page) excluded with a neutral warning, instruction-like phrases logged (visible text is kept), references split
  off and excluded from units, low-text pages flagged with low confidence, page cap, printed page labels.
- `tables.py`: pdfplumber and PyMuPDF `find_tables` as two extractors, merged by bbox overlap; table unit plus one cell
  unit per non-empty cell (row 1 is the header, column 1 the row labels, both 1-indexed); cell text carries
  `row label | column header | value`; mean (SD) and n (%) cells are labelled; agreement recorded per cell.
- `figures.py`: figure regions from images and drawing clusters; unit text is caption plus printed text; no vision yet.
- `supplements.py`: code units with true line ranges (Python via `ast`, R by brace matching, others by blank-line
  blocks), data-file profiles (columns, dtypes, rows, missing, duplicates, SHA-256).
- `index.py`: `build_index` (one `SourceIndex` per paper), `resolve` (units, arbitrary code ranges, data cells, with
  path-escape protection), `BM25Index`, DOI / repository / NCT identifier extraction.
- `worker.py`: PDF parsing in a spawned child process with a timeout (crash or hang fails that file only).
- `archives.py` and `intake.py`: `papers.yaml`, loose-file layout (`P01.pdf`, `P01_data.csv`, ...), folders with
  archives. Zip and tar extraction refuses absolute paths, `..`, drive letters, symlinks, hard links and special files,
  and caps size, file count and compression ratio. Staged papers live under `runs/<id>/staged/<paper>/`; inputs are never
  modified.
- `source_index.json` is now a `SourceIndex` object (units, references, identifiers, data profiles, ingest warnings).

## Assumptions used (plan 16.1, no answers from the user yet)

- Input: one folder per paper (or loose files, or `papers.yaml`) with a text-based PDF and optional supplements.
- Size: 5 to 30 papers per collection, each under 100 pages. Language: English.
- Models: an LLM API with structured output and image input in two tiers. **Names, provider and budget are unknown**;
  `models.*` in the config is `null` and token budgets are placeholders.
- Sandbox: Docker is available (Docker 28.3.2 on this machine; not used yet).
- Output: Markdown or HTML dossiers plus a collection summary; a live demo is optional.

## Decisions

M0 (unchanged):
1. **Recommendation label `Cannot be determined`** (confidence `low`), used only when no claim could be assessed.
   Deviates from section 1.2; kept at the user's instruction for now.
2. Repository root is the project root (`src/sei`, `config`, `eval`, `tests`), not a nested `sei/` folder.
3. Extra files outside the section 4 layout: `config.py`, `dossier/build.py`, `eval/synth.py`, and in M1
   `ingest/units.py`, `ingest/numbers.py`, `ingest/archives.py`, `ingest/worker.py`.
4. `Dossier.assessment_notes` added; `Dossier.summary` validated to 150 words by the model.
5. `DataCodeCheck.verified/failed` hold finding IDs.
6. Config values the plan does not fix are marked "assumption" in the YAML (M1 added `pdf_timeout_seconds` 120 and
   `pdf_memory_mb` 2048).
7. Python 3.13 here; `requires-python >=3.11`.
8. The fixture's `analysis.py` is never executed in tests (plan 14.3).

M1:
9. **Camelot replaced by PyMuPDF `find_tables`** as the second table extractor (Camelot needs Ghostscript and OpenCV).
10. **No OCR and no Docling/GROBID fallback.** Scanned pages are flagged (`low_text_page`) and units on them get
    confidence 0.3. Not available as dependencies here.
11. **No vision transcription** of figures or image tables (needs the M2 LLM client). Figure units hold caption plus
    printed text, `vision_transcribed: false`, confidence 0.6. Printed text may include axis tick labels.
12. **Notebooks (`.ipynb`) are not indexed**: JSON line numbers do not match cells. A `notebook_not_indexed` warning is
    recorded. Revisit in M5 when execution exists.
13. Locator conventions: table rows and columns are 1-indexed with row 1 the header; `data_cell` rows are 1-indexed
    record numbers excluding the header; bounding boxes are PyMuPDF page coordinates (points, origin top-left,
    y down); captions use `text` locators and share the paragraph counter; headings use `para0`; the title is
    section `title`; text before the first heading is section `front`; unnumbered headings get a slug id.
14. `papers.yaml`, when present and valid, is exclusive: it overrides folder and loose-file auto-detection. Folders
    or PDFs in the input folder that it does not claim and that contain a PDF are named in a run warning
    ("not listed in papers.yaml, so it was skipped"), so a partial file cannot drop a paper silently (not emitted
    when `--papers` filters the run).
14a. Rotated lines are excluded only in a page-edge strip (8% of the width, such as the arXiv stamp), with a
    `rotated_text_excluded` warning (page, count, snippet). Rotated text elsewhere is kept. A wrapped title is merged
    only from blocks of the page's single largest font size.
15. Ambiguity rules in the number parser: `1,234` is a thousands group, a comma after a leading zero or followed by
    other than three digits is a decimal comma (documented in `numbers.py`).
16. Hidden-text and instruction-like findings are recorded as ingest warnings and shown as dossier notes; turning them
    into low-severity documented gaps with finding IDs belongs to M2/M6 (needs the finding machinery).
17. A loose PDF in the input folder is now a paper (M0 treated it as ignored); the M0 test was updated.
18. Memory limit for the PDF worker applies on POSIX only (no `resource` module on Windows); the timeout applies everywhere.
19. Git repository initialised in M1 (`git init`); nothing committed by the agent yet.

## Known limits (M1)

- Heuristics were tuned on synthetic PDFs and one real arXiv paper. Rotated and image-heavy appendix pages produce
  junk headings, a garbage table (rotated words) and figures without a region (`figure_region_not_found`). Real papers
  from the competition are needed to tune further.
- Tables without ruling lines usually yield no table (a `table_extraction_failed` warning; numbers stay in paragraph
  text). Only one extractor found most tables in the arXiv paper, so their confidence is 0.7.
- Paragraphs split across a page or column break remain two units. White-on-white detection assumes a white page.
- Author-year reference lists are one entry per PDF block, not per reference; numbered lists are merged correctly.
- The viewer-facing page images and highlights are M8; boxes are stored, nothing renders them yet.

## Open questions for the user (plan 16.2)

- Deadline and what is submitted. Blocks: scope planning (cut line) from M2 on.
- Models, APIs, budget, image-input support. **Blocks M2.**
- Docker on the final machine; languages of supplied code. Blocks M5.
- Collection size and fields; sample papers available now (would let me tune M1 on real layouts).
- Published judging criteria; required dossier format; viewer hosting. Affect milestone weighting and M8.
