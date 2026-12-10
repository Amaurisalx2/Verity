# Verity

Verity reviews a collection of scientific papers and writes one **evidence dossier** per paper plus a short
**collection summary**. It reads each paper, extracts its claims, searches for evidence in the paper, re-runs statistical
and data checks where possible, executes supplied code in a sandbox, and labels every claim **Verified**, **Contradicted**
or **Cannot be assessed**. The model proposes; code decides. No finding reaches the dossier unless its citation resolves
and the cited text is checked: a locator that does not exist, a quote that is not in the unit, a number that is not in
the cited text, or a statement the unit does not entail is dropped or marked unverified.

The command line tool is called `sei` (Scientific Evidence Intelligence). `README_JUDGES.md` is a shorter install and
citation guide; this file is the complete one.

## Quickstart

Requirements: Python 3.11 or newer. Docker is optional (only for executing supplied code). Node is optional (only for
the web UI).

**Windows (PowerShell):**

```powershell
git clone https://github.com/Amaurisalx2/Verity.git
cd Verity
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"

# One command on a folder of papers (no model, no Docker):
sei run C:\path\to\papers --out runs --run-id review --no-llm --no-code
```

If PowerShell blocks activation, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` for that terminal.

**macOS / Linux:**

```bash
git clone https://github.com/Amaurisalx2/Verity.git
cd Verity
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

sei run /path/to/papers --out runs --run-id review --no-llm --no-code
```

With a model key, omit `--no-llm`:

```bash
sei run /path/to/papers --out runs --run-id review
```

The command prints the run directory, e.g. `runs/review`.

If the `sei` launcher is not on `PATH`, or Windows/Git Bash denies it with `Permission denied`, every command works
through the module instead:

```bash
python -m sei.cli run /path/to/papers --out runs --run-id review --no-llm --no-code
```

## API keys

Verity uses one [OpenRouter](https://openrouter.ai) key for both model tiers. Create one at
<https://openrouter.ai/keys>. The key is read from the environment and is never written to the repository.

| Variable | Required for |
|---|---|
| `OPENROUTER_API_KEY` | all model stages: claims, evidence, entailment, skeptic, methodology, collection comparison, summaries, questions |

PowerShell:

```powershell
$env:OPENROUTER_API_KEY = "sk-or-v1-..."
```

bash / zsh:

```bash
export OPENROUTER_API_KEY="sk-or-v1-..."
```

You can also put it in `.env` in the project root (copy `.env.example` to `.env`); `.env` is git-ignored.

Default models in `config/default.yaml`:

| Tier | Model | Used for |
|---|---|---|
| cheap | `deepseek/deepseek-v4.1-flash` | claim extraction, summaries, author questions, request reading |
| strong | `deepseek/deepseek-v4-pro` | evidence mapping, entailment, methodology audit, skeptic |

Change the names, base URL or key variable under `models.cheap` / `models.strong` in `config/default.yaml`. To use a
different OpenAI-compatible provider, set `base_url`, `api_key_env` and `reasoning_style` there.

Check the key and both tiers before a run:

```bash
sei check-llm
```

Without a key, use `--no-llm`: ingestion, deterministic statistics/arithmetic checks, data integrity and dossier
rendering still run. If you forget `--no-llm`, the first model call fails with
`environment variable OPENROUTER_API_KEY is not set (API key for ...)`; the paper still gets a degraded dossier.

## Input layout

Pass a directory. Each paper may be its own subfolder (recommended) or a loose PDF. Put supplements, data and code next
to the paper so Verity can review them:

```text
papers/
  my-paper/
    paper.pdf
    supplement.pdf
    data/results.csv
    code/analysis.py
    code/requirements.txt
  another-paper/
    paper.pdf
```

`papers.yaml` is also accepted when present; loose PDFs become one paper each. Files with the paper id in the name
(`Q01_results.csv`) are assigned to that paper. Several PDFs in one folder are split into papers when the layout allows;
a folder without a PDF still becomes a paper with a dossier that says so. Corrupt, encrypted, image-only, oversized
or unreadable files are reported, never crash the run. Archives are extracted with a hostile-archive-safe extractor.

## What you get

```text
runs/review/
  papers/<paper_id>/
    dossier.md          complete review, 8 sections
    dossier.html        self-contained, clickable citations
    dossier.pdf         formatted report
    dossier.docx        formatted report
    dossier.json        machine-readable record
    findings.json       every finding, including dropped/unverified
    claims.json
    checks.json
    evidence_graph.json
    logs/llm_calls.jsonl
  collection/
    summary.md          collection summary
    summary.{json,pdf,docx}
    relations.json
