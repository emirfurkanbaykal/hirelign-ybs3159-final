"""Test doubles for the embedding layer.

``FakeEmbeddingProvider`` returns exactly the vectors a test gives it and records every call.
``ToyMultilingualEmbedder`` is a tiny stand-in for a multilingual model: phrases with the same
meaning in Turkish and English get nearly the same vector, related phrases (two programming
languages, two front-end frameworks) get similar ones, everything else is unrelated. It lets the
unit tests check the *pipeline* (batching, caching, thresholds, guards). How good the real model
is at this is measured by the live evaluation, not here.
"""

import hashlib
from collections.abc import Mapping, Sequence

import numpy as np

from app.core.text import fold


class FakeEmbeddingProvider:
    """Returns the scripted vector of each text; records every call (the texts it was asked)."""

    model = "fake-embeddings"

    def __init__(
        self,
        vectors: Mapping[str, Sequence[float]] | None = None,
        *,
        error: Exception | None = None,
    ) -> None:
        self._vectors = {fold(text): list(vector) for text, vector in (vectors or {}).items()}
        self._error = error
        self.calls: list[list[str]] = []

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        if self._error is not None:
            raise self._error
        missing = [text for text in texts if fold(text) not in self._vectors]
        if missing:
            raise AssertionError(f"no vector scripted for {missing}")
        return [self._vectors[fold(text)] for text in texts]

    @property
    def asked(self) -> list[str]:
        """Every text of every call, in order."""
        return [text for call in self.calls for text in call]


DIMENSIONS = 64
# Concept name -> basis position. Words that share a concept share a direction.
_CONCEPTS = {
    "ai": 0,
    "preprocessing": 1,
    "python": 2,
    "java": 3,
    "language": 4,
    "react": 5,
    "angular": 6,
    "frontend": 7,
    "ml": 8,
    "datascience": 9,
    "analytics": 10,
    "turkish": 11,
}
# phrase -> {concept: weight}; looked up by the folded phrase (see ``_PHRASES`` below)
_RAW_PHRASES: dict[str, dict[str, float]] = {
    "yapay zeka uygulamaları": {"ai": 0.97, "turkish": 0.24},
    "artificial intelligence applications": {"ai": 1.0},
    "veri ön işleme": {"preprocessing": 0.95, "turkish": 0.31},
    "data preprocessing": {"preprocessing": 1.0},
    "veri temizleme ve hazırlama": {"preprocessing": 0.9, "turkish": 0.43},
    "python": {"python": 0.6, "language": 0.8},
    "java": {"java": 0.6, "language": 0.8},
    "react": {"react": 0.3, "frontend": 0.95},
    "angular": {"angular": 0.3, "frontend": 0.95},
    "acme ui kit": {"frontend": 0.97, "react": 0.1},
    "zeta ui kit": {"frontend": 0.97, "angular": 0.1},
    "machine learning": {"ml": 0.3, "datascience": 0.95},
    "data science": {"datascience": 0.95, "analytics": 0.3},
}


_PHRASES = {fold(phrase): weights for phrase, weights in _RAW_PHRASES.items()}


class ToyMultilingualEmbedder:
    """A deterministic toy model (see the module docstring). Unknown phrases are unrelated."""

    model = "toy-multilingual"

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [self._vector(text) for text in texts]

    @staticmethod
    def _vector(text: str) -> list[float]:
        folded = fold(text)
        weights = _PHRASES.get(folded)
        if weights is None:  # unknown: a fixed pseudo-random direction, unrelated to the rest
            seed = int.from_bytes(hashlib.blake2b(folded.encode(), digest_size=8).digest(), "big")
            return [float(value) for value in np.random.default_rng(seed).normal(size=DIMENSIONS)]
        vector = [0.0] * DIMENSIONS
        for concept, weight in weights.items():
            vector[_CONCEPTS[concept]] = weight
        return vector
