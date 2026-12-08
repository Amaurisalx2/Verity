"""S4c orchestration (plan 7.4): static review, then sandbox execution of the entry points and comparison of
their output with the paper. Produces `CheckResult` records; findings are built later by verify/check_findings.

K-R01: one per script (`code_run`): pass when it ran to completion, `not_run` with a neutral reason when it
could not, `not_applicable` for library modules. K-R02: one per reported value that the output reproduces
(pass) or contradicts under a unique label match (fail). K-C01..K-C05: static review.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from sei.agents.code_reviewer import propose_constants
from sei.checks.code_compare import (
    Comparison, compare, merge_runs, parse_output_lines, reported_numbers,
)
from sei.checks.code_runner import RunOutcome, SandboxUnavailable, run_script, sandbox_status
from sei.checks.code_static import (
    ScriptInfo, analyse_python, analyse_r, constant_mismatch, language_of, static_results,
)
from sei.checks.evidence import make_result, text_evidence
from sei.checks.view import PaperView
from sei.config import Config
from sei.llm.client import LLMClient, LLMError
from sei.models import CheckResult, ManifestFile, PaperManifest, SourceIndex, parse_locator

WORDING = ("The supplied code could not be executed in the review environment: {reason}. "
           "This does not indicate an error in the reported results.")
_README_CMD = re.compile(r"(?:python3?|Rscript)\s+([\w./\\-]+\.(?:py|R|r))")
_ENTRY_STEMS = {"main", "run_all", "run", "analysis", "analyze", "reproduce", "run_analysis"}
MAX_STOCHASTIC_RUNS = 3
MAX_SCRIPTS = 10
_PIN_FILES = ("requirements.txt", "environment.yml", "environment.yaml", "poetry.lock", "pipfile.lock",
              "renv.lock", "conda-lock.yml")


@dataclass
class CodeStage:
    results: list[CheckResult] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    detail: dict = field(default_factory=dict)


def _read(root: Path, rel: str) -> str:
    return (root / rel).read_bytes().decode("utf-8", errors="replace")


def entry_points(pm: PaperManifest, infos: list[ScriptInfo], root: Path) -> tuple[list[str], str]:
    """Scripts to run, in order, and how they were found (plan 7.4 'Entry point detection')."""
    py = [i for i in infos if i.language in ("python", "r") and i.parse_error is None]
    by_rel = {i.rel: i for i in py}
    by_name = {i.rel.rsplit("/", 1)[-1]: i.rel for i in py}
    readme = " ".join(_read(root, f.path) for f in pm.files if f.cls == "readme" and f.status == "ok")
    listed: list[str] = []
    for m in _README_CMD.finditer(readme):
        ref = m.group(1).replace("\\", "/").lstrip("./")
        rel = ref if ref in by_rel else by_name.get(ref.rsplit("/", 1)[-1])
        if rel and rel not in listed:
            listed.append(rel)
    if listed:
        return listed[:MAX_SCRIPTS], "README"
    stems = {Path(i.rel).stem for i in py}
    imported = {m for i in py for m in i.imports} & stems
    named = sorted(i.rel for i in py if Path(i.rel).stem not in imported and (
        Path(i.rel).stem.lower() in _ENTRY_STEMS or Path(i.rel).stem.lower().startswith(("run_", "analysis"))))
    if named:
        return named[:MAX_SCRIPTS], "script name"
    candidates = sorted(i.rel for i in py if Path(i.rel).stem not in imported or len(py) == 1)
    return candidates[:MAX_SCRIPTS], "alphabetical order"


def _pinned(pm: PaperManifest, root: Path) -> bool:
    for f in pm.files:
        name = f.path.lower().rsplit("/", 1)[-1]
        if name in _PIN_FILES and f.status == "ok":
            text = _read(root, f.path)
            if name != "requirements.txt" or "==" in text:
                return True
    return False


def _code_locator(pid: str, rel: str, lines: int):
    return parse_locator(f"{pid}/{rel}#L1-{max(1, lines)}")


def _not_run(view: PaperView, pm: PaperManifest, info: ScriptInfo, category: str, reason: str) -> CheckResult:
    r = make_result(view, "K-R01", "code_run", [], "not_run", WORDING.format(reason=reason),
                    {"script": info.rel, "category": category})
    r.targets = [_code_locator(pm.paper_id, info.rel, info.text.count("\n") + 1)]
    return r


def _artifacts(logs_dir: Path, script: str, runs: list[RunOutcome], text: str) -> list[str]:
    base = logs_dir / "code" / re.sub(r"[^A-Za-z0-9_.-]", "_", script)
    base.mkdir(parents=True, exist_ok=True)
    (base / "script.txt").write_text(text, encoding="utf-8")
    paths = [base / "script.txt"]
    for i, run in enumerate(runs, start=1):
        for name, content in ((f"run{i}.stdout.txt", run.stdout), (f"run{i}.stderr.txt", run.stderr)):
            (base / name).write_text(content, encoding="utf-8")
            paths.append(base / name)
        (base / f"run{i}.files.json").write_text(json.dumps(
            {"exit_code": run.exit_code, "seconds": round(run.seconds, 2), "category": run.category,
             "new_or_changed_files": run.file_hashes}, indent=2), encoding="utf-8")
        paths.append(base / f"run{i}.files.json")
    return [p.relative_to(logs_dir.parent).as_posix() for p in paths]


def _best_code_unit(index: SourceIndex, rel: str, words: set[str]):
    best, score = None, 0
    for u in index.units:
        if u.kind == "code_block" and u.locator.file == rel:
            s = len(words & {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9_]*", u.text)})
            if s > score:
                best, score = u, s
    return best


def _comparison_results(view: PaperView, index: SourceIndex, rel: str, comps: list[Comparison],
                        pinned_seeded: bool, runs: int, artifacts: list[str]) -> list[CheckResult]:
    out: list[CheckResult] = []
    for c in comps:
        if c.status == "not_found" or c.output is None:
            continue
        r, x = c.reported, c.output
        ev = [text_evidence(r.unit, {"reported": r.number})]
        meta = {"script": rel, "output_line": x.line[:200], "runs": runs, "pinned_and_seeded": pinned_seeded,
                "label_context": r.description}
        if c.status == "reproduced":
            res = make_result(view, "K-R02", "code_reproduction", ev, "pass",
                              f"Running {rel} reproduces the reported {r.number.raw} ({r.description}).",
                              {**meta, "value": r.number.value}, {"output_value": x.value})
        else:
            unit = _best_code_unit(index, rel, x.line_words | r.context)
            if unit is not None:
                ev.append({"locator": unit.unit_id, "quote": None, "values": None, "role": "computation"})
            res = make_result(
                view, "K-R02", "code_reproduction", ev, "fail",
                f"The paper reports {r.number.raw} for {r.description}. Running {rel} prints {x.raw} for the same "
                f"quantity (output line: {x.line[:120]}).", {**meta, "value": r.number.value},
                {"output_value": x.value}, {"rule": "plan 7.1", "spread": x.spread})
        res.artifacts = artifacts
        out.append(res)
    return out


def run_code_stage(pm: PaperManifest, index: SourceIndex, cfg: Config, llm: LLMClient | None, logs_dir: Path,
                   options: dict) -> CodeStage:
    stage = CodeStage()
    root = Path(pm.root)
    code_files: list[ManifestFile] = [f for f in pm.files if f.cls == "code" and f.status == "ok"]
    if not code_files:
        return stage
    view = PaperView(index, cfg)
    known = {f.path for f in pm.files}
    infos: list[ScriptInfo] = []
    for f in code_files:
        lang = language_of(f.path)
        info = (analyse_python(f.path, _read(root, f.path), known) if lang == "python"
                else analyse_r(f.path, _read(root, f.path), known) if lang == "r"
                else ScriptInfo(rel=f.path, language=lang, text=_read(root, f.path)))
        infos.append(info)

    stage.results += static_results(infos, pm, index, cfg)
    if llm is not None:
        try:
            seen = {(r.reported.get("file"), r.reported.get("line")) for r in stage.results if r.check_id == "K-C05"}
            by_file = {i.rel: i for i in infos}
            for p in propose_constants(index, llm, pm.paper_id):
                code_u, paper_u = index.get_unit(p.code_unit_id), index.get_unit(p.paper_unit_id)
                if not code_u or code_u.kind != "code_block" or not paper_u or paper_u.locator.kind in ("code", "data_cell"):
                    continue
                info = by_file.get(code_u.locator.file)
                const = info.constants.get(p.constant_name) if info else None
                num = next((n for n in paper_u.numbers if abs(n.value - p.paper_value) <= 1e-9
                            * max(1.0, abs(p.paper_value))), None)
                if not const or num is None or (info.rel, const[1]) in seen:
                    continue
                if not (code_u.locator.line_start <= const[1] <= code_u.locator.line_end):
                    continue
                value, line = const
                if abs(value - num.value) <= 1e-9 or any(
                        abs(a * 100 - b) <= 1e-9 * max(1.0, abs(b)) for a, b in ((value, num.value), (num.value, value))):
                    continue  # same value, or the same quantity written as a fraction and as a percentage
                seen.add((info.rel, line))
                stage.results.append(constant_mismatch(view, pm.paper_id, info, p.constant_name, value, line, paper_u,
                                                       num, f"a value of {num.raw}"))
        except LLMError as exc:
            stage.notes.append(f"The code reviewer could not compare code constants with the paper: {exc}")

    # --- execution -------------------------------------------------------------------------------------
    entries, how = entry_points(pm, infos, root)
    stage.detail = {"entry_points": entries, "found_by": how}
    skip_reason: tuple[str, str] | None = None
    if options.get("no_code"):
        skip_reason = ("disabled", "code execution was disabled for this run (--no-code)")
    else:
        ok, why = sandbox_status(cfg.sandbox)
        if not ok:
            skip_reason = ("sandbox_unavailable", why.removeprefix("sandbox_unavailable: "))
            stage.notes.append(f"Code was not executed: {why}.")
    data_files = [f for f in pm.files if f.cls == "data" and f.status == "ok"]
    too_big = next((f for f in data_files if f.size > cfg.sandbox.max_input_bytes), None)
    rel_files = [f.path for f in pm.files if f.status == "ok"]
    reported = reported_numbers(index)
    pinned = _pinned(pm, root)
    deadline = time.monotonic() + cfg.sandbox.wall_seconds_per_paper

    for info in infos:
        if info.language not in ("python", "r"):
            stage.results.append(_not_run(
                view, pm, info, "unsupported_language",
                f"{info.language} code cannot be executed in this review environment"))
            continue
        if info.parse_error:
            stage.results.append(_not_run(view, pm, info, "runtime_error", f"it could not be parsed ({info.parse_error})"))
            continue
        if info.rel not in entries:
            r = make_result(view, "K-R01", "code_run", [], "not_applicable",
                            f"{info.rel} is a library module or not an entry point ({how}); it was not run on its own.",
                            {"script": info.rel})
            r.targets = [_code_locator(pm.paper_id, info.rel, info.text.count("\n") + 1)]
            stage.results.append(r)
            continue
        if skip_reason:
            stage.results.append(_not_run(view, pm, info, skip_reason[0], skip_reason[1]))
            continue
        if info.gpu:
            stage.results.append(_not_run(view, pm, info, "resource", "it requires GPU libraries"))
            continue
        if too_big:
            stage.results.append(_not_run(view, pm, info, "resource",
                                          f"the data file {too_big.path} exceeds the size limit for execution"))
            continue
        remaining = int(deadline - time.monotonic())
        if remaining <= 5:
            stage.results.append(_not_run(view, pm, info, "timeout", "the time limit for this paper was reached"))
            continue
        n_runs = MAX_STOCHASTIC_RUNS if info.unseeded else 1
        runs: list[RunOutcome] = []
        try:
            for _ in range(n_runs):
                runs.append(run_script(root, rel_files, info.rel, cfg.sandbox,
                                       min(cfg.sandbox.wall_seconds_per_script, max(5, int(deadline - time.monotonic())))))
                if not runs[-1].ok:
                    break
        except SandboxUnavailable as exc:
            stage.results.append(_not_run(view, pm, info, "sandbox_unavailable", str(exc).removeprefix("sandbox_unavailable: ")))
            continue
        artifacts = _artifacts(logs_dir, info.rel, runs, info.text)
        last = runs[-1]
        if not last.ok:
            res = _not_run(view, pm, info, last.category or "runtime_error", last.reason or "it failed")
            res.artifacts = artifacts
            stage.results.append(res)
            continue
        per_run = [parse_output_lines(r.stdout) + [ln for p, t in sorted(r.new_files.items())
                                                   for ln in parse_output_lines(t, p)] for r in runs]
        comps = compare(reported, merge_runs(per_run), cfg.numeric)
        counts = {s: sum(c.status == s for c in comps) for s in ("reproduced", "mismatch", "not_found")}
        seeded_pinned = pinned and not info.unseeded
        ok_res = make_result(
            view, "K-R01", "code_run", [], "pass",
            f"{info.rel} ran to completion in the review environment ({counts['reproduced']} reported values "
            f"reproduced, {counts['mismatch']} differ, {counts['not_found']} not found in the output"
            + (f"; {len(runs)} runs because the code uses unseeded randomness" if len(runs) > 1 else "") + ").",
            {"script": info.rel, "exit_code": last.exit_code, "seconds": round(last.seconds, 2), "runs": len(runs),
             "pinned_and_seeded": seeded_pinned, **counts})
        ok_res.targets = [_code_locator(pm.paper_id, info.rel, info.text.count("\n") + 1)]
        ok_res.artifacts = artifacts
        stage.results.append(ok_res)
        stage.results += _comparison_results(view, index, info.rel, comps, seeded_pinned, len(runs), artifacts)
    return stage
