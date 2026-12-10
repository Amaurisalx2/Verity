# Verity

Verity reviews a collection of scientific papers and writes one **evidence dossier** per paper plus a short
**collection summary**. It checks each paper's main claims against the paper's own tables, the supplied data and the
supplied code, and it never states anything it cannot point to: every finding cites a locator (a paragraph, a table
cell, a figure, a code line range or a data cell), and code verifies each citation before it is shown.

Findings are discrepancies in the reported material, not determinations about the authors. Each finding says how it was
verified (code recomputation, text comparison, code execution, or model judgment) and how confident that makes us.

Judges in a hurry: `README_JUDGES.md` is the short install, run, output and citation guide.

The command line tool is called `sei` (Scientific Evidence Intelligence). `AGENT_PLAN.md` is the full design;
`PROGRESS.md` records what is built, every decision, and the measured results.

## What you get per paper

`dossier.json`, `dossier.md`, a self-contained `dossier.html`, and formatted **`dossier.pdf`** and **`dossier.docx`** reports (cover block, recommendation, at-a-glance table, tables of claims and findings with severity and source, appendices for assessment notes and cited evidence; the collection summary has the same two formats) with eight sections: Paper information (materials reviewed,
scope and the user's instruction, review steps not run), Summary (150 words or fewer), Main claims, Evidence check
(Verified, Contradicted or Cannot be assessed per claim, with citations, the verification methods and coverage; a claim that
is supported only in part is Cannot be assessed, marked "only partly supported"),
Data and code check (dataset, code and reproduction status: what was verified, what failed, what could not be run),
Reporting gaps (documented problems the paper itself supports, kept apart from missing information), Questions for the authors,
Recommendation (Accept, Minor revision, Major revision or Reject, with a confidence level and the findings that drove it). A paper that cannot be parsed, or whose code cannot run,
still gets a complete dossier that says what could not be assessed and why.

Across the collection: conflicting findings, studies that share data, what further evidence is needed, and reporting
issues that recur.

## Requirements

| For | You need |
| --- | --- |
| Everything | Python 3.11 or newer |
| Model stages (claims, evidence mapping, entailment, skeptic, methodology audit, collection comparison) | One key, `OPENROUTER_API_KEY` (https://openrouter.ai), serves both tiers: `deepseek/deepseek-v4.1-flash` (cheap) and `deepseek/deepseek-v4-pro` (strong). Without a key everything deterministic still runs |
| Running the supplied code | Docker (Docker Desktop on Windows or macOS). Code never runs outside the container |
| The viewer | Node 20 or newer, only to build it once |

## Quick start (about 10 minutes, no API keys, no Docker)

```bash
git clone https://github.com/Amaurisalx2/Verity.git
cd Verity
python -m venv .venv
.venv\Scripts\activate          # Windows;   source .venv/bin/activate on macOS and Linux
pip install -e ".[dev]"

# 1. Review the bundled synthetic paper with the deterministic checks only
sei run tests/fixtures/papers --no-llm --no-code --out runs --run-id quick
#    -> runs/quick/papers/P01/dossier.md, dossier.html, findings.json ... and runs/quick/collection/summary.md

# 2. Build a demo collection (scripted model answers, so no keys) and look at it in the viewer
python scripts/make_demo_run.py            # writes runs/demo (uses Docker if it is available)
cd web && npm install && npm run build && cd ..
sei serve --runs runs                      # open http://127.0.0.1:8000
```

The viewer opens on a landing screen: add a paper (and its data or code), say or type what to look at, and start. The workspace then
shows the Lead Investigator's plan, the agents at work, findings as they are verified, and finally the dossier. Open
`/i/demo?replay=1` to watch the stored demo run again at its original pace (it is labelled as precomputed). In a dossier, click a
citation: the source is highlighted on the PDF page, on the code lines or on the data row. `docs/DEMO.md` walks through the demo.

Run the tests: `pytest` (offline, a few minutes; the tests marked `docker` skip when Docker is missing) and, in `web/`,
`npm test`.

## The agent fleet

Per paper, Verity runs a fleet of agents rather than one pass. The agents that use a model take real steps: they choose an action
(search the paper, read a unit, consult the deterministic checks), see the result, and go on until they can answer.

| Agent | How many | What it does |
|---|---|---|
| Lead Investigator | 1 | reads your instruction, plans the review, and re-plans when a step fails or comes back empty |
| Research (claims) | 1 | extracts the claims; if the first reading finds none, the strong model re-reads the whole document |
| Claim investigator | one per claim, in parallel | searches and reads the paper, consults the recomputed checks, and proposes evidence for or against its claim; a second investigator takes any claim the first could not find evidence for |
| Statistical, Data, Reproducibility | 1 each, in parallel | code: recompute statistics and data values, run the supplied scripts in the sandbox |
| Methodology Auditor | 1 | audits the design; repeated at low effort if it fails |
| Skeptic | one per finding, in parallel | tries to prove its finding wrong; code-recomputed confirmations are not challenged |
| Evidence Guardian | 1 | validates every citation and merges the agents' results |
| Dossier Writer | 1 | summary and author questions |

`agents.json` in each paper's run folder records every agent's steps and the plan revisions; the workspace shows the fleet live.
Settings are under `agents:` in `config/default.yaml`.

## Using real models

```bash
$env:OPENROUTER_API_KEY="sk-or-..."   # PowerShell, in the same terminal that runs sei; bash: export OPENROUTER_API_KEY=...
sei check-llm                       # one tiny request per tier: confirms keys, endpoints and structured output
sei run path/to/papers --out runs   # full pipeline
```

Useful options: `--papers P01,P02` (a subset), `--no-code` (skip code execution), `--cheap` (cheap tier for every call,
for prompt iteration), `--no-llm` (ingestion and deterministic checks only), `--budget-paper-tokens N`,
`--budget-run-tokens N`, `--paper-wall-seconds N`, `--no-fetch` (do not download the data and code the paper cites). Model answers are cached on disk (`.cache/llm`), so repeated runs on
unchanged input spend no tokens. When a budget is used up the run still finishes: every paper gets a dossier and the
notes and coverage say what was not assessed. Keys are read from the environment only and never logged.

**Which variable and models.** `OPENROUTER_API_KEY` is the only variable. The cheap model is `deepseek/deepseek-v4.1-flash` and the
strong model is `deepseek/deepseek-v4-pro`, both through https://openrouter.ai/api/v1. To use a different OpenAI-compatible provider
or model, change `base_url`, `api_key_env` and `name` under `models:` in `config/default.yaml`; nothing else needs to change
(`reasoning_style: native` sends DeepSeek/Moonshot-style fields instead of OpenRouter's `reasoning` object). The environment variables `SEI_LLM_BASE_URL`, `SEI_LLM_KEY_ENV` (the name of the variable that holds the key), `SEI_MODEL_CHEAP`
and `SEI_MODEL_STRONG` override those settings without editing the file. Page images always go to the cheap model, which reads them (the strong one is text only), also under `--cheap`.

**Cited data and code.** After reading a paper, Verity downloads the repositories and data records the paper itself names
(GitHub, Zenodo, Figshare, OSF) when the folder has no code or no data, within size limits and only from those hosts. They go into a
copy of the paper folder under `runs/<id>/papers/<paper>/material/fetched/`, and the dossier notes list each one. It never looks for
reviews, corrections or comments by other people. Anything it could not fetch is listed with the reason.

**Time and cost.** Each run writes `runs/<id>/llm_usage.json` with tokens, calls, cache hits, the cost in US dollars reported by
OpenRouter, and seconds per paper. No real run has been measured yet, so there is no per-paper figure to quote.

**Honest status:** the model-backed stages have only been exercised with scripted responses, because no API keys were
available while this was built. Run `sei check-llm` and one real run on a sample paper first; expect to tune prompts.
See "Known limits" below.

## Input layout

One folder per paper (the folder name is the paper id), each holding the paper's PDF and optional supplements: other
PDFs, `.csv`, `.tsv`, `.xlsx` or `.json` data, Python or R code, a `requirements.txt` or `environment.yml`, a README.
Loose files sharing a prefix (`P01.pdf`, `P01_data.csv`) and archives (`.zip`, `.tar.gz`) also work, and an optional
`papers.yaml` maps paper ids to files explicitly. Archives are extracted with zip-slip, symlink and size protections.

```
papers/
  P01/  paper.pdf  data/results.csv  code/analysis.py  requirements.txt
  P02/  paper.pdf
```

## Output layout

```
runs/<run_id>/
  manifest.json            every file with class, size and SHA-256
  papers/<id>/             source_index.json  claims.json  evidence_graph.json  checks.json  findings.json
                           dossier.json  dossier.md  dossier.html  logs/ (stages, prompts and responses, sandbox output)
  collection/              summary.md  summary.json  relations.json
  llm_usage.json           calls, cache hits and tokens
```

## Running the supplied code safely

Supplied code is untrusted and runs only in a Docker container: no network, read-only root file system, all
capabilities dropped, `no-new-privileges`, a non-root user, process, memory and CPU limits, a small tmpfs, a wall-clock
limit enforced by the host, capped output, and only a copy of the paper's own files mounted. If Docker or the image is
missing, the code is recorded as "could not be executed in the review environment" and nothing runs on the host.

```bash
sei build-sandbox      # builds the sei-sandbox image from docker/sandbox/Dockerfile (Python scientific stack and R with common statistics packages)
```

A failure to run is never reported as an error in the paper's results.

## The viewer and the API

`sei serve --runs runs [--port 8000] [--input-root FOLDER]` starts the FastAPI app and serves the built viewer. The server
has no login, so it binds to `127.0.0.1` by default and only reads paper folders under `--input-root` (default: the
current folder). Interactive API docs are at `/docs`. For viewer development run `npm run dev` in `web/` (port 5173,
proxying `/api`), and `npm run gen:api` (with the virtualenv active) after an API change to regenerate the typed client.
`sei rebuild-db` recreates the SQLite mirror (`runs/sei.db`) from the run files, which stay the source of truth.

## Evaluation

`sei eval fixtures/` generates synthetic papers whose errors are known exactly (wrong p-values, sample sizes, CIs,
percentages, GRIM-impossible means, code bugs, constants that differ from the paper, unrunnable code, causal wording for an
observational design, reused data, opposing results, and decoys that change only notation), runs the pipeline and
prints the metrics table (also written to `eval/report.json`). Add `--llm` once keys exist to score the model-dependent
injections (3, 11, 15 and the conflict scenario). Latest offline result on 36 synthetic papers: recall 18/18 on the
deterministic injection types, 0 false alarms on clean and decoy papers, calibration 47/47, citation validity 100%.
These show the checks work on the layout the generator produces, not on arbitrary real papers.

## Deployment

`docs/DEPLOY.md`: Docker Compose with PostgreSQL, a VPS, Coolify, Render or Railway, and the one limit of hosted platforms (the
code sandbox needs Docker, so supplied code is reported as not executed there). `sei serve --host 0.0.0.0` is refused unless
`VERITY_TOKEN` is set.

## Ask the Auditor

`POST /api/runs/{id}/ask` with `{"question": "...", "paper_id": null}` answers from the stored review only: its findings, claims,
checks, task statuses, data and code statuses and notes. The cheap model writes the answer from the retrieved records when
one is available; the answer is rejected and replaced by one assembled from the records themselves if it cites a finding,
record or location that the review does not contain. A question the review cannot answer gets "the review does not contain
this" and what would be needed. Every question and answer is appended to `runs/<id>/ask.jsonl`.

## Marking a source unreliable

If a table was misparsed or a data file is not the one the authors used, `POST /api/runs/{id}/papers/{paper}/flags` with
`{"source": "<locator or file>", "reason": "..."}` marks it. Every finding that cites it, and every claim that depends on it
through the evidence graph, shows as "needs review" in the findings, verdicts and dossier, and a re-run keeps the flag.
`GET .../impact?source=...` previews the dependents; `DELETE .../flags?source=...` clears it. Flagging never changes a verdict
or recomputes the recommendation: it marks what must be looked at again.

## Server settings

Environment variables read by `sei serve`: `DATABASE_URL` (default: SQLite at `runs/sei.db`; for PostgreSQL install
`pip install -e ".[postgres]"` and use `postgresql+psycopg://user:pass@host/db`; the schema is migrated automatically with
Alembic), `VERITY_TOKEN` (when set, every `/api` call except `/api/health` needs `Authorization: Bearer <token>` or
`?token=`; there are no user accounts), and `STT_API_KEY` with optional `STT_BASE_URL` and `STT_MODEL` (server-side speech to
text through an OpenAI-compatible `/audio/transcriptions` endpoint; without it the viewer uses the browser's recognition or
typing). A run can be shared read-only with `POST /api/runs/{id}/share`.

## Configuration

All thresholds, tolerances, model names, budgets and sandbox limits are in `config/default.yaml`. Values marked
"assumption" there are not fixed by the plan; `PROGRESS.md` lists each one.

## Project layout

```
src/sei/ingest/      PDF text, tables, figures, numbers, code and data indexing, locators, safe archives
src/sei/checks/      statistical and arithmetic checks, data recomputation, code review and sandbox
src/sei/agents/      model-backed steps (claims, evidence, entailment, planner, auditor, code reviewer)
src/sei/verify/      citation validator, guard, skeptic, confidence, verdicts, findings from checks
src/sei/dossier/     recommendation, dossier build, render, final validation
src/sei/collection/  shared data, conflicts, gaps, collection summary
src/sei/api/         FastAPI app, SQLite mirror, run manager      web/  React viewer
eval/                synthetic paper generator, injections, scoring    tests/   offline test suite
```

## Known limits

- Model-backed stages are untested against live models (see above). Prompt wording, strict-schema acceptance and claim
  and evidence quality are unknown until a real run.
- Parser limits: scanned pages (no OCR), rotated appendix text, tables without ruling lines, equations. A table the parser
  cannot extract is listed as "could not be extracted", never silently skipped.
- Not built (the plan's cut line): research lineage across papers, embedding retrieval (BM25 is used), figure
  transcription, vision fallback for whole image-only tables, notebook execution, re-running a single stage on its
  own (`sei stage` re-runs the paper from cached model answers).
- The synthetic evaluation set is small and deterministic. No real papers were available to measure on.
- The viewer's keyboard and screen-reader behaviour was designed for but not tested with assistive technology.

## Ideas for later

- Run on real papers and tune the parser, prompts and thresholds; publish measured recall on real data.
- OCR and a vision fallback for scanned or image-only tables; figure transcription with approximate values marked.
- Research lineage (shared citations across the collection) and embedding-based claim matching.
- Notebook execution in the sandbox image; Celery job backend; stage-level re-runs.
- Group repeated code-output findings that come from one root cause into a single finding.
