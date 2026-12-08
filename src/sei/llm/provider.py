"""Provider-backed LLM client for OpenAI-compatible chat completions (plan 9.1).

One implementation serves both configured models (DeepSeek V4.1 Flash as `cheap`, DeepSeek V4 Pro as `strong`):
schema-constrained output (strict `json_schema` where supported, `json_object` plus the schema in the prompt
otherwise), one repair call on invalid output, retries with backoff, a disk cache keyed on (model, prompt
version, rendered inputs), per-paper and per-run token budgets, image input, and a full call log with the API
key redacted. Keys come from environment variables named in the config and are never logged or cached.
"""

from __future__ import annotations

import base64
import json
import mimetypes
import threading
import time
from pathlib import Path
from typing import Any, Callable, Mapping, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from sei.config import Config, ModelSpec
from sei.llm.client import (
    BudgetExceeded, LLMError, LLMRequest, LLMResponseError, Tier, cache_key,
)

T = TypeVar("T", bound=BaseModel)

_RETRYABLE = {408, 409, 425, 429}


def strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    """JSON schema of `model` with every object closed and every property required, as strict
    constrained decoding needs. Optional values must be declared nullable in the model."""
    schema = model.model_json_schema()

    def close(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object" or "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node.get("properties", {}))
            for v in node.values():
                close(v)
        elif isinstance(node, list):
            for v in node:
                close(v)

    close(schema)
    return schema


class TokenLedger:
    """Thread-safe token accounting with per-paper and per-run budgets (plan 9.1 'Rate limits and budgets')."""

    def __init__(self, per_paper: int, per_run: int):
        self.per_paper, self.per_run = per_paper, per_run
        self._lock = threading.Lock()
        self._paper: dict[str, int] = {}
        self._run = 0
        self.calls = 0
        self.cache_hits = 0
        self.by_model: dict[str, dict[str, int]] = {}
        self._paper_cost: dict[str, float] = {}
        self.cost_usd = 0.0  # as reported by the provider (OpenRouter returns it with usage accounting); 0 when not reported

    def used(self, paper_id: str | None) -> int:
        with self._lock:
            return self._paper.get(paper_id or "", 0)

    @property
    def run_used(self) -> int:
        with self._lock:
            return self._run

    def check(self, paper_id: str | None) -> None:
        with self._lock:
            if self._run >= self.per_run:
                raise BudgetExceeded(f"run token budget of {self.per_run} exhausted")
            if self._paper.get(paper_id or "", 0) >= self.per_paper:
                raise BudgetExceeded(f"token budget of {self.per_paper} exhausted for paper {paper_id}")

    def paper_cost(self, paper_id: str | None) -> float:
        with self._lock:
            return self._paper_cost.get(paper_id or "", 0.0)

    def add(self, paper_id: str | None, model: str, prompt_tokens: int, completion_tokens: int, cost: float = 0.0) -> None:
        with self._lock:
            self._paper_cost[paper_id or ""] = self._paper_cost.get(paper_id or "", 0.0) + cost
            self.cost_usd += cost
            n = prompt_tokens + completion_tokens
            self._paper[paper_id or ""] = self._paper.get(paper_id or "", 0) + n
            self._run += n
            self.calls += 1
            m = self.by_model.setdefault(model, {"prompt": 0, "completion": 0, "calls": 0})
            m["prompt"] += prompt_tokens
            m["completion"] += completion_tokens
            m["calls"] += 1

    def record_cache_hit(self) -> None:
        with self._lock:
            self.cache_hits += 1


def _extract_json(text: str) -> Any:
    t = (text or "").strip()
    if not t:
        raise ValueError("empty output")
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else ""
        t = t.rsplit("```", 1)[0].strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        a, b = t.find("{"), t.rfind("}")
        if a != -1 and b > a:
            return json.loads(t[a:b + 1])
        raise


