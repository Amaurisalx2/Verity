# PROGRESS

## Current milestone

**X6 to X11 (the command-center experience): built and checked in a real browser, with limits below.** All of M0 to M9 and X1 to X5 and X10
are done. The product-spec plan (`docs/PRODUCT_SPEC_PLAN.md`) is now fully built: landing screen with the particle sphere, file
upload with per-file status, voice or text instruction, the three-phase workspace (agent roster and inspector, live activity, findings that
move from needs-verification to settled, claims, Ask the Auditor), dossier hand-off with export and share, replay of stored runs, Docker
deployment files and a PostgreSQL-tested persistence layer. Every model-backed step is still tested only with scripted responses (no API
keys); no real papers were supplied. A real microphone, real speech-to-text and a long live run with a real model were not exercised.

Verified after the last edit: full `pytest`, `npm test` (191), `npm run typecheck`, `npm run build`; a real-browser walk-through (landing,
upload of three files, start without a model, workspace to completion, replay of the demo run, a legacy audit screen); the Docker image
build; migrations and the API against a real PostgreSQL 16 container (rebuild, sorted listing, findings query). Details in the commit message.

Run the viewer: `npm install && npm run build` in `web/`, then `sei serve --runs runs` and open http://127.0.0.1:8000.
For development run `npm run dev` (port 5173, proxies `/api`). `python scripts/make_demo_run.py` builds `runs/demo`
with scripted model answers. After an API change run `npm run gen:api` in `web/` with the project virtualenv active.

**Before the first real run:** set `DEEPSEEK_API_KEY` and `MOONSHOT_API_KEY` (Kimi K3 needs a one-off top-up of at least
$1 to unlock), then run `sei check-llm`. It sends one tiny structured request per tier and prints OK or the reason.

## Evaluation metrics (latest `sei eval`, no model, sandbox on, 36 synthetic papers, seeds 7 and 21)

| Metric | Value | Target |
| --- | --- | --- |
| Citation validity | 100% (84/84) | 100% |
| Recall, deterministic types (1, 2, 4 to 10) | 100% (18/18) | at least 90% |
| Locator accuracy | 100% (18/18) | at least 95% |
| False-alarm rate (medium or above, clean and decoy papers) | 0.000 (10 papers) | at most 0.05 |
| Unrunnable-code discrepancies (injection 14) | 0 of 2; both reported as `not_run` | 0 |
| Calibration (high-confidence discrepancies that are correct) | 100% (47/47) | at least 95% |
| Discrepancies on injection-15 papers | 0 (2 papers) | 0 |
| Dossier completeness | 100% (36/36) | 100% |
| Collection relation recall (scenario S12, injection 12) | 100% (1/1) | reported |
| Spurious relations in the collection scenarios | 0 | 0 |
| Relation citation coverage (a citation in every paper of each relation) | 100% (1/1) | 100% |
| Collection summary within 600 words and four sections | 2/2 | all |
| Seconds per paper | 6.5 (includes sandbox runs) | reported |
| Verdict accuracy, injection 11 | not scored: needs the language model | reported |

Injections 3, 11 and 15 need a model (recompute planner; claim extraction and verdicts; methodology auditor), so they are
generated but skipped without `--llm`. Collection scenarios: S00 (control), S12 (injection 12, data reuse; scored
without a model) and S13 (injection 13, opposing directions; needs a model, scripted in `test_m7_acceptance.py`). Calibration counts knock-on findings as correct through
`collateral_check_ids` in the ground truth (for example, an injected p-value also makes the supplied code disagree with
the paper). The synthetic set is small and deterministic: the numbers show the checks work on the layout the generator
produces, not on arbitrary real papers.

## What exists

- M0: models (plan section 5), config, runner, dossier renderers, collection stub, `eval/synth.py`, CLI.
- M1: ingestion (PDF text, sections, tables with two extractors, figures, code and data indexing, `resolve`, BM25,
  `papers.yaml`, loose files, safe archives, isolated PDF worker). See the M1 notes in git history for details.
- M2, under `src/sei/`:
  - `llm/provider.py`: one client for both models over plain `httpx` (OpenAI-compatible chat completions): strict
    `json_schema` for Kimi K3, `json_object` plus the schema in the prompt for DeepSeek, one repair call on invalid
    output, 3 retries with backoff, disk cache of validated answers keyed on (model, prompt version, rendered input),
    per-paper and per-run token budgets, image input, call log per paper with the key redacted.
  - `llm/prompts/`, `llm/schemas.py`: one prompt module per agent; flat, fully required, nullable output schemas.
  - `agents/`: `context.py` (which units each agent sees), `claims.py` (S2), `evidence.py` (S3), `entailment.py`,
    `repair.py`, `writers.py` (summary and author questions).
  - `verify/`: `validator.py` (citation validator), `verification.py` (S5 gate), `verdicts.py` (plan 8.3),
    `confidence.py` (plan 8.2 and coverage 8.4), `graph.py` (evidence graph and impact analysis).
  - `dossier/`: `recommend.py` (plan 8.5), `validate.py` (final dossier check), updated `build.py` and `render.py`.
  - `pipeline/stages.py`: S2, S3, S5, S6 orchestration with the degradation rules; `runner.py` wiring.
  - CLI: `sei run` (`--cheap` forces the cheap tier for every call, `--no-llm` skips all model stages) and
    `sei check-llm`. `sei stage` and `sei serve` move to M8.
- M4: `checks/data_recompute.py` (declarative interpreter with an allowlist, comparison by the plan 7.1 rule,
  integrity checks), `agents/planner.py` and `llm/prompts/recompute.py` (strong-tier planner), `run_data_stage` in
  `pipeline/stages.py` (integrity always; recomputation only with a model), injection 3 in `eval/inject.py`.
