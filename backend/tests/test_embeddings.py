import math

from app.adapters.embeddings.fake import HashEmbedder


def test_hash_embedder_is_deterministic_normalised_and_right_size() -> None:
    e = HashEmbedder(dim=16)
    a1, b = e.embed_documents(["alpha text", "beta text"])
    (a2,) = e.embed_documents(["alpha text"])
    assert a1 == a2
    assert a1 != b
    assert len(a1) == 16
    assert math.isclose(sum(x * x for x in a1), 1.0, rel_tol=1e-6)
    assert len(e.embed_query("alpha")) == 16


def test_hash_embedder_empty_list() -> None:
    assert HashEmbedder(dim=8).embed_documents([]) == []
