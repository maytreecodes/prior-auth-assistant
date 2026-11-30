"""`FakeLlm`: a scripted chat backend for unit tests, CI and the Playwright smoke test.

Replies are scripted per prompt ID and consumed in order. A reply can be text, a callable that
builds text from the messages, or a `ProviderError` to raise.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from app.ports.llm import ChatMessage, ChatReply, ProviderError

Scripted = str | ProviderError | Callable[[Sequence[ChatMessage]], str]


@dataclass(frozen=True)
class FakeCall:
    prompt_id: str
    messages: tuple[ChatMessage, ...]
    json_mode: bool


class FakeLlm:
    name = "fake"
    model = "fake-model"

    def __init__(self, script: Mapping[str, Sequence[Scripted]]) -> None:
        self._script = {k: list(v) for k, v in script.items()}
        self.calls: list[FakeCall] = []

    def chat(
        self, messages: Sequence[ChatMessage], *, json_mode: bool, prompt_id: str
    ) -> ChatReply:
        self.calls.append(FakeCall(prompt_id, tuple(messages), json_mode))
        queue = self._script.get(prompt_id)
        if not queue:
            raise ProviderError(
                self.name,
                f"no scripted reply left for prompt {prompt_id!r}",
                retryable=False,
                status=None,
            )
        item = queue.pop(0)
        if isinstance(item, ProviderError):
            raise item
        text = item(messages) if callable(item) else item
        return ChatReply(text=text, provider=self.name, model=self.model, latency_ms=0)