- M8: `api/` (`app.py` all endpoints of plan 11.1, `db.py` SQLite mirror via SQLAlchemy, `manager.py` run start and
  re-run through the `JobRunner`, `store.py` validated read access, `schemas.py`), `pipeline/events.py` (progress events
  in `runs/<id>/events.jsonl`), `sei serve`, `sei rebuild-db`, `scripts/export_openapi.py`, `scripts/make_demo_run.py`,
  `web/` (React 18, TypeScript, Vite, React Router, TanStack Query, pdfjs-dist, Recharts, React Flow, CodeMirror 6;
  API types generated from the OpenAPI schema), and the self-contained `dossier.html` appendix of citations with quotes
  and page references (plan 12.7).
- M7: `collection/load.py`, `data_relations.py` (hash, row overlap, identifiers, numeric conflict, clusters),
  `conflicts.py` (claim tags, same-hypothesis pairing, conflict detection and classification, named cohorts), `gaps.py`,
  `summary.py` (build, render, validate), `analyze.py` (orchestration, citation validation of every relation);
  prompts `collection_tag`, `collection_hypothesis`, `collection_conflict`; `eval/collection.py`; `sei eval` scores the
  collection scenarios too.
- M6: `verify/guard.py` (parser-agreement guard), `verify/skeptic.py` (skeptic pass), `agents/methodology.py` with
  `verify/concerns.py` (S4d), `ingest/render.py` (page and cell images), prompts `skeptic`, `vision_cell`, `methodology`,
  `combine_findings` in `pipeline/stages.py` applies guard then skeptic before numbering, injection 15 in `eval/`.
- M5: `checks/code_static.py` (ast-based static review, K-C01 to K-C05), `checks/code_runner.py` (Docker sandbox),
  `checks/code_compare.py` (output against the paper), `checks/code_check.py` (orchestration, K-R01 and K-R02),
  `agents/code_reviewer.py` with `llm/prompts/code_review.py` (strong-tier proposals of constant pairs),
  `docker/sandbox/Dockerfile`, `sei build-sandbox`, injections 9, 10 and 14 in `eval/`.
- M3, under `src/sei/checks/` and `eval/`:
  - `checks/rounding.py` (plan 7.1 rule and interval propagation), `view.py` (tables, group sizes, test statistics
    and group summaries parsed once per paper), `sample.py` (total N mentions), `stat_checks.py` (K-S01 to K-S08),
    `arith_checks.py` (K-A01 to K-A04), `evidence.py` (evidence entries and quotes).
  - `verify/check_findings.py`: failed checks to `verified_discrepancy`, passed checks that a claim's numeric assertion
    rests on to `confirmation`, attribution doubts to author questions; every citation passes the validator.
    `pipeline/stages.py` runs S4a also with `--no-llm` and merges check findings first (`F-001`..) with model findings.
  - `eval/inject.py`, `eval/score.py`, `sei eval [--llm] [--regenerate]`: the error-injection harness (plan 13).

## Models (chosen by the user)

| Tier | Model | Used for |
| --- | --- | --- |
| cheap | DeepSeek V4.1 Flash (`deepseek-flash`, base URL `https://api.deepseek.com`) | claim extraction, summary, question writing, quote repair, prompt iteration |
| strong | Kimi K3 (`kimi-k3`, base URL `https://api.moonshot.ai/v1`) | evidence mapping, entailment, (later) methodology audit, table and figure reading |

Facts checked in the vendors' documentation: DeepSeek supports `json_object` (not `json_schema`), thinking on by
default, vision input, 1M context; Kimi K3 supports strict `json_schema`, vision input, always-on thinking with
`reasoning_effort` low/high/max, 1M context, and requires a top-up of at least $1. Kimi's docs call K3 the "previous
generation" flagship (a `kimi-k3.1-pro` exists); K3 is what was chosen and is what the config uses.

## Assumptions used (plan 16.1, no answers from the user yet)

- Input: one folder per paper (or loose files, or `papers.yaml`) with a text-based PDF and optional supplements.
- Size: 5 to 30 papers per collection, each under 100 pages. Language: English.
- Sandbox: Docker is assumed. On this machine the Docker client (28.3.2) is installed but the daemon is not running
  (`docker info` cannot connect), so sandbox tests would skip until Docker Desktop is started.
- Output: Markdown or HTML dossiers plus a collection summary; a live demo is optional.
- Budget: **unknown**. `budgets.tokens_per_paper` 2,000,000 and `tokens_per_run` 20,000,000 are placeholders.

## Decisions

