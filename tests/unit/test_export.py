import zipfile

import pytest

from sei.dossier.export import build_document, write_exports
from sei.models import Dossier


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    from eval.inject import build_fixture_set
    from sei.pipeline import runner
    from tests.integration.test_m2_acceptance import scripted
    from sei.config import load_config
    from sei.ingest.index import build_index
    from sei.ingest.intake import intake_paper

    tmp = tmp_path_factory.mktemp("exp")
    root = tmp / "fx"
    build_fixture_set(root, seeds=(7,), include_llm_only=True)
    cfg = load_config()
    index = build_index(intake_paper(root / "papers" / "I02-1", cfg), cfg, isolated=False)
    llm = scripted(index)
    llm.on("skeptic", lambda req: {"outcome": "upheld", "reason": "r"})
    llm.on("methodology", lambda req: {"concerns": []})
    llm.on("recompute_plan", lambda req: {"targets": []})
    llm.on("code_review", lambda req: {"comparisons": []})
    out = runner.run_pipeline(root / "papers", tmp / "out", {"isolated_ingest": False, "no_code": True, "papers": ["I02-1"]}, run_id="r", llm=llm)
    return out


def test_the_run_writes_a_word_and_a_pdf_dossier_and_collection_summary(run):
    p = run / "papers" / "I02-1"
    assert (p / "dossier.pdf").read_bytes()[:5] == b"%PDF-" and zipfile.is_zipfile(p / "dossier.docx")
    assert (run / "collection" / "summary.pdf").is_file() and (run / "collection" / "summary.docx").is_file()


def test_the_pdf_and_word_files_carry_the_rubric_sections_the_verdicts_and_the_recommendation(run):
    import fitz
    from docx import Document

    p = run / "papers" / "I02-1"
    d = Dossier.model_validate_json((p / "dossier.json").read_text(encoding="utf-8"))
    pdf = "\n".join(page.get_text() for page in fitz.open(p / "dossier.pdf"))
    doc = Document(str(p / "dossier.docx"))
    word = "\n".join(x.text for x in doc.paragraphs) + "\n" + "\n".join(c.text for t in doc.tables for r in t.rows for c in r.cells)
    for text in (pdf, word):
        for section in ("Summary", "Main claims", "Evidence check", "Data and code check", "Reporting gaps",
                        "Questions for the authors", "Recommendation"):
            assert section in text
        assert d.recommendation.label in text
        assert all(v.verdict in text for v in d.claim_verdicts)
        assert d.claims[0].claim_id in text and d.summary.split()[0] in text


def test_every_finding_cited_in_the_dossier_appears_in_the_document(run):
    from sei.models import Finding
    import json

    p = run / "papers" / "I02-1"
    d = Dossier.model_validate_json((p / "dossier.json").read_text(encoding="utf-8"))
    findings = [Finding.model_validate(f) for f in json.loads((p / "findings.json").read_text(encoding="utf-8"))]
    shown = [f for f in findings if f.status == "verified"]
    blocks = build_document(d, shown)
    text = repr(blocks)
    cited = {i for v in d.claim_verdicts for i in v.finding_ids} | set(d.reporting_gaps_documented) | set(d.reporting_gaps_missing)
    assert cited and all(i in text for i in cited)


def test_text_outside_the_pdf_font_does_not_break_the_pdf(tmp_path, run):
    import json
    from sei.models import Finding

    p = run / "papers" / "I02-1"
    d = Dossier.model_validate_json((p / "dossier.json").read_text(encoding="utf-8"))
    d.summary = "Cohen's \u03b1 \u2265 0.05 \u2192 \u4e2d\u6587 and <b>markup</b> & more."
    findings = [Finding.model_validate(f) for f in json.loads((p / "findings.json").read_text(encoding="utf-8"))]
    write_exports(d, [f for f in findings if f.status == "verified"], tmp_path)
    assert (tmp_path / "dossier.pdf").stat().st_size > 1000
