"""The real HTTP adapter, tested against a mocked transport (no network, no keys)."""

import json
from collections.abc import Callable

import httpx2
import pytest

from app.adapters.llm.openai_compatible import OpenAICompatibleChat
from app.ports.llm import ChatMessage, ProviderError

MESSAGES = (ChatMessage("system", "s"), ChatMessage("user", "u"))


def _completion(content: str) -> dict[str, object]:
    return {
        "id": "c1",
        "object": "chat.completion",
        "created": 0,
        "model": "test-model",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
    }


def _backend(handler: Callable[[httpx2.Request], httpx2.Response]) -> OpenAICompatibleChat:
    return OpenAICompatibleChat(
        name="nim",
        base_url="https://example.test/v1",
        api_key="test-key",
        model="test-model",
        timeout_seconds=5,
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
    )


def test_success_returns_text_provider_model_and_tokens() -> None:
    seen: list[dict[str, object]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(json.loads(request.content))
        return httpx2.Response(200, json=_completion('{"ok": true}'))

    reply = _backend(handler).chat(MESSAGES, json_mode=True, prompt_id="p")
    assert reply.text == '{"ok": true}'
    assert reply.provider == "nim"
    assert reply.model == "test-model"
    assert reply.prompt_tokens == 11
    assert reply.completion_tokens == 7
    body = seen[0]
    assert body["model"] == "test-model"
    assert body["temperature"] == 0
    assert body["response_format"] == {"type": "json_object"}
    assert body["messages"] == [
        {"role": "system", "content": "s"},
        {"role": "user", "content": "u"},
    ]


def test_json_mode_off_sends_no_response_format() -> None:
    seen: list[dict[str, object]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(json.loads(request.content))
        return httpx2.Response(200, json=_completion("x"))

    _backend(handler).chat(MESSAGES, json_mode=False, prompt_id="p")
    assert "response_format" not in seen[0]


@pytest.mark.parametrize(("status", "retryable"), [(429, True), (500, True), (503, True)])
def test_capacity_errors_are_retryable(status: int, retryable: bool) -> None:
    backend = _backend(lambda _: httpx2.Response(status, json={"error": {"message": "busy"}}))
    with pytest.raises(ProviderError) as exc:
        backend.chat(MESSAGES, json_mode=True, prompt_id="p")
    assert exc.value.retryable is retryable
    assert exc.value.status == status


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_config_errors_are_not_retryable(status: int) -> None:
    backend = _backend(lambda _: httpx2.Response(status, json={"error": {"message": "no"}}))
    with pytest.raises(ProviderError) as exc:
        backend.chat(MESSAGES, json_mode=True, prompt_id="p")
    assert exc.value.retryable is False
    assert exc.value.status == status


def test_timeout_is_retryable() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("slow", request=request)

    with pytest.raises(ProviderError) as exc:
        _backend(handler).chat(MESSAGES, json_mode=True, prompt_id="p")
    assert exc.value.retryable is True
    assert exc.value.status is None


def test_api_key_never_appears_in_error_messages() -> None:
    backend = _backend(lambda _: httpx2.Response(401, json={"error": {"message": "bad"}}))
    with pytest.raises(ProviderError) as exc:
        backend.chat(MESSAGES, json_mode=True, prompt_id="p")
    assert "test-key" not in str(exc.value)
    assert "test-key" not in repr(backend)


def test_null_content_is_returned_as_empty_text() -> None:
    def handler(_: httpx2.Request) -> httpx2.Response:
        body = _completion("")
        body["choices"][0]["message"]["content"] = None  # type: ignore[index]
        return httpx2.Response(200, json=body)

    assert _backend(handler).chat(MESSAGES, json_mode=True, prompt_id="p").text == ""


def test_408_is_retryable_and_409_is_not() -> None:
    for status, retryable in ((408, True), (409, False)):
        backend = _backend(lambda _, s=status: httpx2.Response(s, json={"error": {}}))  # type: ignore[misc]
        with pytest.raises(ProviderError) as exc:
            backend.chat(MESSAGES, json_mode=True, prompt_id="p")
        assert exc.value.retryable is retryable


def test_malformed_success_body_becomes_provider_error() -> None:
    backend = _backend(lambda _: httpx2.Response(200, text="<html>not json</html>"))
    with pytest.raises(ProviderError):
        backend.chat(MESSAGES, json_mode=True, prompt_id="p")


def test_reasoning_effort_is_sent_only_when_configured() -> None:
    seen: list[dict[str, object]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(json.loads(request.content))
        return httpx2.Response(200, json=_completion("{}"))

    _backend(handler).chat(MESSAGES, json_mode=True, prompt_id="p")
    quiet = OpenAICompatibleChat(
        name="ollama",
        base_url="https://example.test/v1",
        api_key="k",
        model="qwen3:4b",
        timeout_seconds=5,
        reasoning_effort="none",
        http_client=httpx2.Client(transport=httpx2.MockTransport(handler)),
    )
    quiet.chat(MESSAGES, json_mode=True, prompt_id="p")
    assert "reasoning_effort" not in seen[0]
    assert seen[1]["reasoning_effort"] == "none"
