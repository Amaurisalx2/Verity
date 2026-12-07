# PROGRESS

## Current milestone

**M4 (data recomputation): done and verified offline with a scripted planner.** M0 to M3 are done. M2 and M4's planner
are still not run against the live models (no API keys). Next: M5 (code execution and review). Docker Desktop is running
now (server 28.3.2), so the sandbox tests can run.

Verified after the last edit: full `pytest` (477 tests, about 1.5 min) passes; offline `sei eval` still meets every M3
target. `tests/integration/test_m4_acceptance.py` runs the real interpreter, comparison, findings and dossier on
generated papers with a scripted recompute plan: injection 3 is detected at the injected table cell, the clean paper
recomputes all mapped values with no discrepancy, and a low-confidence mapping gives a question.

**Before the first real run:** set `DEEPSEEK_API_KEY` and `MOONSHOT_API_KEY` (Kimi K3 needs a one-off top-up of at least
$1 to unlock), then run `sei check-llm`. It sends one tiny structured request per tier and prints OK or the reason.

## Evaluation metrics (latest `sei eval`, mode `--no-llm`, 26 synthetic papers, seeds 7 and 21)

| Metric | Value | Target |
| --- | --- | --- |
| Citation validity | 100% (34/34) | 100% |
| Recall, deterministic types (1, 2, 4 to 8) | 100% (14/14) | at least 90% |
| Locator accuracy | 100% (14/14) | at least 95% |
| False-alarm rate (medium or above, clean and decoy papers) | 0.000 (0 alarms, 10 papers) | at most 0.05 |
| Calibration (high-confidence findings that are correct) | 100% (22/22) | at least 95% |
| Dossier completeness | 100% (26/26) | 100% |
| Seconds per paper | 3.1 | reported |
| Verdict accuracy, injection 11 | not scored: needs the language model | reported |

Injections 9, 10, 12 to 15 belong to M5 to M7. Injection 3 (M4) needs the recompute planner, so like 11 it is generated but skipped without `--llm`. Injection 11 (text says "no significant difference" while the table
is significant) needs claim extraction and verdicts, so it is generated but skipped without `--llm`. Run
`sei eval <dir> --llm` once keys exist. The synthetic set is small and deterministic: these numbers show the checks
work on the paper layout the generator produces, not on arbitrary real papers.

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

## Not in M2 (by plan or by choice)

- Vision transcription of tables and figures (Kimi K3 has image input and the client supports images; the S1 fallback
  and the parser-agreement guard that use it are M6, figure transcription is on the cut line).
- Skeptic pass, methodology audit, code-derived candidates, missing-information findings, `not_run` findings for
  failed table extraction (M3 to M6).

## Known limits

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
