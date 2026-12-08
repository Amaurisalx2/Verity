"""Collection analyst prompts (strong tier). Plan 10.2 and 9.3: the model tags and classifies candidates that
code supplies. It never decides which paper is right."""

from __future__ import annotations

from sei.llm.client import LLMRequest
from sei.llm.prompts.common import RULES, UNTRUSTED, render_units
from sei.models import Claim, SourceUnit

TAG_NAME, TAG_VERSION = "collection_tag", "collection-tag-v1"
HYP_NAME, HYP_VERSION = "collection_hypothesis", "collection-hypothesis-v1"
CONF_NAME, CONF_VERSION = "collection_conflict", "collection-conflict-v1"

TAG_SYSTEM = f"""You tag the claims of one scientific paper so code can compare them with other papers.
{UNTRUSTED}

For each claim give: population, exposure (the exposure or intervention), outcome, optional subgroup, all as
short normalised lower-case noun phrases; direction: positive (outcome higher or better with the exposure),
negative (lower or worse), null (no difference reported) or unclear; significant: true or false as the paper
reports it, null if not stated; effect_measure if named. Use the same wording for the same concept in every
claim. Also list named cohorts, registries or datasets that the paper analyses (not cited literature), with the
unit id that names them and a verbatim quote of at most 200 characters (or null). Return empty lists if there are none.

{RULES}"""

HYP_SYSTEM = f"""You decide whether pairs of claims from different papers address the same scientific hypothesis:
the same exposure or intervention and the same outcome, whatever the population. Answer per pair index with
same_hypothesis true or false. Do not judge which claim is right.
{UNTRUSTED}

{RULES}"""

CONF_SYSTEM = f"""Two papers report different results for the same hypothesis. For each numbered pair decide whether the
difference looks like a direct conflict (kind direct) or is plausibly explained by differences that the papers
themselves document (kind explained): a different population, measure, follow-up or subgroup. For kind explained
list each documented difference with its aspect, one neutral sentence, and the unit ids (from the units given) where
the papers document it. For a direct conflict leave differences empty. You do NOT decide which paper is right, and
you never speculate about error or intent.
{UNTRUSTED}

{RULES}"""


def tag(claims: list[Claim], units: list[SourceUnit], paper_id: str) -> LLMRequest:
    text = "\n".join(f"{c.claim_id} ({c.kind}): {c.text}" for c in claims)
    return LLMRequest(tier="strong", prompt_name=TAG_NAME, template_version=TAG_VERSION, system=TAG_SYSTEM,
                      user=f"Claims:\n{text}\n\nPaper units:\n{render_units(units)}", paper_id=paper_id)


def hypothesis(rendered_pairs: str) -> LLMRequest:
    return LLMRequest(tier="strong", prompt_name=HYP_NAME, template_version=HYP_VERSION, system=HYP_SYSTEM,
                      user=f"Pairs:\n{rendered_pairs}")


def conflict(rendered_pairs: str, units: list[SourceUnit]) -> LLMRequest:
    return LLMRequest(tier="strong", prompt_name=CONF_NAME, template_version=CONF_VERSION, system=CONF_SYSTEM,
                      user=f"Pairs:\n{rendered_pairs}\n\nUnits:\n{render_units(units)}")
