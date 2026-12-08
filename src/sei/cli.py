"""Entry point: sei run | stage | serve | eval | check-llm | build-sandbox (plan 4.2)."""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from pydantic import BaseModel

from sei.config import Config, load_config
from sei.llm.client import LLMClient, LLMError, LLMRequest
from sei.pipeline.runner import run_pipeline



class _Pong(BaseModel):
    ok: bool
    word: str


def check_llm(cfg: Config, client: LLMClient | None = None) -> int:
    """One tiny structured request per tier: confirms keys, endpoints, model names and structured output
    work before a long run. Prints one line per tier; returns 0 when both tiers answer."""
    from sei.llm.provider import OpenAICompatClient

    client = client or OpenAICompatClient(cfg)  # no cache: a check must hit the provider
    failed = 0
    for tier in ("cheap", "strong"):
        spec = getattr(cfg.models, tier)
        req = LLMRequest(tier=tier, prompt_name="check", template_version="v1",
                         system='Reply with a JSON object {"ok": true, "word": "<the word you are given>"}.',
                         user="word: pong")
        t0 = time.monotonic()
        try:
            out = client.complete(req, _Pong)
            ok = out.ok and out.word.strip().lower() == "pong"
            print(f"{tier:6} {spec.name:28} {'OK' if ok else 'UNEXPECTED ANSWER'}  {time.monotonic() - t0:.1f}s")
            failed += 0 if ok else 1
        except LLMError as exc:
            print(f"{tier:6} {spec.name:28} FAILED  {exc}")
            failed += 1
    return 1 if failed else 0


def run_eval(fixtures_dir: Path, llm: bool = False, out: Path | None = None, regenerate: bool = False,
             no_code: bool = False) -> int:
    """Generate the fixture set when missing, run the pipeline over it, score the run and write eval/report.json."""
    import tempfile

    try:
        from eval.collection import build_collection_fixtures
        from eval.inject import build_fixture_set
        from eval.score import (DEFAULT_REPORT, aggregate_collection, format_report, score_collection, score_run,
                                write_report)
    except ImportError:  # installed without the repo root on sys.path: the harness lives next to src/
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from eval.collection import build_collection_fixtures
        from eval.inject import build_fixture_set
        from eval.score import (DEFAULT_REPORT, aggregate_collection, format_report, score_collection, score_run,
                                write_report)

    if regenerate or not (fixtures_dir / "papers").is_dir():
        records = build_fixture_set(fixtures_dir)
        print(f"generated {len(records)} fixture papers in {fixtures_dir}")
        regenerate = True
    if regenerate or not (fixtures_dir / "collection").is_dir():
        scenarios = build_collection_fixtures(fixtures_dir / "collection")
        print(f"generated {len(scenarios)} collection scenarios in {fixtures_dir / 'collection'}")
    out_dir = out or Path(tempfile.mkdtemp(prefix="sei-eval-"))
    options = {"no_llm": not llm, "no_code": no_code}  # eval fixtures are self-contained: nothing is fetched
    run_dir = run_pipeline(fixtures_dir / "papers", out_dir, options, run_id="eval")
    report = score_run(run_dir, fixtures_dir)
    results = []
    for scenario_dir in sorted(p for p in (fixtures_dir / "collection").iterdir() if p.is_dir()):
        scenario_run = run_pipeline(scenario_dir / "papers", out_dir / "collection_runs", options,
                                    run_id=scenario_dir.name)
        results.append(score_collection(scenario_run, scenario_dir))
    report["collection"] = aggregate_collection(results)
    print(format_report(report))
    print(f"\nrun: {run_dir}\nreport: {write_report(report, DEFAULT_REPORT)}")
    return 0


def bind_problem(host: str, token: str | None, no_auth: bool) -> str | None:
    """Why this bind address is refused: the API can read folders and start runs, so a non-local address needs a token."""
    if host in ("127.0.0.1", "localhost", "::1") or token or no_auth:
        return None
    return (f"refusing to listen on {host} without VERITY_TOKEN: anyone who can reach the port could use the API. "
            f"Set VERITY_TOKEN, or pass --no-auth if the network is trusted.")


