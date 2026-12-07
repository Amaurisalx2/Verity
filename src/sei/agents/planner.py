"""S4b recompute planner (plan 7.3 step 2): the strong model maps reported results to the data files as a
declarative plan. Code interprets it (checks/data_recompute.py); the model never sees a computed number."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from sei.agents.context import section_categories
from sei.checks.data_recompute import load_dataframe
from sei.llm.client import LLMClient
from sei.llm.prompts import recompute as prompt
from sei.llm.schemas import PlanTarget, RecomputePlan
from sei.models import SourceIndex, SourceUnit

MAX_TARGETS = 40
MAX_PROMPT_CHARS = 30_000
_MAX_LEVELS = 12


def data_profile_text(index: SourceIndex, paper_root: Path) -> str | None:
    """Column names, types and the levels of small categorical columns; None when no file is usable."""
    blocks = []
    for prof in index.data_profiles:
        if prof.error is not None or not prof.columns:
            continue
        lines = [f"file: {prof.path} ({prof.rows} rows)"]
        try:
            df = load_dataframe(paper_root / prof.path)
        except Exception:  # noqa: BLE001
            df = None
        for c in prof.columns:
            extra = ""
            if df is not None and c.name in df.columns and not pd.api.types.is_numeric_dtype(df[c.name]):
                levels = [str(v) for v in pd.unique(df[c.name].dropna())]
                if len(levels) <= _MAX_LEVELS:
                    extra = " values: " + ", ".join(levels)
            lines.append(f"  column {c.name} ({c.dtype}, {c.missing} missing){extra}")
        blocks.append("\n".join(lines))
    return "\n".join(blocks) or None


def planner_units(index: SourceIndex) -> list[SourceUnit]:
    """Tables, plus results paragraphs that report statistics."""
    cats = section_categories(index)
    out, size = [], 0
    for u in index.units:
        keep = u.kind == "table" or (u.kind == "paragraph" and cats.get(u.locator.section or "") == "results"
                                     and any(n.label for n in u.numbers))
        if keep and size + len(u.text) <= MAX_PROMPT_CHARS:
            out.append(u)
            size += len(u.text)
    return out


def plan_recompute(index: SourceIndex, paper_root: Path, llm: LLMClient, paper_id: str
                   ) -> tuple[list[PlanTarget], list[str]]:
    """Targets that name existing units and data files, plus the reasons others were dropped.
    Raises LLMError subclasses."""
    profile = data_profile_text(index, paper_root)
    units = planner_units(index)
    if profile is None or not units:
        return [], []
    plan = llm.complete(prompt.build(units, profile, paper_id), RecomputePlan)
    files = {p.path for p in index.data_profiles if p.error is None}
    kept: list[PlanTarget] = []
    dropped: list[str] = []
    for t in plan.targets[:MAX_TARGETS]:
        if index.get_unit(t.target_unit_id) is None:
            dropped.append(f"target cites {t.target_unit_id!r}, which is not a unit of this paper")
        elif t.file not in files:
            dropped.append(f"target names data file {t.file!r}, which was not supplied")
        else:
            kept.append(t)
    return kept, dropped
