"""S4c without Docker: static review, entry points, failure classification, output comparison, findings."""

import pytest

from sei.checks.code_check import entry_points
from sei.checks.code_compare import compare, merge_runs, parse_output_lines, reported_numbers
from sei.checks.code_runner import classify_failure
from sei.checks.code_static import analyse_python, static_results
from sei.models import ManifestFile, PaperManifest
from sei.verify.check_findings import findings_from_checks
from tests.helpers_checks import CFG, index_of

CLEAN = '''import numpy as np
import pandas as pd
ALPHA = 0.05
np.random.seed(1)
df = pd.read_csv("data/results.csv")
df.to_csv("out/summary.csv")
'''


def manifest(files: list[str], root="x") -> PaperManifest:
    cls = lambda p: ("code" if p.endswith((".py", ".R", ".ipynb")) else "readme" if p.lower().startswith("readme")  # noqa: E731
                     else "environment" if p.endswith(("requirements.txt", ".yml")) else "data")
    return PaperManifest(paper_id="T01", root=root, main_pdf="paper.pdf",
                         files=[ManifestFile(path=p, cls=cls(p), size=1, sha256="x") for p in files])


# --- static analysis -------------------------------------------------------------------------------------


def test_reading_a_missing_file_is_found_but_outputs_and_present_files_are_not():
    info = analyse_python("code/a.py", CLEAN, {"data/results.csv", "code/a.py"})
    assert info.missing_inputs == [] and info.seeded and info.unseeded == []
    info = analyse_python("code/a.py", CLEAN, {"code/a.py"})
    assert info.missing_inputs == [(5, "data/results.csv")]  # to_csv("out/summary.csv") is an output, not an input


def test_absolute_paths_urls_and_variable_paths():
    src = 'import pandas as pd\nP = "/home/me/data.csv"\npd.read_csv(P)\npd.read_csv("https://x.org/a.csv")\n' \
          'pd.read_csv("C:\\\\Users\\\\me\\\\a.csv")\nopen("notes.txt", "w")\n'
    info = analyse_python("a.py", src, {"a.py"})
    assert [p for _, p in info.abs_paths] == ["/home/me/data.csv", "C:\\Users\\me\\a.csv"]
    assert info.missing_inputs == []


@pytest.mark.parametrize("src,unseeded", [
    ("import numpy as np\nx = np.random.rand(3)\n", True),
    ("import numpy as np\nnp.random.seed(0)\nx = np.random.rand(3)\n", False),
    ("import numpy as np\nrng = np.random.default_rng(42)\nx = rng.random()\n", False),
    ("import numpy as np\nrng = np.random.default_rng()\n", True),
    ("import random\nrandom.shuffle([1, 2])\n", True),
    ("from sklearn.model_selection import train_test_split\ntrain_test_split([1, 2], random_state=1)\n", False),
])
def test_unseeded_randomness(src, unseeded):
    assert bool(analyse_python("a.py", src, {"a.py"}).unseeded) is unseeded


def test_constants_and_gpu_imports_are_recorded():
    info = analyse_python("a.py", "import torch\nALPHA = 0.05\nTHRESH = -2\nname = 'x'\n", {"a.py"})
    assert info.gpu and info.constants == {"ALPHA": (0.05, 2), "THRESH": (-2.0, 3)}


def test_unparsable_python_is_reported_not_raised():
    assert analyse_python("a.py", "def (:\n", {"a.py"}).parse_error == "syntax error at line 1"


