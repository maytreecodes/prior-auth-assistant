"""`StructuredLlm`: schema-validated calls with one retry, then fail safe (design §10)."""

import json

from pydantic import BaseModel

from app.adapters.llm.parsing import parse_structured
from app.logging_setup import get_logger
from app.ports.llm import (
    ChatBackend,
    ChatMessage,
    ChatReply,
    LlmFailure,
    LlmSuccess,
    ProviderError,
    ProviderUnavailable,
    RenderedPrompt,
)

MAX_ATTEMPTS = 2  # the first call plus exactly one retry
log = get_logger()


def _schema_message(schema: type[BaseModel]) -> ChatMessage:
    return ChatMessage(
        "system",
        "Reply with only one JSON object that matches this JSON Schema. "
        "No prose, no code fences.\n" + json.dumps(schema.model_json_schema()),
    )


def _retry_message(error: str) -> ChatMessage:
    return ChatMessage(
        "user",
        f"Your previous reply was not usable: {error}. "
        "Reply again with only the JSON object that matches the schema.",
    )


class StructuredLlm:
    def __init__(self, backend: ChatBackend) -> None:
        self._backend = backend

    def complete[T: BaseModel](
        self, prompt: RenderedPrompt, schema: type[T]
    ) -> LlmSuccess[T] | LlmFailure:
        """Never raises: any unexpected error becomes an LlmFailure, so callers fail safe."""
        try:
            return self._complete(prompt, schema)
        except Exception as exc:  # noqa: BLE001 — the fail-safe guarantee is the point
            log.error("llm_unexpected_error", prompt_id=prompt.prompt_id, error=type(exc).__name__)
            return LlmFailure(
                kind="provider_error",
                reason=f"unexpected {type(exc).__name__}",
                prompt_id=prompt.prompt_id,
                prompt_version=prompt.version,
                attempts=1,
            )

    def _complete[T: BaseModel](
        self, prompt: RenderedPrompt, schema: type[T]
    ) -> LlmSuccess[T] | LlmFailure:
        messages = [*prompt.messages, _schema_message(schema)]
        raw_outputs: list[str] = []
        latency_ms = 0
        last: ChatReply | None = None
        error = ""
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                last = self._backend.chat(messages, json_mode=True, prompt_id=prompt.prompt_id)
            except ProviderError as exc:
                return LlmFailure(
                    kind="provider_unavailable"
                    if isinstance(exc, ProviderUnavailable)
                    else "provider_error",
                    reason=str(exc),
                    prompt_id=prompt.prompt_id,
                    prompt_version=prompt.version,
                    attempts=attempt,
                    provider=exc.provider,
                    model=last.model if last else None,
                    raw_outputs=raw_outputs,
                )
            raw_outputs.append(last.text)
            latency_ms += last.latency_ms
            value, parse_error = parse_structured(last.text, schema)
            if value is not None:
                return LlmSuccess(
                    value=value,
                    provider=last.provider,
                    model=last.model,
                    prompt_id=prompt.prompt_id,
                    prompt_version=prompt.version,
                    attempts=attempt,
                    raw_outputs=raw_outputs,
                    latency_ms=latency_ms,
                    prompt_tokens=last.prompt_tokens,
                    completion_tokens=last.completion_tokens,
                )
            error = parse_error or "unparseable reply"
            messages = [*messages, ChatMessage("assistant", last.text), _retry_message(error)]
        return LlmFailure(
            kind="parse_failure",
            reason=error,
            prompt_id=prompt.prompt_id,
            prompt_version=prompt.version,
            attempts=MAX_ATTEMPTS,
            provider=last.provider if last else None,
            model=last.model if last else None,
            raw_outputs=raw_outputs,
        )
