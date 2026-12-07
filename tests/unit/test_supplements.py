import textwrap

from sei.ingest.supplements import index_code_file, profile_data_file
from sei.models import parse_locator

PY = textwrap.dedent('''\
    """Module docstring."""
    import pandas as pd

    ALPHA = 0.05  # significance level


    # Load and filter.
    # Keep adults only.
    @decorator
    def load(path):
        df = pd.read_csv(path)
        return df[df["age"] >= 18]


    class Model:
        def fit(self):
            return 1


    print("done", ALPHA)
''')


def _units(text, rel="code/a.py"):
    return index_code_file("P01", rel, text)


def test_python_units_have_true_one_indexed_line_ranges_that_reproduce_the_text():
    units, warnings = _units(PY)
    lines = PY.split("\n")
    assert warnings == []
    for u in units:
        s, e = u.locator.line_start, u.locator.line_end
        assert 1 <= s <= e <= len(PY.rstrip("\n").split("\n"))
        assert u.text == "\n".join(lines[s - 1:e])
        assert u.unit_id == u.locator.canonical and parse_locator(u.unit_id) == u.locator
        assert u.kind == "code_block" and u.extraction_confidence == 1.0


def test_function_unit_includes_decorator_and_preceding_comment_block():
    units, _ = _units(PY)
    fn = next(u for u in units if u.structured["name"] == "load")
    assert fn.text.startswith("# Load and filter.\n# Keep adults only.\n@decorator\ndef load")
    assert fn.structured["type"] == "function"


def test_module_level_statements_are_grouped_and_class_is_one_unit():
    units, _ = _units(PY)
    kinds = [(u.structured["type"], u.structured["name"]) for u in units]
    assert kinds == [("module", None), ("function", "load"), ("class", "Model"), ("module", None)]
    assert "ALPHA = 0.05" in units[0].text
    assert any(n.value == 0.05 for n in units[0].numbers)


def test_syntax_error_falls_back_to_blank_line_blocks_with_a_warning():
    units, warnings = _units("def broken(:\n    pass\n\nx = 1\n")
    assert [u.text for u in units] == ["def broken(:\n    pass", "x = 1"]
    assert warnings and warnings[0].code == "code_parse_fallback"


def test_r_functions_are_split_by_brace_matching():
    r = 'a <- 1\n\nf <- function(x) {\n  if (x) {\n    "}"\n  }\n  x\n}\n\nb <- f(2)\n'
    units, _ = _units(r, "code/a.R")
    types = [(u.structured["type"], u.structured["name"]) for u in units]
    assert ("function", "f") in types
    fn = next(u for u in units if u.structured["name"] == "f")
    assert fn.text.endswith("  x\n}") and fn.locator.line_start == 3 and fn.locator.line_end == 8


def test_other_languages_split_on_blank_lines():
    units, _ = _units("x = 1\ny = 2\n\nz = 3\n", "code/run.sh")
    assert [u.text for u in units] == ["x = 1\ny = 2", "z = 3"]
    assert [(u.locator.line_start, u.locator.line_end) for u in units] == [(1, 2), (4, 4)]


def test_notebooks_are_reported_not_indexed_silently():
    units, warnings = _units("{}", "code/a.ipynb")
    assert units == [] and warnings[0].code == "notebook_not_indexed"


def test_empty_code_file_has_no_units():
    assert _units("") == ([], [])


def test_data_profile_counts_missing_and_duplicate_rows(tmp_path):
    (tmp_path / "d.csv").write_text("a,b\n1,x\n1,x\n2,\n", encoding="utf-8")
    p = profile_data_file(tmp_path, "d.csv", "deadbeef")
    assert (p.rows, p.duplicate_rows, p.error) == (3, 1, None)
    assert {c.name: c.missing for c in p.columns} == {"a": 0, "b": 1}
    assert p.sha256 == "deadbeef"


def test_data_profile_records_error_instead_of_raising(tmp_path):
    (tmp_path / "bad.xlsx").write_bytes(b"not a zip")
    p = profile_data_file(tmp_path, "bad.xlsx", "00")
    assert p.error and p.rows is None


def test_tsv_and_json_are_profiled(tmp_path):
    (tmp_path / "t.tsv").write_text("a\tb\n1\t2\n", encoding="utf-8")
    (tmp_path / "j.json").write_text('[{"a": 1}, {"a": 2}]', encoding="utf-8")
    assert profile_data_file(tmp_path, "t.tsv", "0").rows == 1
    assert profile_data_file(tmp_path, "j.json", "0").rows == 2
