# PROGRESS

## Current milestone

**M2 (end-to-end MVP): code complete; not yet run against the live models** (no API keys were available in this
environment). M0 and M1 are done. Next: M3 (statistical and arithmetic checks, error-injection harness).

Verified after the last edit: `pytest` (about 330 tests, offline, about 20 s) passes. M2 acceptance (plan 15.1) holds
with a scripted model: a run on the fixture produces a dossier with numbered claims, verdicts and citations; every
citation in `findings.json` re-validates against the saved index; the summary is at most 150 words with a locator after
each sentence; the rendered dossier contains no locator that a validated citation does not back. Degradation paths are
tested: claim-extraction failure, budget exhaustion during evidence mapping, entailment dropping everything, and missing
API keys all still give a complete seven-section dossier.

**Before the first real run:** set `DEEPSEEK_API_KEY` and `MOONSHOT_API_KEY` (Kimi K3 needs a one-off top-up of at least
$1 to unlock), then run `sei check-llm`. It sends one tiny structured request per tier and prints OK or the reason.

## Evaluation metrics (latest `sei eval`)

Not available. `sei eval` and `eval/score.py` arrive in M3; the harness starts scoring at M3.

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
    `sei check-llm`. `sei stage` and `sei serve` move to M8, `sei eval` stays M3.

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
- Sandbox: Docker is available (Docker 28.3.2 on this machine; not used yet).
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

## Not in M2 (by plan or by choice)

- Vision transcription of tables and figures (Kimi K3 has image input and the client supports images; the S1 fallback
  and the parser-agreement guard that use it are M6, figure transcription is on the cut line).
- Skeptic pass, methodology audit, code-derived candidates, missing-information findings, `not_run` findings for
  failed table extraction (M3 to M6).

## Known limits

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
