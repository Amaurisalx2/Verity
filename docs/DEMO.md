# Demo script

The flow of the product specification (sections 4 and 17) on a synthetic paper with an injected error. About five minutes.

## Setup (once)

```bash
pip install -e ".[dev]"
python scripts/make_demo_run.py        # builds runs/demo from synthetic papers (scripted model answers, no keys)
cd web && npm install && npm run build && cd ..
sei serve --runs runs                  # http://127.0.0.1:8000
```

Run `sei build-sandbox` first if Docker is available, so the code-execution findings are present.

## The first 30 seconds (live, no model keys needed)

1. Open http://127.0.0.1:8000. A slowly rotating particle sphere, the product name and one sentence about what it does.
2. Add `tests/fixtures/papers/P01/paper.pdf`; then add its `data/results.csv` and `code/analysis.py` as supplementary files.
   Each file appears in the table with its type, size and what the server found (pages, columns, lines).
3. A Live Activity column slides in on the right as soon as you do anything and lists, in order, what has happened. Press the microphone and say: "Review this paper thoroughly. Focus on the statistical results and try to reproduce the
   analysis." The sphere reacts to your voice, the transcript appears, and you can correct it. (With no speech-to-text
   configured the browser's own recognition is used; typing always works.)
4. With no model keys the page says so in one line: parsing and the deterministic checks still run, and the AI steps are reported
   as unavailable. Start the investigation.

## What happens (all of it comes from stored events)

- The sphere moves from thinking (reading the paper) to deploying (the Lead Investigator's plan: agent nodes appear around it)
  to investigating (agents working).
- The phase bar shows Investigation, Evidence & Verification and Dossier Generation. The roster shows each agent with a status
  label and icon; click an agent for its tasks, outputs, reasons, limitations and dependencies.
- The Activity tab lists real milestones. A finding appears as "needs verification" and is settled by the Evidence Guardian
  (verified, kept with a lower standing, or rejected) with its reasons.
- Plans only remove work for a stated reason: no code supplied, no model, or "skip the code" said by you.

## Reliable demo: replay a finished run

`http://127.0.0.1:8000/i/demo?replay=1&speed=1` replays the stored events of the demo run at their original pace. The header
says **Precomputed replay** and **Scripted demo answers**, so nothing precomputed is presented as freshly executed. `speed=0.25`
slows it down for talking over it.

## The end of the demo

1. When the investigation completes, open the dossier from the completion panel: nine sections, each claim with its verdict,
   verification methods and coverage.
2. Open a finding and click its citation: the Evidence Explorer shows the highlighted table cell, code lines or data row.
3. Expand the recomputation (Auditor view): reported against recomputed values.
4. Ask the Auditor: "Why did you flag the first finding?", "Did you actually reproduce the main result?", "Which steps were
   skipped?" Answers come from the stored review only; without a model they are assembled from the records and say so.
5. Share (read-only link) and Export (zip) from the completion panel.

## If something is missing

- No viewer: `npm run build` in `web/` was not run; the API still serves `/docs`.
- No code findings: Docker is not running or the image is not built; the dossier lists the code as not executed.
- Model-backed stages are scripted in the demo run and untested against live models (see README).
