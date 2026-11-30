"""`MockRecordedLlm`: replies from a recordings file, for the Playwright smoke test (Task 14 AC6).

Each reply is keyed by a hash of the exact prompt (prompt ID and every message's role and
content), so a changed prompt can never reuse an old answer. A prompt that isn't recorded raises a
non-retryable provider error: the workflow then fails safe (human review or a template draft),
never an invented answer. Turned on only by `PRIOR_AUTH_RECORDED_LLM`; no network calls.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from pathlib import Path

from app.ports.llm import ChatMessage, ChatReply, ProviderError


class MockRecordedLlm:
    name = "recorded"
    model = "recorded"

    def __init__(self, recordings: Mapping[str, str]) -> None:
        self._recordings = dict(recordings)

    @classmethod
    def from_file(cls, path: Path) -> "MockRecordedLlm":
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"{path.name}: recordings must be a JSON object")
        return cls({str(k): str(v) for k, v in data.items()})

    @staticmethod
    def key(prompt_id: str, messages: Sequence[ChatMessage]) -> str:
        canonical = json.dumps([prompt_id, [[m.role, m.content] for m in messages]])
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def chat(
        self, messages: Sequence[ChatMessage], *, json_mode: bool, prompt_id: str
    ) -> ChatReply:
        reply = self._recordings.get(self.key(prompt_id, messages))
        if reply is None:
            raise ProviderError(
                self.name,
                f"no recorded reply for prompt {prompt_id!r}",
                retryable=False,
                status=None,
            )
        return ChatReply(text=reply, provider=self.name, model=self.model, latency_ms=0)
