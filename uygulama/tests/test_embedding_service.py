"""Tests for the embedding service: one provider call, a cache, unit-length vectors."""

import logging
from typing import Any

import numpy as np
import pytest

from app.core.llm import LLMError, LLMUnavailableError
from app.services.embeddings import EmbeddingCache, EmbeddingService
from tests.embedding_fakes import FakeEmbeddingProvider

pytestmark = pytest.mark.anyio

VECTORS = {"python": [3.0, 4.0], "java": [0.0, 5.0], "kubernetes": [1.0, 0.0], "docker": [1.0, 1.0]}


def make(provider: FakeEmbeddingProvider, size: int = 100) -> EmbeddingService:
    return EmbeddingService(provider, EmbeddingCache(size))


async def test_every_text_gets_a_unit_length_row_in_the_order_given() -> None:
    matrix = await make(FakeEmbeddingProvider(VECTORS)).embed(["python", "java", "kubernetes"])

    assert matrix.shape == (3, 2) and matrix.dtype == np.float32
    assert np.linalg.norm(matrix, axis=1) == pytest.approx([1.0, 1.0, 1.0], abs=1e-6)
    assert matrix[0].tolist() == pytest.approx([0.6, 0.8], abs=1e-6)
    assert matrix[1].tolist() == pytest.approx([0.0, 1.0], abs=1e-6)
    assert matrix[2].tolist() == pytest.approx([1.0, 0.0], abs=1e-6)


async def test_all_new_texts_go_to_the_provider_in_one_call() -> None:
    provider = FakeEmbeddingProvider(VECTORS)

    await make(provider).embed(["python", "java", "kubernetes", "docker"])

    assert provider.calls == [["python", "java", "kubernetes", "docker"]]


async def test_a_text_written_several_ways_is_asked_once_and_shares_one_vector() -> None:
    provider = FakeEmbeddingProvider(VECTORS)

    matrix = await make(provider).embed(["Python", "python", " PYTHON ", "java"])

    assert provider.calls == [["Python", "java"]]  # the first wording, trimmed
    assert matrix[0].tolist() == matrix[1].tolist() == matrix[2].tolist()
    assert matrix.shape[0] == 4


async def test_texts_that_differ_only_in_turkish_letters_case_share_a_vector() -> None:
    vectors = {"çalışma ilkesi": [1.0, 2.0]}
    provider = FakeEmbeddingProvider(vectors)

    matrix = await make(provider).embed(["Çalışma İlkesi", "ÇALIŞMA ILKESI"])

    assert len(provider.asked) == 1 and matrix[0].tolist() == matrix[1].tolist()


async def test_texts_are_sent_trimmed() -> None:
    provider = FakeEmbeddingProvider(VECTORS)

    await make(provider).embed(["  python \n"])

    assert provider.calls == [["python"]]


async def test_a_vector_that_is_already_known_is_not_asked_for_again() -> None:
    provider = FakeEmbeddingProvider(VECTORS)
    service = make(provider)
    await service.embed(["python", "java"])

    await service.embed(["python", "kubernetes"])

    assert provider.calls == [["python", "java"], ["kubernetes"]]


async def test_when_everything_is_known_there_is_no_provider_call_at_all() -> None:
    provider = FakeEmbeddingProvider(VECTORS)
    service = make(provider)
    first = await service.embed(["python", "java"])

    second = await service.embed(["java", "python"])

    assert len(provider.calls) == 1
    assert second[0].tolist() == first[1].tolist() and second[1].tolist() == first[0].tolist()


async def test_the_order_and_the_duplicates_of_the_input_are_kept() -> None:
    matrix = await make(FakeEmbeddingProvider(VECTORS)).embed(["java", "python", "java"])

    assert matrix.shape[0] == 3 and matrix[0].tolist() == matrix[2].tolist()
    assert matrix[0].tolist() != matrix[1].tolist()


async def test_warming_up_fills_the_cache() -> None:
    provider = FakeEmbeddingProvider(VECTORS)
    service = make(provider)

    await service.warm_up(["python", "java"])
    await service.embed(["python", "java"])

    assert len(provider.calls) == 1


async def test_a_call_with_more_distinct_texts_than_the_cache_holds_still_returns_every_row() -> (
    None
):
    vectors = {f"skill {n}": [float(n + 1), 1.0] for n in range(7)}
    service = make(FakeEmbeddingProvider(vectors), size=2)
    texts = [f"skill {n}" for n in range(7)]

    matrix = await service.embed(texts)

    assert matrix.shape == (7, 2)  # nothing lost to the cache's size limit
    for number in range(7):
        expected = np.array([number + 1.0, 1.0]) / np.linalg.norm([number + 1.0, 1.0])
        assert matrix[number].tolist() == pytest.approx(expected.tolist(), abs=1e-6)


