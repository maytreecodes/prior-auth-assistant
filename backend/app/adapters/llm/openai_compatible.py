"""One adapter for every OpenAI-compatible provider: NVIDIA NIM, OpenRouter, Ollama (design §10)."""

import time
from collections.abc import Sequence

import httpx2
import openai
from openai.types.chat import ChatCompletionMessageParam

from app.ports.llm import ChatMessage, ChatReply, ProviderError

# Capacity errors (design §10): 429, 5xx, and 408 (request timeout, a timeout by another name).
_RETRYABLE_STATUS = {408, 429}


class OpenAICompatibleChat:
    def __init__(
        self,
        *,
        name: str,
        base_url: str,
        api_key: str,
        model: str,
        timeout_seconds: float,
        reasoning_effort: str | None = None,
        http_client: httpx2.Client | None = None,
    ) -> None:
        self.name = name
        self.reasoning_effort = reasoning_effort
        self.model = model
        self.base_url = base_url
        self._client = openai.OpenAI(
            base_url=base_url,
            api_key=api_key,
            timeout=timeout_seconds,
            max_retries=0,  # retries and failover are ours (ProviderChain), not the SDK's
            http_client=http_client,
        )

    def __repr__(self) -> str:
        return f"OpenAICompatibleChat(name={self.name!r}, model={self.model!r})"

    def chat(
        self, messages: Sequence[ChatMessage], *, json_mode: bool, prompt_id: str
    ) -> ChatReply:
        payload: list[ChatCompletionMessageParam] = [
            {"role": m.role, "content": m.content}  # type: ignore[misc]
            for m in messages
        ]
        extra: dict[str, object] = {}
        if json_mode:
            extra["response_format"] = {"type": "json_object"}
        if self.reasoning_effort is not None:
            extra["reasoning_effort"] = self.reasoning_effort
        started = time.monotonic()
        try:
            completion = self._client.chat.completions.create(
                model=self.model, messages=payload, temperature=0, extra_body=extra or None
            )
        except openai.APIStatusError as exc:
            status = exc.status_code
            retryable = status >= 500 or status in _RETRYABLE_STATUS
            raise ProviderError(
                self.name, f"HTTP {status}", retryable=retryable, status=status
            ) from None
        except (openai.APITimeoutError, openai.APIConnectionError) as exc:
            raise ProviderError(
                self.name, type(exc).__name__, retryable=True, status=None
            ) from None
        except (openai.APIError, ValueError) as exc:
            # e.g. a 200 with a body that isn't a chat completion: a provider fault, so fail over.
            raise ProviderError(
                self.name, f"bad response ({type(exc).__name__})", retryable=True, status=None
            ) from None
        try:
            usage = completion.usage
            content = completion.choices[0].message.content if completion.choices else None
        except (AttributeError, IndexError, TypeError):
            raise ProviderError(
                self.name, "bad response (not a chat completion)", retryable=True, status=None
            ) from None
        return ChatReply(
            text=content or "",
            provider=self.name,
            model=completion.model or self.model,
            latency_ms=int((time.monotonic() - started) * 1000),
            prompt_tokens=usage.prompt_tokens if usage else None,
            completion_tokens=usage.completion_tokens if usage else None,
        )