class OpenAICompatClient:
    def __init__(self, cfg: Config, *, ledger: TokenLedger | None = None, cache_dir: Path | None = None,
                 log_dir_for: Callable[[str | None], Path | None] | None = None,
                 transport: httpx.BaseTransport | None = None, env: Mapping[str, str] | None = None,
                 sleep: Callable[[float], None] = time.sleep, force_tier: Tier | None = None):
        import os

        self.cfg = cfg
        self.ledger = ledger or TokenLedger(cfg.budgets.tokens_per_paper, cfg.budgets.tokens_per_run)
        self.cache_dir = cache_dir
        self.log_dir_for = log_dir_for
        self.force_tier = force_tier
        self._env = env if env is not None else os.environ
        self._sleep = sleep
        self._http = httpx.Client(transport=transport, timeout=cfg.models.request_timeout_seconds)
        self._sems = {t: threading.BoundedSemaphore(cfg.budgets.max_concurrent_llm_calls)
                      for t in ("cheap", "strong")}
        self._log_lock = threading.Lock()

    # -- helpers -------------------------------------------------------------------------------

    def _spec(self, tier: Tier) -> ModelSpec:
        return self.cfg.models.cheap if (self.force_tier or tier) == "cheap" else self.cfg.models.strong

    def _api_key(self, spec: ModelSpec) -> str:
        key = self._env.get(spec.api_key_env)
        if not key:
            raise LLMError(f"environment variable {spec.api_key_env} is not set (API key for {spec.name})")
        return key

    @staticmethod
    def _redact(text: str, key: str | None) -> str:
        return text.replace(key, "[REDACTED]") if key else text

    def _messages(self, request: LLMRequest, spec: ModelSpec, schema: type[BaseModel]) -> list[dict]:
        system = request.system
        if spec.structured == "json_object":
            system += ("\n\nRespond with a single JSON object (JSON only, no prose, no code fences) that "
                       "matches this JSON schema:\n" + json.dumps(strict_schema(schema), separators=(",", ":")))
        if request.images:
            if not spec.supports_images:
                raise LLMError(f"model {spec.name} is configured without image support")
            parts: list[dict] = []
            for img in request.images:
                if not img.path:
                    raise LLMError("an image in the request has no file path to send")
                mime = mimetypes.guess_type(img.path)[0] or "image/png"
                data = base64.b64encode(Path(img.path).read_bytes()).decode()
                parts.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{data}"}})
            parts.append({"type": "text", "text": request.user})
            user: Any = parts
        else:
            user = request.user
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]

    def _body(self, request: LLMRequest, spec: ModelSpec, schema: type[BaseModel], messages: list[dict]) -> dict:
        body: dict[str, Any] = {"model": spec.name, "messages": messages,
                                "max_tokens": self.cfg.models.max_output_tokens}
        if spec.structured == "json_schema":
            body["response_format"] = {"type": "json_schema", "json_schema": {
                "name": schema.__name__, "strict": True, "schema": strict_schema(schema)}}
        else:
            body["response_format"] = {"type": "json_object"}
        if spec.reasoning_style == "openrouter":
            if spec.thinking == "disabled":
                body["reasoning"] = {"enabled": False}
            elif spec.reasoning_effort:
                body["reasoning"] = {"effort": spec.reasoning_effort}
        else:
            if spec.thinking == "disabled":
                body["thinking"] = {"type": "disabled"}
            if spec.reasoning_effort:
                body["reasoning_effort"] = spec.reasoning_effort
        if spec.send_temperature:
            body["temperature"] = request.temperature
        for k, v in spec.extra_body.items():
            body.setdefault(k, v)
        return body

    def _post(self, spec: ModelSpec, body: dict, key: str, tier: Tier) -> dict:
        url = spec.base_url.rstrip("/") + "/chat/completions"
        headers = {**spec.extra_headers, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        attempts = 1 + self.cfg.models.max_retries
        last = "no attempt made"
        for i in range(attempts):
            try:
                with self._sems[tier]:
                    resp = self._http.post(url, headers=headers, content=json.dumps(body))
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last = f"{type(exc).__name__}: {exc}"
            else:
                if resp.status_code == 200:
                    return resp.json()
                detail = self._redact(resp.text[:300], key)
                last = f"HTTP {resp.status_code}: {detail}"
                if resp.status_code not in _RETRYABLE and resp.status_code < 500:
                    raise LLMError(f"{spec.name} request failed ({last})")
            if i < attempts - 1:
                self._sleep(self.cfg.models.retry_backoff_seconds * (2 ** i))
        raise LLMError(f"{spec.name} request failed after {attempts} attempts ({last})")

    def _log(self, request: LLMRequest, spec: ModelSpec, key: str, api_key: str | None, **fields: Any) -> None:
        d = self.log_dir_for(request.paper_id) if self.log_dir_for else None
        if d is None:
            return
        rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "prompt_name": request.prompt_name,
               "template_version": request.template_version, "tier": request.tier, "model": spec.name,
               "key": key, "system": request.system, "user": request.user,
               "images": [i.sha256 for i in request.images], **fields}
        line = self._redact(json.dumps(rec, ensure_ascii=False), api_key)
        d.mkdir(parents=True, exist_ok=True)
        with self._log_lock, (d / "llm_calls.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    def _cache_path(self, key: str) -> Path | None:
        return self.cache_dir / f"{key}.json" if self.cache_dir else None

    # -- API -----------------------------------------------------------------------------------

    def complete(self, request: LLMRequest, schema: type[T]) -> T:
        spec = self._spec(request.tier)
        tier: Tier = self.force_tier or request.tier
        if request.images and not spec.supports_images:  # page images go to whichever tier can read them, even under --cheap
            other: Tier = "strong" if tier == "cheap" else "cheap"
            if getattr(self.cfg.models, other).supports_images:
                spec, tier = getattr(self.cfg.models, other), other
        key = cache_key(spec.name, request)

        path = self._cache_path(key)
        if path and path.is_file():
            try:
                cached = schema.model_validate(json.loads(path.read_text(encoding="utf-8"))["parsed"])
            except (ValueError, KeyError, ValidationError):
                cached = None
            if cached is not None:
                self.ledger.record_cache_hit()
                self._log(request, spec, key, None, cached=True, attempts=0, prompt_tokens=0,
                          completion_tokens=0, latency_s=0.0, response=json.dumps(cached.model_dump(mode="json")))
                return cached

        api_key = self._api_key(spec)
        self.ledger.check(request.paper_id)
        messages = self._messages(request, spec, schema)
        t0 = time.monotonic()
        calls = ptok = ctok = 0
        cost = 0.0
        content = ""
        error = ""
        for attempt in range(2):  # the original call plus one repair call
            data = self._post(spec, self._body(request, spec, schema, messages), api_key, tier)
            calls += 1
            usage = data.get("usage") or {}
            ptok += int(usage.get("prompt_tokens") or 0)
            ctok += int(usage.get("completion_tokens") or 0)
            cost += float(usage.get("cost") or 0.0)
            choice = (data.get("choices") or [{}])[0]
            content = (choice.get("message") or {}).get("content") or ""
            try:
                if choice.get("finish_reason") == "length":
                    raise ValueError("output was truncated at the token limit")
                parsed = schema.model_validate(_extract_json(content))
                break
            except (ValueError, ValidationError) as exc:
                error = str(exc)[:500]
                if attempt == 0:
                    messages = messages + [
                        {"role": "assistant", "content": content},
                        {"role": "user", "content": f"Your previous output was invalid: {error}\n"
                                                    f"Return only the corrected JSON object."},
                    ]
        else:
            self.ledger.add(request.paper_id, spec.name, ptok, ctok, cost)
            self._log(request, spec, key, api_key, cached=False, attempts=calls, prompt_tokens=ptok,
                      completion_tokens=ctok, latency_s=round(time.monotonic() - t0, 3), response=content,
                      error=error, cost_usd=cost)
            raise LLMResponseError(f"{spec.name} output for {request.prompt_name!r} stayed invalid after "
                                   f"one repair call: {error}")

        self.ledger.add(request.paper_id, spec.name, ptok, ctok, cost)
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"model": spec.name, "prompt_name": request.prompt_name,
                                        "parsed": parsed.model_dump(mode="json")}, ensure_ascii=False),
                            encoding="utf-8")
        self._log(request, spec, key, api_key, cached=False, attempts=calls, prompt_tokens=ptok,
                  completion_tokens=ctok, latency_s=round(time.monotonic() - t0, 3), response=content, cost_usd=cost)
        return parsed
