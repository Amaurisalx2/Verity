import pytest

from sei.models import Locator, parse_locator

CASES = [
    ("text", dict(page=4, section="s3.2", para=2), "P07/paper.pdf#p4/s3.2/para2"),
    ("table", dict(page=6, table_id="2"), "P07/paper.pdf#p6/table2"),
    ("table_cell", dict(page=6, table_id="2", row=3, col=2), "P07/paper.pdf#p6/table2/r3c2"),
    ("figure", dict(page=7, figure_id="3"), "P07/paper.pdf#p7/fig3"),
    ("code", dict(line_start=45, line_end=60), "P07/code/analysis.py#L45-60"),
    ("data_cell", dict(data_row=12, data_col="mean_score"), "P07/data/results.csv#r12/mean_score"),
    ("supp_text", dict(page=2, para=1), "P07/supp/S1.pdf#p2/para1"),
]


def _file_for(kind: str) -> str:
    return {
        "code": "code/analysis.py",
        "data_cell": "data/results.csv",
        "supp_text": "supp/S1.pdf",
    }.get(kind, "paper.pdf")


@pytest.mark.parametrize("kind,fields,expected", CASES)
def test_canonical_generated_and_parsed_back(kind, fields, expected):
    loc = Locator(paper_id="P07", kind=kind, file=_file_for(kind), **fields)
    assert loc.canonical == expected
    parsed = parse_locator(expected)
    assert parsed.kind == kind
    assert parsed == loc


@pytest.mark.parametrize("kind,fields,expected", CASES)
def test_json_round_trip_preserves_locator(kind, fields, expected):
    loc = Locator(paper_id="P07", kind=kind, file=_file_for(kind), **fields)
    assert Locator.model_validate_json(loc.model_dump_json()) == loc


def test_hand_written_canonical_that_disagrees_with_fields_is_rejected():
    with pytest.raises(ValueError, match="does not match fields"):
        Locator(paper_id="P07", kind="table", file="paper.pdf", page=6, table_id="2",
                canonical="P07/paper.pdf#p6/table9")


@pytest.mark.parametrize("bad", [
    "P07/paper.pdf",                      # no fragment
    "P07/paper.pdf#p4",                   # fragment not a known kind
    "P07#p4/s1/para1",                    # no file
    "P07/paper.pdf#p4/s1/para1#extra",    # two hashes
    "P07/code/a.py#L60-45",               # reversed range
    "P07/code/a.py#L0-3",                 # not 1-indexed
    "P07/../x/paper.pdf#p1/s1/para1",     # traversal
])
def test_malformed_locators_are_rejected(bad):
    with pytest.raises(ValueError):
        parse_locator(bad)


def test_text_locator_requires_section_and_paragraph():
    with pytest.raises(ValueError, match="needs page, section, para"):
        Locator(paper_id="P07", kind="text", file="paper.pdf", page=1)


def test_paper_id_cannot_contain_path_separator():
    with pytest.raises(ValueError, match="invalid paper_id"):
        Locator(paper_id="P/07", kind="figure", file="paper.pdf", page=1, figure_id="1")


def test_column_names_with_slashes_survive_round_trip():
    loc = Locator(paper_id="P01", kind="data_cell", file="data/r.csv", data_row=3, data_col="a/b score")
    assert parse_locator(loc.canonical) == loc
