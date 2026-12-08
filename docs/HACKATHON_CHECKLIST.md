# Hackathon requirements checklist

Each line is a requirement from the competition description or its FAQ, where Verity meets it, and what shows it.
**Met** = built and tested offline. **Met, never run on a live model** = the code path exists and passes tests with scripted
model answers; it has not run against a real model, because no key or real papers were available when this was written.
**Gap** = not done; said plainly.

Run it: `sei run <folder of paper folders> --out runs`, or `sei serve` and open the web screen. One folder per paper holds the PDF,
supplements, data and code. See `README.md`.

## What the system must do

| # | Requirement | Status | Where | Evidence |
|---|---|---|---|---|
| 1 | Review every paper in a collection | Met | `sei run` takes a folder of paper folders, runs each, and always writes a dossier, even when a paper cannot be parsed | `tests/integration/test_m9_robustness.py` |
| 2 | Check methods, results, figures, tables and supplements against the main claims | Met, never run on a live model | claim extraction, evidence mapping, entailment, methodology audit (`src/sei/verify`, `src/sei/agents`); PDF tables and figure captions are indexed as sources; supplement PDFs are indexed | `tests/unit/test_rubrics.py`, `tests/integration/test_m2_acceptance.py`; eval: 18 of 18 injected errors found, 0 false alarms (offline, scripted) |
| 3 | Check supplied data and code: do they support or reproduce the reported results | Met for Python and R scripts | data recomputation (`checks/data_recompute.py`), statistics and arithmetic re-checks (`stat_checks.py`, `arith_checks.py`), Python and R (`Rscript`) scripts run in a Docker sandbox with no network (`checks/code_runner.py`); R scripts are also read for missing input files, absolute paths, unseeded randomness and constants that differ from the paper (`checks/code_static.py::analyse_r`). A package missing from the image is reported as "could not be run: package not available" | `tests/unit/test_code_checks.py`, `tests/integration/test_m4_acceptance.py`, `tests/integration/test_m5_sandbox.py` (runs an R script in the container) |
| 4 | Identify and obtain the data and code the paper itself cites (FAQ, rule 5(a)(ii)) | Met, never run against the real services | `src/sei/ingest/fetch.py`: GitHub repositories, Zenodo, Figshare and OSF records named in the paper are downloaded (size limits, fixed host list, https only), put in a copy of the paper folder (`runs/<id>/papers/<paper>/material/fetched/`), listed in the dossier notes. Dryad, GEO and DOI-only references are reported as "not fetched, with the reason". `--no-fetch` turns it off | `tests/unit/test_fetch.py`, `tests/integration/test_x3_dossier.py::test_cited_data_and_code_are_fetched...` (mocked HTTP) |
| 5 | Never look for other people's reviews, corrections or comments outside the folder (rule 5(b)) | Met | The fetcher only requests identifiers found in the paper's own text and reference list, from repository hosts; there is no search and no request for reviews | `fetch.py` host list; nothing else in the code opens a network connection except the model API |
| 6 | Use files inside the folder, including a correction or erratum (rule 5(a), FAQ) | Met | Every file in the paper's folder is indexed, including supplement PDFs; an erratum PDF is just another source the review can cite | `ingest/intake.py`, `ingest/supplements.py` |
| 7 | Trace every finding: paper ID plus exact location (section, page, figure, table, file and line) | Met | Locators look like `P01/paper.pdf#p3/results/para2`, `P01/code/run.py#L10-14`, `P01/data/results.csv#r12/score`; the validator rejects any finding whose citation does not resolve, quote-matches or recomputes | `src/sei/verify/validator.py`, `tests/unit/test_validator.py`; every dossier is checked again at build time (`dossier/validate.py`) |
| 8 | One dossier per paper | Met | `runs/<id>/papers/<paper>/dossier.md`, `.json`, `.html` | all integration tests |
| 9 | A short summary of the whole collection | Met | `runs/<id>/collection/summary.md` (600 words or fewer) | `tests/unit/test_collection.py` |