```

The dossier has eight sections: **Paper information**, **Summary**, **Main claims**, **Evidence check**, **Data and code
check**, **Reporting gaps**, **Questions**, **Recommendation**. Claims carry only `Verified`, `Contradicted` or
`Cannot be assessed`; a claim supported only in part is `Cannot be assessed` and says “only partly supported”. Findings
carry a severity (`critical`, `high`, `medium`, `low`, `info`), a method (`code_recompute`, `code_run`,
`text_comparison`, `llm_entailed`), a confidence, and at least one citation.

Locator formats:

| Kind | Example | Meaning |
|---|---|---|
| text | `my-paper/paper.pdf#p13/sResults/para2` | page 13, section Results, paragraph 2 |
| table cell | `my-paper/paper.pdf#p7/table2/r3c1` | page 7, table 2, row 3, column 1 |
| table | `my-paper/paper.pdf#p7/table2` | whole table 2 |
| figure | `my-paper/paper.pdf#p4/fig2` | figure 2 on page 4 |
| code | `my-paper/code/analysis.py#L10-L24` | lines 10–24 of a code file |
| data | `my-paper/data/results.csv#r5/score` | row 5, column `score` |

In `dossier.html`, every locator is a `<span class="cite" data-locator="...">`; clicking it highlights the source.
The collection summary cites papers and findings as `paper_id:F-001`, and every locator it prints is backed by a
validated relation.

## Validating output

Run this after a review. It checks the eight sections, finding references and every locator in the rendered dossier;
it must print `[]` for every paper.

```bash
python - <<'PY'
import glob, json, re
from sei.models import Dossier, Finding
from sei.dossier.validate import validate_dossier

LOC = re.compile(r"[A-Za-z0-9_.\-]+/[^\s#()\[\],;<>&]+#[^\s,;()\[\]<>&]+")
for p in glob.glob(r"runs/review/papers/*"):
    d = Dossier.model_validate_json(open(p + r"/dossier.json", encoding="utf-8").read())
    fs = [Finding.model_validate(x) for x in json.load(open(p + r"/findings.json", encoding="utf-8"))]
    locs = {t.rstrip(".") for t in LOC.findall(d.summary or "")}
    print(p, validate_dossier(d, fs, locs))
PY
```

The examples in `examples/real-6-papers/` are generated dossiers and the collection summary for six open-licence
papers. They contain no publisher PDF and no run logs.

## Docker sandbox for code execution (optional)

Docker is **not needed** to read papers or produce dossiers. It is needed to execute supplied code.

```bash
sei build-sandbox
```

The image runs a fresh container per script with no network, a read-only root, a non-root user, `--cap-drop ALL`,
`no-new-privileges`, memory/CPU/pids limits and a writable tmpfs; only a copy of the supplied files is mounted at
`/work`. The host enforces the wall-clock limit and kills the container on timeout or output flood. Code never runs on
the host. Without Docker, code checks are `not_run` with an explicit note, and the dossier is still complete. See
`docs/DEPLOY.md` for hosted environments.

## Web UI (optional)

The CLI does not need Node. To use the viewer:

```bash
cd web
npm install
npm run build
cd ..
sei serve --runs runs
```

Open <http://127.0.0.1:8000>. For development, `npm run dev` runs on port 5173 and proxies `/api`.

## Expected time and cost

Measured cold run (no cache, six real papers, 47–48 claims, `run_real.py --paper-tokens 250000`):

- **Whole collection wall time:** 868.3 s and **$0.415** ($0.069 per paper). That is **144.7 s of wall time per paper**
  because four papers run in parallel; it is not the wait for one paper.
- **One paper on its own:** 311–688 s, mean about **489 s**; expect **5–11.5 minutes** for a single paper. BICEP2 is
  the slowest at **688 s (about 11.5 minutes)**; treat ~13 minutes as a safe planning figure.
- BICEP2's 688 s is not mostly ingest: S1 ingest was 131.5 s, methodology S4d 407 s, evidence S3 391 s and guardian S5
  143.9 s (stages overlap, so they do not sum to the wall time).
