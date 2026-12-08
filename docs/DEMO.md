# Demo script

Shows the flow of plan section 12.8 on a synthetic paper with an injected error. About five minutes.

## Setup (once)

```bash
pip install -e ".[dev]"
python scripts/make_demo_run.py        # builds runs/demo from synthetic papers (scripted model answers, no keys)
cd web && npm install && npm run build && cd ..
sei serve --runs runs                  # http://127.0.0.1:8000
```

Add `sei build-sandbox` before the demo run if Docker is available, so the code-execution findings are present.

## Walk-through

1. **Runs page.** Open run `demo`. The stage matrix shows every paper with each stage complete (live progress appears
   here when a run is started from the viewer or with `sei run`).
2. **Start a run from the viewer (optional).** Point at a papers folder under `--input-root` or upload a zip; watch the
   matrix fill in. Choose "no model" if no API keys are set.
3. **Open a paper with an injected error.** The Reviewer view shows the recommendation, its confidence and the findings
   that drove it, then the extracted claims with their verdict chips.
4. **Open a verified discrepancy.** The finding card says how it was verified. Expand the recomputation: reported and
   recomputed values side by side, the formula, the tolerance and the inputs.
5. **Click the citation.** The Evidence Explorer opens the PDF page with the table cell highlighted, or the code lines, or
   the data row. Every citation in the dossier resolves like this.
6. **Evidence graph tab.** Select the finding: the claims it affects are highlighted. Select a claim to see its evidence.
7. **Back to the recommendation.** Each reason links to the finding behind it; changing nothing, the rule that produced the
   label is shown.
8. **Collection screen.** Conflicting findings between papers, shared data, evidence gaps, recurring reporting issues.
9. **Auditor view and offline copy.** The same data with checks, logs and the model's inputs. `dossier.html` in any paper
   folder opens offline with the cited evidence embedded.

## If something is missing

- No viewer: `npm run build` in `web/` was not run; the API still serves `/docs`.
- No code findings: Docker is not running or the image is not built; the dossier lists the code as not executed.
- Any model-backed stage is scripted in the demo run; real model output has not been measured (see README).
