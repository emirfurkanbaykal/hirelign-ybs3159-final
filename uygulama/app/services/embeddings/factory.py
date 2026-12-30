"""Builds the embedding service and the semantic matcher from application settings.

The OpenAI adapter is imported lazily, so code that only uses the interfaces (or this factory)
never loads the OpenAI SDK until a provider is actually created. Build the service **once** and
share it: its cache is what saves the API calls.
"""

from app.core.config import Settings
from app.core.embeddings import EmbeddingProvider
from app.services.embeddings.cache import EmbeddingCache
from app.services.embeddings.matcher import SemanticMatcher
from app.services.embeddings.service import EmbeddingService


def build_embedding_provider(settings: Settings) -> EmbeddingProvider:
    """Create the embedding provider.

    Raises:
        LLMConfigurationError: If its credentials are missing.
    """
    from app.services.embeddings.openai_provider import OpenAIEmbeddingProvider

    return OpenAIEmbeddingProvider.from_settings(settings)


def build_embedding_service(
    settings: Settings, provider: EmbeddingProvider | None = None
) -> EmbeddingService:
    """Create the embedding service (with a cache of ``EMBEDDING_CACHE_SIZE`` vectors)."""
    return EmbeddingService(
        provider if provider is not None else build_embedding_provider(settings),
        EmbeddingCache(settings.embedding_cache_size),
    )


def build_semantic_matcher(
    settings: Settings, provider: EmbeddingProvider | None = None
) -> SemanticMatcher:
    """Create the matcher with ``SEMANTIC_MATCH_THRESHOLD`` around a new embedding service."""
    return SemanticMatcher(
        build_embedding_service(settings, provider),
        threshold=settings.semantic_match_threshold,
    )
