"""Hybrid retrieval over `policy_chunks`: pgvector cosine similarity + Postgres full-text search,
merged by reciprocal-rank fusion (design §6.2).

Keyword search matters because policies are full of exact codes ("J9271", "MSI-H"). A vector hit
only counts above `min_similarity`; with no keyword hit and no close vector hit the result is
empty. An empty result is not enough on its own to say "Not found in the policy" (G7): in-domain
but unrelated text still scores ~0.7 with bge-small on the real corpus, so callers restrict the
search to the covering policy and rely on the reviewed criteria list. Only chunks of `current`
(hash-verified) documents are ever returned.
"""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import Engine, bindparam, text

from app.ports.embeddings import Embedder
from app.ports.policy import PolicyChunk, PolicyDocumentInfo, RetrievedChunk

RRF_K = 60

_VECTOR_SQL = """
SELECT c.id, 1 - (c.embedding <=> CAST(:q AS vector)) AS similarity
FROM policy_chunks c JOIN policy_documents d ON d.id = c.document_id AND d.status = 'current'
WHERE (CAST(:docs AS text[]) IS NULL OR c.document_id = ANY(CAST(:docs AS text[])))
ORDER BY c.embedding <=> CAST(:q AS vector)
LIMIT :n
"""

_KEYWORD_SQL = """
SELECT c.id, ts_rank(c.tsv, query) AS rank
FROM policy_chunks c
JOIN policy_documents d ON d.id = c.document_id AND d.status = 'current',
     websearch_to_tsquery('english', :query) AS query
WHERE c.tsv @@ query
  AND (CAST(:docs AS text[]) IS NULL OR c.document_id = ANY(CAST(:docs AS text[])))
ORDER BY rank DESC, c.id
LIMIT :n
"""

_CHUNKS_SQL = text(
    "SELECT c.id, c.document_id, c.section, c.page, c.text FROM policy_chunks c"
    " JOIN policy_documents d ON d.id = c.document_id AND d.status = 'current'"
    " WHERE c.id IN :ids"
).bindparams(bindparam("ids", expanding=True))


_DOCUMENT_CHUNKS_SQL = text(
    "SELECT c.id, c.document_id, c.section, c.page, c.text FROM policy_chunks c"
    " JOIN policy_documents d ON d.id = c.document_id AND d.status = 'current'"
    " WHERE c.document_id = :doc ORDER BY c.seq"
)
_DOCUMENT_INFO_SQL = text(
    "SELECT id, version, url, retrieved FROM policy_documents"
    " WHERE id = :doc AND status = 'current'"
)


def _vector_literal(vector: Sequence[float]) -> str:
    return "[" + ",".join(f"{x:.7f}" for x in vector) + "]"


class PgPolicyRetriever:
    """Hybrid search plus document reads. `embedder` may be None for a caller that only reads
    a document's chunks (the case workflow), so the embedding model isn't loaded there."""

    def __init__(
        self,
        engine: Engine,
        embedder: Embedder | None,
        *,
        min_similarity: float,
        candidates: int = 20,
    ) -> None:
        self._engine = engine
        self._embedder = embedder
        self._min_similarity = min_similarity
        self._candidates = candidates

    def _load(self, ids: Sequence[str]) -> dict[str, PolicyChunk]:
        if not ids:
            return {}
        with self._engine.connect() as conn:
            rows = conn.execute(_CHUNKS_SQL, {"ids": list(ids)}).all()
        return {r.id: PolicyChunk(r.id, r.document_id, r.section, r.page, r.text) for r in rows}

    def search(
        self, query: str, *, document_ids: Sequence[str] | None = None, k: int = 5
    ) -> list[RetrievedChunk]:
        if not query.strip():
            return []
        if self._embedder is None:
            raise RuntimeError("PgPolicyRetriever.search needs an embedder")
        params: dict[str, Any] = {
            "docs": list(document_ids) if document_ids is not None else None,
            "n": self._candidates,
        }
        with self._engine.connect() as conn:
            vector_rows = conn.execute(
                text(_VECTOR_SQL),
                {**params, "q": _vector_literal(self._embedder.embed_query(query))},
            ).all()
            keyword_rows = conn.execute(text(_KEYWORD_SQL), {**params, "query": query}).all()

        similarity = {r.id: float(r.similarity) for r in vector_rows}
        vector_ranks = {
            r.id: i
            for i, r in enumerate(
                (r for r in vector_rows if r.similarity >= self._min_similarity), start=1
            )
        }
        keyword_ranks = {r.id: i for i, r in enumerate(keyword_rows, start=1)}
        scores: dict[str, float] = {}
        for ranks in (vector_ranks, keyword_ranks):
            for chunk_id, rank in ranks.items():
                scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (RRF_K + rank)
        top = sorted(scores, key=lambda cid: (-scores[cid], cid))[:k]
        chunks = self._load(top)
        return [
            RetrievedChunk(
                chunk=chunks[cid],
                score=scores[cid],
                vector_rank=vector_ranks.get(cid),
                keyword_rank=keyword_ranks.get(cid),
                similarity=similarity.get(cid),
            )
            for cid in top
            if cid in chunks
        ]

    def get_chunk(self, chunk_id: str) -> PolicyChunk | None:
        return self._load([chunk_id]).get(chunk_id)

    def document_chunks(self, document_id: str) -> list[PolicyChunk]:
        with self._engine.connect() as conn:
            rows = conn.execute(_DOCUMENT_CHUNKS_SQL, {"doc": document_id}).all()
        return [PolicyChunk(r.id, r.document_id, r.section, r.page, r.text) for r in rows]

    def document_info(self, document_id: str) -> PolicyDocumentInfo | None:
        with self._engine.connect() as conn:
            row = conn.execute(_DOCUMENT_INFO_SQL, {"doc": document_id}).first()
        if row is None:
            return None
        return PolicyDocumentInfo(row.id, row.version, row.url, row.retrieved)
