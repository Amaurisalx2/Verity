# Implementation plan: Verity Product Specification

Source: `Verity_Product_Specification.md` (2,207 lines, read in full). Baseline: `AGENT_PLAN.md` M0 to M9, all built and pushed.
This plan adds milestones **X1 to X11**. Every milestone ends with a pushed commit, `PROGRESS.md` updated, and checks run.

## 1. What the spec asks for, in one paragraph

A voice-first "research command center". The user lands on a calm screen with a particle sphere, adds PDFs and supplements,
speaks or types an instruction, and a **Lead Investigator** turns it into a plan and deploys named agents (Research,
Methodology Auditor, Statistical Auditor, Data Auditor, Reproducibility, Evidence Guardian, Dossier Writer). The run is shown as
three phases (Investigation, Evidence & Verification, Dossier Generation) with an agent roster, a live activity feed and
progressive findings, all driven by persisted backend events. It ends in an interactive dossier with clickable citations, and
the user can "Ask the Auditor" follow-up questions grounded in the stored review. Underneath, the integrity rules (real
progress only, "Cannot be assessed", Guardian challenges negative findings, code failures are not paper errors) are
unchanged from the existing plan.

## 2. Gap analysis

"Have" means built and tested. "Delta" is the work in this plan.

| Spec area | Have | Delta |
| --- | --- | --- |
| 3 Principles, findings as structured objects, citation validity vs relevance | Finding model, validator, entailment, confidence | Add `review_status` lifecycle (pending, verifying, verified, challenged, revised, rejected) and Guardian disposition per finding |
| 3.5 Locators with logical and physical position | Locators carry page, printed page, bbox, kind | None |
| 4.2 to 4.4 Landing screen, upload, voice, text path | Viewer has a runs list and a zip upload form | New landing screen, per-file status table, supplement-to-paper assignment, mic capture, waveform, transcription, confirm and edit |
| 4.5 to 4.7 Workspace (sphere, roster, feed, bottom bar), agent inspection, progressive findings | Run page with stage matrix; paper audit screens | New workspace shell, roster, feed, inspector drawer, provisional findings that update |
| 4.8, 6.3.3 Dossier view, export, follow-up | Dossier tab, Evidence Explorer, md/html/zip export | Transition into dossier, share link, ask bar |
| 5 Particle sphere, six states, audio-reactive, reduced motion, fallback | None | New (Three.js points shader, state machine bound to events, 2D fallback) |
| 6.1.1 Lead Investigator interprets request, makes plan, may ask a clarification | Fixed pipeline, no instruction input | New instruction parser and plan object; deterministic fallback without a model |
| 6.1.5, 7, 7.9 Task graph with owner, status, inputs, outputs, dependencies; parallel work | Linear stages S0 to S7, `JobRunner` interface | New task graph, parallel execution of independent workstreams, persisted task records |
| 7.2 to 7.8 Seven named agents | The work exists but is not organised or exposed as agents | Map stages to agents, expose inputs, outputs, checks, errors per agent |
| 6.2.7, 7.7 Evidence Guardian | Citation validator, skeptic pass, parser-agreement guard | Unify as one visible agent that emits accepted, revised, downgraded or rejected per finding |
| 6.2.6 Reproduction outcomes (Reproduced, Partially reproduced, Not reproduced, Could not run, N/A) | Run, compare, not_run statuses | Map to the five spec outcomes in the dossier and UI |
| 6.3.1 Dossier sections A to I (nine) | Seven sections | Add A Paper information (incl. scope and user instructions) and G Documented problems (separate from F Reporting gaps) |
| 6.2.9 Verdict, coverage and confidence shown per claim | Computed and stored | Show the three together in every claim view |
| 8.3 Impact analysis, reopen dependents | Evidence graph exists | Dependents query, "needs review" marking, targeted re-run |
| 9.2, 9.5 PostgreSQL, queue and workers, auth and ownership, migrations, object storage | SQLite mirror, files, in-process threads, no auth | `DATABASE_URL` (SQLite default, PostgreSQL supported), Alembic migrations, restart recovery, optional access token and owner field |
| 9.6 Persisted event stream with the spec's event names, recoverable after refresh | `events.jsonl`, stage events, SSE | New event vocabulary, sequence numbers, SSE resume, per-agent and per-finding events |
| 10.1, 10.2 Voice in (MediaRecorder, Whisper or Deepgram), voice out | None | Transcription endpoint with provider adapter, browser fallback, SpeechSynthesis acknowledgements |
| 10.3 Ask the Auditor, grounded, says so when it cannot answer | None | New endpoint and UI; answers must cite stored records |
| 11.3 Task states: success, partial, failure, blocked, not applicable, needs human review | Partly (not_run, coverage) | One status vocabulary across tasks, agents and the UI |
| 12 Design system, agent card statuses with icons, reduced motion, keyboard use | Plain CSS viewer | Tailwind and Motion for the new shell; keep existing screens, restyle later |
| 9.7 Deployment without Next.js or Vercel | CLI and local server only | Dockerfile, compose with PostgreSQL, deployment guide |
| 15 Self-test harness | Built (error injection, collection scenarios) | Add orchestration, event-truthfulness and Ask the Auditor tests |
| 17.3 Be transparent about precomputed work | Demo run uses scripted answers | Visible "precomputed replay" label, replay mode with original timing |
| 9.3 Docling, GROBID, OCR | PyMuPDF and pdfplumber only | OCR remains out of scope (spec says "evaluate"); documented |

