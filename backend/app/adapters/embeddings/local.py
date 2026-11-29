"""`LocalEmbedder`: an open-source embedding model run on the CPU with fastembed (design D7).

Default `BAAI/bge-small-en-v1.5` (384 dimensions). The model is cached in `~/.cache/fastembed`
after the first download, so later runs work offline. Nothing leaves the machine.
"""

from collections.abc import Sequence
from pathlib import Path

from fastembed import TextEmbedding

DEFAULT_MODEL = "BAAI/bge-small-en-v1.5"
DEFAULT_DIM = 384
DEFAULT_CACHE_DIR = Path.home() / ".cache" / "fastembed"


class LocalEmbedder:
    def __init__(
        self,
        model_name: str = DEFAULT_MODEL,
        dim: int = DEFAULT_DIM,
        cache_dir: Path = DEFAULT_CACHE_DIR,
    ) -> None:
        self._model = TextEmbedding(model_name=model_name, cache_dir=str(cache_dir))
        self._dim = dim

    @property
    def dim(self) -> int:
        return self._dim

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._model.passage_embed(list(texts))]

    def embed_query(self, text: str) -> list[float]:
        (vector,) = list(self._model.query_embed(text))
        result: list[float] = vector.tolist()
        return result