- These numbers use the benchmark's **250,000 tokens/paper cap**. With that cap the dossier notes say the skeptic pass
  and the model summary were stopped by the budget. The shipped `config/default.yaml` uses **2,000,000 tokens/paper**,
  so a default run may do more model work (full skeptic, model summary) and its time and cost are **not measured**
  (`[NO PROBADO]`). To reproduce the benchmark numbers, pass `--budget-paper-tokens 250000`.
- A warm response cache reduces the same six-paper run to about 146 s and $0.004; cache hits cost no tokens.
- Costs depend on OpenRouter prices and paper length; the per-paper token budget is enforced and a paper that exhausts
  it still produces a dossier.

## How it works

```text
PDF + supplements/data/code
        │
        ▼
ingest ──► claims ──► plan ──┬─► statistics/arithmetic checks
        │                   ├─► data integrity/recomputation
        │                   ├─► code static review/execution
        │                   └─► methodology audit
        │
        ▼
claim investigators (one per claim) ──► evidence edges
        │
        ▼
citation validator ──► entailment ──► skeptic ──► Evidence Guardian
        │
        ▼
claim verdicts + evidence graph + dossier writers
        │
        ▼
per-paper dossiers + collection analysis
```

The model proposes claims and evidence; code decides what is admissible. A citation must resolve to a real unit, its
quote must occur in that unit, every cited number must occur there, and a strong-model entailment check must accept the
statement. A text-comparison check is not called a recomputation. Generated summaries, author questions and collection
relation explanations may only contain numbers present in their cited units; otherwise the sentence is dropped or falls
back to a deterministic template. Instruction-like text found inside a paper is quarantined and cannot change a verdict.

Every failure path ends with a dossier: unparseable/encrypted/scanned PDF, oversized input, missing model key, provider
402/429/5xx, exhausted budget, Docker absent, broken data/code files. The failure becomes an explicit note, not a
missing output.

## Design choices and a documented failure

- Citation-first: the validator and entailment gate run before numbering; invalid findings are dropped, not shown.
- Deterministic checks first: statistics, data and code checks run before model agents and their findings merge first.
- Conservative labels: `Cannot be assessed` when evidence is missing or only partial; never “Verified” for a partially
  supported claim.
- Never zero: a complete dossier is a hard requirement for every paper.
- One model family for proposal and verification: the strong tier checks the cheap/strong proposals. This is a known
  limitation, not independent human review.

**Documented failure: the token counter counted twice.** In the second real run, `settle` and `ledger.add` both
subtracted the same call from the per-paper budget. The papers had claims and findings, but **0/6 had a model summary**:
the budget was exhausted before S6, and `llm_calls.jsonl` contains no `summary` or `question` call for that run. The
duplicate `add` was removed in commit `c59c5da`; the next run produced 6/6 summaries. Evidence:
`docs/PHASE3_REPORT.md` and `runs/real_live2/20261210-000155/papers/*/logs/llm_calls.jsonl`. Lesson: the budget counter is
part of the evidence path; if it is wrong, the system degrades silently.

The first live run also hit HTTP 402 `in_flight_budget_exhausted` with eight calls in flight and a BICEP2 ingest timeout;
those were separate fixes. They are recorded in `docs/PHASE2_REPORT.md`.

## Evaluation

Measured:

- Synthetic error-injection benchmark, no model: **84/84 citations valid**, **18/18 deterministic recall**,
  **47/47 high-confidence calibration**, 0 spurious collection relations. See `eval/report.json`.
- Real six-paper benchmark (BICEP2, OPERA, eLife/RPCB, PLOS ONE, Frontiers, MDPI): 47–48 claims; cached final
  **81/81** valid citations; cold run **87/87** and **6/6** dossiers valid. See `eval/real/report_final.json` and
  `eval/real/report_cold.json`.
- Adversarial tests: a real unit that does not support the sentence → `not_entailed`/dropped; nonexistent locator or
  quote → `citation_invalid`/dropped; invented number in a finding, summary, question or relation → dropped; invented
  code file/line → locator rejected.
- Hostile-input matrix: corrupt, empty, encrypted, image-only, oversized, hidden-text, instruction-injection, rotated,
  blank, no-PDF, garbage supplements, wide CSV, unicode names and empty folders all produce a complete valid dossier
  (`tests/integration/test_m9_robustness.py`).

