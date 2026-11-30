"""In-memory policy retriever for tests and the demo without a database (design §5)."""

from collections.abc import Sequence

from app.ports.policy import PolicyChunk, PolicyDocumentInfo, RetrievedChunk


class MockPolicyRetriever:
    """Chunks are kept in the order given, which stands for document order."""

    def __init__(
        self, chunks: Sequence[PolicyChunk] = (), documents: Sequence[PolicyDocumentInfo] = ()
    ) -> None:
        self._chunks = tuple(chunks)
        self._documents = {d.id: d for d in documents}

    def search(
        self, query: str, *, document_ids: Sequence[str] | None = None, k: int = 5
    ) -> list[RetrievedChunk]:
        return []

    def get_chunk(self, chunk_id: str) -> PolicyChunk | None:
        return next((c for c in self._chunks if c.id == chunk_id), None)

    def document_chunks(self, document_id: str) -> list[PolicyChunk]:
        return [c for c in self._chunks if c.document_id == document_id]

    def document_info(self, document_id: str) -> PolicyDocumentInfo | None:
        return self._documents.get(document_id)