def _stage(args) -> int:
    from sei.pipeline.runner import STAGE_NAMES, make_llm_client, rerun_paper
    from sei.llm.provider import TokenLedger

    if args.stage not in STAGE_NAMES:
        print(f"sei stage: unknown stage {args.stage!r}; choose one of {', '.join(sorted(STAGE_NAMES))}", file=sys.stderr)
        return 2
    runs = [d for d in args.runs.iterdir() if (d / "manifest.json").is_file()] if args.runs.is_dir() else []
    if args.run_id:
        runs = [d for d in runs if d.name == args.run_id]
    if not runs:
        print("sei stage: no such run", file=sys.stderr)
        return 2
    run_dir = max(runs, key=lambda d: d.stat().st_mtime)
    import json

    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    if args.paper_id not in {p["paper_id"] for p in manifest["papers"]}:
        print(f"sei stage: paper {args.paper_id!r} is not in run {run_dir.name}", file=sys.stderr)
        return 2
    cfg = load_config()
    options = manifest.get("options", {})
    llm = None if options.get("no_llm") else make_llm_client(
        cfg, options, run_dir, TokenLedger(cfg.budgets.tokens_per_paper, cfg.budgets.tokens_per_run))
    rerun_paper(run_dir, args.paper_id, cfg, llm)
    print(f"{args.paper_id} re-run end to end in {run_dir} (model answers come from the cache); "
          f"re-running stage {args.stage} on its own is not implemented")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sei", description="Scientific Evidence Intelligence")
    sub = p.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run the pipeline over every paper in a folder")
    run.add_argument("input_dir", type=Path)
    run.add_argument("--out", type=Path, default=Path("runs"))
    run.add_argument("--papers", help="comma-separated paper IDs to run, e.g. P01,P02")
    run.add_argument("--no-code", action="store_true", help="skip S4c (code execution and review)")
    run.add_argument("--cheap", action="store_true", help="use the cheaper model tier for every LLM call")
    run.add_argument("--no-llm", action="store_true", help="run only ingestion and deterministic checks")
    run.add_argument("--no-fetch", action="store_true",
                     help="do not download the data and code the paper cites (GitHub, Zenodo, Figshare, OSF)")
    run.add_argument("--run-id", help="override the generated run ID")
    run.add_argument("--instruction", help="what the review should focus on, in plain language (voice or text request)")
    run.add_argument("--budget-paper-tokens", type=int, help="token budget per paper (default: config budgets.tokens_per_paper)")
    run.add_argument("--budget-run-tokens", type=int, help="token budget for the whole run (default: config budgets.tokens_per_run)")
    run.add_argument("--paper-wall-seconds", type=int, help="time budget per paper (default: config budgets.paper_wall_seconds)")

    st = sub.add_parser("stage", help="re-run a paper of an earlier run from cached model answers")
    st.add_argument("stage", help="S1 S2 S3 S4a S4b S4c S4d S5 S6 S7 (the paper is re-run end to end; see PROGRESS.md)")
    st.add_argument("paper_id")
    st.add_argument("--runs", type=Path, default=Path("runs"))
    st.add_argument("--run-id", help="run to use (default: the newest)")

    sv = sub.add_parser("serve", help="start the API and viewer")
    sv.add_argument("--runs", type=Path, default=Path("runs"))
    sv.add_argument("--host", default="127.0.0.1", help="bind address (the API has no login: keep it local)")
    sv.add_argument("--port", type=int, default=8000)
    sv.add_argument("--no-auth", action="store_true",
                    help="allow a non-local bind address without VERITY_TOKEN (anyone who can reach the port can use the API)")
    sv.add_argument("--input-root", type=Path, action="append",
                    help="a folder the API may read paper folders from (repeatable; default: the current folder)")
    rb = sub.add_parser("rebuild-db", help="recreate the SQLite mirror of the run files")
    rb.add_argument("--runs", type=Path, default=Path("runs"))

    ev = sub.add_parser("eval", help="run the error-injection evaluation")
    ev.add_argument("fixtures_dir", type=Path)
    ev.add_argument("--llm", action="store_true", help="run the language-model stages too (default: no_llm)")
    ev.add_argument("--out", type=Path, help="directory for the run (default: a temporary directory)")
    ev.add_argument("--no-code", action="store_true", help="skip S4c (code execution and review)")
    ev.add_argument("--regenerate", action="store_true", help="rebuild the fixture set even if it exists")

    sub.add_parser("check-llm", help="check API keys, endpoints and structured output for both model tiers")
    sub.add_parser("build-sandbox", help="build the Docker image that runs supplied code (plan 14.2)")
    return p


def main(argv: list[str] | None = None) -> int:
    from sei.envfile import load_dotenv

    load_dotenv()
    args = build_parser().parse_args(argv)
    if args.command == "stage":
        return _stage(args)
    if args.command == "serve":
        import uvicorn

        from sei.api.app import create_app

        problem = bind_problem(args.host, os.environ.get("VERITY_TOKEN"), args.no_auth)
        if problem:
            print(f"sei serve: {problem}", file=sys.stderr)
            return 2
        uvicorn.run(create_app(args.runs, input_roots=args.input_root), host=args.host, port=args.port)
        return 0
    if args.command == "rebuild-db":
        from sei.api.db import make_engine, rebuild_db

        n = rebuild_db(make_engine(args.runs / "sei.db"), args.runs)
        print(f"indexed {n} run(s) from {args.runs}")
        return 0
    if args.command == "build-sandbox":
        from sei.checks.code_runner import build_image

        cfg = load_config()
        return build_image(cfg.sandbox, Path(__file__).resolve().parents[2] / "docker" / "sandbox")
    if args.command == "check-llm":
        return check_llm(load_config())
    if args.command == "eval":
        return run_eval(args.fixtures_dir, llm=args.llm, out=args.out, regenerate=args.regenerate, no_code=args.no_code)
    if not args.input_dir.is_dir():
        print(f"sei run: input directory not found: {args.input_dir}", file=sys.stderr)
        return 2
    options = {
        "papers": [x for x in args.papers.split(",") if x] if args.papers else None,
        "no_code": args.no_code, "cheap": args.cheap, "no_llm": args.no_llm, "fetch": not args.no_fetch,
    }
    if args.instruction:
        options["instruction"] = args.instruction
    cfg = load_config()
    if args.budget_paper_tokens is not None:
        cfg.budgets.tokens_per_paper = args.budget_paper_tokens
    if args.budget_run_tokens is not None:
        cfg.budgets.tokens_per_run = args.budget_run_tokens
    if args.paper_wall_seconds is not None:
        cfg.budgets.paper_wall_seconds = args.paper_wall_seconds
    run_dir = run_pipeline(args.input_dir, args.out, options, cfg, run_id=args.run_id)
    print(run_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
