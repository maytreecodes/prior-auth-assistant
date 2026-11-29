from typing import Literal

from pydantic import BaseModel

from app.adapters.llm.fake import FakeLlm
from app.adapters.llm.structured import StructuredLlm
from app.ports.llm import ChatMessage, LlmFailure, LlmSuccess, ProviderError, RenderedPrompt


class Verdict(BaseModel):
    status: Literal["met", "not_met", "unknown"]


PROMPT = RenderedPrompt(
    prompt_id="criterion_eval",
    version=1,
    messages=(ChatMessage("system", "Judge."), ChatMessage("user", "data")),
)


def test_valid_reply_succeeds_first_try() -> None:
    fake = FakeLlm({"criterion_eval": ['{"status": "met"}']})
    result = StructuredLlm(fake).complete(PROMPT, Verdict)
    assert isinstance(result, LlmSuccess)
    assert result.value.status == "met"
    assert result.attempts == 1
    assert result.provider == "fake"
    assert result.prompt_id == "criterion_eval"
    assert result.prompt_version == 1


def test_invalid_then_valid_retries_once_and_succeeds() -> None:
    fake = FakeLlm({"criterion_eval": ["not json", '{"status": "unknown"}']})
    result = StructuredLlm(fake).complete(PROMPT, Verdict)
    assert isinstance(result, LlmSuccess)
    assert result.attempts == 2
    assert result.raw_outputs == ["not json", '{"status": "unknown"}']
    # The retry tells the model what was wrong.
    retry_messages = fake.calls[1].messages
    assert retry_messages[-1].role == "user"
    assert "JSON" in retry_messages[-1].content


def test_two_parse_failures_fail_safe() -> None:
    fake = FakeLlm({"criterion_eval": ["nope", '{"status": "maybe"}']})
    result = StructuredLlm(fake).complete(PROMPT, Verdict)
    assert isinstance(result, LlmFailure)
    assert result.kind == "parse_failure"
    assert result.attempts == 2
    assert len(fake.calls) == 2  # retried exactly once, never more


def test_empty_reply_fails_safe() -> None:
    result = StructuredLlm(FakeLlm({"criterion_eval": ["", ""]})).complete(PROMPT, Verdict)
    assert isinstance(result, LlmFailure)
    assert result.kind == "parse_failure"


def test_provider_error_becomes_failure_not_exception() -> None:
    fake = FakeLlm(
        {"criterion_eval": [ProviderError("nim", "bad key", retryable=False, status=401)]}
    )
    result = StructuredLlm(fake).complete(PROMPT, Verdict)
    assert isinstance(result, LlmFailure)
    assert result.kind == "provider_error"
    assert "bad key" in result.reason


def test_schema_is_sent_to_the_model_and_json_mode_requested() -> None:
    fake = FakeLlm({"criterion_eval": ['{"status": "met"}']})
    StructuredLlm(fake).complete(PROMPT, Verdict)
    call = fake.calls[0]
    assert call.json_mode is True
    assert any('"status"' in m.content and m.role == "system" for m in call.messages)


def test_fake_llm_with_no_script_for_prompt_raises_clearly() -> None:
    fake = FakeLlm({})
    result = StructuredLlm(fake).complete(PROMPT, Verdict)
    assert isinstance(result, LlmFailure)
    assert "criterion_eval" in result.reason


def test_provider_unavailable_becomes_its_own_failure_kind() -> None:
    from app.ports.llm import ProviderUnavailable

    fake = FakeLlm({"criterion_eval": [ProviderUnavailable([])]})
    result = StructuredLlm(fake).complete(PROMPT, Verdict)
    assert isinstance(result, LlmFailure)
    assert result.kind == "provider_unavailable"


def test_unexpected_exception_still_fails_safe() -> None:
    def explode(_: object) -> str:
        raise RuntimeError("boom")

    result = StructuredLlm(FakeLlm({"criterion_eval": [explode]})).complete(PROMPT, Verdict)
    assert isinstance(result, LlmFailure)
    assert result.kind == "provider_error"
    assert "RuntimeError" in result.reason


def test_provider_error_on_retry_keeps_the_first_attempts_model() -> None:
    fake = FakeLlm(
        {"criterion_eval": ["nope", ProviderError("fake", "down", retryable=True, status=500)]}
    )
    result = StructuredLlm(fake).complete(PROMPT, Verdict)
    assert isinstance(result, LlmFailure)
    assert result.model == "fake-model"
    assert result.raw_outputs == ["nope"]


def test_fake_llm_scripts_are_separate_per_prompt_id() -> None:
    fake = FakeLlm({"a": ['{"status": "met"}'], "b": ['{"status": "not_met"}']})
    llm = StructuredLlm(fake)
    b = llm.complete(RenderedPrompt("b", 1, PROMPT.messages), Verdict)
    a = llm.complete(RenderedPrompt("a", 1, PROMPT.messages), Verdict)
    assert isinstance(a, LlmSuccess)
    assert isinstance(b, LlmSuccess)
    assert (a.value.status, b.value.status) == ("met", "not_met")
