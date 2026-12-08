"""Error-injection fixture set (plan 13.2).

`build_fixture_set(out_dir)` writes, for each seed, one clean paper, one paper per injection type that the
deterministic checks, the code checks and the claim verdicts can be scored on (1 to 11, 14) and four decoys
(16a to 16d). An injection changes exactly one printed fragment of the PDF (see `_Spec`), or, for the code
injections 9, 10 and 14, one line of the script and nothing in the PDF; the CSV stays true to the data, and every other printed number stays consistent. `expected_locators` are never hand-written: each
paper is ingested after writing and the locators come from the units that contain the injected snippet.

Paper ids: `C<nn>` clean, `I<injection>-<k>` injected, `D16<letter>-<k>` decoy (k is the 1-based seed position).

Usage: python -m eval.inject OUT_DIR [--seeds 7 21] [--no-llm-only]
Writes OUT_DIR/papers/<id>/... and OUT_DIR/ground_truth/<id>.json
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from scipy import stats

from eval.synth import build_values, fmt_p, write_paper
from sei.config import load_config
from sei.ingest.index import build_index
from sei.ingest.intake import intake_paper
from sei.models import SourceIndex

NO_DIFFERENCE_SENTENCE = "There was no significant difference between the groups."


@dataclass
class _Spec:
    key: str  # id stem, e.g. "I01" or "D16a"
    variant: str  # "injected" | "decoy"
    injection_type: int
    injection_name: str
    expected_class: str | None = None
    expected_check_id: str | None = None
    expected_min_severity: str | None = None
    expected_verdicts: dict | None = None
    requires_llm: bool = False
    # checks that legitimately also fire as a consequence of this injection
    collateral_check_ids: list[str] = field(default_factory=list)
    printed: dict = field(default_factory=dict)
    style: dict = field(default_factory=dict)
    # (snippet, unit kind) pairs: units of that kind whose text contains the snippet carry the injection
    snippets: list[tuple[str, str]] = field(default_factory=list)
    notes: str = ""
    # exact old -> new replacements in code/analysis.py; the PDF is left untouched
    code_edits: list[tuple[str, str]] = field(default_factory=list)
    requires_docker: bool = False
    # (index, edited script) -> locators, for injections not found by a printed snippet
    locate_fn: Callable[[SourceIndex, str, str], list[str]] | None = None
    flag: bool | None = None  # overrides "injected papers are flagged" (injection 14 must not be)

    @property
    def should_flag(self) -> bool:
        return self.variant == "injected" if self.flag is None else self.flag


def grim_inconsistent_mean(mean: float, n: int) -> float:
    """The nearest two-decimal mean that no integer sum over n observations can produce."""
    for step in range(1, 40):
        for sign in (1, -1):
            cand = round(mean + sign * 0.01 * step, 2)
            if cand < 0:
                continue
            k = round(cand * n)
            if round(k / n, 2) != cand:
                return cand
    raise RuntimeError("no GRIM-inconsistent mean found")  # pragma: no cover


def _specs(v: dict, include_llm_only: bool) -> list[_Spec]:
    n_tot, df, t, p = v["n_total"], v["df"], v["t"], v["p"]
    diff, lo, hi = v["diff"], v["ci_low"], v["ci_high"]
    width = hi - lo
    ci = f"[{lo:.1f}, {hi:.1f}]"
    out: list[_Spec] = []

    out.append(_Spec(
        "I01", "injected", 1, "sample size", "verified_discrepancy", "K-A01",
        printed={"n_participants": n_tot - 2}, snippets=[(f"N = {n_tot - 2}", "paragraph")],
        notes=f"Participants paragraph says N = {n_tot - 2}; tables and abstract say {n_tot}."))

    bad_p = ".008" if p >= 0.02 else ".048"  # always clearly different from the true p
    out.append(_Spec(
        "I02", "injected", 2, "p-value", "verified_discrepancy", "K-S01",
        collateral_check_ids=["K-S02", "K-A03", "K-R02"],  # K-R02: the supplied code prints the true p
        printed={"res_p": f"= {bad_p}"}, snippets=[(f"t({df}) = {t:.2f}, p = {bad_p}", "paragraph")],
        notes=f"Results text p = {bad_p}; t, df and abstract unchanged (true p {fmt_p(p)})."))

    inside = 3.0 if lo + 0.5 < 3.0 < hi - 0.5 and abs(3.0 - diff) > 1.0 else round(lo + 0.35 * width, 1)
    out.append(_Spec(
        "I04", "injected", 4, "abstract headline number", "verified_discrepancy", "K-A03", "high",
        collateral_check_ids=["K-S02", "K-A03"],
        printed={"abs_diff": f"{inside:.1f}"}, snippets=[(f"{inside:.1f} points higher", "paragraph")],
        notes=f"Abstract difference {inside:.1f} (inside the CI) instead of {diff:.1f}."))

    bad_pct = v["responder_pct"]["Treatment"]
    bad_pct = round(bad_pct + 10 if bad_pct + 10 <= 100 else bad_pct - 10, 1)
    cell = f"{v['responders']['Treatment']} ({bad_pct:.1f}%)"
    out.append(_Spec(
        "I05", "injected", 5, "percentage", "verified_discrepancy", "K-S04",
        collateral_check_ids=["K-R02"],  # the supplied code prints the true percentage
        printed={"cell_responder_treatment": cell}, snippets=[(cell, "table_cell")],
        notes=f"Table 2 Treatment responder cell {cell}; count/n gives {v['responder_pct']['Treatment']:.1f}%."))

    new_lo = round(diff + 0.8, 1)
    new_ci = f"[{new_lo:.1f}, {new_lo + width:.1f}]"
    out.append(_Spec(
        "I06", "injected", 6, "CI excludes estimate", "verified_discrepancy", "K-S02",
        collateral_check_ids=["K-A03"],
        printed={"res_ci": new_ci}, snippets=[(new_ci, "paragraph")],
        notes=f"Results CI {new_ci} excludes the estimate {diff:.1f}; abstract keeps {ci}."))

    bad_df = df - 10
    new_p = round(float(2 * stats.t.sf(abs(t), bad_df)), 3)
    out.append(_Spec(
        "I07", "injected", 7, "df inconsistent with n", "verified_discrepancy", "K-S05",
        collateral_check_ids=["K-R02"],  # the supplied code prints the true p
        printed={"res_df": bad_df, "res_p": fmt_p(new_p), "abs_p": fmt_p(new_p)},
        snippets=[(f"t({bad_df}) = {t:.2f}", "paragraph")],
        notes=f"Results text t({bad_df}) instead of t({df}) with N = {n_tot}; p recomputed for df {bad_df} "
              f"({fmt_p(new_p)}, in text and abstract)."))

    n_pg = v["n_per_group"]
    bad_mean = grim_inconsistent_mean(v["symptom_mean"]["Control"], n_pg)
    gcell = f"{bad_mean:.2f} ({v['symptom_sd']['Control']:.2f})"
    out.append(_Spec(
        "I08", "injected", 8, "GRIM", "verified_discrepancy", "K-S03",
        collateral_check_ids=["K-R02"],  # the supplied code prints the true mean
        printed={"cell_symptom_control": gcell}, snippets=[(gcell, "table_cell")],
        notes=f"Table 2 Control symptom mean {bad_mean:.2f} (true {v['symptom_mean']['Control']:.2f}); "
              f"no integer total over n = {n_pg} gives it."))

    out.append(_Spec(
        "I09", "injected", 9, "code bug (off-by-one filter)", "verified_discrepancy", "K-R02",
        requires_docker=True, locate_fn=_table1_treatment_cells,
        collateral_check_ids=["K-R02"],  # the bug also shifts every statistic computed from the Treatment group
        code_edits=[('treat = df[df["group"] == "Treatment"]', 'treat = df[df["group"] == "Treatment"].iloc[1:]')],
        notes="The script drops the first Treatment row, so it no longer reproduces the printed Table 1 "
              "Treatment n and Mean (SD); the PDF is unchanged."))
    out.append(_Spec(
        "I10", "injected", 10, "code constant differs from paper", "verified_discrepancy", "K-C05",
        "medium", collateral_check_ids=["K-R02"], requires_docker=True,
        locate_fn=lambda _idx, script, pid: [_code_locator(pid, script, "ALPHA = 0.01")],
        code_edits=[("ALPHA = 0.05", "ALPHA = 0.01")],
        notes="The script uses ALPHA = 0.01 while the paper states alpha = 0.05; the 95% CI the script prints changes."))
    out.append(_Spec(
        "I14", "injected", 14, "unrunnable code", "not_run", "K-R01", requires_docker=True, flag=False,
        code_edits=[("\"\"\"Reproduces", "import sei_missing_dependency_xyz\n\"\"\"Reproduces")],
        notes="The script's first line imports a module that does not exist: it cannot run and must produce "
              "a not_run result, never a discrepancy."))

    if include_llm_only:
        bad_mean_t = round(v["score_mean"]["Treatment"] + 3.0, 1)
        mcell = f"{bad_mean_t:.1f} ({v['score_sd']['Treatment']:.1f})"
        out.append(_Spec(
            "I03", "injected", 3, "table mean differs from data", "verified_discrepancy", "K-D01",
            collateral_check_ids=["K-S06", "K-S07", "K-R02"], requires_llm=True,
            printed={"cell_score_treatment": mcell}, snippets=[(mcell, "table_cell")],
            notes=f"Table 1 Treatment mean {bad_mean_t:.1f} (data and text give {v['score_mean']['Treatment']:.1f}). "
                  f"Needs the recompute planner."))
        out.append(_Spec(
            "I15", "injected", 15, "causal wording for observational design", "methodological_concern", None,
            requires_llm=True, style={"design": "observational"},
            snippets=[("Adults chose their own programme", "paragraph"),
                      ("Structured sleep coaching improved well-being compared with usual care", "paragraph")],
            notes="The paper is a cohort study (participants chose their programme) but the Discussion says "
                  "coaching improved well-being; every number is unchanged. A methodological concern, never a "
                  "discrepancy."))
        out.append(_Spec(
            "I11", "injected", 11, "text contradiction", None, None,
            expected_verdicts={"any_of": ["Not supported", "Partially supported"]}, requires_llm=True,
            printed={"extra_results": NO_DIFFERENCE_SENTENCE}, snippets=[(NO_DIFFERENCE_SENTENCE, "paragraph")],
            notes="Results say no significant difference while the reported p is significant."))

    out.append(_Spec(
        "D16a", "decoy", 16, "p-value formatting",
        style={"p_style": "leading_zero"},
        snippets=[(f"p = {p:.3f}", "paragraph"), (f"p={p:.3f}", "paragraph")],
        notes="p printed with a leading zero; abstract without spaces around '='."))
    out.append(_Spec(
        "D16b", "decoy", 16, "CI notation", style={"ci_style": "variants"},
        snippets=[(f"{lo:.1f} to {hi:.1f}", "paragraph"), (f"[{lo:.1f}; {hi:.1f}]", "paragraph")],
        notes="CI as 'a to b' in the abstract and '[a; b]' in the results."))
    out.append(_Spec(
        "D16c", "decoy", 16, "rounding", style={"score_decimals": 2, "p_style": "two_decimals"},
        snippets=[(f"{v['score_mean']['Control']:.2f} ({v['score_sd']['Control']:.2f})", "table_cell"),
                  (f"{v['score_mean']['Treatment']:.2f} ({v['score_sd']['Treatment']:.2f})", "table_cell"),
                  (f"p = {p:.2f}".replace("0.", ".", 1), "paragraph")],
        notes="Score means and SDs with two decimals; results p rounded to two decimals."))
    out.append(_Spec(
        "D16d", "decoy", 16, "table layout", style={"table1_layout": "mean_pm_sd"},
        snippets=[(f"{v['score_mean']['Control']:.1f} \u00b1 {v['score_sd']['Control']:.1f}", "table_cell"),
                  (f"{v['score_mean']['Treatment']:.1f} \u00b1 {v['score_sd']['Treatment']:.1f}", "table_cell")],
        notes="Table 1 columns reordered and written as 'Mean \u00b1 SD'."))
    return out


def _norm(text: str) -> str:
    return " ".join(text.split())


def locate(index: SourceIndex, snippets: list[tuple[str, str]]) -> list[str]:
    """Canonical locators of the units of the given kind whose text contains each snippet."""
    found: list[str] = []
    for snippet, kind in snippets:
        want = _norm(snippet)
        hits = [u.unit_id for u in index.units if u.kind == kind and want in _norm(u.text)]
        if not hits:
            raise RuntimeError(f"snippet {snippet!r} not found in any {kind} unit of {index.paper_id}")
        found += [h for h in hits if h not in found]
    return found


def _code_locator(pid: str, script: str, snippet: str) -> str:
    """Single-line code locator of the (only) script line containing the snippet."""
    hits = [i for i, line in enumerate(script.splitlines(), start=1) if snippet in line]
    if len(hits) != 1:
        raise RuntimeError(f"code snippet {snippet!r} occurs on {len(hits)} lines")
    return f"{pid}/code/analysis.py#L{hits[0]}-{hits[0]}"


def _table1_treatment_cells(index: SourceIndex, _script: str, pid: str) -> list[str]:
    """The n and Mean (SD) cells of the Treatment row of Table 1 (the cells an off-by-one filter changes)."""
    cells = {(u.locator.row, u.locator.col): u for u in index.units
             if u.kind == "table_cell" and u.locator.table_id == "1"}
    heads = [rc for rc, u in cells.items() if _norm(u.text) == "Treatment"]
    if len(heads) != 1:
        raise RuntimeError(f"Table 1 of {pid} has {len(heads)} Treatment row labels")
    row, col = heads[0]
    return [cells[(row, col + 1)].unit_id, cells[(row, col + 2)].unit_id]


def ingest_index(paper_dir: Path) -> SourceIndex:
    cfg = load_config()
    return build_index(intake_paper(paper_dir, cfg), cfg, isolated=False)


def _write_truth(out_dir: Path, truth: dict) -> None:
    gt = out_dir / "ground_truth"
    gt.mkdir(parents=True, exist_ok=True)
    (gt / f"{truth['paper_id']}.json").write_text(json.dumps(truth, indent=2, ensure_ascii=False),
                                                  encoding="utf-8")


def build_fixture_set(out_dir: Path, seeds: tuple[int, ...] = (7, 21), include_llm_only: bool = True) -> list[dict]:
    """Write every clean, injected and decoy paper plus ground truth; return the ground-truth records."""
    out_dir = Path(out_dir)
    records: list[dict] = []
    for k, seed in enumerate(seeds, start=1):
        values = build_values(seed)[1]
        cid = f"C{k:02d}"
        truth = write_paper(out_dir, cid, seed)
        truth.update(injection_name=None, expected_class=None, expected_check_id=None, expected_locators=[],
                     expected_min_severity=None, expected_verdicts=None, requires_llm=False, requires_docker=False,
                     collateral_check_ids=[], snippets=[],
                     notes="Clean paper: no injected error.")
        _write_truth(out_dir, truth)
        records.append(truth)
        for spec in _specs(values, include_llm_only):
            pid = f"{spec.key}-{k}"
            assert re.fullmatch(r"[A-Za-z0-9_.-]+", pid)
            write_paper(out_dir, pid, seed, spec.printed, spec.style, spec.code_edits)
            index = ingest_index(out_dir / "papers" / pid)
            locators = locate(index, spec.snippets)
            if spec.locate_fn:
                script = (out_dir / "papers" / pid / "code" / "analysis.py").read_text(encoding="utf-8")
                locators += spec.locate_fn(index, script, pid)
            record = {
                "paper_id": pid, "variant": spec.variant,
                "injection_type": spec.injection_type, "injection_name": spec.injection_name,
                "should_flag": spec.should_flag, "expected_class": spec.expected_class,
                "expected_check_id": spec.expected_check_id,
                "expected_locators": locators if spec.should_flag else [],
                "expected_min_severity": spec.expected_min_severity,
                "expected_verdicts": spec.expected_verdicts, "requires_llm": spec.requires_llm,
                "requires_docker": spec.requires_docker,
                "collateral_check_ids": spec.collateral_check_ids,
                "values": values, "printed": spec.printed, "style": spec.style,
                "snippets": [s for s, _ in spec.snippets], "notes": spec.notes,
            }
            if spec.code_edits:
                record["code_edits"] = [list(e) for e in spec.code_edits]
            if not spec.should_flag:
                record["changed_locators"] = locators  # where the notation changed; no finding expected there
            _write_truth(out_dir, record)
            records.append(record)
    return records


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Generate the clean, injected and decoy fixture set")
    ap.add_argument("out_dir", type=Path)
    ap.add_argument("--seeds", type=int, nargs="+", default=[7, 21])
    ap.add_argument("--no-llm-only", action="store_true", help="skip injections that need the language model")
    args = ap.parse_args(argv)
    records = build_fixture_set(args.out_dir, tuple(args.seeds), include_llm_only=not args.no_llm_only)
    for r in records:
        print(f"{r['paper_id']:8} {r['variant']:8} type={r['injection_type']} {r['snippets']}")
    print(f"wrote {len(records)} papers to {args.out_dir / 'papers'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
