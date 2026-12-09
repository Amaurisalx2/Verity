"""M6: skeptic pass, parser-agreement guard, methodology concerns (plan S5 steps 4 and 5, S4d)."""

import copy
from pathlib import Path

import pytest

from sei.config import load_config
from sei.ingest.index import build_index
from sei.ingest.intake import intake_paper
from sei.llm.client import BudgetExceeded, LLMError, MockLLMClient
from sei.models import Citation, Claim, Finding, Validation
from sei.verify.concerns import concern_findings
from sei.verify.guard import PageBudget, norm_cell, parser_guard
from sei.verify.skeptic import apply_outcome, needs_skeptic, run_skeptic

CFG = load_config()
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "papers" / "P01"
CELL = "P01/paper.pdf#p1/table1/r3c3"


@pytest.fixture(scope="module")
def index():
    return build_index(intake_paper(FIXTURE, CFG), CFG, isolated=False)


def finding(index, locator=CELL, severity="high", method="code_recompute", confidence="high", cls="verified_discrepancy",
            statement="The paper reports 76.1 for the treatment mean; the data give 79.1."):
    unit = index.get_unit(locator)
    return Finding(finding_id="F-001", paper_id="P01", class_=cls, section="reporting_gap_documented", claim_ids=[],
                   title="t", statement=statement, severity=severity,
                   citations=[Citation(locator=unit.locator, quote=None, role="contradicts")],
                   verification_method=method, check_ids=["K-D01"],
                   validation=Validation(citation_valid=True, entailment="skipped", skeptic="not_run"),
                   confidence=confidence, status="verified")


# --- skeptic ---------------------------------------------------------------------------------------------


def test_every_verified_finding_goes_to_a_skeptic_except_what_a_model_cannot_refute(index):
    assert needs_skeptic(finding(index, severity="high"), index)
    assert needs_skeptic(finding(index, severity="medium"), index)  # a code-found discrepancy may rest on a misread table
    assert needs_skeptic(finding(index, cls="confirmation", severity="info", method="llm_entailed"), index)
    assert not needs_skeptic(finding(index, cls="confirmation", severity="info", method="code_recompute"), index)
    assert not needs_skeptic(finding(index, cls="confirmation", severity="info", method="code_run"), index)
    assert not needs_skeptic(finding(index, cls="not_run", severity="info"), index)
    dropped = finding(index)
    dropped.status = "dropped"
    assert not needs_skeptic(dropped, index)


@pytest.mark.parametrize("outcome,severity,confidence,status", [
    ("upheld", "high", "high", "verified"),
    ("weakened", "medium", "medium", "verified"),   # one level lower, confidence one level lower
    ("overturned", "high", "high", "dropped"),
])
def test_outcomes_for_a_code_derived_finding(index, outcome, severity, confidence, status):
    f = finding(index)
    apply_outcome(f, outcome, index, CFG)
    assert (f.severity, f.confidence, f.status, f.validation.skeptic) == (severity, confidence, status, outcome)
    assert f.dropped_reason == ("skeptic_overturned" if status == "dropped" else None)
    if outcome == "weakened":
        assert "less certain" in f.statement


def test_model_judged_findings_get_their_confidence_rederived_from_the_skeptic_outcome(index):
    up, weak = finding(index, method="llm_entailed", confidence="low"), finding(index, method="llm_entailed", confidence="low")
    apply_outcome(up, "upheld", index, CFG)
    apply_outcome(weak, "weakened", index, CFG)
    assert up.confidence == "medium"      # plan 8.2: llm_entailed is medium once the skeptic upheld it
    assert weak.confidence == "low" and weak.severity == "medium"


def test_run_skeptic_challenges_every_finding_and_applies_each_outcome(index):
    llm = MockLLMClient()
    llm.on("skeptic", lambda req: {"outcome": "weakened" if "treatment mean" in req.user else "upheld", "reason": "r"})
    a, b = finding(index), finding(index, severity="medium", statement="Other statement.")
    skipped = finding(index, cls="not_run", severity="info", statement="Not run.")
    notes: list[str] = []
    run_skeptic([a, b, skipped], index, FIXTURE, llm, CFG, PageBudget(5), None, notes)
    assert a.validation.skeptic == "weakened" and b.validation.skeptic == "upheld" and skipped.validation.skeptic == "not_run"
    assert len(llm.calls) == 2


