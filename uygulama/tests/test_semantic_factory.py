"""Tests for the factories and the settings of semantic matching."""

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.matching import RequirementMatcher
from app.schemas.skill import Skill
from app.services.embeddings import (
    EmbeddingService,
    SemanticMatcher,
    build_embedding_service,
    build_semantic_matcher,
)
from tests.embedding_fakes import FakeEmbeddingProvider, ToyMultilingualEmbedder

pytestmark = pytest.mark.anyio


def skill(text: str) -> Skill:
    return Skill(original=text, canonical=text.casefold(), resolution="unchanged")


async def test_the_matcher_uses_the_threshold_of_the_settings(settings: Settings) -> None:
    provider = FakeEmbeddingProvider({"alpha topic": [1.0, 0.0], "beta topic": [0.6, 0.8]})
    strict = settings.model_copy(update={"semantic_match_threshold": 0.7})
    lenient = settings.model_copy(update={"semantic_match_threshold": 0.5})

    [missing] = await build_semantic_matcher(strict, provider).match(
        [skill("alpha topic")], [skill("beta topic")]
    )
    [matched] = await build_semantic_matcher(lenient, provider).match(
        [skill("alpha topic")], [skill("beta topic")]
    )

    assert (missing.status, matched.status) == ("missing", "matched")


async def test_the_matcher_is_built_around_the_given_provider(settings: Settings) -> None:
    matcher = build_semantic_matcher(settings, ToyMultilingualEmbedder())

    [result] = await matcher.match([skill("Data Preprocessing")], [skill("Veri Ön İşleme")])

    assert isinstance(matcher, SemanticMatcher) and isinstance(matcher, RequirementMatcher)
    assert result.status == "matched"


async def test_the_cache_size_of_the_settings_is_applied(settings: Settings) -> None:
    provider = FakeEmbeddingProvider({"a": [1.0, 0.0], "b": [0.0, 1.0], "c": [1.0, 1.0]})
    service = build_embedding_service(
        settings.model_copy(update={"embedding_cache_size": 2}), provider
    )

    await service.embed(["a", "b"])
    await service.embed(["c"])  # "a" is forgotten
    await service.embed(["b", "c"])
    await service.embed(["a"])

    assert provider.calls == [["a", "b"], ["c"], ["a"]]


def test_the_embedding_service_is_built_without_a_provider_only_with_a_key(
    settings: Settings,
) -> None:
    with pytest.raises(Exception, match="OPENAI_API_KEY"):
        build_embedding_service(settings)
    keyed = settings.model_copy(update={"openai_api_key": SecretStr("sk-test-not-a-real-key")})

    assert isinstance(build_embedding_service(keyed), EmbeddingService)
