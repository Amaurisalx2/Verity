"""Entry point: sei run | stage | serve | eval (plan 4.2)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sei.pipeline.runner import run_pipeline

# Commands whose implementation belongs to a later milestone; they exit non-zero rather than pretend.
_PENDING = {"stage": "M2", "serve": "M8", "eval": "M3"}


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
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command in _PENDING:
        print(f"sei {args.command}: not implemented yet (milestone {_PENDING[args.command]})", file=sys.stderr)
        return 2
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
