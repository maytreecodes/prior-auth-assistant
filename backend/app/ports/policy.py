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
class PolicyDocumentInfo:
    """A document's source-register row: what a citation of it shows (design §6.3)."""

    id: str
    version: str | None
    url: str | None
    retrieved: str | None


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

    def document_chunks(self, document_id: str) -> list[PolicyChunk]:
        """Every chunk of a current document, in document order. Empty if it has none."""
        ...

    def document_info(self, document_id: str) -> PolicyDocumentInfo | None: ...