def test_a_skeptic_can_search_read_and_consult_checks_before_it_answers(index):
    """The skeptic is an agent: it takes tool steps, sees what they return, and then finishes."""
    llm = MockLLMClient()
    steps = iter([
        {"thought": "look it up", "action": "search", "query": "treatment mean", "outcome": None, "reason": ""},
        {"thought": "read it", "action": "read", "unit_id": CELL, "outcome": None, "reason": ""},
        {"thought": "done", "action": "finish", "outcome": "overturned", "reason": "the cell is a different group"}])
    seen_users = []

    def respond(req):
        seen_users.append(req.user)
        return next(steps)

    llm.on("skeptic", respond)
    f = finding(index)
    run_skeptic([f], index, FIXTURE, llm, CFG, PageBudget(5), None, [])
    assert f.status == "dropped" and f.validation.skeptic == "overturned" and len(seen_users) == 3
    assert "Result:" in seen_users[1] and CELL in seen_users[1] and "[Step 2]" in seen_users[2]


def test_skeptic_sees_the_cited_units_and_the_page_image(index, tmp_path):
    llm = MockLLMClient()
    llm.on("skeptic", lambda req: {"outcome": "upheld", "reason": "r"})
    run_skeptic([finding(index)], index, FIXTURE, llm, CFG, PageBudget(5), tmp_path, [])
    (req,) = llm.requests
    assert CELL in req.user and len(req.images) == 1 and Path(req.images[0].path).is_file()


def test_skeptic_without_a_model_says_so_and_a_failing_model_leaves_findings_unreviewed(index):
    notes: list[str] = []
    f = finding(index)
    run_skeptic([f], index, FIXTURE, None, CFG, PageBudget(5), None, notes)
    assert f.validation.skeptic == "not_run" and "did not run" in notes[0]
    llm = MockLLMClient()
    llm.on("skeptic", lambda req: (_ for _ in ()).throw(LLMError("down")))
    notes = []
    run_skeptic([f], index, FIXTURE, llm, CFG, PageBudget(5), None, notes)
    assert f.status == "verified" and "could not review 1" in notes[0]
    llm.on("skeptic", lambda req: (_ for _ in ()).throw(BudgetExceeded("budget")))
    notes = []
    run_skeptic([f, finding(index)], index, FIXTURE, llm, CFG, PageBudget(5), None, notes)
    assert "stopped" in notes[0]


def test_page_budget_limits_images():
    b = PageBudget(2)
    assert [b.take(), b.take(), b.take()] == [True, True, False]


# --- parser-agreement guard ----------------------------------------------------------------------------------


def disagreeing(index):
    idx = copy.deepcopy(index)
    u = idx.get_unit(CELL)
    u.structured.update({"alt_value": "78.1 (10.1)", "extractors_agree": False})
    return idx


def test_agreeing_extractors_leave_the_discrepancy_alone(index):
    f = finding(index)
    parser_guard([f], index, FIXTURE, None, PageBudget(5), None, [])
    assert f.class_ == "verified_discrepancy"


def test_disagreement_without_a_model_demotes_to_a_question(index):
    idx, notes = disagreeing(index), []
    f = finding(idx)
    parser_guard([f], idx, FIXTURE, None, PageBudget(5), None, notes)
    assert (f.class_, f.section, f.severity, f.verification_method, f.confidence) == (
        "missing_information", "author_question", "low", "none", "low")
    assert "not read the same way" in f.statement and "no model was available" in f.statement and notes


def test_vision_reading_that_confirms_the_value_keeps_the_discrepancy(index, tmp_path):
    idx = disagreeing(index)
    llm = MockLLMClient()
    llm.on("vision_cell", lambda req: {"legible": True, "value": "76.1 (10.1)"})
    f = finding(idx)
    parser_guard([f], idx, FIXTURE, llm, PageBudget(5), tmp_path, [])
    assert f.class_ == "verified_discrepancy"
    (req,) = llm.requests
    assert "Treatment" in req.user and Path(req.images[0].path).is_file()


@pytest.mark.parametrize("answer", [{"legible": True, "value": "78.1 (10.1)"}, {"legible": False, "value": None}])
def test_vision_reading_that_does_not_confirm_demotes(index, tmp_path, answer):
    idx = disagreeing(index)
    llm = MockLLMClient()
    llm.on("vision_cell", lambda req: answer)
    f = finding(idx)
    parser_guard([f], idx, FIXTURE, llm, PageBudget(5), tmp_path, [])
    assert f.class_ == "missing_information" and "did not confirm" in f.statement


def test_exhausted_page_budget_demotes_rather_than_asserting(index, tmp_path):
    idx = disagreeing(index)
    llm = MockLLMClient()
    llm.on("vision_cell", lambda req: {"legible": True, "value": "76.1 (10.1)"})
    f = finding(idx)
    parser_guard([f], idx, FIXTURE, llm, PageBudget(0), tmp_path, [])
    assert f.class_ == "missing_information" and not llm.calls


