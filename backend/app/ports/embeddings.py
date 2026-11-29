"""Embeddings port (design §5). Production can swap in a hosted embedder under a BAA."""

from collections.abc import Sequence
from typing import Protocol


class Embedder(Protocol):
    @property
    def dim(self) -> int: ...

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...
