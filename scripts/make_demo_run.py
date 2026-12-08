"""Build `runs/demo`: a small collection run with scripted model answers, for developing and demonstrating the
viewer without API keys. Papers: I02-1 (a wrong p-value), I09-1 (a code bug, executed in the sandbox when Docker is
available), I15-1 (a methodological concern), S13a and S13b (opposing results). Usage: python scripts/make_demo_run.py"""

import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from eval.collection import build_collection_fixtures  # noqa: E402
from eval.inject import build_fixture_set  # noqa: E402
from sei.config import load_config  # noqa: E402
from sei.ingest.index import build_index  # noqa: E402
from sei.ingest.intake import intake_paper  # noqa: E402
from sei.llm.client import MockLLMClient  # noqa: E402
from sei.pipeline import runner  # noqa: E402
from tests.integration.test_m2_acceptance import scripted  # noqa: E402

CFG = load_config()


class Routed:
    def __init__(self, per_paper: dict[str, MockLLMClient], default: MockLLMClient):
        self.per_paper, self.default = per_paper, default

    def complete(self, request, schema):
        return self.per_paper.get(request.paper_id or "", self.default).complete(request, schema)


def build(out_runs: Path, run_id: str = "demo") -> Path:
    work = Path(tempfile.mkdtemp(prefix="sei-demo-"))
    build_fixture_set(work / "fx", seeds=(7,), include_llm_only=True)
    build_collection_fixtures(work / "col")
    inp = work / "input"
    for src, pid in [(work / "fx" / "papers" / "I02-1", "I02-1"), (work / "fx" / "papers" / "I09-1", "I09-1"),
                     (work / "fx" / "papers" / "I15-1", "I15-1"), (work / "col" / "S13" / "papers" / "S13a", "S13a"),
                     (work / "col" / "S13" / "papers" / "S13b", "S13b")]:
        shutil.copytree(src, inp / pid)
    directions = {"S13a": "positive", "S13b": "negative"}
    per = {}
    for pid in sorted(p.name for p in inp.iterdir()):
        index = build_index(intake_paper(inp / pid, CFG), CFG, isolated=False)
        llm = scripted(index)
        participants = next((u.unit_id for u in index.units if u.kind == "paragraph" and "own programme" in u.text), None)
        if pid == "I15-1" and participants:
            llm.on("methodology", lambda req, u=participants: {"concerns": [{
                "item": "causal_wording", "statement": "The paper uses causal wording although participants chose their own programme.",
                "unit_ids": [u], "quote": "Adults chose their own programme", "severity": "medium", "claim_ids": ["C02"],
                "question": "Could the authors discuss whether the design supports causal wording?"}]})
        else:
            llm.on("methodology", lambda req: {"concerns": []})
        llm.on("recompute_plan", lambda req: {"targets": []})
        llm.on("code_review", lambda req: {"comparisons": []})
        llm.on("skeptic", lambda req: {"outcome": "upheld", "reason": "No misparse or different definition was found."})
        d = directions.get(pid)
        llm.on("collection_tag", lambda req, d=d: {"claims": [] if d is None else [
            {"claim_id": c, "population": "adults", "exposure": "sleep coaching", "outcome": "well-being", "subgroup": None,
             "direction": d, "significant": True, "effect_measure": None} for c in ("C01", "C02")], "cohorts": []})
        per[pid] = llm
    default = MockLLMClient()
    pairs = lambda req: [int(m) for m in re.findall(r"^(\d+)\. ", req.user, flags=re.M)]  # noqa: E731
    default.on("collection_hypothesis", lambda req: {"pairs": [{"pair": i, "same_hypothesis": True} for i in pairs(req)]})
    default.on("collection_conflict", lambda req: {"items": [{"pair": i, "kind": "direct", "differences": []} for i in pairs(req)]})
    shutil.rmtree(out_runs / run_id, ignore_errors=True)
    run_dir = runner.run_pipeline(inp, out_runs, {"isolated_ingest": False, "provenance": "scripted"}, CFG, run_id=run_id, llm=Routed(per, default))
    return run_dir


if __name__ == "__main__":
    runs = ROOT / "runs"
    print(build(runs))
