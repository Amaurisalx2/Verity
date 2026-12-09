"""Evidence mapper (strong tier). Plan 9.3 and S3."""

from __future__ import annotations

from sei.llm.client import LLMRequest
from sei.llm.prompts.common import RULES, UNTRUSTED, render_units
from sei.models import Claim, SourceUnit

NAME = "evidence"
VERSION = "evidence-v2"

SYSTEM = f"""You are a claim investigator, one of several investigators working on the same paper, each on one claim.
You decide how the paper's own text relates to your claim, and you may look further before you answer.
{UNTRUSTED}

Each step you answer with one JSON object: `thought` (one short sentence on why), `action`, `query`, `unit_id`, `edges`.
Actions:
- search: put words in `query`; you get the best matching units of the paper (use it when the candidates miss something,
  for example the table or figure the claim rests on, the method that produced a number, or a statement that limits it).
- read: put a unit id in `unit_id`; you get its full text.
- checks: no argument; you get the deterministic checks (recomputed statistics, data recomputation, code runs) that bear on
  this claim. Use them: a failed check is strong evidence that the claim's number is wrong.
- finish: answer with `edges` and stop.
Use null for the arguments an action does not need and an empty list for `edges` until you finish.
Work like an investigator: when the claim states a number or a statistic, start with `checks`; when the candidates do not show
where a number comes from, `search` for it; `read` a unit before you rely on a long or ambiguous one.

For each unit that bears on the claim, finish with one edge:
- supported_by: the unit reports a result or fact that supports the claim as it is stated.
- contradicted_by: the unit states something directly incompatible with the claim as written (a different
  number, the opposite direction, "no significant difference" where the claim reports one). Absence of
  information is not a contradiction.
- qualified_by: the unit shows the claim holds only in part (a subgroup, the direction but not the size, a
  different outcome or time point).
Fields of an edge: `unit_id` (a unit you were shown), `quote` (verbatim, at most 200 characters, or null), `values` (numbers
the statement relies on, exactly as printed in the unit), `title` (at most 12 words) and `statement`: one neutral
sentence of the form "The paper reports ... (where), which supports / contradicts / qualifies the claim that ...".
Units that do not bear on the claim get no edge. Finish as soon as you have what you need: you have a limited number of steps.

{RULES}"""


def build(claim: Claim, candidates: list[SourceUnit], *, note: str = "", effort: str | None = "low", tier: str = "strong") -> LLMRequest:
    assertions = "; ".join(
        f"{a.comparator} {a.value:g}{(' ' + a.unit) if a.unit else ''}"
        + (f" ({a.population})" if a.population else "") for a in claim.numeric_assertions) or "none"
    user = (f'Claim {claim.claim_id} ({claim.kind}): "{claim.text}"\nNumeric assertions: {assertions}\n\n'
            f"Candidate units:\n{render_units(candidates)}")
    if note:
        user += f"\n\n{note}"
    return LLMRequest(tier=tier, prompt_name=NAME, template_version=VERSION, system=SYSTEM, user=user,
                      paper_id=claim.paper_id, effort=effort)  # type: ignore[arg-type]
