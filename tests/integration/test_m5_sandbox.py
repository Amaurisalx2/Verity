"""M5 acceptance (plan 15.1) and sandbox safety (plan 14.2). Marked `docker`: skipped when the daemon or the
sei-sandbox image is missing. Supplied code is executed only inside the container."""

import json

import pytest

from eval.inject import build_fixture_set
from sei.checks.code_runner import SandboxUnavailable, run_script, sandbox_status
from sei.config import load_config
from sei.models import Dossier, Finding
from sei.pipeline import runner

CFG = load_config()
_OK, _WHY = sandbox_status(CFG.sandbox)
pytestmark = [pytest.mark.docker, pytest.mark.skipif(not _OK, reason=_WHY)]


def run(tmp_path, code: str, timeout=60, files=None):
    (tmp_path / "code").mkdir(exist_ok=True)
    (tmp_path / "code" / "s.py").write_text(code, encoding="utf-8")
    rels = ["code/s.py"] + list(files or [])
    return run_script(tmp_path, rels, "code/s.py", CFG.sandbox, timeout)


def test_script_runs_and_prints(tmp_path):
    o = run(tmp_path, "print(6 * 7)")
    assert o.ok and o.stdout.strip() == "42" and o.exit_code == 0


def test_container_has_no_network(tmp_path):
    o = run(tmp_path, "import socket\ns = socket.socket(); s.settimeout(3)\n"
                      "try:\n    s.connect(('1.1.1.1', 53)); print('CONNECTED')\nexcept OSError as e:\n    print('blocked')\n")
    assert o.stdout.strip() == "blocked"


def test_container_is_non_root_with_a_read_only_root_filesystem(tmp_path):
    o = run(tmp_path, "import os\nprint(os.getuid())\n"
                      "try:\n    open('/etc/sei_probe', 'w').write('x'); print('WROTE')\nexcept OSError:\n    print('read-only')\n")
    assert o.stdout.split() == ["65534", "read-only"]


def test_the_original_folder_is_never_modified_and_new_files_are_captured(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "in.txt").write_text("original", encoding="utf-8")
    o = run(tmp_path, "open('data/in.txt', 'w').write('changed')\nopen('out.csv', 'w').write('a,b\\n1,2\\n')\n",
            files=["data/in.txt"])
    assert o.ok and (tmp_path / "data" / "in.txt").read_text(encoding="utf-8") == "original"
    assert o.new_files["out.csv"] == "a,b\n1,2\n" and "data/in.txt" in o.file_hashes


def test_host_files_outside_the_copy_are_not_visible(tmp_path):
    secret = tmp_path.parent / "sei_secret.txt"
    secret.write_text("secret", encoding="utf-8")
    o = run(tmp_path, f"import os\nprint(os.path.exists({str(secret)!r}), os.path.exists('/var/run/docker.sock'))")
    assert o.stdout.split() == ["False", "False"]


def test_timeout_kills_the_container(tmp_path):
    o = run(tmp_path, "import time\ntime.sleep(60)\n", timeout=3)
    assert o.category == "timeout" and "3 seconds" in o.reason and o.seconds < 40


def test_failure_categories_from_real_runs(tmp_path):
    assert run(tmp_path, "import sei_missing_dependency_xyz").category == "missing_dependency"
    o = run(tmp_path, "import pandas as pd\npd.read_csv('data/none.csv')")
    assert o.category == "missing_data_file" and "data/none.csv" in o.reason
    o = run(tmp_path, "raise ValueError('boom')")
    assert o.category == "runtime_error" and "ValueError: boom" in o.reason


def test_output_flood_is_capped_and_stopped(tmp_path):
    o = run(tmp_path, "while True:\n    print('x' * 1000)\n", timeout=60)
    assert o.category == "resource" and len(o.stdout) <= CFG.sandbox.max_output_bytes


def test_a_missing_image_means_nothing_runs(tmp_path):
    cfg = CFG.sandbox.model_copy(update={"image": "sei-sandbox-does-not-exist:none"})
    (tmp_path / "s.py").write_text("print(1)", encoding="utf-8")
    with pytest.raises(SandboxUnavailable, match="not built"):
        run_script(tmp_path, ["s.py"], "s.py", cfg, 10)


# --- injections 9, 10 and 14 through the whole pipeline --------------------------------------------------------