Not measured:

- Human-confirmed expected-finding recall and human false-alarm triage on the real corpus. Keyword hits are candidates,
  not ground truth (`eval/real/expected_findings.json`).
- A real paper that supplies **both** data and code and runs end to end in live mode. The full data+code path was tested
  on the synthetic fixture (data verified, code verified, reproduction reproduced).
- Bit-for-bit determinism across fresh model runs. Cache hits are deterministic; fresh calls vary.
- Locator precision beyond the validator on every finding; a 20-finding manual sample had one doubtful support (F-011).

## Known limitations

- **Text-only verification can mark a claim Verified when the paper merely asserts it.** Verified means the cited text
  entails the claim; it does not mean an independent study or computation confirmed it. Coverage shows
  `claims_independently_verified` separately, and is often 0 when no data or code were supplied.
- **Tables with counts are not fully recomputed yet.** Percentages, p-values, CIs and sample sizes have checks; column
  and row totals, and count consistency inside arbitrary tables, do not.
- **The parser can lose headings and tables in unusual layouts** (scanned pages, rotated text, no ruling lines,
  multi-column edge cases). Lost extraction is reported as `not_run`, not as a paper error.
- **Title and authors may not be extracted.** Paper information says what was and was not read.
- **Fresh model runs vary.** Different wording, evidence candidates and even a finding can change between runs; the
  cached run and a cold run are not bit-identical. The skeptic and budget order can change which finding survives.
- **The verifier is from the same model family as the proposer.** It is a second prompt/tier, not an independent
  reviewer.
- **No OCR.** Image-only PDFs yield a degraded dossier.
- **Collection relations need a model** for cross-paper claim comparison; without one the summary says so.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `environment variable OPENROUTER_API_KEY is not set` | Set the variable in this terminal, or add it to `.env`; or use `--no-llm`. |
| `401` / invalid key | Create a key at OpenRouter, set it again, run `sei check-llm`. |
| `402` / budget exhausted | Check the provider balance; raise `budgets.tokens_per_paper` or `--budget-paper-tokens`; the paper still gets a dossier. |
| `429` / rate limited | Wait and rerun; the client retries with backoff. Reduce `budgets.max_concurrent_llm_calls` if persistent. |
| Docker errors / `sandbox_unavailable` | Start Docker Desktop or use `--no-code`; text review needs no Docker. |
| Encrypted or scanned PDF | Dossier is produced with a note; there is no OCR. Provide a text PDF. |
| Ingest timeout on a large paper | Raise `--paper-wall-seconds` or `budgets.max_pdf_pages`; BICEP2 is the known slow case. |
| Windows path with `#` or long name | Quote the path and try a short folder name; `researchpaperfortest#1.pdf` should be copied to `paper.pdf`. |
| `sei: Permission denied` or command not found | Use `python -m sei.cli <same arguments>`; the package is installed, only the launcher is blocked. |
| Viewer blank | Run `npm run build` in `web/`; the CLI does not need it. |
| Duplicate `--run-id` | The existing folder is reused/overwritten; use a new `--run-id` to keep both runs. |

## Running the tests

Targeted (fast):

```bash
python -m pytest -q tests/unit/test_verification.py tests/unit/test_writers.py tests/unit/test_collection.py
python -m pytest -q tests/integration/test_m9_robustness.py
```

Full suite (offline, about 8–9 minutes; Docker tests run when a daemon exists):

```bash
python -m pytest -q
```

The current tree reports **775 passed** in about 9 minutes on Windows with Docker.

## Project layout, licence and credits

```text
src/sei/          pipeline, agents, checks, ingestion, verification, dossier, API
tests/            unit and integration tests, fixtures and generated hostile inputs
eval/             synthetic injection harness and real-paper benchmark manifests/reports
examples/         generated dossiers for six open-licence papers (no publisher PDFs)
web/              React viewer (optional)
docs/             phase reports, deployment notes, demo
config/           default models, budgets and thresholds
```

MIT licence; see `LICENSE`. Examples: six papers under CC BY licences, listed with DOI and licence in
`examples/real-6-papers/SOURCE.md`; no publisher PDF is included. Third-party skill folders and local caches are not
part of the repository.
