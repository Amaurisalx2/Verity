import pytest
from pydantic import BaseModel

from sei.llm.client import (
    LLMImage,
    BudgetExceeded, LLMRequest, LLMResponseError, MockLLMClient, MockResponseMissing, cache_key,
)


class Answer(BaseModel):
    verdict: str
    score: int


def _req(user="the unit text", **over) -> LLMRequest:
    base = dict(tier="cheap", prompt_name="claims", template_version="v1", system="sys", user=user)
    base.update(over)
    return LLMRequest(**base)


def test_replays_registered_response_validated_against_schema():
    client = MockLLMClient()
    client.register(_req(), {"verdict": "ok", "score": 3})
    out = client.complete(_req(), Answer)
    assert out == Answer(verdict="ok", score=3)


def test_unrecorded_request_fails_loudly_instead_of_inventing_output():
    client = MockLLMClient()
    with pytest.raises(MockResponseMissing, match="claims"):
        client.complete(_req(), Answer)


def test_any_change_to_rendered_input_misses_the_recording():
    client = MockLLMClient()
    client.register(_req(), {"verdict": "ok", "score": 3})
    with pytest.raises(MockResponseMissing):
        client.complete(_req(user="different text"), Answer)
    with pytest.raises(MockResponseMissing):
        client.complete(_req(template_version="v2"), Answer)
    with pytest.raises(MockResponseMissing):
        client.complete(_req(tier="strong"), Answer)


def test_recorded_response_that_violates_schema_raises_response_error():
    client = MockLLMClient()
    client.register(_req(), {"verdict": "ok", "score": "not a number"})
    with pytest.raises(LLMResponseError):
        client.complete(_req(), Answer)


def test_recordings_survive_save_and_load(tmp_path):
    path = tmp_path / "rec.json"
    first = MockLLMClient()
    first.register(_req(), {"verdict": "ok", "score": 1})
    first.save(path)
    second = MockLLMClient.load(path)
    assert second.complete(_req(), Answer).score == 1


def test_calls_are_logged_with_cache_key_for_assertions():
    client = MockLLMClient()
    client.register(_req(), {"verdict": "ok", "score": 1})
    client.complete(_req(), Answer)
    assert [c.prompt_name for c in client.calls] == ["claims"]
    assert client.calls[0].key == cache_key("cheap", _req())


def test_cache_key_is_stable_and_distinguishes_images():
    assert cache_key("m", _req()) == cache_key("m", _req())
    assert cache_key("m", _req(images=[LLMImage(sha256="a" * 64)])) != cache_key("m", _req(images=[LLMImage(sha256="b" * 64)]))


def test_budget_exceeded_is_an_exception_type_pipeline_can_catch():
    assert issubclass(BudgetExceeded, Exception)


def test_scripted_responder_sees_the_request_and_overrides_recordings():
    client = MockLLMClient()
    client.on("claims", lambda req: {"verdict": req.user.upper(), "score": len(req.user)})
    out = client.complete(_req(user="abc"), Answer)
    assert out == Answer(verdict="ABC", score=3)
    assert client.requests[0].user == "abc"


def test_scripted_response_that_violates_the_schema_raises_response_error():
    client = MockLLMClient()
    client.on("claims", lambda req: {"verdict": 1})
    with pytest.raises(LLMResponseError):
        client.complete(_req(), Answer)