## 3. Decisions (answered by the user: defaults accepted, except item 4 where shadcn/ui is included, and item 6 where the name stays Verity)

Original options, kept for the record (recommended default in bold):

1. **Priority under the deadline.** Spec section 16 puts the sphere and voice at priority 5 and Ask the Auditor at 6. Default: **build in spec order, so X1 to X4 (engine) before X5 to X8 (experience)**.
2. **Database and auth.** Default: **SQLite stays the default, PostgreSQL works through `DATABASE_URL`, Alembic migrations, one optional shared access token and an `owner` field, no user accounts**. Say if you need real accounts.
3. **Speech to text.** Neither DeepSeek nor Kimi transcribes audio. Default: **server transcription through an OpenAI-compatible `/audio/transcriptions` endpoint when `STT_API_KEY` is set, otherwise the browser's built-in speech recognition (Chrome and Edge), and text always works**. A Deepgram adapter is possible if you prefer it.
4. **Front-end stack.** Decided: **Tailwind, shadcn/ui, Motion, Three.js with `@react-three/fiber`, Recharts; the existing screens stay and are restyled later**.
5. **Hosting and the sandbox.** Managed platforms (Railway, Render) cannot run Docker-in-Docker, so code execution would report "could not be executed". Default: **document both a Docker-capable VPS or Coolify (full features) and Railway (no code execution)**. Which do you want first?
6. **Naming.** Default: **the Python package and command stay `sei`; the product is Verity everywhere a user sees it**.

## 4. Design

### 4.1 Mapping of agents to existing code

| Agent | Phase | Existing code it wraps | New |
| --- | --- | --- | --- |
| Lead Investigator | 1, coordinates all | none | `orchestrator/` plan, task graph, scheduler, blocked and missing-input handling |
| Research Agent | 1 and 2 | S1 ingest, S2 claims, S3 evidence mapping | task wrappers, outline output |
| Statistical Auditor | 2 | S4a stat and arithmetic checks | wrapper, calculation log output |
| Data Auditor | 2 | S4b data recompute, collection data relations | wrapper |
| Reproducibility Agent | 2 | S4c static review, sandbox, comparison | wrapper, five-outcome mapping |
| Methodology Auditor | 2 | S4d | wrapper |
| Evidence Guardian | 2 | S5 validator, S6 guard, skeptic | single agent with per-finding dispositions |
| Dossier Writer | 3 | S7, collection summary | nine-section dossier |

Deterministic tools stay deterministic. A roster entry is shown only when its task was scheduled, so nothing is decorative.

### 4.2 Data model additions (new Pydantic models, versioned)

