"""Embedding service: unit-length vectors for many texts, one provider call, with a cache.

``embed`` takes any number of texts and returns a matrix with one unit-length row per text, in
the same order. Texts that are already in the cache cost nothing; all the others, without
duplicates, go to the provider **together in one call**. Texts that differ only in case,
spacing or the Turkish ``i``/``ı`` share a vector.

Privacy: the texts are skill names; they are never logged. Log lines hold counts only.
"""

import logging
import time
from collections.abc import Sequence

import numpy as np
from numpy.typing import NDArray

from app.core.embeddings import EmbeddingProvider
from app.core.llm import LLMError
from app.core.text import fold
from app.services.embeddings.cache import EmbeddingCache
from app.services.embeddings.similarity import normalize_rows

logger = logging.getLogger(__name__)

DEFAULT_CACHE_SIZE = 5000


class EmbeddingService:
    """Embeds texts through a provider, remembering the vectors."""

    def __init__(self, provider: EmbeddingProvider, cache: EmbeddingCache | None = None) -> None:
        """Create the service.

        Args:
            provider: Where vectors come from.
            cache: Where they are remembered (a new cache of the default size if omitted).
        """
        self._provider = provider
        self._cache = cache if cache is not None else EmbeddingCache(DEFAULT_CACHE_SIZE)

    def _key(self, text: str) -> str:
        return f"{self._provider.model}\x00{fold(text)}"

    async def embed(self, texts: Sequence[str]) -> NDArray[np.float32]:
        """Unit-length vectors for ``texts``: a matrix of shape ``(len(texts), dimensions)``.

        Raises:
            ValueError: A text is blank.
            LLMError: The provider returned the wrong number of vectors, vectors of different
                lengths, or non-finite numbers. Nothing is cached then.
            LLMUnavailableError: The provider could not be reached.
            LLMConfigurationError: The provider rejected the request or the credentials.
        """
        if any(not text.strip() for text in texts):
            raise ValueError("texts must not be blank")
        if not texts:
            return np.zeros((0, 0), dtype=np.float32)

        started = time.perf_counter()
        keys = [self._key(text) for text in texts]
        # The vectors of THIS call are kept here, not re-read from the cache at the end: a call
        # with more distinct texts than the cache holds would otherwise lose rows to eviction.
        vectors: dict[str, NDArray[np.float32]] = {}
        missing: dict[str, str] = {}  # key -> the first wording; every distinct text once
        for key, text in zip(keys, texts, strict=True):
            if key in vectors or key in missing:
                continue
            cached = self._cache.get(key)
            if cached is not None:
                vectors[key] = cached
            else:
                missing[key] = text.strip()

        if missing:
            vectors.update(self._store(missing, await self._provider.embed(list(missing.values()))))

        matrix = np.vstack([vectors[key] for key in keys])
        logger.info(
            "embeddings texts=%d distinct=%d requested=%d duration_ms=%d",
            len(texts),
            len(vectors),
            len(missing),
            int((time.perf_counter() - started) * 1000),
        )
        return matrix

    async def warm_up(self, texts: Sequence[str]) -> None:
        """Embed ``texts`` ahead of time (for example common skills at startup)."""
        await self.embed(texts)

    def _store(
        self, missing: dict[str, str], vectors: list[list[float]]
    ) -> dict[str, NDArray[np.float32]]:
        """Check the provider's answer, remember the vectors and return them by key."""
        if len(vectors) != len(missing):
            raise LLMError(
                f"The embedding provider returned {len(vectors)} vectors for {len(missing)} texts"
            )
        try:
            matrix = normalize_rows(vectors)
        except ValueError:
            raise LLMError("The embedding provider returned unusable vectors") from None
        if matrix.shape[1] == 0:
            raise LLMError("The embedding provider returned empty vectors")
        stored: dict[str, NDArray[np.float32]] = {}
        for key, vector in zip(missing, matrix, strict=True):
            self._cache.put(key, vector)
            stored[key] = vector
        return stored