def test_static_findings_are_notes_and_a_constant_mismatch_is_a_discrepancy(tmp_path):
    code = "import numpy as np\nALPHA = 0.01\nx = np.random.rand(2)\n"
    sections = [("s2", "methods", ["We used alpha = 0.05 throughout."])]
    idx = index_of(sections=sections)
    pm = manifest(["code/a.py"])
    info = analyse_python("code/a.py", code, {"code/a.py"})
    results = static_results([info], pm, idx, CFG)
    assert sorted(r.check_id for r in results) == ["K-C03", "K-C04", "K-C05"]
    (c05,) = [r for r in results if r.check_id == "K-C05"]
    assert "sets ALPHA = 0.01 at line 2" in c05.reason and c05.reported["paper_value"] == 0.05
    (tmp_path / "code").mkdir()
    (tmp_path / "code" / "a.py").write_text(code, encoding="utf-8")
    findings = findings_from_checks(results, [], idx, tmp_path, CFG)
    by = {f.check_ids[0]: f for f in findings}
    assert by["K-C05"].class_ == "verified_discrepancy" and by["K-C05"].severity == "medium"
    assert by["K-C05"].status == "verified" and by["K-C05"].verification_method == "text_comparison"
    assert {c.locator.kind for c in by["K-C05"].citations} == {"code", "text"}
    assert by["K-C03"].class_ == "missing_information" and by["K-C03"].section == "reporting_gap_missing"
    assert by["K-C03"].citations[0].locator.canonical == "T01/code/a.py#L3-3"


def test_pinned_requirements_silence_the_version_note():
    idx = index_of(sections=[("s2", "methods", ["Methods."])])
    info = analyse_python("code/a.py", CLEAN, {"code/a.py", "data/results.csv"})
    with_pins = manifest(["code/a.py", "requirements.txt"])
    assert not [r for r in static_results([info], with_pins, idx, CFG) if r.check_id == "K-C04"]
    assert [r for r in static_results([info], manifest(["code/a.py"]), idx, CFG) if r.check_id == "K-C04"]


# --- entry points ------------------------------------------------------------------------------------------


def infos(*names):
    return [analyse_python(n, "import helper\n" if n.endswith("main.py") else "x = 1\n", set(names)) for n in names]


def test_entry_points_prefer_the_readme_then_names_then_alphabetical(tmp_path):
    (tmp_path / "README.md").write_text("Run `python code/b.py` and then python code/a.py.", encoding="utf-8")
    pm = manifest(["README.md", "code/a.py", "code/b.py", "code/c.py"], str(tmp_path))
    assert entry_points(pm, infos("code/a.py", "code/b.py", "code/c.py"), tmp_path) == (
        ["code/b.py", "code/a.py"], "README")
    pm = manifest(["code/main.py", "code/z.py"], str(tmp_path))
    assert entry_points(pm, infos("code/main.py", "code/z.py"), tmp_path) == (["code/main.py"], "script name")
    pm = manifest(["code/b.py", "code/a.py"], str(tmp_path))
    assert entry_points(pm, infos("code/b.py", "code/a.py"), tmp_path)[0] == ["code/a.py", "code/b.py"]


def test_a_module_imported_by_another_script_is_not_an_entry_point(tmp_path):
    a = analyse_python("analysis_lib.py", "x = 1\n", set())
    b = analyse_python("zz.py", "import analysis_lib\n", set())
    pm = manifest(["analysis_lib.py", "zz.py"], str(tmp_path))
    assert entry_points(pm, [a, b], tmp_path)[0] == ["zz.py"]


# --- failure classification -----------------------------------------------------------------------------------


@pytest.mark.parametrize("code,err,timed,expected", [
    (0, "", False, None),
    (1, "ModuleNotFoundError: No module named 'torchvision.ops'", False, ("missing_dependency", "torchvision")),
    (1, "FileNotFoundError: [Errno 2] No such file or directory: 'data/x.csv'", False, ("missing_data_file", "data/x.csv")),
    (137, "", False, ("resource", "memory")),
    (None, "", True, ("timeout", "300 seconds")),
    (1, "Traceback\nValueError: bad input", False, ("runtime_error", "ValueError: bad input")),
    (125, "docker: Error response from daemon", False, ("sandbox_unavailable", "container")),
])
def test_failure_categories_and_reasons(code, err, timed, expected):
    got = classify_failure(code, err, timed, 300, False)
    if expected is None:
        assert got is None
    else:
        assert got[0] == expected[0] and expected[1] in got[1]


# --- output comparison ------------------------------------------------------------------------------------------


STDOUT = """Table 1 | Control | n 30 | Mean 70.0 | SD 11.0
Table 1 | Treatment | n 30 | Mean 76.1 | SD 10.1
t(58) = 2.25 | p = 0.028 | d = 0.58
Table 2 | Control | Responders 16 | 53.3%
"""
TABLES = [("1", [["Group", "n", "Mean (SD)"], ["Control", "30", "70.0 (11.0)"], ["Treatment", "30", "76.1 (10.1)"]]),
          ("2", [["Outcome", "Control"], ["Responders, n (%)", "16 (53.3%)"]])]
