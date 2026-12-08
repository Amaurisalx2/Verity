"""Collection-analysis fixtures (plan 13.2, injections 12 and 13).

Collection scenarios cannot share a folder with the flat injection set: every paper of one folder is compared
with every other, and many flat papers share the seed-7 data. Each scenario is therefore its own folder
`OUT_DIR/<scenario>/papers/<id>/...` with `OUT_DIR/<scenario>/ground_truth/collection.json`.

| scenario | papers | expected |
| --- | --- | --- |
| S00 control | S00a (seed 7), S00b (seed 21), independent | no relation of the data-reuse types, no conflict |
| S12 data reuse | S12a (seed 7), S12b (the same data, another paper), S12c (seed 21) | identical_data S12a + S12b |
| S13 conflict | S13a (seed 7, positive), S13b (seed 21, negative direction) | conflict S13a + S13b (needs the model) |

Ground truth fields: `expected_relations` (type, exact `paper_ids`, `must_cite_each_paper`) and `forbidden`
(`types`, `paper_ids`, `match`): a relation violates an entry when its type is listed and its papers share at
least one id with `paper_ids` (`match` "any") or are all inside `paper_ids` (`match` "all").

Usage: python -m eval.collection OUT_DIR
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from eval.synth import write_paper

DATA_REUSE_TYPES = ["identical_data", "overlapping_data", "same_source_cited"]


def _expected(type_: str, paper_ids: list[str]) -> dict:
    return {"type": type_, "paper_ids": paper_ids, "must_cite_each_paper": True}


def _scenarios() -> list[dict]:
    return [
        {"scenario": "S00", "injection_type": None, "name": "control: independent papers", "requires_llm": False,
         "papers": [{"paper_id": "S00a", "seed": 7}, {"paper_id": "S00b", "seed": 21}],
         "expected_relations": [],
         "forbidden": [{"types": DATA_REUSE_TYPES + ["conflict"], "paper_ids": ["S00a", "S00b"], "match": "all"}],
         "notes": "Two papers with different data on the same topic and agreeing direction."},
        {"scenario": "S12", "injection_type": 12, "name": "data reuse", "requires_llm": False,
         "papers": [{"paper_id": "S12a", "seed": 7},
                    {"paper_id": "S12b", "seed": 7, "style": {"design": "observational"}},
                    {"paper_id": "S12c", "seed": 21}],
         "expected_relations": [_expected("identical_data", ["S12a", "S12b"])],
         "forbidden": [{"types": DATA_REUSE_TYPES, "paper_ids": ["S12c"], "match": "any"}],
         "notes": "S12b reuses S12a's data file byte for byte under a different paper (a cohort-study "
                  "write-up); S12c has its own data."},
        {"scenario": "S13", "injection_type": 13, "name": "opposing directions", "requires_llm": True,
         "papers": [{"paper_id": "S13a", "seed": 7},
                    {"paper_id": "S13b", "seed": 21, "style": {"direction": "negative"}}],
         "expected_relations": [_expected("conflict", ["S13a", "S13b"])],
         "forbidden": [{"types": DATA_REUSE_TYPES, "paper_ids": ["S13a", "S13b"], "match": "all"}],
         "notes": "Same hypothesis (coaching and well-being): S13a finds higher well-being with coaching, "
                  "S13b lower."},
    ]


def build_collection_fixtures(out_dir: Path) -> list[dict]:
    """Write the scenario folders under out_dir; return the collection ground-truth records."""
    out_dir = Path(out_dir)
    records: list[dict] = []
    for spec in _scenarios():
        root = out_dir / spec["scenario"]
        for p in spec["papers"]:
            write_paper(root, p["paper_id"], p["seed"], style=p.get("style"))
        gt = root / "ground_truth"
        gt.mkdir(parents=True, exist_ok=True)
        (gt / "collection.json").write_text(json.dumps(spec, indent=2, ensure_ascii=False), encoding="utf-8")
        records.append(spec)
    return records


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Generate the collection-analysis scenario folders")
    ap.add_argument("out_dir", type=Path)
    args = ap.parse_args(argv)
    for r in build_collection_fixtures(args.out_dir):
        print(f"{r['scenario']:4} {r['name']}: {', '.join(p['paper_id'] for p in r['papers'])}")
    print(f"wrote scenarios to {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