- `Investigation`: id (reuses run id), instruction text, instruction source (voice or text), parsed `ReviewPlan`, papers, status, owner, created and finished times, provenance (`live`, `cached`, `replay`).
- `ReviewPlan`: depth, focus areas, tasks per paper with reasons, `blocked` tasks with the missing input, clarification question if needed.
- `AgentTask`: id, agent, paper id, status (`queued`, `working`, `waiting`, `completed`, `partial`, `failed`, `blocked`, `not_applicable`, `needs_review`), depends_on, inputs, outputs (references), checks run, errors, limitations, timing.
- `Finding.review_status` and `Finding.guardian` (disposition, reason, objections), `Finding.contributors` (agents).
- `Dossier` gains `paper_info` and `documented_problems`.

### 4.3 Event vocabulary

Adopt the spec's names (`investigation.created`, `document.parsed`, `phase.*.started`, `investigation.plan.created`,
`agent.started|progress|completed|failed`, `claim.extracted`, `evidence.mapped`, `finding.detected|verified|revised|rejected`,
`dossier.generated`, `investigation.completed`, plus `voice.transcribed`). Each event carries `seq`, `investigation_id`, `phase`,
`agent`, `task_id`, `paper_id`, `finding_id` as applicable. Stored in the database and `events.jsonl`; SSE supports
`Last-Event-ID` resume. The old `stage_*` events are removed and the viewer migrated in the same milestone (clean cutover).
**Truthfulness rule, tested:** every event is emitted from the code that did the work, and a test fails if an agent shows
`working` without a matching started and finished pair.

### 4.4 Front-end state

One reducer folds the event stream into `{phase, agents, tasks, findings, feed, sphereState}`. The sphere and every panel read
only that state, so a page refresh replays persisted events and reaches the same screen. Sphere states: `idle`, `listening`,
`thinking`, `investigating`, `deploying`, `complete`, and `error`, each derived from the state, never from a timer.

## 5. Milestones

### X1 Orchestration core (backend)
- Instruction parser: model-backed with a strict schema, plus a keyword fallback so `--no-llm` still gives a plan; the plan lists tasks that cannot run and why (no code, no data).
- Task graph and scheduler (thread pool): S1 then claims, then S3, S4a, S4b, S4c, S4d in parallel, then Guardian, then Dossier Writer. Token ledger and event sink made thread-safe.
- Task records persisted per paper (`tasks.json`) and mirrored to the database.
- Rename and regroup events per section 4.3; keep per-paper results byte-identical to today (regression check: `sei eval` metrics unchanged).
- Acceptance: a run produces `plan.json`, `tasks.json`, events in order; parallel execution gives the same findings as the sequential run on the full evaluation set; killing a task marks it `failed` and the dossier still completes.

### X2 Findings lifecycle and Evidence Guardian
- Detected findings are published immediately as `needs verification`; the Guardian then accepts, revises, downgrades or rejects each, with reasons recorded and events emitted.
- Reproduction outcomes mapped to the five spec outcomes. One shared status vocabulary (11.3).
- Acceptance: injected-error recall and zero false alarms unchanged; every finding in a dossier has a Guardian disposition; a rejected finding never appears as verified.