M0 and M1 decisions are unchanged (see git history of this file). Still in force: recommendation label
`Cannot be determined` (kept at the user's request); `papers.yaml` is exclusive and names what it leaves out; rotated
text is excluded only in page-edge strips; Camelot replaced by PyMuPDF `find_tables`; no OCR; notebooks not indexed.

M2:
20. Plain `httpx` instead of the OpenAI SDK: the current SDK depends on a forked HTTP library, and both providers are
    simple REST; this keeps mocking and retries under our control.
21. **DeepSeek runs with thinking disabled** (assumption): extraction needs no chain of thought, it is cheaper, and it
    allows `temperature` 0. **Kimi K3 runs at `reasoning_effort: high`** (assumption; K3's default is `max`) and no
    temperature is sent, because thinking mode fixes it. Determinism therefore comes from the response cache, not
    from temperature 0 on the strong tier. Both settings are in `config/default.yaml`.
22. The cache stores the validated, parsed answer, never raw or invalid output. Cache key includes the model name.
23. Finding mapping from S3 edges: `supported_by` is a `confirmation` (severity info); `contradicted_by` is a
    `verified_discrepancy` (high on a primary claim, medium on a secondary one); `qualified_by` is a `confirmation` of
    severity low whose entailment is recorded as `partial`. Partial entailment lowers severity one level and narrows
    the wording. Confidence is derived by the plan 8.2 table; an LLM-only high-severity contradiction is therefore low
    confidence until the M6 skeptic pass exists.
24. Findings are numbered per status in input order: `F-` verified, `U-` unverified (model unavailable), `D-` dropped.
    Only verified findings reach the dossier; all are kept in `findings.json`. The evidence graph holds only edges that
    carry a verified finding.
25. Pulled forward from M6 because verdicts need them: rule-derived confidence (8.2), coverage (8.4), recommendation
    (8.5). M6 still owns the skeptic pass, parser-agreement guard, methodology auditor and calibration.
26. Recommendation edge case (the plan's table has a gap): primary claims that are a mix of Supported and Cannot be
    assessed, with nothing else raising a concern, give `Minor revision` with an explanatory reason.
27. **Deliberate deviation from plan 8.5:** `Accept` requires a coverage ratio above 0. When every primary claim is
    supported but nothing was independently verified by code (all support rests on a model agreeing with the paper's
    own text), the label is `Cannot be determined` with an explanatory reason. Reject, Major and Minor are unaffected,
    since a contradiction is a warning, not an endorsement. Revisit in M6 when the deterministic checks exist.
28. Claims are limited to 3 to 8; a claim's text must be a verbatim substring (fuzzy at least 0.95, rewritten to the
    exact text) of a unit that was in the prompt. Units outside the prompt are never accepted as citations.
29. Dossier HTML wraps each locator in `<span class="cite" data-locator=...>`; the viewer (M8) turns them into
    highlight links. Paper text is always HTML-escaped.
30. Dossier text for empty sections says what could not run ("absence here is not evidence of absence") once any claim
    was assessed; "Not assessed" when nothing was.
31. Tests never reach a real model: older pipeline tests use `no_llm`, M2 tests inject a scripted mock.

M3:
32. Checks fail only when both sides can be attributed with confidence. Otherwise: `not_applicable` plus, for K-A01 and
    K-A03, an author question (`missing_information`, section `author_question`). K-S06 and K-S07 pass if any table
    whose group sizes fit the reported df explains the value; they fail only when exactly one table fits.
33. Documented exclusions ("excluded", "dropped out", "missing data", ...) anywhere in the paper turn every
    sample-size mismatch (K-A01, K-S05) into `not_applicable`: the difference may be explained.
34. Severity: plan 7.2 defaults; K-S01 high when the significance decision flips; K-A03 `critical` when the
    mismatched number is in the abstract (plan 8.1 headline rule) and `high` in a conclusion. K-A01 is `high`.
35. Check findings that are discrepancies go to the dossier's documented reporting gaps (section 5), because they are
    inconsistencies the paper's own text shows; confirmations go to Evidence check. A discrepancy links to a claim when
    the claim is stated in a cited unit or its numeric assertion equals a value the check used. A confirmation links only
    by value (the claim's central number was recomputed). Coverage counts a claim as independently verified only for
    `code_recompute` confirmations; `stat_reports_checked` counts K-S01 recomputations.
36. K-A01 treats the sum of group sizes in one table as a total-N mention, and only capital `N = x`, enrolment-verb
    counts and total rows as totals; lower-case `n = x` is a group size.
37. K-S02 symmetry is tested only when the words before the interval say the estimate is a difference or mean, or a
    ratio (log scale); the p implied by the interval only when the same text gives the t test's df. K-S03 (GRIM) only for
    measures whose row or column label says count, number of, item or symptom.
38. K-A04 compares labelled numbers printed in a figure (`printed_text`) with one unambiguous table cell. It produced no
    result on the synthetic papers; it will matter once figure transcription exists (M6).
39. Parser limit found while testing: `chi2(1) = 5.2` (ASCII) is not parsed as a chi-square statistic; `χ²(1)` is.

M4:
40. The plan is JSON in a flat strict schema (`PlanTarget`); the model writes no code and no numbers. The interpreter
    rejects columns not in the file, non-numeric columns for numeric statistics, unparsable filter values, empty
    selections, and formulas with anything but names, operators and `C(...)` (statsmodels formulas can otherwise run code).
41. Check ids: `K-D01` (type `data_recompute`, one per plan target) and `K-D02` (type `data_integrity`). They land in the
    dossier's Data and code check (`section data_code`): confirmations under Verified, discrepancies under Failed.
    A K-D01 discrepancy is `medium`, raised to `high` when it is linked to a primary claim (plan 8.1).
42. A target is `not_applicable`, and becomes an author question, when `mapping_confidence` is below
    `checks.mapping_confidence_threshold` (0.7), when the planner says the paper does not state the filter, test or model,
    or when the reported number is ambiguous in its unit. A t statistic is compared by absolute value; a 2x2 chi-square
    passes under either continuity convention; `proportion` is scaled to percent when the reported number is a percentage.
43. Integrity (K-D02) findings are `low`: duplicate rows, negative counts and percentages outside 0 to 100 (by column
    name), and row count versus reported N (only for a single data file with an id column; `not_applicable` when the paper
    mentions exclusions). They cite the offending data cell. Missing-data counts versus reported exclusions and
    "values outside a stated range" are not implemented: both need the paper's wording and the plan gives no rule.
44. Without a model, `--no-llm` runs only the integrity checks and the dossier says the recomputation was skipped. I did not
    add a heuristic planner: the plan assigns the mapping to the strong model, and a guess would risk false discrepancies.

M5:
45. Sandbox (plan 14.2) as specified: fresh container per run, `--network none`, `--read-only`, `--cap-drop ALL`,
    `no-new-privileges`, user 65534, pids, memory and CPU limits, a 256 MB tmpfs, and a fresh copy of only the supplied
    regular files mounted as `/work`. The host enforces the wall-clock limit and kills the container, and kills it on an
    output flood. Tests prove: no network, read-only root, non-root, original folder untouched, host files and the Docker
    socket invisible, timeout kill, output cap, and that a missing image runs nothing. There is no host fallback.
46. Check ids: `K-R01` (type `code_run`, one per script: `pass` = ran to completion, `not_run` = could not run,
    `not_applicable` = library module), `K-R02` (type `code_reproduction`, one per reported value that the output
    reproduces or contradicts), `K-C01` missing input file, `K-C02` absolute path, `K-C03` unseeded randomness, `K-C04`
    package versions not stated, `K-C05` constant differs from the paper. K-C01 to K-C04 are facts about the files, so
    they become `missing_information` findings (section Reporting gaps, missing information), never discrepancies.
47. Failure to run: `not_run` with the plan's wording ("The supplied code could not be executed in the review environment:
    <reason>. This does not indicate an error in the reported results."), categories missing dependency, missing data
    file, timeout, resource (memory, output flood, GPU libraries, data file above `sandbox.max_input_bytes`), runtime
    error, unsupported language, sandbox unavailable, disabled (`--no-code`). It becomes a `not_run` finding and a line
    in "Could not be run"; it never creates a discrepancy (injection 14 scores 0).
48. Entry points: README commands in order, else scripts named main, run_all, run, analysis and similar, else all scripts
    alphabetically; a module imported by another script is not run on its own; at most 10 scripts. Not implemented:
    Makefile, notebooks (not indexed since M1) and R (the image has no R; R and other languages are `not_run` with
    reason unsupported language).
49. Comparison: a reported number (table cell mean, SD, count, percentage; text t, F, chi2, z, r, p, d) is reproduced if
    an output number with the same label context is within the plan 7.1 tolerance, or, for values with two or more
    decimals, any output number is. It is a mismatch only when exactly one output number matches its label context and
    differs; with several label matches or none, the value is `not_found` (informational, never a failure). Output is
    stdout plus new text files. Unseeded randomness: up to 3 runs; tolerance is widened by the spread between runs when
    the runs print the same structure.
50. K-R02 findings use method `code_run`: high confidence when reproduced, medium when not (high only if requirements
    are pinned and the run is seeded); a K-R02 discrepancy is `medium`, `high` when linked to a primary claim. K-C05 is
    `text_comparison` (code reads the constant with `ast` and the paper number from the parsed text) and `medium`. The
    significance level is compared deterministically; other constants (thresholds, folds) are proposed by the strong
    model and kept only if code verifies the constant name, its literal value, the paper number and that they differ
    (a fraction against a percentage is ignored).
51. Synthetic papers now ship a pinned `requirements.txt`, otherwise every clean paper would carry a K-C04 note. Dossier
    effect: failed K-R02 and K-D findings list under Data and code check (Failed) and under documented reporting gaps.

M6:
52. Parser-agreement guard: a verified discrepancy citing a table cell is kept only if both table extractors read the cell
    the same way (`extractors_agree` is not false and `alt_value` equals `value` after normalising spaces, commas and
    minus signs). On disagreement the cell is re-read from a 200 dpi crop of the page by the vision model; the finding
    stays only if that reading equals the value the finding relied on. Otherwise (illegible, different, no model, page
    budget used up) it is demoted in place to `missing_information` in the questions section, severity low, method none.
    The synthetic papers never trigger it (their extractors agree); it is covered by unit tests with a disagreeing cell.
53. Skeptic pass: runs only for verified discrepancies of severity high or critical, and for discrepancies citing
    vision-transcribed cells (plan 9.5). The strong model gets the cited units (code lines included) and up to two page
    images at 110 dpi, within `budgets.max_vision_pages_per_paper` (shared with the guard). `upheld` keeps the finding;
    `weakened` lowers severity and confidence one level and appends a note; `overturned` drops it (`skeptic_overturned`,
    kept in `findings.json`). Model-judged findings get confidence re-derived with plan 8.2; code-derived ones are lowered
    one level. Without a model the pass is skipped and a note says how many findings were not re-examined.
54. Methodology auditor (S4d): methods, abstract, discussion and conclusion paragraphs plus the claims go to the strong
    model, at most 8 concerns. Code keeps a concern only if every cited unit was shown to the model, its quote validates,
    the wording has no accusatory term (fraud, fabricated, deliberate, manipulated, misleading and similar), and the
    entailment check passes (partial lowers severity to low). Findings are `methodological_concern`, severity at most
    medium, method `llm_entailed` (confidence medium), listed under documented reporting gaps and fed to the author
    questions. S4d runs after claim extraction, so it does not run when claim extraction failed.
55. Not implemented: the `unstated_assumption` confidence modifier is never set (no check relies on an assumption the
    paper leaves unstated); figure transcription and vision-based table fallback for image-only tables remain on the
    plan's cut line (the guard's vision step covers only cells where the two extractors disagree).

M7:
56. S7 reads the finished run directory (source index, dossier, findings per paper) and writes `relations.json`,
    `summary.json`, `summary.md` and, when a model tagged claims, `claim_tags.json`. A relation is kept only if each of its
    papers has at least one citation that passes the citation validator (data cells are read back from the data file).
    A failure inside S7 is a note in the summary, never a missing file.
57. Shared data: `identical_data` (same SHA-256; method hash; high), `overlapping_data` (column-name Jaccard at least 0.8,
    at least 3 shared columns, at least 5 identical rows and at least 20% of the smaller file by row hash on the shared
    columns; high from 80% overlap, else medium), `same_source_cited` (the same Zenodo, Dryad, Figshare, OSF, GEO, GitHub
    or NCT identifier found in a paper's text; DOIs, URLs and identifiers found only in reference lists are ignored
    because two papers citing one article share no data, and reference entries have no locator to cite), and
    `possible_overlap` (the same normalised cohort name tagged by the model; medium; the text says only "possible overlap").
    Papers joined by a strong relation form a cluster and are described as one source of evidence. "Similar sample
    description and author names" is not implemented (authors are not extracted).
58. Conflicts: the model tags each claim (population, exposure, outcome, direction, significance); code pairs each claim
    with its best-matching claim in every other paper by word overlap of exposure and outcome (at least 0.5; this replaces
    embedding similarity, which is on the plan's cut line), the model confirms same-hypothesis pairs, and code decides
    the conflict (different directions, or different significance). The model then says `direct` or `explained` and cites
    documented differences; a difference counts only if every unit it cites was shown to the model and its wording is
    not accusatory. Types: `conflict`, `subgroup_difference` (explained), `agreement`. Confidence is medium (model-tagged).
    The CI non-overlap rule of plan 10.2 step 3 is not implemented (effect measures are not comparable without a scale).
59. Numeric conflict: only the total sample size, for papers that share data (low confidence; different subsets can explain
    it). Research lineage (plan 10.3, first on the cut line) is not implemented.
60. Gaps and cross-cutting issues are written by code from the dossiers (no model), each naming papers and `Paper:F-nnn`
    finding ids: no data, no code or code that could not run, total N below `collection.small_sample_n` (30), clusters
    needing replication, conflicts needing resolution, populations studied once, recurring check families, claims never
    verified by code. The plan has a model phrase these; templates avoid any unvalidated wording.
61. The summary counts header, section titles and notes toward the 600-word limit, shortens by dropping trailing items
    (said in a note and in the last bullet), and is checked by `validate_collection`: every locator must be backed by a
    relation citation, every `Paper:F-nnn` must be a verified finding of that paper, four sections, within the limit.

M8:
62. The API is a thin layer over the run files; the SQLite mirror (`runs/sei.db`) holds runs, papers, stage runs, findings
    and relations and serves the paper list and the findings filters. A run is indexed when it finishes (or on first
    request for a run made by the CLI); `sei rebuild-db` recreates every row from the files.
63. Security: the server has no login, so `sei serve` binds to 127.0.0.1 by default. `POST /api/runs` takes only folders
    inside `--input-root` (default: the current folder). Uploads are extracted with the hostile-archive-safe extractor;
    `/file` serves only paths listed in the paper's manifest; every id from a URL is validated; dossier HTML is served with a
    restrictive Content-Security-Policy; the viewer renders paper text only as text nodes.
64. Progress is published as events in `runs/<id>/events.jsonl` (run, paper and stage events) and streamed as SSE. The
    per-stage events come from the stage log, so a stage appears as running only for the stages that the runner starts
    itself (S1, S4a, S4b, S4c, S2 and S7); the others show as running when the paper does and as done when they finish.
65. Added beyond the plan's endpoint list: `POST /api/runs/upload`, `GET .../checks` (all checks of a paper) and
    `GET .../data` (windows of a data file for the virtualized table).
66. `POST .../stages/{stage}/rerun` validates the stage and re-runs the whole paper (model answers come from the response
    cache, so unchanged inputs cost no tokens), then refreshes the collection analysis. Re-running one stage on its own
    from cached upstream outputs is not implemented, and the response says so.
67. Bug found while checking the viewer and fixed: the collection and dossier validators treated a locator followed by a
    full stop as an unbacked locator, so the demo summary carried a false validation note. The M7 tests now assert that no
    such note appears.

68. M9 failure matrix, each row has a test (`tests/integration/test_m9_robustness.py`): unparseable, empty, encrypted, image-only
    and over-cap PDFs; folders with no PDF; binary, empty, wide and syntactically broken data and code files; archives that
    are not archives; unicode folder names; an empty input folder. Each runs with no model and with a model that fails on
    every call, and every paper must end with all output files, a dossier with the seven sections and a passing final
    validator. No crash was found, so no parser change was needed.
69. Failed table or figure extraction is now a `not_run` check K-I01 (`checks/ingest_checks.py`), a `not_run` finding that names
    the table or figure and says it does not indicate an error, and a line in the "not run" list of the Data and code
    section. This closes the plan's S1 failure behaviour that M8 listed as open.
70. `budgets.paper_wall_seconds` is now enforced. `BudgetGuard` (`llm/client.py`) wraps each paper's client: after one
    `BudgetExceeded`, or when the paper's time is used up, every later call fails at once without reaching the provider, so
    the data planner, code reviewer and later stages stop together. The time check is between model calls; a call or a
    sandbox script already running is not interrupted (the sandbox has its own wall-clock limit).
71. `sei run` accepts `--budget-paper-tokens`, `--budget-run-tokens` and `--paper-wall-seconds`.
72. `sei stage <stage> <paper_id> [--runs DIR] [--run-id ID]` exists. Like the API endpoint it re-runs the paper end to end from
    cached model answers (`runner.rerun_paper`, shared with the API) and says that single-stage execution is not implemented.
73. Packaging: the distribution is named `verity` (command and import package stay `sei`); `fastapi`, `uvicorn`,
    `python-multipart` and `sqlalchemy` were missing from the dependencies and are added. A clean install now runs the
    README quick start.
74. Delivery files: `README.md` (install, keys, run, serve, sandbox, eval, limits, ideas list), `docs/DEMO.md` (plan 12.8 flow),
    `.github/workflows/ci.yml` (pytest and web checks; not run on GitHub yet). Third-party skill folders `.agents/`, `.claude/`
    and `skills-lock.json` are deliberately not committed.

75. X1 task graph (`pipeline/tasks.py`, `pipeline/scheduler.py`): ingest, claims, plan (Phase 1); stat, data, code, method, evidence in
    parallel, then guardian (Phase 2); writers (Phase 3). The dossier is assembled by `process_paper` after the writers task. Each task
    runs an existing stage on a private scratch analysis and the guardian merges them in a fixed order, so parallel output equals
    sequential output. `options["task_workers"]` sets the pool size (default 4).
76. Task statuses: queued, working, completed, partial, failed, blocked, not_applicable, needs_review. A `requires` dependency that did
    not complete makes a task `blocked` without running it; a task that raises is `failed` and the paper continues. A task the Lead
    Investigator decides not to run is finished before it starts (`agent.skipped`, no start event, no timing), so no agent is ever shown
    working on something it did not do. This is tested.
77. Lead Investigator (`pipeline/lead.py`): the request becomes a `ReviewIntent` (depth, focus, skip, optional clarification), by the
    cheap model when one is available and by a keyword reading otherwise. Focus is emphasis only. Only an explicit "skip/don't/without X"
    removes an agent, and "quick" removes the methodology audit; both appear in `plan.json` with the reason. Data and code tasks are
    `not_applicable` when nothing was supplied; model tasks are `blocked` with `--no-llm` or when no claim was extracted. The plan is
    built after the claims exist (`papers/<id>/plan.json`); `intent.json` is written per run. The clarification question is stored and
    published but nothing asks the user yet (X8).
78. Events (`pipeline/events.py`) now use the spec vocabulary and carry a run-wide `seq` and `investigation_id`: `investigation.created`,
    `investigation.intent`, `paper.started`, `document.parsing.started`, `document.parsed`, `phase.<phase>.started|completed`,
    `claim.extracted`, `investigation.plan.created`, `agent.started|completed|failed|skipped`, `verification.started|completed`,
    `evidence.mapped`, `dossier.generated`, `paper.finished`, `collection.started|completed`, `investigation.completed|failed`,
    `paper.rerun.started|finished`. The old `stage_*` and `run_*` events are gone; the API stage matrix and the web reducer were migrated.
    CLI runs now write `events.jsonl` too. `finding.*` events come with X2.
79. `sei run --instruction "..."` passes a request through the same path as a voice or typed request.
80. Behaviour change: an exception in the writers step used to discard the whole analysis; it now fails only that task.

81. X2: every finding has a stable `ref` (`verify/refs.py`, from class, claims, checks, cited locators and the title at creation), so
    `finding.detected` and the settling event refer to the same record even after the guard rewrites the title. Check tasks, the
    evidence task and the methodology task announce a finding (`finding.detected`, status `needs_verification`) as soon as they hold
    it; confirmations are announced only when settled. The guardian task then emits exactly one `finding.verified`, `finding.revised`
    or `finding.rejected` per finding, and a `finding.rejected` for any announced finding that did not survive merging. Tested: each
    announced ref is settled once and nothing is settled unannounced.
82. `Finding` gained `guardian` (disposition accepted, revised, downgraded or rejected, with reasons and the challenges it went
    through), `contributors` (agents), `ref` and `demoted_reason`. Dispositions are bookkeeping over the validators' decisions
    (`verify/guardian.py`) and never change a verdict. This replaces the plan's separate `review_status` field. Unverified findings
    are `downgraded`, never `accepted`.

83. X3 dossier: sections A to I of the spec (`dossier/render.py` `SECTION_NAMES`): Paper information, Summary, Main claims, Evidence
    check, Data and code check, Reporting gaps, Documented problems, Questions, Recommendation. The old "Reporting gaps" section
    held both lists; they are now two sections over the same two finding lists (`reporting_gaps_missing`, `reporting_gaps_documented`),
    so the records did not change. Authors and publication details are not extracted from the PDF and the dossier says so.
84. Data and code statuses use the spec's words (`dossier/status.py`): dataset and code are verified, partially verified, failed, could
    not run or not applicable; the reproduction attempt is reproduced, partially reproduced, not reproduced, could not run or not
    applicable. I added a sixth reproduction value, `ran_no_comparison` (scripts ran but no output could be compared with a reported
    value), because calling it any of the five would be untrue. Statuses are derived from the recorded checks; a run that could not
    execute is never `failed`.
85. Each claim in the Evidence check lists its verification methods and coverage (independently verified, or text evidence only),
    read from the findings its verdict cites. `PaperInfo` records the materials, the instruction, depth, focus and the agents the
    plan did not run, with reasons. Dossiers written before X3 stay readable (new fields default).

86. X4 investigations (`api/investigations.py`): `POST /api/investigations` makes a draft run directory, `POST .../files` adds files one by
    one (classified and probed: page count, columns, lines, archive size; unsupported and unreadable files are listed with the
    reason, supplements with several papers present are `unassigned` until `PATCH .../files/{id}`), `GET /api/investigations/{id}` is the
    state snapshot (status, intent, files, plan and tasks per paper, last event sequence), `POST .../start` runs the same pipeline with
    the instruction. The investigation id is the run id. Archives with no paper id are unpacked into papers (a root PDF makes one
    paper); with a paper id they are kept as supplements and extracted by intake.
87. Events are resumable: SSE lines carry `id: <seq>`, and `?after=` or `Last-Event-ID` skips what a client has seen. A draft's events
    (`investigation.created`, `document.uploaded`) continue into the run's stream (`investigation.started` follows).
88. Restart recovery: starting the app marks runs that were queued or running as `interrupted` and appends `investigation.interrupted`;
    `POST /api/runs/{id}/resume` runs an interrupted or failed run again from its stored input (cached model answers). This replaces a
    real job queue; a crashed run is re-run, not continued mid-stage.
89. Persistence: `DATABASE_URL` (SQLite by default, any SQLAlchemy URL), Alembic migrations in `api/migrations` (first revision
    `0001`; a database made before migrations is stamped, not recreated); `rebuild_db` keeps the schema. PostgreSQL is supported
    through the `postgres` extra but was not exercised here.
90. Access control: optional `VERITY_TOKEN` (bearer or `?token=`), `/api/health` open, and a per-run read-only share token (GET only,
    that run only, revocable). No user accounts and no `owner` field: the plan's owner field was dropped because a single shared
    token has no owners.
91. Voice: `POST /api/voice/transcribe` forwards audio to an OpenAI-compatible endpoint when `STT_API_KEY` is set (503 otherwise, so the
    viewer falls back to browser recognition or typing), records `voice.transcribed` on the investigation, never echoes the key, and
    is tested with a mock transport only. `/api/health` reports `stt_configured` and `auth_required`.

92. X5 Ask the Auditor (`agents/ask.py`, `POST /api/runs/{id}/ask`): the stored review becomes records (claims with verdicts, every
    finding with its Evidence Guardian record, failed and not-run checks, task statuses, data and code status, recommendation,
    coverage, author questions, notes, scope, collection summary), retrieved by BM25 plus rules for questions of a known shape
    (reproduction, uncertainty, authors, recommendation, what was skipped, a named finding or "the second claim"). The cheap model
    answers from the retrieved records only; the answer is accepted only if every cited record, finding id and location exists in
    the review, it is short and it cites a record when it claims to answer. Otherwise, or with no model, the answer is assembled
    from the records (`mode: records`) with a note. An unanswerable question gets "does not contain" and a `missing` statement.
    Answers are logged to `ask.jsonl`. Found by test: a keyword pattern matched "scope" inside "telescope"; all patterns are word-bound.

93. X10 impact analysis (`verify/impact.py`, `dossier/flags.py`): a source is a locator (a table, a cell, a code range) or a file. A
    finding depends on it when one of its citations is the source, lies inside it, or contains it (path-prefix containment, so
    Table2 does not match Table20); a claim depends on it through those findings, through its own locators, or through the
    evidence graph. `POST .../flags` stores `review_flags.json`, sets `Finding.review_flag` and `ClaimVerdict.needs_review`, and renders
    the dossier again with a visible "NEEDS REVIEW" marker and the note that the recommendation was not recomputed. It never changes
    a verdict. A re-run keeps the flags and recomputes their dependents. `source.flagged` and `source.unflagged` events are emitted.
    "Re-run relevant checks" is the existing paper re-run; re-running only the affected checks is not implemented.

94. X6 foundation: Tailwind v4 without preflight (utilities only; the old audit screens keep their plain CSS, now inside `@layer legacy` so
    utilities win on the dark screens), shadcn-style primitives written by hand (no CLI), Motion, Three.js with react-three-fiber 8.
    `state/investigation.ts` is a pure fold of the stored events; every panel and the sphere read only that state. The sphere state is
    derived (thinking while the paper is read, deploying after the plan, investigating while verification agents work); only `listening`
    comes from the microphone. `useInvestigation` replays the stored history, resumes after the last sequence number and stops
    reconnecting to an investigation that is finished or unknown.
95. X7 sphere (`components/sphere`): 14000-point GLSL shader sphere with adaptive particle count (9000, 5500, 3200), eight states eased over
    about 0.6 s, agent nodes with travelling packets, reduced-motion and no-WebGL fallbacks, pause when hidden. Measured on one machine
    (RX 5700 XT): 6.1 ms per frame at 300 to 700 px, i.e. the 165 Hz refresh interval, so this says nothing about slow laptops; the
    adaptive step-down was triggered once under 30x CPU throttling.
96. X8 landing and voice: lazy draft creation, per-file table (status icon and text, probe detail, reason), inline paper assignment,
    MediaRecorder plus AnalyserNode for the sphere, server transcription first and browser recognition only when the server has none,
    editable transcript and explicit confirmation, no-model notice with a pre-set toggle. Probe errors no longer reveal server paths.
97. X9 workspace: sphere on top of the centre column, phase bar, activity line, completion panel; agent roster with status icon and label;
    inspector sheet; findings tab with the Guardian's reasons; claims tab; Ask the Auditor bar with example questions; interrupted
    state with Resume; token field on 401; narrow-screen tabs. Not checked: reduced-motion behaviour of the card animations, a finding
    changing state while watched live (the pipeline runs in about 3 s without a model), a real microphone.
98. X11 delivery: `Dockerfile` (viewer built in a first stage, installed editable so config and viewer are found), `docker-compose.yml`
    with PostgreSQL, `docs/DEPLOY.md` (including that hosted platforms cannot run the code sandbox), `sei serve` refuses a non-local
    `--host` without `VERITY_TOKEN` unless `--no-auth`. Runs carry a provenance (live, cached, scripted) shown in the workspace
    header; `/api/runs/{id}/events?replay=true&speed=N` replays stored events at their original pace (each gap capped at 2 s) after a
    `replay.started` event, and the workspace labels it "Precomputed replay". PostgreSQL was exercised with a real container.
99. Open items in the viewer: the legacy audit screens keep the older light design; the bundle is large (three.js sphere is lazy-loaded
    at 905 kB); keyboard and screen-reader use is designed for but untested with assistive technology; the clarification question the
    Lead Investigator may produce is displayed but cannot be answered yet.

100. Landing and workspace redesign (user feedback): the prompt box is the only control at the bottom of the landing screen; the
    "run without a model" and "say an acknowledgement" options are gone (a spoken acknowledgement is now always on where the browser
    supports it, and the placeholder says so; with no model key a one-line notice says the AI steps will be reported as unavailable);
    "Add papers" and "Add supplementary" are small boxes beside the prompt; the sphere is larger; a phase strip (Add papers, Instruction,
    Investigation, Evidence & Verification, Dossier) sits between the text and the prompt; a **Live Activity** column slides in on the first
    interaction and shows a vertical path with a progress bar (on the landing screen from the user's own actions; in the workspace from the
    stored events, where document uploads and the transcription are now feed lines too); a **Research Team** column shows only the agents
    that have started, each with two or three words on what it is doing, and lists agents that did not run with the reason. Progress in the
    workspace is finished steps over ten steps per paper, so it never moves backwards. `PhaseBar` and `AgentRoster` were removed.

101. Hackathon alignment (the competition description and FAQ were supplied; `docs/HACKATHON_CHECKLIST.md` maps every requirement to
    the code and tests). Changes: (a) one **OpenRouter** key for both model tiers (`OPENROUTER_API_KEY`; `deepseek/deepseek-v4.1-flash`
    and `deepseek/deepseek-v4-pro`; the `reasoning` object, usage accounting and provider routing are sent; cost is recorded per paper);
    (b) claim verdicts are the rubric's **Verified / Contradicted / Cannot be assessed**: "Partially supported" is Cannot be assessed marked "only partly
    supported" (never Verified), and the old four-level grade stays as `detail` for the recommendation rule; (c) the recommendation is always one of
    the four rubric labels: when nothing could be assessed it is Major revision with low confidence and `assessed: false`, and the text
    says it is a placeholder (older runs with "Cannot be determined" still load); (d) the dossier has **eight** sections: documented
    problems and missing information are two parts of Reporting gaps (this replaces the separate "Documented problems" section of the
    product specification, because the rubric names one section); (e) **cited resources are fetched** (`ingest/fetch.py`): GitHub,
    Zenodo, Figshare and OSF records named in the paper, only when the folder lacks code or data, never searching for reviews (rule 5(b));
    (f) **R scripts are analysed and executed** in the sandbox image (Debian R plus common packages); (g) `llm_usage.json` records cost and
    seconds per paper. Repository links are now also read from the body text, not only the availability statements and references.

102. First run on the user's own PDFs (a report and a slide deck about confidential computing). Findings and fixes: (a) claim extraction
    read only units under abstract, results, discussion or conclusion headings, so a document without them gave the model a few stray
    lines and no claims; it now reads the whole text (spread over the document when long) when there is no abstract and almost nothing
    under those headings; (b) the dossier is also written as a formatted **PDF and Word document** (`dossier/export.py`, one structured
    description rendered twice) and the collection summary likewise; the web screen labels "PDF report", "Word document", "Markdown",
    "HTML" and "Export everything (.zip)". Live cost for the report: about $0.02 and 2.4 minutes.

103. The agent fleet. The pipeline was a fixed graph of single-shot model calls; it is now agentic where it matters
    (`agents/runtime.py`: a tool-using loop; tools are plain code over the source index). (a) **One claim investigator per claim, all
    in parallel**: each starts from candidate units and may `search`, `read` a unit, or consult the deterministic `checks` (recomputed
    statistics, data recomputation, code runs) before it finishes with evidence edges; an edge may only cite a unit the agent was
    shown, and every edge still goes through the entailment and citation validation steps. (b) **One skeptic per finding, in
    parallel**: it may read, search and consult checks, then upholds, weakens or overturns. Not challenged: the record of a script
    not run, and confirmations that code recomputed or reproduced (a first live run showed models overturning correct
    recomputations; arithmetic is not an opinion). (c) **Re-planning**: an investigator that finds nothing is replaced by a second
    one with more reasoning effort; a claim reading that finds nothing is retried by the strong model over the whole document; a
    methodology audit that fails is repeated at low effort. Each revision is an event, is listed under "Plan revisions" in the
    dossier, and is written to `agents.json` with every agent's steps. New events: `agent.spawned`, `agent.step`, `agent.finished`,
    `plan.revised`; the Research Team column shows the fleet live. Live result on the synthetic paper: about 185 model calls,
    $0.20, 5 minutes (the single-pass pipeline: 31 calls, $0.10, 6 minutes). New settings: `agents.*` and
    `budgets.max_concurrent_llm_calls: 8`.

## Still open after M9

- Vision transcription of whole tables and figures (the S1 fallback for image-only tables): on the plan's cut line, not
  built. The guard's vision step only re-reads single cells. Failed extraction is reported as `not_run` (decision 69).
- A run on real papers, and any prompt tuning that needs one. Research lineage (10.3) and the CI-overlap rule are not built. Keyboard and screen-reader
  use of the viewer was designed for (ARIA tabs, text equivalents for charts and the graph) but not tested with assistive
  technology. The built bundle is large (the pdf.js worker is 1.4 MB).

## Known limits

- K-S02 and K-A03 read the sign of an estimate written as "8.3 points lower" from the wording; an unsigned estimate next to a negative interval without such a word is `not_applicable`.
- M3: K-S08 (plausibility) needs Min and Max columns in the same table row; a range stated only in prose is not used.
  K-A02 needs a row or column headed Total. K-A03 compares only labelled statistics, CIs and "X points higher" or
  "difference was X" phrasing, not percentages. These patterns are what the synthetic papers and the unit tests cover;
  other layouts yield `not_applicable` or nothing, never a failure.

- The prompts have not been run against real models, so wording, schema acceptance (notably Kimi's strict-schema
  rules for `$defs`, and DeepSeek returning blank content in JSON mode) and the claim and evidence quality are
  untested. `sei check-llm` and one real run on the fixture are the first things to do once keys exist.
- Entailment is checked per cited unit; a claim supported only by several units together is judged unit by unit.
- M1 parser limits still apply (appendix pages with rotated text, tables without ruling lines, scanned pages).

## Open questions for the user (plan 16.2)

- API keys for both providers (as environment variables) and the token or money budget. **Blocks the first real run.**
- Deadline and what is submitted (affects scope: cut line, viewer).
- Docker on the final machine; languages of the supplied code. Blocks M5.
- Collection size and fields; sample papers available now (would let me tune M1 and the prompts on real papers).
- Published judging criteria; required dossier format; viewer hosting.