@pytest.fixture(scope="module")
def evaluated(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("m5")
    fx = tmp / "fx"
    records = {r["paper_id"]: r for r in build_fixture_set(fx, seeds=(7,), include_llm_only=False)}
    run_dir = runner.run_pipeline(fx / "papers", tmp / "runs", {"papers": ["C01", "I09-1", "I10-1", "I14-1"],
                                                                "no_llm": True, "isolated_ingest": False}, run_id="m5")
    return run_dir, records


def _load(run_dir, pid):
    paper = run_dir / "papers" / pid
    findings = [Finding.model_validate(f) for f in json.loads((paper / "findings.json").read_text(encoding="utf-8"))]
    return findings, Dossier.model_validate_json((paper / "dossier.json").read_text(encoding="utf-8")), paper


def test_off_by_one_in_the_code_is_a_discrepancy_with_paper_and_code_citations(evaluated):
    run_dir, records = evaluated
    findings, dossier, paper = _load(run_dir, "I09-1")
    hits = [f for f in findings if f.check_ids == ["K-R02"] and f.class_ == "verified_discrepancy"]
    assert hits and all(f.status == "verified" for f in hits)
    expected = set(records["I09-1"]["expected_locators"])
    assert expected & {c.locator.canonical for f in hits for c in f.citations}
    assert all("code" in {c.locator.kind for c in f.citations} for f in hits)
    assert "table_cell" in {c.locator.kind for f in hits for c in f.citations}
    assert all(f.finding_id in dossier.data_code_check.failed for f in hits)
    checks = json.loads((paper / "checks.json").read_text(encoding="utf-8"))
    run = next(c for c in checks if c["check_id"] == "K-R01")
    assert run["outcome"] == "pass" and all((paper / a).is_file() for a in run["artifacts"])


def test_constant_that_differs_from_the_paper_is_found_with_a_code_line_citation(evaluated):
    run_dir, records = evaluated
    findings, _, _ = _load(run_dir, "I10-1")
    (hit,) = [f for f in findings if f.check_ids == ["K-C05"]]
    assert [c.locator.canonical for c in hit.citations if c.locator.kind == "code"] == records["I10-1"]["expected_locators"]
    assert hit.severity == "medium" and hit.class_ == "verified_discrepancy"


def test_unrunnable_code_is_not_run_and_never_a_discrepancy(evaluated):
    run_dir, _ = evaluated
    findings, dossier, _ = _load(run_dir, "I14-1")
    assert not [f for f in findings if f.class_ == "verified_discrepancy"]
    (nr,) = [f for f in findings if f.class_ == "not_run"]
    assert "the package sei_missing_dependency_xyz is not available" in nr.statement
    assert nr.statement.startswith("The supplied code could not be executed in the review environment:")
    assert nr.statement.endswith("This does not indicate an error in the reported results.")
    assert [i.what for i in dossier.data_code_check.not_run] == ["code/analysis.py"]
    assert dossier.coverage.scripts_failed_to_run == 1 and dossier.coverage.scripts_run == 0


def test_clean_paper_code_reproduces_every_value_it_prints_with_no_discrepancy(evaluated):
    run_dir, _ = evaluated
    findings, dossier, paper = _load(run_dir, "C01")
    assert not [f for f in findings if f.class_ == "verified_discrepancy"]
    checks = json.loads((paper / "checks.json").read_text(encoding="utf-8"))
    assert [c["outcome"] for c in checks if c["check_id"] == "K-R02"].count("fail") == 0
    assert sum(c["outcome"] == "pass" for c in checks if c["check_id"] == "K-R02") >= 8
    assert dossier.coverage.scripts_run == 1


def _r_available() -> bool:
    import subprocess

    r = subprocess.run(["docker", "run", "--rm", CFG.sandbox.image, "Rscript", "--version"], capture_output=True, timeout=120)
    return r.returncode == 0


def test_an_r_script_runs_in_the_sandbox_and_a_missing_package_is_reported(tmp_path):
    if not _r_available():
        pytest.skip("the sandbox image was built without R (rebuild with `sei build-sandbox`)")
    (tmp_path / "code").mkdir()
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "d.csv").write_text("x\n1\n2\n3\n", encoding="utf-8")
    (tmp_path / "code" / "a.R").write_text("d <- read.csv('data/d.csv')\ncat('mean =', mean(d$x), '\\n')\n", encoding="utf-8")
    (tmp_path / "code" / "b.R").write_text("library(notinstalledpkg)\n", encoding="utf-8")
    ok = run_script(tmp_path, ["code/a.R", "data/d.csv"], "code/a.R", CFG.sandbox, 120)
    assert ok.ok and ok.stdout.strip() == "mean = 2"
    bad = run_script(tmp_path, ["code/b.R"], "code/b.R", CFG.sandbox, 120)
    assert not bad.ok and bad.category == "missing_dependency" and "notinstalledpkg" in bad.reason
