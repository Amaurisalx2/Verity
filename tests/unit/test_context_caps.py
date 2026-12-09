from sei.agents.context import cap_units
from sei.models import SourceUnit, parse_locator


def _unit(text: str) -> SourceUnit:
    loc = parse_locator("P01/paper.pdf#p1/s1/para1")
    return SourceUnit(unit_id=loc.canonical, locator=loc, kind="paragraph", text=text,
                      content_hash="h", extraction_confidence=1.0)


def test_cap_units_bounds_one_huge_unit_without_mutating_the_index_unit():
    unit = _unit("x" * 10_000)
    capped = cap_units([unit], max_unit_chars=1_000, max_total_chars=5_000)
    assert len(capped[0].text) <= 1_000 + len("\n[truncated]")
    assert capped[0].text.endswith("[truncated]")
    assert unit.text == "x" * 10_000  # the object in the source index is untouched
    assert capped[0].unit_id == unit.unit_id


def test_cap_units_bounds_the_total_context():
    units = [_unit("y" * 20_000) for _ in range(3)]
    capped = cap_units(units, max_unit_chars=10_000, max_total_chars=15_000)
    assert sum(len(u.text) for u in capped) <= 15_000
    assert len(capped) >= 1


def test_cap_units_keeps_units_that_fit():
    unit = _unit("short paragraph")
    capped = cap_units([unit], max_unit_chars=100, max_total_chars=100)
    assert capped[0] is unit