def test_cell_text_normalisation():
    assert norm_cell(" 76.1 (10.1) ") == norm_cell("76.1(10.1)") and norm_cell("\u22122.5") == "-2.5"


# --- methodology concerns ---------------------------------------------------------------------------------------


PARAGRAPH = "P01/paper.pdf#p1/s2.1/para1"


def concern(**kw):
    base = dict(item="causal_wording", statement="The paper does not state how participants were assigned to groups.",
                unit_ids=[PARAGRAPH], quote="All participants completed follow-up", severity="medium", claim_ids=["C01"],
                question="How were participants assigned?")
    return {**base, "unit_ids": base["unit_ids"], **kw}


def claims():
    unit_loc = None
    return [Claim(claim_id="C01", paper_id="P01", text="x", kind="primary", quantitative=False,
                  locators=[unit_loc] if unit_loc else [])]


def audit(index, items, verdict="entailed", llm=None):
    from sei.llm.schemas import MethodConcern
    llm = llm or MockLLMClient()
    llm.on("entailment", lambda req: {"verdict": verdict, "reason": "r"})
    shown = [index.get_unit(PARAGRAPH)]
    return concern_findings([MethodConcern(**c) for c in items], shown, claims(), index, FIXTURE, llm, CFG, "P01")


def test_a_supported_concern_becomes_a_methodological_concern_below_high_severity(index):
    (f,), notes = audit(index, [concern()])
    assert (f.class_, f.status, f.severity, f.verification_method, f.check_ids) == (
        "methodological_concern", "verified", "medium", "llm_entailed", [])
    assert f.confidence == "medium" and f.claim_ids == ["C01"] and f.title.startswith("Potential limitation")
    assert f.citations[0].quote == "All participants completed follow-up"


def test_partial_entailment_lowers_severity_and_not_entailed_drops(index):
    (f,), _ = audit(index, [concern()], verdict="partial")
    assert f.severity == "low" and "only part" in f.statement
    (f,), _ = audit(index, [concern()], verdict="not_entailed")
    assert f.status == "dropped" and f.dropped_reason == "not_entailed"


@pytest.mark.parametrize("kw,reason", [
    (dict(unit_ids=["P01/paper.pdf#p1/s4/para1"]), "citation_invalid: unit_not_shown"),
    (dict(unit_ids=[]), "citation_invalid: unit_not_shown"),
    (dict(quote="This sentence is not in the paragraph at all"), "citation_invalid: quote_not_found"),
    (dict(statement="The authors deliberately manipulated the sample."), "wording_not_neutral"),
    (dict(question="Did you fabricate the follow-up?"), "wording_not_neutral"),
])
def test_unverifiable_or_non_neutral_concerns_are_dropped(index, kw, reason):
    (f,), _ = audit(index, [concern(**kw)])
    assert f.status == "dropped" and f.dropped_reason == reason


def test_unknown_claim_ids_are_removed_and_model_failure_leaves_concerns_unverified(index):
    (f,), _ = audit(index, [concern(claim_ids=["C01", "C99"])])
    assert f.claim_ids == ["C01"]
    llm = MockLLMClient()
    llm.on("entailment", lambda req: (_ for _ in ()).throw(BudgetExceeded("budget")))
    from sei.llm.schemas import MethodConcern
    out, notes = concern_findings([MethodConcern(**concern()), MethodConcern(**concern())], [index.get_unit(PARAGRAPH)],
                                  claims(), index, FIXTURE, llm, CFG, "P01")
    assert [x.status for x in out] == ["unverified", "unverified"] and "could not be verified" in notes[0]


def test_a_skeptic_that_would_overturn_a_recomputed_confirmation_is_never_asked(index):
    """Arithmetic and code runs are facts: no model call is made for them, and the finding keeps its status and confidence."""
    llm = MockLLMClient()
    llm.on("skeptic", lambda req: {"outcome": "overturned", "reason": "it does not look right"})
    recomputed = finding(index, cls="confirmation", severity="info", method="code_recompute", confidence="high")
    reproduced = finding(index, cls="confirmation", severity="info", method="code_run", confidence="high")
    run_skeptic([recomputed, reproduced], index, FIXTURE, llm, CFG, PageBudget(5), None, [])
    assert llm.calls == []
    for f in (recomputed, reproduced):
        assert (f.status, f.confidence, f.severity, f.validation.skeptic) == ("verified", "high", "info", "not_run")
