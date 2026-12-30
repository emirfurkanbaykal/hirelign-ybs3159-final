"""Embeddings and semantic matching services. Use the build_* factories."""

from app.services.embeddings.cache import EmbeddingCache
from app.services.embeddings.factory import (
    build_embedding_provider,
    build_embedding_service,
    build_semantic_matcher,
)
from app.services.embeddings.matcher import SemanticMatcher
from app.services.embeddings.service import EmbeddingService
from app.services.embeddings.similarity import (
    cosine_similarity,
    cosine_similarity_matrix,
    normalize_rows,
)

__all__ = [
    "EmbeddingCache",
    "EmbeddingService",
    "SemanticMatcher",
    "build_embedding_provider",
    "build_embedding_service",
    "build_semantic_matcher",
    "cosine_similarity",
    "cosine_similarity_matrix",
    "normalize_rows",
]
