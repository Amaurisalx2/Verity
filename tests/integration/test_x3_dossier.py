"""X3 acceptance (product spec 6.3.1): nine sections A to I, with scope recorded, data and code statuses in the
spec's vocabulary, and documented problems kept apart from reporting gaps."""

import json
import re

import pytest

from eval.inject import build_fixture_set
from sei.config import load_config
from sei.dossier.render import SECTION_NAMES
from sei.dossier.status import code_status, data_status, limitations, reproduction
from sei.ingest.index import build_index
from sei.ingest.intake import intake_paper
from sei.models import CheckResult, Dossier
from sei.pipeline import runner
from tests.integration.test_m2_acceptance import scripted

CFG = load_config()
OPTS = {"isolated_ingest": False, "no_code": True}


@pytest.fixture(scope="module")
def fx(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("x3")
    root = tmp / "fx"
    build_fixture_set(root, seeds=(7,), include_llm_only=True)
    return tmp, root


def _scripted_run(fx, pid, **opts):
    tmp, root = fx
    index = build_index(intake_paper(root / "papers" / pid, CFG), CFG, isolated=False)
    llm = scripted(index)
    llm.on("skeptic", lambda req: {"outcome": "upheld", "reason": "r"})
    llm.on("methodology", lambda req: {"concerns": []})
    llm.on("recompute_plan", lambda req: {"targets": []})
    llm.on("code_review", lambda req: {"comparisons": []})
    return runner.run_pipeline(root / "papers", tmp / f"r-{pid}-{len(opts)}", {**OPTS, "papers": [pid], **opts},
                               run_id="r", llm=llm)


def _dossier(run_dir, pid) -> tuple[Dossier, str]:
    p = run_dir / "papers" / pid
    return Dossier.model_validate_json((p / "dossier.json").read_text(encoding="utf-8")), (p / "dossier.md").read_text(encoding="utf-8")


def test_the_dossier_has_the_eight_sections_in_order(fx):
    run_dir = _scripted_run(fx, "I01-1", instruction="Review thoroughly and focus on the data, but skip the code")
    d, md = _dossier(run_dir, "I01-1")
    assert re.findall(r"^## \d+\. (.+)$", md, flags=re.M) == SECTION_NAMES == [
        "Paper information", "Summary", "Main claims", "Evidence check", "Data and code check", "Reporting gaps",
        "Questions for the authors", "Recommendation"]
    assert len(d.summary.split()) <= 150


def test_paper_information_records_materials_scope_and_the_steps_that_were_not_run(fx):
    run_dir = _scripted_run(fx, "I01-1", instruction="Review thoroughly and focus on the data, but skip the code")
    d, md = _dossier(run_dir, "I01-1")
    pi = d.paper_info
    assert pi.depth == "thorough" and "data" in pi.focus and pi.instruction_source == "text"
    assert {m.path.rsplit("/", 1)[-1] for m in pi.materials} >= {"results.csv", "analysis.py"} and pi.review_date == d.generated_at[:10]
    assert any("Reproducibility Agent" in n.what and "user's request" in n.reason for n in pi.tasks_not_run)
    assert "Instruction (text): Review thoroughly" in md and "Review steps not run" in md and "/results.csv (data," in md
    assert "Authors and publication details: not extracted from the PDF." in md


def test_documented_problems_and_reporting_gaps_are_disjoint_and_both_verified(fx):
    run_dir = _scripted_run(fx, "I01-1")
    d, md = _dossier(run_dir, "I01-1")
    assert d.reporting_gaps_documented and not set(d.reporting_gaps_documented) & set(d.reporting_gaps_missing)
    section = md.split("## 6. Reporting gaps")[1].split("## 7.")[0]
    problems, missing = section.split("### Missing information")
    assert "### Documented problems" in problems
    assert all(fid in problems for fid in d.reporting_gaps_documented) and not any(fid in problems for fid in d.reporting_gaps_missing)
    assert all(fid in missing for fid in d.reporting_gaps_missing) and not any(fid in missing for fid in d.reporting_gaps_documented)


def test_each_claim_shows_its_verification_methods_and_coverage(fx):
    run_dir = _scripted_run(fx, "I01-1")
    _, md = _dossier(run_dir, "I01-1")
    block = md.split("## 4. Evidence check")[1].split("## 5.")[0]
    assert block.count("Verification:") == len(re.findall(r"^- C\d+:", block, flags=re.M))
    assert "coverage:" in block


def test_no_model_and_no_supplements_still_give_nine_sections_with_explicit_statuses(fx, tmp_path):
    import shutil
    _, root = fx
    only = tmp_path / "in" / "P9"
    only.mkdir(parents=True)
    shutil.copy(next((root / "papers" / "I01-1").glob("*.pdf")), only / "paper.pdf")
    run_dir = runner.run_pipeline(tmp_path / "in", tmp_path / "r", {**OPTS, "no_llm": True}, run_id="n")
    d, md = _dossier(run_dir, "P9")
    assert d.data_code_check.data_status == d.data_code_check.code_status == d.data_code_check.reproduction == "not_applicable"
    assert re.findall(r"^## \d+\. (.+)$", md, flags=re.M) == SECTION_NAMES
    assert "No specific instruction was given" in md


def _c(cid, outcome, reason="r"):
    return CheckResult(check_id=cid, paper_id="P", check_type="t", targets=[], reported={}, outcome=outcome, reason=reason)


def test_data_and_code_statuses_follow_the_recorded_checks():
    assert data_status([], False) == "not_applicable" and data_status([], True) == "could_not_run"
    assert data_status([_c("K-D01", "pass")], True) == "verified"
    assert data_status([_c("K-D01", "pass"), _c("K-D01", "fail")], True) == "partially_verified"
    assert data_status([_c("K-D01", "fail")], True) == "failed"
    assert data_status([_c("K-D01", "pass"), _c("K-D02", "not_run")], True) == "partially_verified"
    assert code_status([], False) == "not_applicable" == reproduction([], False)
    assert code_status([_c("K-R01", "not_run")], True) == "could_not_run" == reproduction([_c("K-R01", "not_run")], True)
    ran = _c("K-R01", "pass")
    assert reproduction([ran], True) == "ran_no_comparison" and code_status([ran], True) == "verified"
    assert reproduction([ran, _c("K-R02", "pass")], True) == "reproduced"
    assert reproduction([ran, _c("K-R02", "pass"), _c("K-R02", "fail")], True) == "partially_reproduced"
    assert reproduction([ran, _c("K-R02", "fail")], True) == "not_reproduced" and code_status([ran, _c("K-R02", "fail")], True) == "failed"
    assert reproduction([ran, _c("K-R01", "not_run"), _c("K-R02", "pass")], True) == "partially_reproduced"
    assert limitations([_c("K-R01", "not_run", "no network"), _c("K-R01", "not_run", "no network")]) == ["no network"]


def test_a_title_with_a_url_fragment_does_not_look_like_an_unbacked_locator(fx):
    from sei.dossier.validate import validate_dossier
    from sei.models import Finding
    run_dir = _scripted_run(fx, "I01-1")
    d, _ = _dossier(run_dir, "I01-1")
    d.paper_info.title = "Code at github.com/x/y#readme and osf.io/ab12/files#top"
    findings = [Finding.model_validate(f) for f in json.loads((run_dir / "papers" / "I01-1" / "findings.json").read_text(encoding="utf-8"))]
    assert validate_dossier(d, findings, set()) == []


def test_cited_data_and_code_are_fetched_into_a_copy_and_the_input_folder_is_untouched(fx, tmp_path, monkeypatch):
    import io
    import shutil
    import zipfile

    import httpx

    _, root = fx
    paper = tmp_path / "papers" / "P1"
    paper.mkdir(parents=True)
    from tests.pdfgen import references_pdf

    references_pdf(paper / "paper.pdf")  # names zenodo.org/records/1234567 in its text and a repository in its references
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("repo-1/analysis.py", "print(1)\n")
    routes = {
        "https://zenodo.org/api/records/1234567": httpx.Response(200, json={"files": [
            {"key": "results.csv", "size": 8, "links": {"self": "https://zenodo.org/api/records/1234567/files/results.csv/content"}}]}),
        "https://zenodo.org/api/records/1234567/files/results.csv/content": httpx.Response(200, content=b"a,b\n1,2\n"),
    }
    monkeypatch.setattr("sei.ingest.fetch._client", lambda: httpx.Client(
        transport=httpx.MockTransport(lambda req: routes.get(str(req.url)) or httpx.Response(404))))
    before = sorted(p.name for p in paper.rglob("*"))
    run_dir = runner.run_pipeline(tmp_path / "papers", tmp_path / "out", {**OPTS, "no_llm": True, "fetch": True}, run_id="r")
    d, md = _dossier(run_dir, "P1")
    assert sorted(p.name for p in paper.rglob("*")) == before  # inputs are never modified
    assert (run_dir / "papers" / "P1" / "material" / "fetched" / "zenodo_1234567" / "results.csv").is_file()
    assert any("Fetched 1 file(s) the paper cites" in n and "zenodo_1234567/results.csv" in n for n in d.assessment_notes)
    assert any(m.path.endswith("fetched/zenodo_1234567/results.csv") for m in d.paper_info.materials)


def test_usage_report_counts_the_tokens_of_a_client_the_caller_supplied(tmp_path):
    """The web server builds its own client; llm_usage.json must show that client's calls, not zero."""
    from sei.llm.client import LLMError
    from sei.llm.provider import TokenLedger
    from tests.pdfgen import references_pdf

    class Stub:
        def __init__(self):
            self.ledger = TokenLedger(10**6, 10**6)
            self.ledger.add("P1", "model-x", 700, 300, cost=0.01)

        def complete(self, request, schema):
            raise LLMError("stub provider")

    (tmp_path / "papers" / "P1").mkdir(parents=True)
    references_pdf(tmp_path / "papers" / "P1" / "paper.pdf")
    run_dir = runner.run_pipeline(tmp_path / "papers", tmp_path / "out", {**OPTS, "no_llm": False}, run_id="r", llm=Stub())
    usage = json.loads((run_dir / "llm_usage.json").read_text(encoding="utf-8"))
    assert usage["tokens_used"] == 1000 and usage["cost_usd"] == 0.01 and usage["by_paper"]["P1"]["tokens"] == 1000
