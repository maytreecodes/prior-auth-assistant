"""Provider failover: NIM → OpenRouter → Ollama (design §10).

- Capacity errors (5xx, timeout) move to the next provider.
- A 429 backs off once and retries the same provider, then moves on.
- Configuration errors (400/401/403/404) stop immediately: failing over would hide a real bug.
The provider and model that answered are on the returned `ChatReply`, so the audit trail shows
any failover.
"""

import time
from collections.abc import Callable, Sequence

from app.adapters.llm.rate_limiter import RateLimiter
from app.logging_setup import get_logger
from app.ports.llm import ChatBackend, ChatMessage, ChatReply, ProviderError, ProviderUnavailable

log = get_logger()


class ProviderChain:
    def __init__(
        self,
        backends: Sequence[tuple[ChatBackend, RateLimiter]],
        *,
        backoff_seconds: float,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._backends = list(backends)
        self._backoff = backoff_seconds
        self._sleep = sleep

    @property
    def backends(self) -> list[ChatBackend]:
        return [b for b, _ in self._backends]

    def _call_with_backoff(
        self,
        backend: ChatBackend,
        limiter: RateLimiter,
        messages: Sequence[ChatMessage],
        json_mode: bool,
        prompt_id: str,
    ) -> ChatReply:
        limiter.acquire()
        try:
            return backend.chat(messages, json_mode=json_mode, prompt_id=prompt_id)
        except ProviderError as exc:
            if exc.status != 429 or self._backoff <= 0:
                raise
            log.warning("llm_rate_limited", provider=exc.provider, backoff_s=self._backoff)
            self._sleep(self._backoff)
            limiter.acquire()
            return backend.chat(messages, json_mode=json_mode, prompt_id=prompt_id)

    def chat(
        self, messages: Sequence[ChatMessage], *, json_mode: bool, prompt_id: str
    ) -> ChatReply:
        errors: list[ProviderError] = []
        for backend, limiter in self._backends:
            try:
                return self._call_with_backoff(backend, limiter, messages, json_mode, prompt_id)
            except ProviderError as exc:
                if not exc.retryable:
                    raise
                log.warning("llm_failover", provider=exc.provider, status=exc.status)
                errors.append(exc)
        raise ProviderUnavailable(errors)