## The dossier (one per paper)

| Section the rubric asks for | Status | Where in the dossier |
|---|---|---|
| Summary, 150 words or fewer | Met | section 2; the length is enforced and every sentence carries a locator (`tests/integration/test_x3_dossier.py`) |
| Main claims, numbered | Met | section 3: `C01`, `C02`, ... with their locators |
| Evidence check: per claim a verdict of **Verified / Contradicted / Cannot be assessed**, with citations | Met | section 4. Labels follow the rubric and the FAQ answer (the older Supported / Partially supported / Not supported wording is gone). Verified needs full, validated support and Contradicted needs a validated contradiction; a claim supported only in part is Cannot be assessed and is marked "only partly supported". Each verdict cites its findings and their locators |
| Data and code check: what was verified, what failed, what could not be run | Met | section 5, with three lists: Verified, Failed, Could not be run (each with its reason) |
| Reporting gaps: documented problems kept separate from missing information | Met | section 6 has two parts, "Documented problems" and "Missing information"; a test checks that no finding appears in both |
| Questions for the authors | Met | section 7; each question cites the finding it came from |
| Recommendation: Accept / Minor revision / Major revision / Reject, with a confidence level | Met | section 8. Always one of the four labels. When nothing could be assessed it says "Major revision", confidence low, and states in words that this is a placeholder and not a finding about the paper |
| Extra section | Paper information (section 1): files reviewed, scope, steps not run. Not required; harmless |

## Collection summary

| Required content | Status | Where |
|---|---|---|
| Conflicting findings across papers | Met, never run on a live model | `collection/summary.md` section 1 (claims on the same hypothesis in opposite directions) |
| Studies that share the same data | Met | section 2 (identical files by hash, overlapping rows, same repository identifiers); runs offline |
| What further evidence is needed | Met | section 3 |

## FAQ and rules

| Point | Status | Notes |
|---|---|---|
| Output format: any clear format | Met | Markdown, JSON, HTML, a formatted PDF report and a Word document are written for every dossier and for the collection summary; the web screen labels each export |
| Several papers in parallel is optional | Met | up to four papers run at once; each is reviewed independently |
| Evaluation papers may be from any field and may lack data or supplements | Partly | the system does not need data or code (it then says what could not be checked) and fetches cited resources. The prompts and checks were written around statistics-reporting papers; other fields are untested |
| API keys: do not store keys; read them from an environment variable; say which variable and model in the README | Met | `OPENROUTER_API_KEY`; models `deepseek/deepseek-v4.1-flash` and `deepseek/deepseek-v4-pro`; both are set in `config/default.yaml`, so another provider is a config change. No key is in the repository (checked by `git grep`) |
| Speed and cost count; report time and estimated cost per paper in the write-up | Gap until measured | every run writes `llm_usage.json` with tokens, cost in US dollars (from OpenRouter) and seconds per paper. The numbers for the write-up must come from a real run and do not exist yet |
| No time or cost limit is imposed | Met | `--budget-paper-tokens` and `--budget-run-tokens` exist as a safeguard, defaults are generous |
| A user interface is optional; give clear run instructions | Met | `README.md` quick start; `docs/DEPLOY.md` for Docker |
| Reproducibility: valid output | Met | a fresh clone installs, passes its tests, builds the image and runs (see `PROGRESS.md`) |

## Known gaps, in order of how much they matter for scoring

1. **R packages outside the image fail.** The sandbox has no network, so an R script that loads a package the image does not include
   is reported as "could not be run" with the package name. The image carries dplyr, tidyr, ggplot2, readr, readxl, data.table,
   lme4, lmerTest, broom, car, emmeans, metafor and the recommended packages; anything else (for example Bioconductor) is absent.
2. **No live-model run yet.** Prompt wording, the PDF table reader on real layouts, and the cost and time figures are untested.
3. **Whole-table and figure image reading is not built**; tables come from the PDF text layer.
4. **Fetching uses four repository types.** Dryad, GEO, and datasets behind a login are not downloaded.
