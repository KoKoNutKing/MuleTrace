"""Local embeddings with multilingual-e5-small (design §7A, §9).

Chunks and questions MUST be embedded by the same model, with e5 prefixes:
"passage: " for chunks/findings at build time, "query: " for questions.
"""

from __future__ import annotations

import hashlib
import math
from typing import Any, Protocol


class Embedder(Protocol):
    dim: int

    def embed_query(self, text: str) -> list[float]: ...

    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...


class E5Embedder:
    def __init__(
        self,
        model: str = "intfloat/multilingual-e5-small",
        query_prefix: str = "query: ",
        passage_prefix: str = "passage: ",
    ) -> None:
        self.model_name = model
        self.query_prefix = query_prefix
        self.passage_prefix = passage_prefix
        self.dim = 384
        self._model: Any = None

    def _load(self) -> Any:
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name)
        return self._model

    def embed_query(self, text: str) -> list[float]:
        vec = self._load().encode(self.query_prefix + text, normalize_embeddings=True)
        return [float(x) for x in vec]

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        vecs = self._load().encode(
            [self.passage_prefix + t for t in texts], normalize_embeddings=True
        )
        return [[float(x) for x in v] for v in vecs]


class FakeEmbedder:
    """Deterministic bag-of-words hashing embedder for fast tests (tiny_kg fixture)."""

    def __init__(self, dim: int = 384) -> None:
        self.dim = dim

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        for word in text.lower().split():
            h = int(hashlib.md5(word.encode()).hexdigest(), 16)
            v[h % self.dim] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed_query(self, text: str) -> list[float]:
        return self._vec(text)

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [self._vec(t) for t in texts]
