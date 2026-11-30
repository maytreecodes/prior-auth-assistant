"""Where the workflow writes its audit trail (design §11: `agent_steps`, `case_transitions`,
`outbox`). `InMemoryRecorder` for unit tests; the database recorder is in `app/db/case_store.py`."""

from dataclasses import dataclass, field
from typing import Any, Protocol

from app.domain.state_machine import Transition


@dataclass(frozen=True)
class StepRecord:
    """One audited workflow step. `inputs` holds references (ids, codes), never chart text."""

    node: str
    inputs: dict[str, Any] = field(default_factory=dict)
    output: dict[str, Any] = field(default_factory=dict)
    provider: str | None = None
    model: str | None = None
    prompt_id: str | None = None
    prompt_version: int | None = None
    raw_output: str | None = None
    validation: str | None = None
    confidence: str | None = None
    score: float | None = None
    latency_ms: int | None = None
    retrieved_chunk_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class OutboxDraft:
    kind: str  # "document_request" | "care_team_note"
    recipient: str
    subject: str
    body: str
    drug_id: str
    status: str = "draft"  # sent only by a coordinator (PRD FR-10/FR-11)
    generated_by: str = "llm"  # or "template" when the model failed


class Recorder(Protocol):
    def step(self, case_id: str, record: StepRecord) -> None: ...

    def transition(self, case_id: str, record: Transition) -> None: ...

    def add_outbox(self, case_id: str, draft: OutboxDraft) -> None: ...

    def clear_drafts(self, case_id: str) -> None:
        """Remove unsent drafts before a (re-)run, so a retry never duplicates a request."""
        ...


@dataclass
class InMemoryRecorder:
    steps: list[StepRecord] = field(default_factory=list)
    transitions: list[Transition] = field(default_factory=list)
    outbox: list[OutboxDraft] = field(default_factory=list)

    def step(self, case_id: str, record: StepRecord) -> None:
        self.steps.append(record)

    def transition(self, case_id: str, record: Transition) -> None:
        self.transitions.append(record)

    def add_outbox(self, case_id: str, draft: OutboxDraft) -> None:
        self.outbox.append(draft)

    def clear_drafts(self, case_id: str) -> None:
        self.outbox = [d for d in self.outbox if d.status != "draft"]
