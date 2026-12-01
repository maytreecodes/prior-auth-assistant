"""Chunk, embed and store every `current` policy document (design §6.2). Re-ingesting replaces."""

from collections.abc import Sequence
from pathlib import Path

from sqlalchemy import Engine, delete, select, update
from sqlalchemy.orm import Session

from app.config import HYPHEN_KEEP_PREFIXES
from app.db.models import EMBEDDING_DIM, PolicyChunk, PolicyDocument
from app.ingest.chunking import Chunk, chunk_sections
from app.ingest.parsers import parse_document
from app.logging_setup import get_logger
from app.ports.embeddings import Embedder
from app.registry.catalog import Catalog
from app.registry.fingerprint import document_fingerprint

log = get_logger()
_BATCH = 64


def store_chunks(engine: Engine, embedder: Embedder, chunks: Sequence[Chunk]) -> None:
    """Replace the stored chunks of every document that appears in `chunks`."""
    if embedder.dim != EMBEDDING_DIM:
        raise ValueError(
            f"embedder produces {embedder.dim}-dim vectors; policy_chunks stores {EMBEDDING_DIM}"
        )
    doc_ids = {c.document_id for c in chunks}
    with Session(engine) as session, session.begin():
        session.execute(delete(PolicyChunk).where(PolicyChunk.document_id.in_(doc_ids)))
        for start in range(0, len(chunks), _BATCH):
            batch = chunks[start : start + _BATCH]
            vectors = embedder.embed_documents([c.text for c in batch])
            if any(len(v) != EMBEDDING_DIM for v in vectors):
                raise ValueError(f"embedder returned a vector that isn't {EMBEDDING_DIM}-dim")
            session.add_all(
                PolicyChunk(
                    id=c.id,
                    document_id=c.document_id,
                    section=c.section,
                    page=c.page,
                    seq=c.seq,
                    text=c.text,
                    embedding=v,
                )
                for c, v in zip(batch, vectors, strict=True)
            )


def _delete_chunks(engine: Engine, document_id: str) -> None:
    with Session(engine) as session, session.begin():
        session.execute(delete(PolicyChunk).where(PolicyChunk.document_id == document_id))


def _mark_hash_mismatch(engine: Engine, document_id: str) -> None:
    with Session(engine) as session, session.begin():
        session.execute(
            update(PolicyDocument)
            .where(PolicyDocument.id == document_id)
            .values(status="hash_mismatch")
        )
        session.execute(delete(PolicyChunk).where(PolicyChunk.document_id == document_id))


def ingest_documents(
    engine: Engine,
    embedder: Embedder,
    catalog: Catalog,
    policies_dir: Path,
    *,
    max_chars: int,
    overlap: int,
    hyphen_keep_prefixes: Sequence[str] = HYPHEN_KEEP_PREFIXES,
) -> dict[str, int]:
    """Ingest documents whose registry status is `current`. Returns chunk counts per document.

    The file is re-fingerprinted first, as the sync does (`registry/fingerprint.py`): one
    changed since the last sync is marked `hash_mismatch` and its chunks are removed, so
    tampered text can never be retrieved or cited. Documents that aren't current, or that
    parse to nothing, are left with no chunks.
    """
    with Session(engine) as session:
        rows = session.execute(
            select(PolicyDocument.id, PolicyDocument.sha256).where(
                PolicyDocument.status == "current"
            )
        ).all()
        expected = {row.id: row.sha256 for row in rows}
    counts: dict[str, int] = {}
    for doc in catalog.documents:
        if doc.id not in expected:
            _delete_chunks(engine, doc.id)
            continue
        path = policies_dir / doc.file
        if not path.is_file() or document_fingerprint(path, doc.format) != expected[doc.id]:
            log.warning("policy_document_changed_since_sync", document_id=doc.id)
            _mark_hash_mismatch(engine, doc.id)
            continue
        sections = parse_document(
            path,
            doc.format,
            exclude_sections=doc.exclude_sections,
            include_sections=doc.include_sections,
            hyphen_keep_prefixes=hyphen_keep_prefixes,
        )
        chunks = chunk_sections(doc.id, sections, max_chars=max_chars, overlap=overlap)
        if not chunks:
            log.warning("policy_document_empty", document_id=doc.id)
            _delete_chunks(engine, doc.id)
            continue
        store_chunks(engine, embedder, chunks)
        counts[doc.id] = len(chunks)
        log.info("policy_document_ingested", document_id=doc.id, chunks=len(chunks))
    return counts