### X3 Dossier A to I
- Add Paper information (title, authors when parsed, materials reviewed, review date, scope and the user's instruction) and Documented problems. Update validator, markdown, HTML, JSON schema, API schema, the viewer tab, tests and the evaluation completeness check.
- Acceptance: nine sections in order, summary within 150 words, documented problems all carry verified locators and are disjoint from reporting gaps.

### X4 Investigation API and persistence
- `POST /api/investigations` (draft), `POST .../files` (incremental upload with per-file type, size, parse status, paper or supplement assignment, unsupported files listed), `POST .../start` with the instruction, `GET .../state` (snapshot for refresh), SSE with resume.
- Alembic migrations; `DATABASE_URL`; restart recovery (interrupted investigations marked and resumable from cached answers); optional bearer token and `owner`.
- `POST /api/voice/transcribe` with provider adapter (section 3, item 3) and `voice.transcribed` event; `GET .../export` in markdown, HTML and zip; read-only share link.
- Acceptance: API tests for every endpoint; state snapshot equals folded events; upload rejects hostile archives (existing tests reused); PostgreSQL run of the API tests in CI.

### X5 Ask the Auditor
- Retrieval over findings, claims, evidence, checks and dossier text; the model answers from retrieved records only and must cite locators or finding ids; citations validated by the existing validator; unanswerable questions produce "not in the review" plus what would be needed. Deterministic fallback lists matching findings when no model is available.
- Acceptance: tests with scripted answers: grounded answer passes, an answer citing an invented id is rejected and replaced, "did you reproduce the main result?" answers from the code check record.

### X6 Front-end foundation
- Tailwind, Motion, tokens and typography; app shell and routes (`/`, `/i/:id`, `/i/:id/paper/:pid`, `/runs` kept as the archive); event reducer with tests; accessible status components (icon plus label, never colour alone).

### X7 Particle sphere
- Three.js points with a custom shader; state machine from section 4.4; audio amplitude and frequency uniforms from Web Audio; deployment transition (agent nodes join the sphere); completion settle and glow; frame-rate guard that lowers particle count; `prefers-reduced-motion` and no-WebGL fallback (static or slow 2D canvas).
- Acceptance: unit tests for the state derivation; browser check of each state; measured frame rate on this machine; reduced-motion path rendered.

### X8 Landing, upload and voice
- Landing screen per 4.2; file table with statuses; mic button, live waveform, transcript with edit and confirm, text input always visible; browser speech fallback; optional spoken acknowledgements (off by default, toggle).
- Acceptance: whole flow works with text only and with no microphone; a denied-permission state is explained.

### X9 Workspace
- Layout per 4.5: centre sphere with phase and current activity; left roster; right feed and findings; bottom ask bar. Phase bar with completion criteria; agent inspector drawer (responsibility, task, status, inputs, outputs, checks, errors, dependencies); finding cards that update in place; transitions into the dossier; responsive tabs on small screens; existing paper, graph and collection screens linked from here.
- Acceptance: browser run against a live scripted investigation and a refresh mid-run returns the same screen; each roster status has icon and label; keyboard-only path to open a finding and its citation.

### X10 Evidence graph impact analysis
- `dependents(source)` over the graph; API to mark a source unreliable (for example after a parser-agreement failure); dependent findings become `needs_review` and can be re-run; viewer action and highlight.
- Acceptance: unit tests on graph traversal; marking a table unreliable flags exactly the findings that cite it.

### X11 Deployment, demo mode and QA
- `Dockerfile` (build viewer, run API), `docker-compose.yml` with PostgreSQL, environment reference, deployment guide for the hosting choice in section 3, item 5, noting the sandbox limit.
- Replay mode: replay a stored event stream at original pace with a visible "precomputed replay" label (spec 17.3); the demo script updated for the 30-second opening.
- Evaluation additions: event-truthfulness test, task-graph invariants, Ask the Auditor grounding, orchestration failure matrix. Full regression: `pytest`, `sei eval`, `npm test`, typecheck, build, and a browser walk-through of the whole flow with screenshots.

## 6. Order and dependencies

```mermaid
flowchart LR
  X1 --> X2 --> X3
  X1 --> X4 --> X5
  X4 --> X6 --> X7
  X6 --> X8
  X7 --> X9
  X8 --> X9
  X2 --> X9
  X5 --> X9
  X3 --> X10
  X9 --> X11
  X10 --> X11
```

X1 to X5 are the engine and need no new front-end work; X6 to X9 are the experience; X10 and X11 close out.

## 7. Risks

- **Model-backed parts are still unmeasured live.** The instruction parser, Guardian reasoning and Ask the Auditor add more model calls that only run against scripted answers until API keys exist. Each has a deterministic fallback and says so in the UI.
- **Parallel execution** introduces shared state (ledger, sink, cache); X1 starts by making these thread-safe and proves identical results on the evaluation set.
- **Speech recognition support** differs by browser; the text path is always complete.
- **Sphere performance** on ordinary laptops; frame guard and fallback are part of X7, not an afterthought.
- **Hosted deployment cannot execute code** (section 3, item 5).
- **Scope**: the spec lists more than a short build can finish with polish. Spec section 16 order is the cut line: if time runs out, X7 to X9 trim from the bottom of that list, and the engine milestones stay complete.

## 8. Not planned

OCR for scanned papers, Docling or GROBID integration, user accounts and sign-up, and a message queue such as Celery (the `JobRunner` interface keeps that open).
