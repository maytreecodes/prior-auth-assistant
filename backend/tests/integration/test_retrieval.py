"""Hybrid retrieval on a small synthetic corpus with the real local embedding model."""

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, text

from app.adapters.embeddings.local import LocalEmbedder
from app.adapters.rag.pg_retriever import PgPolicyRetriever
from app.ingest.chunking import Chunk
from app.ingest.ingest import store_chunks

pytestmark = pytest.mark.integration

CORPUS = {
    "pol-a": [
        (
            "Colorectal",
            "Pembrolizumab (J9271) is covered for colorectal cancer when the tumor is "
            "microsatellite instability-high (MSI-H) or mismatch repair deficient (dMMR).",
        ),
        (
            "Exclusions",
            "Coverage is excluded for members whose disease progressed while on PD-1 or "
            "PD-L1 inhibitor therapy.",
        ),
        ("Dosage", "Administer 200 mg intravenously every 3 weeks or 400 mg every 6 weeks."),
    ],
    "pol-b": [
        (
            "Preferred products",
            "Mvasi (bevacizumab-awwb) is the preferred oncology product. Avastin and "
            "Zirabev are non-preferred.",
        ),
    ],
}


@pytest.fixture(scope="module")
def embedder() -> LocalEmbedder:
    return LocalEmbedder()


@pytest.fixture
def retriever(clean_engine: Engine, embedder: LocalEmbedder) -> Iterator[PgPolicyRetriever]:
    with clean_engine.begin() as conn:
        for doc_id in CORPUS:
            conn.execute(
                text(
                    "INSERT INTO policy_documents (id, doc_type, title, local_file, format, status)"
                    " VALUES (:id, 'criteria_policy', :id, :id, 'html', 'current')"
                ),
                {"id": doc_id},
            )
    chunks = [
        Chunk(id=f"{doc}#{i}", document_id=doc, section=title, page=None, seq=0, text=body)
        for doc, items in CORPUS.items()
        for i, (title, body) in enumerate(items)
    ]
    store_chunks(clean_engine, embedder, chunks)
    yield PgPolicyRetriever(clean_engine, embedder, min_similarity=0.65)


def test_exact_code_query_hits_via_keyword_search(retriever: PgPolicyRetriever) -> None:
    results = retriever.search("J9271", k=3)
    assert results[0].chunk.id == "pol-a#0"
    assert results[0].keyword_rank == 1
    # the code alone is a weak vector match: keyword search is what finds it
    assert results[0].vector_rank is None


def test_msi_h_query_finds_the_msi_h_criterion(retriever: PgPolicyRetriever) -> None:
    assert retriever.search("MSI-H", k=3)[0].chunk.id == "pol-a#0"


def test_chunks_of_non_current_documents_are_never_returned(
    retriever: PgPolicyRetriever, clean_engine: Engine
) -> None:
    with clean_engine.begin() as conn:
        conn.execute(text("UPDATE policy_documents SET status='hash_mismatch' WHERE id='pol-b'"))
    assert all(r.chunk.document_id != "pol-b" for r in retriever.search("Mvasi preferred", k=5))
    assert retriever.get_chunk("pol-b#0") is None


def test_paraphrased_query_hits_via_vector_search(retriever: PgPolicyRetriever) -> None:
    # Shares almost no words with the chunk ("progressed while on PD-1 ... inhibitor therapy"),
    # so only vector search can find it. bge-small's margin is thin here (0.695 vs 0.678 on
    # 2026-11-29); a lay paraphrase ("got worse during earlier immunotherapy") did not separate.
    results = retriever.search("cancer grew while receiving a previous anti-PD-1 antibody", k=3)
    assert results[0].chunk.id == "pol-a#1"
    assert results[0].keyword_rank is None


def test_preferred_product_question(retriever: PgPolicyRetriever) -> None:
    results = retriever.search("Which bevacizumab product does the insurer prefer?", k=2)
    assert results[0].chunk.id == "pol-b#0"


def test_document_filter(retriever: PgPolicyRetriever) -> None:
    query = "Which bevacizumab product does the insurer prefer?"
    assert retriever.search(query, k=1)[0].chunk.document_id == "pol-b"
    results = retriever.search(query, document_ids=["pol-a"], k=5)
    assert results
    assert all(r.chunk.document_id == "pol-a" for r in results)


def test_unrelated_query_returns_nothing(retriever: PgPolicyRetriever) -> None:
    assert retriever.search("pizza delivery opening hours on weekends", k=3) == []


def test_empty_query_returns_nothing(retriever: PgPolicyRetriever) -> None:
    assert retriever.search("   ", k=3) == []


def test_get_chunk_returns_verbatim_text_or_none(retriever: PgPolicyRetriever) -> None:
    chunk = retriever.get_chunk("pol-b#0")
    assert chunk is not None
    assert chunk.text.startswith("Mvasi (bevacizumab-awwb) is the preferred")
    assert chunk.section == "Preferred products"
    assert retriever.get_chunk("pol-b#99") is None
