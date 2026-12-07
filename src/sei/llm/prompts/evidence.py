"""Evidence mapper (strong tier). Plan 9.3 and S3."""

from __future__ import annotations

from sei.llm.client import LLMRequest
from sei.llm.prompts.common import RULES, UNTRUSTED, render_units
from sei.models import Claim, SourceUnit

NAME = "evidence"
VERSION = "evidence-v1"

SYSTEM = f"""You decide how candidate source units relate to one claim of a scientific paper.
{UNTRUSTED}

For each candidate unit that bears on the claim, return one edge:
- supported_by: the unit reports a result or fact that supports the claim as it is stated.
- contradicted_by: the unit states something directly incompatible with the claim as written (a different
  number, the opposite direction, "no significant difference" where the claim reports one). Absence of
  information is not a contradiction.
- qualified_by: the unit shows the claim holds only in part (a subgroup, the direction but not the size, a
  different outcome or time point).
Fields: `unit_id` (from the candidates), `quote` (verbatim, at most 200 characters, or null), `values` (numbers
the statement relies on, exactly as printed in the unit), `title` (at most 12 words) and `statement`: one neutral
sentence of the form "The paper reports ... (where), which supports / contradicts / qualifies the claim that ...".
Units that do not bear on the claim get no edge. `reasoning` is a short note for the log.

{RULES}"""


def build(claim: Claim, candidates: list[SourceUnit]) -> LLMRequest:
    assertions = "; ".join(
        f"{a.comparator} {a.value:g}{(' ' + a.unit) if a.unit else ''}"
        + (f" ({a.population})" if a.population else "") for a in claim.numeric_assertions) or "none"
    user = (f'Claim {claim.claim_id} ({claim.kind}): "{claim.text}"\nNumeric assertions: {assertions}\n\n'
            f"Candidate units:\n{render_units(candidates)}")
    return LLMRequest(tier="strong", prompt_name=NAME, template_version=VERSION, system=SYSTEM, user=user,
                      paper_id=claim.paper_id)
