"""LLM client interface and the offline mock (plan 9.1, 4.3).

All LLM calls go through an object with `complete(request, schema)`. The provider-backed
implementation (retries, disk cache, token accounting, budgets) arrives with M2; until a
provider is configured, only `MockLLMClient` exists, and it never invents output.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal, Protocol, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)

Tier = Literal["cheap", "strong"]


class LLMError(Exception):
    """Base class for failures the pipeline converts into `Cannot be assessed`."""


class BudgetExceeded(LLMError):
    """A per-paper or per-run token budget was exhausted (plan 9.1)."""


class LLMResponseError(LLMError):
    """The model output did not validate against the requested schema."""


class MockResponseMissing(LLMError):
    """The mock has no recording for this request."""


class LLMRequest(BaseModel):
    tier: Tier
    prompt_name: str
    template_version: str
    system: str
    user: str  # fully rendered input, units wrapped as <unit id="...">...</unit>
    images: list[str] = []  # SHA-256 of each image sent, so changed images change the key
    temperature: float = 0.0


def cache_key(model: str, request: LLMRequest) -> str:
    """Hash of (model, prompt template version, rendered inputs); plan 9.1 'Caching'."""
    payload = json.dumps(
        [model, request.prompt_name, request.template_version, request.system, request.user,
         request.images, request.temperature],
        ensure_ascii=False, separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class LLMClient(Protocol):
    def complete(self, request: LLMRequest, schema: type[T]) -> T: ...


class MockCall(BaseModel):
    prompt_name: str
    key: str


class MockLLMClient:
    """Replays recorded responses keyed by `cache_key`. The mock's 'model' is the request tier."""

    def __init__(self, recordings: dict[str, dict] | None = None):
        self._recordings: dict[str, dict] = dict(recordings or {})
        self.calls: list[MockCall] = []

    def register(self, request: LLMRequest, response: dict) -> None:
        self._recordings[cache_key(request.tier, request)] = response

    def complete(self, request: LLMRequest, schema: type[T]) -> T:
        key = cache_key(request.tier, request)
        self.calls.append(MockCall(prompt_name=request.prompt_name, key=key))
        if key not in self._recordings:
            raise MockResponseMissing(
                f"no recorded response for prompt {request.prompt_name!r} "
                f"(template {request.template_version}, tier {request.tier}, key {key[:12]})"
            )
        try:
            return schema.model_validate(self._recordings[key])
        except ValidationError as exc:
            raise LLMResponseError(f"recorded response violates {schema.__name__}: {exc}") from exc

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self._recordings, indent=2, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> "MockLLMClient":
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))
