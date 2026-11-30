from collections.abc import Sequence
from dataclasses import dataclass, field

import pytest

from app.adapters.llm.chain import ProviderChain
from app.adapters.llm.rate_limiter import RateLimiter
from app.ports.llm import ChatMessage, ChatReply, ProviderError, ProviderUnavailable

MESSAGES = (ChatMessage("user", "hi"),)


@dataclass
class ScriptedBackend:
    name: str
    model: str
    replies: list[str | ProviderError]
    calls: int = 0
    seen: list[str] = field(default_factory=list)

    def chat(
        self, messages: Sequence[ChatMessage], *, json_mode: bool, prompt_id: str
    ) -> ChatReply:
        self.calls += 1
        item = self.replies.pop(0)
        if isinstance(item, ProviderError):
            raise item
        return ChatReply(text=item, provider=self.name, model=self.model, latency_ms=1)


def _chain(*backends: ScriptedBackend, sleeps: list[float] | None = None) -> ProviderChain:
    recorded = sleeps if sleeps is not None else []
    return ProviderChain(
        [(b, RateLimiter(100)) for b in backends],
        backoff_seconds=2.0,
        sleep=recorded.append,
    )


def _err(provider: str, status: int | None, retryable: bool) -> ProviderError:
    return ProviderError(provider, f"status {status}", retryable=retryable, status=status)


@pytest.mark.parametrize("status", [500, 503, None])  # None = timeout / connection error
def test_server_error_or_timeout_fails_over(status: int | None) -> None:
    nim = ScriptedBackend("nim", "m1", [_err("nim", status, True)])
    orr = ScriptedBackend("openrouter", "m2", ["ok"])
    reply = _chain(nim, orr).chat(MESSAGES, json_mode=True, prompt_id="p")
    assert reply.provider == "openrouter"
    assert reply.model == "m2"


def test_429_backs_off_and_retries_same_provider_once_then_fails_over() -> None:
    sleeps: list[float] = []
    nim = ScriptedBackend("nim", "m1", [_err("nim", 429, True), _err("nim", 429, True)])
    orr = ScriptedBackend("openrouter", "m2", ["ok"])
    reply = _chain(nim, orr, sleeps=sleeps).chat(MESSAGES, json_mode=True, prompt_id="p")
    assert nim.calls == 2
    assert 2.0 in sleeps
    assert reply.provider == "openrouter"


def test_429_then_success_stays_on_same_provider() -> None:
    nim = ScriptedBackend("nim", "m1", [_err("nim", 429, True), "ok"])
    orr = ScriptedBackend("openrouter", "m2", ["unused"])
    reply = _chain(nim, orr).chat(MESSAGES, json_mode=True, prompt_id="p")
    assert reply.provider == "nim"
    assert orr.calls == 0


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_config_errors_do_not_fail_over(status: int) -> None:
    nim = ScriptedBackend("nim", "m1", [_err("nim", status, False)])
    orr = ScriptedBackend("openrouter", "m2", ["ok"])
    with pytest.raises(ProviderError) as exc:
        _chain(nim, orr).chat(MESSAGES, json_mode=True, prompt_id="p")
    assert exc.value.status == status
    assert orr.calls == 0


def test_all_providers_fail_raises_provider_unavailable() -> None:
    nim = ScriptedBackend("nim", "m1", [_err("nim", 500, True)])
    orr = ScriptedBackend("openrouter", "m2", [_err("openrouter", None, True)])
    with pytest.raises(ProviderUnavailable) as exc:
        _chain(nim, orr).chat(MESSAGES, json_mode=True, prompt_id="p")
    assert "nim" in str(exc.value)
    assert "openrouter" in str(exc.value)


def test_empty_chain_raises_provider_unavailable() -> None:
    with pytest.raises(ProviderUnavailable):
        _chain().chat(MESSAGES, json_mode=True, prompt_id="p")