SECTIONS = [("s3", "results", ["Groups differed, t(58) = 2.25, p = .028, Cohen's d = 0.58."])]


def statuses(stdout, tables=TABLES, sections=SECTIONS):
    idx = index_of(sections=sections, tables=tables)
    comps = compare(reported_numbers(idx), parse_output_lines(stdout), CFG.numeric)
    return {(c.reported.unit.unit_id.split("#")[1], c.reported.number.raw): c.status for c in comps}


def test_every_reported_value_is_reproduced_by_matching_output():
    got = statuses(STDOUT)
    assert set(got.values()) == {"reproduced"} and len(got) == 11


def test_a_label_matched_value_that_differs_is_a_mismatch():
    got = statuses(STDOUT.replace("Mean 76.1", "Mean 79.1"))
    assert got[("p1/table1/r3c3", "76.1")] == "mismatch"
    assert got[("p1/table1/r2c3", "70.0")] == "reproduced"


def test_a_value_with_no_counterpart_is_not_found_and_never_a_mismatch():
    got = statuses("Something else 1.5\n")
    assert set(got.values()) == {"not_found"}


def test_ambiguous_labels_are_not_guessed():
    out = "Control Mean 1.0 | SD 2.0\nControl Mean 3.0 | SD 4.0\n"
    got = statuses(out, tables=[TABLES[0]], sections=[])
    assert got[("p1/table1/r2c3", "70.0")] == "not_found"


def test_p_comparators_and_stochastic_spread():
    sections = [("s3", "results", ["Groups differed, t(58) = 2.25, p < .05."])]
    assert statuses("t(58) = 2.25 | p = 0.028\n", tables=[], sections=sections)[("p1/s3/para1", ".05")] == "reproduced"
    sections = [("s3", "results", ["Groups differed, t(58) = 2.25, p = .028."])]
    assert statuses("t(58) = 2.25 | p = 0.031\n", tables=[], sections=sections)[("p1/s3/para1", ".028")] == "mismatch"
    runs = [parse_output_lines("t(58) = 2.25 | p = 0.026\n"), parse_output_lines("t(58) = 2.25 | p = 0.031\n")]
    idx = index_of(sections=sections)
    comps = compare(reported_numbers(idx), merge_runs(runs), CFG.numeric)
    assert {c.status for c in comps if c.reported.number.label == "p"} == {"reproduced"}  # widened by the spread


# --- LLM-proposed constant comparisons are verified by code ------------------------------------------------------


def _reviewed(proposals, code="THRESHOLD = 75\nFOLDS = 5\n", paper_text="Responders scored at least 70. We used 10 folds."):
    from sei.checks.code_check import run_code_stage
    from sei.ingest.supplements import index_code_file
    from sei.llm.client import MockLLMClient
    idx = index_of(sections=[("s2", "methods", [paper_text])])
    units, _ = index_code_file("T01", "code/a.py", code)
    idx.units += units
    code_id, para_id = units[0].unit_id, next(u.unit_id for u in idx.units if u.kind == "paragraph")
    llm = MockLLMClient()
    llm.on("code_review", lambda req: {"comparisons": [
        {"code_unit_id": code_id if c.get("code") else "T01/code/zzz.py#L1-1", "constant_name": c["name"],
         "paper_unit_id": para_id, "paper_value": c["paper"]} for c in proposals]})
    import tempfile
    from pathlib import Path
    pm = manifest(["code/a.py", "requirements.txt"], tempfile.mkdtemp())
    (Path(pm.root) / "code").mkdir()
    (Path(pm.root) / "code" / "a.py").write_text(code, encoding="utf-8")
    (Path(pm.root) / "requirements.txt").write_text("numpy==1\n", encoding="utf-8")
    stage = run_code_stage(pm, idx, CFG, llm, Path(tempfile.mkdtemp()), {"no_code": True})
    return [r for r in stage.results if r.check_id == "K-C05"], stage


