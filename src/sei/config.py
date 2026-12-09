"""Typed loader for config/default.yaml. Every threshold lives in the YAML, not in code."""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ModelSpec(_Section):
    name: str  # model identifier sent to the API
    base_url: str  # OpenAI-compatible chat completions endpoint root
    api_key_env: str  # environment variable holding the key (never stored in config)
    structured: Literal["json_schema", "json_object"]  # how structured output is requested
    thinking: Literal["disabled", "always"]  # "disabled": send thinking off; "always": provider cannot disable it
    reasoning_effort: Literal["low", "high", "max"] | None  # sent only when set
    send_temperature: bool  # False for models that fix their own temperature in thinking mode
    supports_images: bool
    # "native": `thinking` and `reasoning_effort` are sent as top-level fields (DeepSeek and Moonshot APIs).
    # "openrouter": they are sent as OpenRouter's `reasoning` object instead.
    reasoning_style: Literal["native", "openrouter"] = "native"
    extra_body: dict[str, Any] = {}  # merged into every request (for example OpenRouter provider routing and usage accounting)
    extra_headers: dict[str, str] = {}


class ModelsConfig(_Section):
    cheap: ModelSpec
    strong: ModelSpec
    prose_temperature: float
    max_output_tokens: int
    request_timeout_seconds: float
    max_retries: int
    retry_backoff_seconds: float


class BudgetsConfig(_Section):
    tokens_per_paper: int
    tokens_per_run: int
    max_concurrent_llm_calls: int
    max_pdf_pages: int
    max_vision_pages_per_paper: int
    paper_wall_seconds: int


class NumericConfig(_Section):
    rounding_epsilon: float
    fallback_relative_tolerance: float


class ValidatorConfig(_Section):
    fuzzy_min_similarity: float
    max_quote_chars: int


class DossierConfig(_Section):
    summary_max_words: int
    max_author_questions: int
    claim_rationale_max_words: int
    finding_title_max_words: int
    collection_summary_max_words: int


class IngestConfig(_Section):
    min_chars_per_page: int
    extraction_confidence_threshold: float
    max_file_bytes: int
    max_files_per_paper: int
    max_archive_bytes: int
    max_archive_compression_ratio: int
    pdf_timeout_seconds: int
    pdf_memory_mb: int


class FetchConfig(_Section):
    max_total_bytes: int  # all downloads for one paper together
    max_file_bytes: int
    max_files_per_record: int


class AgentsConfig(_Section):
    investigator_steps: int  # tool-use steps one claim investigator may take before it must answer
    skeptic_steps: int  # the same for the skeptic that challenges one finding
    workers: int  # agents of one kind working in parallel on one paper


class ChecksConfig(_Section):
    mapping_confidence_threshold: float
    default_alpha: float  # significance level assumed when the paper states none (plan 7.2 K-S01)


class ConfidenceConfig(_Section):
    coverage_high: float
    coverage_low: float
    min_concerns_for_major_revision: int


class CollectionConfig(_Section):
    column_jaccard_min: float  # plan 10.1: overlapping data needs this share of column names in common
    row_overlap_min: float  # plan 10.1: and this share of rows (by hash on the shared columns)
    min_shared_columns: int  # assumption: fewer shared columns make a row match meaningless
    min_overlap_rows: int  # assumption: fewer matching rows is not evidence of overlap
    max_rows: int  # data files are sampled to this many rows for the overlap test
    hypothesis_min_jaccard: float  # assumption: word overlap of exposure and outcome tags to pair two claims
    max_hypothesis_pairs: int
    small_sample_n: int  # plan 10.4: a paper with a smaller total N is listed as a small-sample gap


class SandboxConfig(_Section):
    network: str
    wall_seconds_per_script: int
    wall_seconds_per_paper: int
    memory: str
    cpus: int
    pids_limit: int
    max_output_bytes: int
    max_input_bytes: int  # a supplied data file above this is not run (resource guard, plan 7.4)
    image: str


class CacheConfig(_Section):
    llm_dir: str


class Config(_Section):
    models: ModelsConfig
    budgets: BudgetsConfig
    numeric: NumericConfig
    validator: ValidatorConfig
    dossier: DossierConfig
    ingest: IngestConfig
    fetch: FetchConfig
    agents: AgentsConfig
    checks: ChecksConfig
    confidence: ConfidenceConfig
    sandbox: SandboxConfig
    collection: CollectionConfig
    cache: CacheConfig


def default_config_path() -> Path:
    """config/default.yaml at the repository root (two levels above src/sei)."""
    return Path(__file__).resolve().parents[2] / "config" / "default.yaml"


def load_config(path: str | Path | None = None) -> Config:
    p = Path(path) if path else default_config_path()
    with p.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    cfg = Config.model_validate(data)
    # Environment overrides let another OpenAI-compatible provider be connected without editing the file.
    env = os.environ
    for tier, var in (("cheap", "SEI_MODEL_CHEAP"), ("strong", "SEI_MODEL_STRONG")):
        spec = getattr(cfg.models, tier)
        if env.get(var):
            spec.name = env[var]
        if env.get("SEI_LLM_BASE_URL"):
            spec.base_url = env["SEI_LLM_BASE_URL"]
        if env.get("SEI_LLM_KEY_ENV"):
            spec.api_key_env = env["SEI_LLM_KEY_ENV"]
    return cfg
