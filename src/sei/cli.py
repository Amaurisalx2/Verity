"""Entry point: sei run | stage | serve | eval | check-llm (plan 4.2)."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from pydantic import BaseModel

from sei.config import Config, load_config
from sei.llm.client import LLMClient, LLMError, LLMRequest
from sei.pipeline.runner import run_pipeline

# Commands whose implementation belongs to a later milestone; they exit non-zero rather than pretend.
_PENDING = {"stage": "M8", "serve": "M8"}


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
            print(f"{tier:6} {spec.name:15} {'OK' if ok else 'UNEXPECTED ANSWER'}  {time.monotonic() - t0:.1f}s")
            failed += 0 if ok else 1
        except LLMError as exc:
            print(f"{tier:6} {spec.name:15} FAILED  {exc}")
            failed += 1
    return 1 if failed else 0


def run_eval(fixtures_dir: Path, llm: bool = False, out: Path | None = None, regenerate: bool = False) -> int:
    """Generate the fixture set when missing, run the pipeline over it, score the run and write eval/report.json."""
    import tempfile

    try:
        from eval.inject import build_fixture_set
        from eval.score import DEFAULT_REPORT, format_report, score_run, write_report
    except ImportError:  # installed without the repo root on sys.path: the harness lives next to src/
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
        from eval.inject import build_fixture_set
        from eval.score import DEFAULT_REPORT, format_report, score_run, write_report

    if regenerate or not (fixtures_dir / "papers").is_dir():
        records = build_fixture_set(fixtures_dir)
        print(f"generated {len(records)} fixture papers in {fixtures_dir}")
    out_dir = out or Path(tempfile.mkdtemp(prefix="sei-eval-"))
    run_dir = run_pipeline(fixtures_dir / "papers", out_dir, {"no_llm": not llm}, run_id="eval")
    report = score_run(run_dir, fixtures_dir)
    print(format_report(report))
    print(f"\nrun: {run_dir}\nreport: {write_report(report, DEFAULT_REPORT)}")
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
    run.add_argument("--run-id", help="override the generated run ID")

    st = sub.add_parser("stage", help="re-run one stage for one paper")
    st.add_argument("stage")
    st.add_argument("paper_id")

    sv = sub.add_parser("serve", help="start the API and viewer")
    sv.add_argument("--runs", type=Path, default=Path("runs"))

    ev = sub.add_parser("eval", help="run the error-injection evaluation")
    ev.add_argument("fixtures_dir", type=Path)
    ev.add_argument("--llm", action="store_true", help="run the language-model stages too (default: no_llm)")
    ev.add_argument("--out", type=Path, help="directory for the run (default: a temporary directory)")
    ev.add_argument("--regenerate", action="store_true", help="rebuild the fixture set even if it exists")

    sub.add_parser("check-llm", help="check API keys, endpoints and structured output for both model tiers")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command in _PENDING:
        print(f"sei {args.command}: not implemented yet (milestone {_PENDING[args.command]})", file=sys.stderr)
        return 2
    if args.command == "check-llm":
        return check_llm(load_config())
    if args.command == "eval":
        return run_eval(args.fixtures_dir, llm=args.llm, out=args.out, regenerate=args.regenerate)
    if not args.input_dir.is_dir():
        print(f"sei run: input directory not found: {args.input_dir}", file=sys.stderr)
        return 2
    options = {
        "papers": [x for x in args.papers.split(",") if x] if args.papers else None,
        "no_code": args.no_code, "cheap": args.cheap, "no_llm": args.no_llm,
    }
    run_dir = run_pipeline(args.input_dir, args.out, options, run_id=args.run_id)
    print(run_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
