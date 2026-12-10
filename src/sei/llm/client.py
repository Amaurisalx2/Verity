"""LLM client interface, request/response types and the offline mock (plan 9.1, 4.3).

All LLM calls go through an object with `complete(request, schema)`. `MockLLMClient` replays recorded
responses and never invents output; the provider-backed implementation is `llm.provider`.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Callable, Literal, Protocol, TypeVar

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


class LLMImage(BaseModel):
    sha256: str  # part of the cache key, so a changed image is a different request
    path: str | None = None  # file to send (PNG or JPEG); the mock ignores it

    @classmethod
    def from_file(cls, path: str | Path) -> "LLMImage":
        p = Path(path)
        return cls(sha256=hashlib.sha256(p.read_bytes()).hexdigest(), path=str(p))


class LLMRequest(BaseModel):
    tier: Tier
    prompt_name: str
    template_version: str
    system: str
    user: str  # fully rendered input, units wrapped as <unit id="...">...</unit>
    images: list[LLMImage] = []
    temperature: float = 0.0  # sent only to models that accept it (see config models.*.send_temperature)
    paper_id: str | None = None  # for per-paper token budgets and logs; not part of the cache key
    agent: str | None = None  # who called: investigator, skeptic, ... (trace only; not part of the cache key)
    instance: str | None = None  # concrete agent instance, e.g. a claim id or finding ref (trace only)
    effort: Literal["low", "high", "max"] | None = None  # reasoning effort for this call; None uses the model's configured effort
    max_output_tokens: int | None = None  # per-stage cap; None uses the stage map or the model default


def cache_key(model: str, request: LLMRequest) -> str:
    """Hash of (model, prompt template version, rendered inputs); plan 9.1 'Caching'."""
    parts = [model, request.prompt_name, request.template_version, request.system, request.user,
             [i.sha256 for i in request.images], request.temperature]
    if request.effort:  # absent for ordinary calls, so older cached answers keep their keys
        parts.append(request.effort)
    payload = json.dumps(parts, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class LLMClient(Protocol):
    def complete(self, request: LLMRequest, schema: type[T]) -> T: ...


class BudgetGuard:
    """Wraps a paper's client: once a budget error has been raised, or the paper's time budget is used up, every later
    call fails at once with BudgetExceeded and never reaches the provider (plan failure matrix: finish with what exists)."""

    def __init__(self, inner: "LLMClient", expired: Callable[[], bool]):
        self.inner, self._expired = inner, expired
        self.reason: str | None = None

    def complete(self, request: LLMRequest, schema: type[T]) -> T:
        if self.reason is None and self._expired():
            self.reason = "the time budget for this paper is used up"
        if self.reason is not None:
            raise BudgetExceeded(self.reason)
        try:
            return self.inner.complete(request, schema)
        except BudgetExceeded as exc:
            self.reason = str(exc)
            raise


class MockCall(BaseModel):
    prompt_name: str
    key: str


class MockLLMClient:
    """Replays recorded responses keyed by `cache_key`. The mock's 'model' is the request tier."""

    def __init__(self, recordings: dict[str, dict] | None = None):
        self._recordings: dict[str, dict] = dict(recordings or {})
        self._responders: dict[str, Callable[[LLMRequest], dict]] = {}
        self.calls: list[MockCall] = []
        self.requests: list[LLMRequest] = []

    def register(self, request: LLMRequest, response: dict) -> None:
        self._recordings[cache_key(request.tier, request)] = response

    def on(self, prompt_name: str, responder: Callable[["LLMRequest"], dict]) -> None:
        """Script a prompt: `responder(request)` returns the response dict. Responders are consulted
        before recordings, so tests do not break when prompt wording changes."""
        self._responders[prompt_name] = responder

    def complete(self, request: LLMRequest, schema: type[T]) -> T:
        key = cache_key(request.tier, request)
        self.calls.append(MockCall(prompt_name=request.prompt_name, key=key))
        self.requests.append(request)
        if request.prompt_name in self._responders:
            try:
                return schema.model_validate(self._responders[request.prompt_name](request))
            except ValidationError as exc:
                raise LLMResponseError(f"scripted response violates {schema.__name__}: {exc}") from exc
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
