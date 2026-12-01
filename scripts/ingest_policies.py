"""Chunk, embed (locally) and store every `current` policy document (design §6.2).

Run from backend/ after sync_registry.py:  uv run python ../scripts/ingest_policies.py
Add `--search "query"` to try the hybrid retriever afterwards.
"""

import argparse
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from app.adapters.embeddings.local import LocalEmbedder  # noqa: E402
from app.adapters.rag.pg_retriever import PgPolicyRetriever  # noqa: E402
from app.config import REPO_ROOT, load_settings  # noqa: E402
from app.db.session import make_engine  # noqa: E402
from app.ingest.ingest import ingest_documents  # noqa: E402
from app.logging_setup import configure_logging  # noqa: E402
from app.registry.catalog import load_catalog  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--search", action="append", default=[], help="query to try afterwards")
    parser.add_argument("--skip-ingest", action="store_true")
    args = parser.parse_args()

    settings = load_settings()
    configure_logging(settings.log_file, console=False)
    engine = make_engine(settings.database_url)
    embedder = LocalEmbedder(settings.embeddings.model, settings.embeddings.dim)
    if not args.skip_ingest:
        counts = ingest_documents(
            engine,
            embedder,
            load_catalog(),
            REPO_ROOT / "data" / "policies",
            max_chars=settings.retrieval.chunk_chars,
            overlap=settings.retrieval.chunk_overlap,
            hyphen_keep_prefixes=settings.ingest.hyphen_keep_prefixes,
        )
        for doc_id, n in counts.items():
            print(f"  {n:4} chunks  {doc_id}")
    retriever = PgPolicyRetriever(
        engine,
        embedder,
        min_similarity=settings.retrieval.min_similarity,
        candidates=settings.retrieval.candidates,
    )
    for query in args.search:
        print(f"\n? {query}")
        for r in retriever.search(query, k=3):
            sim = f"{r.similarity:.2f}" if r.similarity is not None else "  - "
            print(
                f"  {r.score:.4f} sim={sim} kw={r.keyword_rank} {r.chunk.id}\n"
                f"      {r.chunk.text[:160]!r}"
            )


if __name__ == "__main__":
    main()
