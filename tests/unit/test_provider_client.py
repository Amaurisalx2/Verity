import base64
import json

import httpx
import pytest
from pydantic import BaseModel

from sei.config import load_config
from sei.llm.client import BudgetExceeded, LLMError, LLMImage, LLMRequest, LLMResponseError
from sei.llm.provider import OpenAICompatClient, TokenLedger, strict_schema

SECRET = "sk-test-secret-123"
ENV = {"DEEPSEEK_API_KEY": SECRET, "MOONSHOT_API_KEY": SECRET + "-kimi"}


class Answer(BaseModel):
    verdict: str
    score: int | None
    tags: list[str]


GOOD = {"verdict": "ok", "score": 3, "tags": ["a"]}


def _resp(content, usage=(10, 5), status=200, finish="stop"):
    body = {"choices": [{"message": {"content": content}, "finish_reason": finish}],
            "usage": {"prompt_tokens": usage[0], "completion_tokens": usage[1]}}
    return httpx.Response(status, json=body)


class Server:
    """Scripted fake of an OpenAI-compatible endpoint; records every request."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        r = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        return r(request) if callable(r) else r

    def body(self, i=-1):
        return json.loads(self.requests[i].content)


def native_config():
    """The direct DeepSeek and Moonshot setup (what the default config was before OpenRouter): top-level `thinking` and
    `reasoning_effort` fields, one key per provider."""
    cfg = load_config()
    cfg.models.cheap = cfg.models.cheap.model_copy(update=dict(
        name="deepseek-flash", base_url="https://api.deepseek.com", api_key_env="DEEPSEEK_API_KEY", reasoning_style="native",
        extra_body={}, extra_headers={}, supports_images=True))
    cfg.models.strong = cfg.models.strong.model_copy(update=dict(
        name="kimi-k3", base_url="https://api.moonshot.ai/v1", api_key_env="MOONSHOT_API_KEY", reasoning_style="native",
        extra_body={}, extra_headers={}))
    return cfg


def _client(server, tmp_path=None, cfg=None, env=ENV, **kw):
    cfg = cfg or native_config()
    return OpenAICompatClient(cfg, transport=httpx.MockTransport(server), env=env, sleep=lambda s: None,
                              cache_dir=tmp_path / "cache" if tmp_path else None, **kw)


def _req(tier="cheap", user="the unit text", **over):
    base = dict(tier=tier, prompt_name="claims", template_version="v1", system="You extract claims.",
                user=user, paper_id="P01")
    base.update(over)
    return LLMRequest(**base)


def test_cheap_tier_sends_deepseek_flash_json_mode_with_thinking_disabled_and_schema_in_prompt():
    s = Server(_resp(json.dumps(GOOD)))
    out = _client(s).complete(_req("cheap"), Answer)
    assert out == Answer(**GOOD)
    req, body = s.requests[0], s.body()
    assert str(req.url) == "https://api.deepseek.com/chat/completions"
    assert req.headers["authorization"] == f"Bearer {SECRET}"
    assert body["model"] == "deepseek-flash"
    assert body["response_format"] == {"type": "json_object"}
    assert body["thinking"] == {"type": "disabled"}
    assert body["temperature"] == 0.0
    system = body["messages"][0]["content"]
    assert "json" in system.lower() and '"verdict"' in system and "You extract claims." in system
    assert body["messages"][1] == {"role": "user", "content": "the unit text"}


def test_strong_tier_sends_kimi_k3_strict_json_schema_and_reasoning_effort_but_no_temperature():
    s = Server(_resp(json.dumps(GOOD)))
    _client(s).complete(_req("strong"), Answer)
    req, body = s.requests[0], s.body()
    assert str(req.url) == "https://api.moonshot.ai/v1/chat/completions"
    assert req.headers["authorization"] == f"Bearer {SECRET}-kimi"
    assert body["model"] == "kimi-k3" and body["reasoning_effort"] == "high"
    assert "temperature" not in body and "thinking" not in body
    rf = body["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] is True
    schema = rf["json_schema"]["schema"]
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {"verdict", "score", "tags"}


def test_strict_schema_closes_every_object_and_requires_every_property():
    class Inner(BaseModel):
        a: int
        b: str = "x"

    class Outer(BaseModel):
        inner: Inner
        items: list[Inner] = []

    s = strict_schema(Outer)
    assert s["additionalProperties"] is False and set(s["required"]) == {"inner", "items"}
    d = s["$defs"]["Inner"]
    assert d["additionalProperties"] is False and set(d["required"]) == {"a", "b"}


def test_images_are_sent_as_data_urls_before_the_text(tmp_path):
    png = tmp_path / "p.png"
    png.write_bytes(b"\x89PNG fake")
    s = Server(_resp(json.dumps(GOOD)))
    _client(s).complete(_req("strong", images=[LLMImage.from_file(png)]), Answer)
    content = s.body()["messages"][1]["content"]
    assert content[0]["type"] == "image_url"
    assert content[0]["image_url"]["url"] == "data:image/png;base64," + base64.b64encode(b"\x89PNG fake").decode()
    assert content[1] == {"type": "text", "text": "the unit text"}


def test_retryable_errors_are_retried_then_succeed():
    s = Server(httpx.Response(429, json={"error": {"message": "slow down"}}),
               httpx.Response(503, text="busy"), _resp(json.dumps(GOOD)))
    out = _client(s).complete(_req(), Answer)
    assert out.verdict == "ok" and len(s.requests) == 3


def test_persistent_server_errors_raise_llm_error_after_three_retries():
    s = Server(httpx.Response(500, text="boom"))
    with pytest.raises(LLMError, match="500"):
        _client(s).complete(_req(), Answer)
    assert len(s.requests) == 4  # first attempt plus three retries


def test_client_errors_are_not_retried_and_message_never_contains_the_key():
    s = Server(httpx.Response(401, json={"error": {"message": f"bad key {SECRET}"}}))
    with pytest.raises(LLMError) as exc:
        _client(s).complete(_req(), Answer)
    assert len(s.requests) == 1 and "401" in str(exc.value) and SECRET not in str(exc.value)


def test_timeout_is_retried():
    def boom(request):
        raise httpx.ReadTimeout("slow", request=request)

    s = Server(boom, _resp(json.dumps(GOOD)))
    assert _client(s).complete(_req(), Answer).verdict == "ok" and len(s.requests) == 2


def test_malformed_json_gets_one_repair_call_that_carries_the_error():
    s = Server(_resp("not json at all"), _resp(json.dumps(GOOD)))
    out = _client(s).complete(_req(), Answer)
    assert out.verdict == "ok" and len(s.requests) == 2
    repair = s.body(1)["messages"]
    assert repair[-2] == {"role": "assistant", "content": "not json at all"}
    assert repair[-1]["role"] == "user" and "invalid" in repair[-1]["content"].lower()


def test_second_invalid_output_raises_response_error():
    s = Server(_resp("nope"), _resp('{"verdict": 1}'))
    with pytest.raises(LLMResponseError):
        _client(s).complete(_req(), Answer)
    assert len(s.requests) == 2


def test_blank_content_from_deepseek_json_mode_is_treated_as_invalid_and_repaired():
    s = Server(_resp("   "), _resp(json.dumps(GOOD)))
    assert _client(s).complete(_req(), Answer).verdict == "ok"


def test_markdown_fences_are_stripped():
    s = Server(_resp("```json\n" + json.dumps(GOOD) + "\n```"))
    assert _client(s).complete(_req(), Answer).tags == ["a"]


def test_validated_responses_are_cached_and_a_hit_costs_no_http_and_no_tokens(tmp_path):
    ledger = TokenLedger(per_paper=10000, per_run=100000)
    s = Server(_resp(json.dumps(GOOD), usage=(100, 20)))
    c = _client(s, tmp_path, ledger=ledger)
    c.complete(_req(), Answer)
    assert ledger.used("P01") == 120
    again = c.complete(_req(), Answer)
    assert again.verdict == "ok" and len(s.requests) == 1
    assert ledger.used("P01") == 120 and ledger.cache_hits == 1
    c.complete(_req(user="different"), Answer)
    assert len(s.requests) == 2


def test_cache_key_depends_on_the_model_so_switching_tier_does_not_reuse_answers(tmp_path):
    s = Server(_resp(json.dumps(GOOD)))
    c = _client(s, tmp_path)
    c.complete(_req("cheap"), Answer)
    c.complete(_req("strong"), Answer)
    assert len(s.requests) == 2


def test_invalid_output_is_never_cached(tmp_path):
    s = Server(_resp("bad"), _resp("still bad"), _resp(json.dumps(GOOD)))
    c = _client(s, tmp_path)
    with pytest.raises(LLMResponseError):
        c.complete(_req(), Answer)
    assert c.complete(_req(), Answer).verdict == "ok"


def test_per_paper_budget_stops_further_calls(tmp_path):
    ledger = TokenLedger(per_paper=5000, per_run=100_000)
    s = Server(_resp(json.dumps(GOOD), usage=(4900, 200)))
    c = _client(s, tmp_path, ledger=ledger)
    c.complete(_req(user="a"), Answer)
    with pytest.raises(BudgetExceeded, match="P01"):
        c.complete(_req(user="b"), Answer)
    c.complete(_req(user="b", paper_id="P02"), Answer)  # another paper still has budget
    assert len(s.requests) == 2


def test_per_run_budget_applies_across_papers():
    ledger = TokenLedger(per_paper=10_000, per_run=5000)
    s = Server(_resp(json.dumps(GOOD), usage=(4900, 200)))
    c = _client(s, ledger=ledger)
    c.complete(_req(user="a"), Answer)
    with pytest.raises(BudgetExceeded, match="run"):
        c.complete(_req(user="b", paper_id="P02"), Answer)


def test_402_in_flight_budget_is_retried_like_429():
    s = Server(httpx.Response(402, json={"error": {"message": "in_flight_budget_exhausted"}}),
               _resp(json.dumps(GOOD)))
    assert _client(s).complete(_req(), Answer).verdict == "ok"
    assert len(s.requests) == 2


def test_stage_cap_limits_max_tokens():
    s = Server(_resp(json.dumps(GOOD)))
    _client(s).complete(_req("strong", prompt_name="evidence"), Answer)
    assert s.body()["max_tokens"] == 12288


def test_reservation_blocks_a_call_that_would_overrun_the_paper_budget():
    ledger = TokenLedger(per_paper=1000, per_run=100_000)
    s = Server(_resp(json.dumps(GOOD)))
    with pytest.raises(BudgetExceeded):
        _client(s, ledger=ledger).complete(_req(), Answer)
    assert s.requests == []


def test_settle_replaces_the_reservation_with_measured_usage():
    ledger = TokenLedger(per_paper=10_000, per_run=100_000)
    ledger.reserve("P01", 500)
    ledger.settle("P01", 500, 10, 5, 0.0, "m")
    assert ledger.used("P01") == 15 and ledger.run_used == 15
    with pytest.raises(BudgetExceeded):
        ledger.reserve("P01", 10_000)


def test_missing_api_key_fails_with_the_variable_name_and_makes_no_request():
    s = Server(_resp(json.dumps(GOOD)))
    with pytest.raises(LLMError, match="DEEPSEEK_API_KEY"):
        _client(s, env={}).complete(_req("cheap"), Answer)
    assert s.requests == []


def test_call_log_has_prompt_response_tokens_and_redacts_the_key(tmp_path):
    log_dir = tmp_path / "logs"
    s = Server(_resp(json.dumps(GOOD), usage=(7, 3)))
    c = _client(s, log_dir_for=lambda pid: log_dir)
    c.complete(_req(user=f"text that echoes {SECRET}"), Answer)
    rec = json.loads((log_dir / "llm_calls.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert rec["prompt_name"] == "claims" and rec["model"] == "deepseek-flash" and rec["cached"] is False
    assert (rec["prompt_tokens"], rec["completion_tokens"]) == (7, 3)
    assert "the unit text" not in rec["user"] and "text that echoes" in rec["user"]
    assert SECRET not in json.dumps(rec) and "[REDACTED]" in rec["user"]
    assert json.loads(rec["response"]) == GOOD


def test_call_log_records_agent_and_instance_and_they_do_not_partition_the_cache(tmp_path):
    log_dir = tmp_path / "logs"
    s = Server(_resp(json.dumps(GOOD)))
    c = _client(s, tmp_path=tmp_path, log_dir_for=lambda pid: log_dir)
    c.complete(_req(agent="investigator", instance="C01"), Answer)
    rec = json.loads((log_dir / "llm_calls.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert (rec["agent"], rec["instance"]) == ("investigator", "C01")
    assert c.complete(_req(), Answer).verdict == "ok"
    assert len(s.requests) == 1  # the trace fields are not part of the cache key


def test_images_to_a_tier_without_image_support_are_refused(tmp_path):
    cfg = native_config()
    cfg.models.cheap.supports_images = cfg.models.strong.supports_images = False
    png = tmp_path / "p.png"
    png.write_bytes(b"x")
    s = Server(_resp(json.dumps(GOOD)))
    with pytest.raises(LLMError, match="image"):
        _client(s, cfg=cfg).complete(_req("cheap", images=[LLMImage.from_file(png)]), Answer)
    assert s.requests == []


def test_force_tier_routes_every_call_to_the_cheap_model():
    s = Server(_resp(json.dumps(GOOD)))
    _client(s, force_tier="cheap").complete(_req("strong"), Answer)
    assert s.body()["model"] == "deepseek-flash"


def test_check_llm_reports_each_tier_and_returns_nonzero_when_one_fails(capsys):
    from sei.cli import check_llm

    s = Server(_resp(json.dumps({"ok": True, "word": "pong"})))
    assert check_llm(native_config(), _client(s)) == 0
    out = capsys.readouterr().out
    assert "deepseek-flash" in out and "kimi-k3" in out and out.count("OK") == 2

    s2 = Server(_resp(json.dumps({"ok": True, "word": "pong"})))
    assert check_llm(native_config(), _client(s2, env={"DEEPSEEK_API_KEY": SECRET})) == 1
    out = capsys.readouterr().out
    assert "MOONSHOT_API_KEY" in out and SECRET not in out


# --- OpenRouter: one key for both tiers (the default configuration) --------------------------------------------------


OR_ENV = {"OPENROUTER_API_KEY": SECRET}


def _or_response(content, cost=0.0042):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}, "finish_reason": "stop"}],
                                     "usage": {"prompt_tokens": 100, "completion_tokens": 20, "cost": cost}})


def test_default_config_uses_openrouter_with_one_key_for_both_tiers():
    cfg = load_config()
    assert cfg.models.cheap.base_url == cfg.models.strong.base_url == "https://openrouter.ai/api/v1"
    assert cfg.models.cheap.api_key_env == cfg.models.strong.api_key_env == "OPENROUTER_API_KEY"
    assert (cfg.models.cheap.name, cfg.models.strong.name) == ("deepseek/deepseek-v4.1-flash", "deepseek/deepseek-v4-pro")


def test_openrouter_requests_use_the_reasoning_object_usage_accounting_and_provider_routing():
    cheap, strong = Server(_or_response(json.dumps(GOOD))), Server(_or_response(json.dumps(GOOD)))
    _client(cheap, cfg=load_config(), env=OR_ENV).complete(_req("cheap"), Answer)
    _client(strong, cfg=load_config(), env=OR_ENV).complete(_req("strong"), Answer)
    cb, sb = cheap.body(), strong.body()
    assert str(cheap.requests[0].url) == "https://openrouter.ai/api/v1/chat/completions"
    assert cheap.requests[0].headers["authorization"] == f"Bearer {SECRET}" == strong.requests[0].headers["authorization"]
    assert cheap.requests[0].headers["x-title"] == "Verity"
    assert cb["model"] == "deepseek/deepseek-v4.1-flash" and cb["reasoning"] == {"enabled": False} and cb["temperature"] == 0.0
    assert cb["response_format"] == {"type": "json_object"} and "thinking" not in cb and "reasoning_effort" not in cb
    assert sb["model"] == "deepseek/deepseek-v4-pro" and sb["reasoning"] == {"effort": "high"} and "temperature" not in sb
    assert sb["response_format"]["type"] == "json_schema" and "thinking" not in sb and "reasoning_effort" not in sb
    for b in (cb, sb):
        assert b["usage"] == {"include": True} and b["provider"] == {"require_parameters": True}


def test_cost_reported_by_the_provider_is_accumulated_per_paper_and_run():
    ledger = TokenLedger(10_000, 100_000)
    s = Server(_or_response(json.dumps(GOOD), cost=0.01))
    c = _client(s, cfg=load_config(), env=OR_ENV, ledger=ledger)
    c.complete(_req(user="a"), Answer)
    c.complete(_req(user="b", paper_id="P02"), Answer)
    assert round(ledger.paper_cost("P01"), 6) == 0.01 and round(ledger.cost_usd, 6) == 0.02


def test_a_missing_openrouter_key_names_the_one_variable(capsys):
    from sei.cli import check_llm

    s = Server(_or_response(json.dumps(GOOD)))
    assert check_llm(load_config(), _client(s, cfg=load_config(), env={})) == 1
    out = capsys.readouterr().out
    assert "OPENROUTER_API_KEY" in out and s.requests == []


def test_images_go_to_the_tier_that_reads_them_even_when_the_request_names_the_other(tmp_path):
    png = tmp_path / "p.png"
    png.write_bytes(b"x")
    cfg = load_config()
    s = Server(_or_response(json.dumps(GOOD)))
    _client(s, cfg=cfg, env=OR_ENV).complete(_req("strong", images=[LLMImage.from_file(png)]), Answer)  # the strong tier is text only
    assert s.body()["model"] == "deepseek/deepseek-v4.1-flash" and isinstance(s.body()["messages"][1]["content"], list)
    s2 = Server(_or_response(json.dumps(GOOD)))
    _client(s2, cfg=cfg, env=OR_ENV, force_tier="cheap").complete(_req("cheap"), Answer)
    assert s2.body()["model"] == "deepseek/deepseek-v4.1-flash"


def test_environment_variables_connect_another_provider_without_editing_the_config(monkeypatch):
    monkeypatch.setenv("SEI_LLM_BASE_URL", "https://example.test/v1")
    monkeypatch.setenv("SEI_LLM_KEY_ENV", "MY_KEY")
    monkeypatch.setenv("SEI_MODEL_CHEAP", "small-1")
    monkeypatch.setenv("SEI_MODEL_STRONG", "big-1")
    cfg = load_config()
    assert [(m.name, m.base_url, m.api_key_env) for m in (cfg.models.cheap, cfg.models.strong)] == [
        ("small-1", "https://example.test/v1", "MY_KEY"), ("big-1", "https://example.test/v1", "MY_KEY")]