async def test_the_cache_is_bounded_and_forgets_the_oldest_vector() -> None:
    provider = FakeEmbeddingProvider(VECTORS)
    service = make(provider, size=2)
    await service.embed(["python", "java"])
    await service.embed(["kubernetes"])  # "python" is forgotten

    await service.embed(["java", "kubernetes"])
    assert len(provider.calls) == 2  # both still remembered
    await service.embed(["python"])

    assert provider.calls[-1] == ["python"]


async def test_changing_the_returned_matrix_cannot_corrupt_the_cache() -> None:
    service = make(FakeEmbeddingProvider(VECTORS))
    matrix = await service.embed(["python"])

    matrix[0, 0] = 99.0
    again = await service.embed(["python"])

    assert again[0].tolist() == pytest.approx([0.6, 0.8], abs=1e-6)


async def test_vectors_of_different_models_are_never_mixed() -> None:
    cache = EmbeddingCache(100)
    first, second = FakeEmbeddingProvider({"python": [1.0, 0.0]}), FakeEmbeddingProvider(
        {"python": [0.0, 1.0]}
    )
    first.model, second.model = "model-a", "model-b"

    one = await EmbeddingService(first, cache).embed(["python"])
    two = await EmbeddingService(second, cache).embed(["python"])

    assert one[0].tolist() == [1.0, 0.0] and two[0].tolist() == [0.0, 1.0]
    assert len(first.calls) == len(second.calls) == 1


# --- input ----------------------------------------------------------------------------


@pytest.mark.parametrize("blank", ["", "   ", "\n"])
async def test_a_blank_text_is_a_programming_error_and_nothing_is_asked(blank: str) -> None:
    provider = FakeEmbeddingProvider(VECTORS)

    with pytest.raises(ValueError, match="must not be blank"):
        await make(provider).embed(["python", blank])

    assert provider.calls == []


async def test_no_texts_give_an_empty_matrix_without_a_call() -> None:
    provider = FakeEmbeddingProvider()

    matrix = await make(provider).embed([])

    assert matrix.shape == (0, 0) and provider.calls == []


# --- a provider that fails or misbehaves ----------------------------------------------


async def test_a_provider_error_passes_through_and_nothing_is_remembered() -> None:
    failing = FakeEmbeddingProvider(VECTORS, error=LLMUnavailableError("down"))
    cache = EmbeddingCache(100)

    with pytest.raises(LLMUnavailableError):
        await EmbeddingService(failing, cache).embed(["python", "java"])
    working = FakeEmbeddingProvider(VECTORS)
    await EmbeddingService(working, cache).embed(["python", "java"])

    assert len(cache) == 2 and working.calls == [["python", "java"]]


class RawProvider:
    """Returns exactly what it is given, however wrong."""

    model = "raw"

    def __init__(self, vectors: list[list[float]]) -> None:
        self._vectors = vectors

    async def embed(self, texts: Any) -> list[list[float]]:
        return self._vectors


@pytest.mark.parametrize(
    ("vectors", "message"),
    [
        ([[1.0, 2.0]], "returned 1 vectors for 2 texts"),
        ([[1.0, 2.0], [1.0, 2.0], [3.0, 4.0]], "returned 3 vectors for 2 texts"),
        ([[1.0, 2.0], [1.0, 2.0, 3.0]], "unusable vectors"),
        ([[1.0, float("nan")], [1.0, 2.0]], "unusable vectors"),
        ([[float("inf"), 1.0], [1.0, 2.0]], "unusable vectors"),
        ([[], []], "empty vectors"),
    ],
    ids=["too-few", "too-many", "ragged", "nan", "infinity", "empty"],
)
async def test_unusable_provider_answers_are_rejected_and_not_cached(
    vectors: list[list[float]], message: str
) -> None:
    cache = EmbeddingCache(100)

    with pytest.raises(LLMError, match=message):
        await EmbeddingService(RawProvider(vectors), cache).embed(["python", "java"])

    assert len(cache) == 0


# --- privacy --------------------------------------------------------------------------


async def test_the_texts_are_never_logged(
    caplog: pytest.LogCaptureFixture, log_stream: Any
) -> None:
    secret = "secret skill name 7431"
    provider = FakeEmbeddingProvider({secret: [1.0, 0.0], "python": [0.0, 1.0]})

    with caplog.at_level(logging.DEBUG):
        await make(provider).embed([secret, "python", "python"])

    output = log_stream.getvalue() + caplog.text
    assert "embeddings texts=3 distinct=2 requested=2" in output
    assert "secret" not in output and "python" not in output
