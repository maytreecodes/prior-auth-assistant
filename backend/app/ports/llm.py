"""LLM port (design §5, §10). Business logic depends only on these types.

Two levels:
- `ChatBackend`: one chat call to one provider (or a chain of providers). Returns raw text.
- `LlmClient`: a structured call. Validates the reply against a Pydantic schema, retries once,
  and returns `LlmSuccess` or `LlmFailure` — it never raises, so a workflow can always fail safe.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal, Protocol

from pydantic import BaseModel

Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class ChatMessage:
    role: Role
    content: str


@dataclass(frozen=True)
class RenderedPrompt:
    """A prompt file rendered with its variables. The ID and version go in the audit trail."""

    prompt_id: str
    version: int
    messages: tuple[ChatMessage, ...]


@dataclass(frozen=True)
class ChatReply:
    text: str
    provider: str
    model: str
    latency_ms: int
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class ProviderError(Exception):
    """A provider call failed. `retryable` means capacity (429, 5xx, timeout), not configuration."""

    def __init__(self, provider: str, message: str, *, retryable: bool, status: int | None) -> None:
        super().__init__(f"{provider}: {message}")
        self.provider = provider
        self.retryable = retryable
        self.status = status


class ProviderUnavailable(ProviderError):
    """Every configured provider failed with a capacity error."""

    def __init__(self, errors: Sequence[ProviderError]) -> None:
        detail = "; ".join(str(e) for e in errors) or "no providers configured"
        super().__init__("all", detail, retryable=True, status=None)
        self.errors = list(errors)


class ChatBackend(Protocol):
    def chat(
        self, messages: Sequence[ChatMessage], *, json_mode: bool, prompt_id: str
    ) -> ChatReply: ...


@dataclass(frozen=True)
class LlmSuccess[T: BaseModel]:
    value: T
    provider: str
    model: str
    prompt_id: str
    prompt_version: int
    attempts: int
    raw_outputs: list[str]
    latency_ms: int
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


FailureKind = Literal["parse_failure", "provider_error", "provider_unavailable"]


@dataclass(frozen=True)
class LlmFailure:
    kind: FailureKind
    reason: str
    prompt_id: str
    prompt_version: int
    attempts: int
    provider: str | None = None
    model: str | None = None
    raw_outputs: list[str] = field(default_factory=list)


class LlmClient(Protocol):
    def complete[T: BaseModel](
        self, prompt: RenderedPrompt, schema: type[T]
    ) -> LlmSuccess[T] | LlmFailure: ...
