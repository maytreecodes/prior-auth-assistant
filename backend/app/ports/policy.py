"""Policy retrieval port (design §5, §6.2). RAG shows and verifies verbatim quotes; it never adds
criteria at runtime."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class PolicyChunk:
    id: str
    document_id: str
    section: str
    page: int | None
    text: str


@dataclass(frozen=True)
class RetrievedChunk:
    chunk: PolicyChunk
    score: float
    vector_rank: int | None
    keyword_rank: int | None
    similarity: float | None


class PolicyRetriever(Protocol):
    def search(
        self, query: str, *, document_ids: Sequence[str] | None = None, k: int = 5
    ) -> list[RetrievedChunk]: ...

    def get_chunk(self, chunk_id: str) -> PolicyChunk | None: ...