def test_a_proposed_pair_with_different_values_becomes_a_code_verified_finding():
    (r,), stage = _reviewed([{"code": True, "name": "THRESHOLD", "paper": 70.0}])
    assert r.reported["code_value"] == 75.0 and r.reported["paper_value"] == 70.0 and r.reported["line"] == 1
    assert [x.outcome for x in stage.results if x.check_id == "K-R01"] == ["not_run"]  # --no-code: static review only


@pytest.mark.parametrize("proposal", [
    {"code": True, "name": "FOLDS", "paper": 10.0},       # real mismatch is fine; checked below separately
])
def test_second_constant_is_also_checked(proposal):
    (r,), _ = _reviewed([proposal])
    assert r.reported["constant"] == "FOLDS"


@pytest.mark.parametrize("proposals,code,text", [
    ([{"code": True, "name": "THRESHOLD", "paper": 75.0}], "THRESHOLD = 75\n", "Cutoff 75 applies."),   # equal
    ([{"code": True, "name": "NOPE", "paper": 70.0}], "THRESHOLD = 75\n", "Cutoff 70 applies."),        # no such constant
    ([{"code": True, "name": "THRESHOLD", "paper": 99.0}], "THRESHOLD = 75\n", "Cutoff 70 applies."),   # value not in paper unit
    ([{"code": False, "name": "THRESHOLD", "paper": 70.0}], "THRESHOLD = 75\n", "Cutoff 70 applies."),  # unknown code unit
    ([{"code": True, "name": "ALPHA", "paper": 5.0}], "ALPHA = 0.05\n", "Alpha was 5 percent."),         # fraction vs percent
])
def test_proposals_that_code_cannot_verify_are_dropped(proposals, code, text):
    results, _ = _reviewed(proposals, code=code, paper_text=text)
    assert results == []


def test_missing_file_and_absolute_path_are_low_missing_information_never_discrepancies(tmp_path):
    code = 'import pandas as pd\npd.read_csv("data/gone.csv")\npd.read_csv("/home/me/x.csv")\n'
    (tmp_path / "code").mkdir()
    (tmp_path / "code" / "a.py").write_text(code, encoding="utf-8")
    idx = index_of(sections=[("s2", "methods", ["Methods."])])
    results = static_results([analyse_python("code/a.py", code, {"code/a.py"})], manifest(["code/a.py", "requirements.txt"]),
                             idx, CFG)
    findings = {f.check_ids[0]: f for f in findings_from_checks(results, [], idx, tmp_path, CFG)}
    for cid in ("K-C01", "K-C02"):
        f = findings[cid]
        assert (f.class_, f.severity, f.section, f.status) == ("missing_information", "low", "reporting_gap_missing", "verified")


# --- R scripts ---------------------------------------------------------------------------------------------------


def test_r_scripts_are_read_for_inputs_seeds_and_constants():
    from sei.checks.code_static import analyse_r

    text = ("library(dplyr)\nsource('helpers.R')\nalpha <- 0.01  # significance\n"
            "d <- read.csv('data/results.csv')\nm <- read_csv('data/missing.csv')\nx <- readRDS('C:/Users/me/x.rds')\n"
            "# s <- sample(1:10)\ny <- rnorm(10)\n")
    info = analyse_r("analysis.R", text, {"data/results.csv", "analysis.R"})
    assert info.imports >= {"dplyr", "helpers"} and info.first_import_line == 1
    assert info.constants["alpha"] == (0.01, 3)
    assert [r for _, r in info.missing_inputs] == ["data/missing.csv"] and [r for _, r in info.abs_paths] == ["C:/Users/me/x.rds"]
    assert info.unseeded == [8] and not info.seeded  # the commented-out sample() is not counted
    assert analyse_r("a.R", "set.seed(1)\ny <- rnorm(3)\n", set()).unseeded == []


def test_r_failures_are_classified_like_python_ones():
    from sei.checks.code_runner import classify_failure

    pkg = classify_failure(1, "Error in library(lme4) : there is no package called ‘lme4’", False, 10, False)
    assert pkg and pkg[0] == "missing_dependency" and "lme4" in pkg[1]
    f = classify_failure(1, "Error in file(file, \"rt\") : cannot open file 'data.csv': No such file or directory", False, 10, False)
    assert f and f[0] == "missing_data_file" and "data.csv" in f[1]
