"""Tests for the vectorized cosine similarity and the embedding cache."""

import ast
import time
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from app.services.embeddings import (
    EmbeddingCache,
    cosine_similarity,
    cosine_similarity_matrix,
    normalize_rows,
)
from app.services.embeddings.similarity import as_matrix

ROOT = Path(__file__).resolve().parent.parent


# === cosine similarity ==================================================================


def test_the_same_vector_has_a_similarity_of_one() -> None:
    assert cosine_similarity([0.3, -0.2, 0.9], [0.3, -0.2, 0.9]) == pytest.approx(1.0, abs=1e-6)


def test_the_same_direction_at_another_length_is_still_one() -> None:
    assert cosine_similarity([1.0, 2.0, 3.0], [10.0, 20.0, 30.0]) == pytest.approx(1.0, abs=1e-6)


def test_vectors_at_a_right_angle_have_a_similarity_of_zero() -> None:
    assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == 0.0


def test_opposite_vectors_are_clipped_to_zero_not_reported_as_minus_one() -> None:
    assert cosine_similarity([1.0, 0.0], [-1.0, 0.0]) == 0.0


def test_a_known_angle_gives_its_cosine() -> None:
    assert cosine_similarity([1.0, 0.0], [0.6, 0.8]) == pytest.approx(0.6, abs=1e-6)
    assert cosine_similarity([1.0, 1.0], [1.0, 0.0]) == pytest.approx(2**-0.5, abs=1e-6)


def test_a_vector_of_zeros_is_similar_to_nothing_not_an_error() -> None:
    assert cosine_similarity([0.0, 0.0], [1.0, 1.0]) == 0.0
    assert cosine_similarity([0.0, 0.0], [0.0, 0.0]) == 0.0


def test_the_matrix_holds_every_pair_in_the_right_place() -> None:
    left = [[1.0, 0.0], [0.0, 1.0], [1.0, 1.0]]
    right = [[1.0, 0.0], [0.0, 2.0]]

    result = cosine_similarity_matrix(left, right)

    assert result.shape == (3, 2)
    assert result.dtype == np.float32
    expected = [[1.0, 0.0], [0.0, 1.0], [2**-0.5, 2**-0.5]]
    assert result == pytest.approx(np.array(expected), abs=1e-6)


def test_the_matrix_equals_the_pair_by_pair_result() -> None:
    generator = np.random.default_rng(7)
    left, right = generator.normal(size=(8, 16)), generator.normal(size=(5, 16))

    matrix = cosine_similarity_matrix(left, right)

    for row in range(8):
        for column in range(5):
            assert matrix[row, column] == pytest.approx(
                max(0.0, cosine_similarity(left[row].tolist(), right[column].tolist())), abs=1e-6
            )


def test_every_similarity_lies_between_zero_and_one() -> None:
    generator = np.random.default_rng(1)

    matrix = cosine_similarity_matrix(
        generator.normal(size=(40, 32)), generator.normal(size=(60, 32))
    )

    assert matrix.min() >= 0.0 and matrix.max() <= 1.0


@pytest.mark.parametrize(("rows_left", "rows_right"), [(0, 3), (3, 0), (0, 0)])
def test_an_empty_side_gives_an_empty_matrix(rows_left: int, rows_right: int) -> None:
    left = np.ones((rows_left, 4)) if rows_left else np.zeros((0, 0))
    right = np.ones((rows_right, 4)) if rows_right else np.zeros((0, 0))

    assert cosine_similarity_matrix(left, right).shape == (rows_left, rows_right)


def test_vectors_of_different_lengths_cannot_be_compared() -> None:
    with pytest.raises(ValueError, match="different length"):
        cosine_similarity_matrix([[1.0, 2.0]], [[1.0, 2.0, 3.0]])


@pytest.mark.parametrize(
    "bad",
    [[1.0, 2.0, 3.0], [[[1.0]]], [[1.0, float("nan")]], [[float("inf"), 1.0]]],
    ids=["one-dimensional", "three-dimensional", "nan", "infinity"],
)
def test_input_that_is_not_a_clean_matrix_is_rejected(bad: object) -> None:
    with pytest.raises(ValueError):
        as_matrix(bad)  # type: ignore[arg-type]


def test_normalized_rows_have_length_one_and_zero_rows_stay_zero() -> None:
    result = normalize_rows([[3.0, 4.0], [0.0, 0.0], [0.0, 5.0]])

    assert np.linalg.norm(result, axis=1) == pytest.approx([1.0, 0.0, 1.0])
    assert result[0].tolist() == pytest.approx([0.6, 0.8])


def test_the_input_is_never_modified() -> None:
    original = np.array([[3.0, 4.0]], dtype=np.float32)
    snapshot = original.copy()

    normalize_rows(original)
    cosine_similarity_matrix(original, original)

    assert (original == snapshot).all()


# --- performance: vectorized, no Python loops -----------------------------------------


def test_the_similarity_module_has_no_python_loops() -> None:
    tree = ast.parse(
        (ROOT / "app" / "services" / "embeddings" / "similarity.py").read_text("utf-8")
    )

    loops = [
        node for node in ast.walk(tree) if isinstance(node, ast.For | ast.While | ast.comprehension)
    ]
    assert loops == []


def test_a_large_comparison_is_one_fast_matrix_product() -> None:
    generator = np.random.default_rng(3)
    left = generator.normal(size=(200, 1536)).astype(np.float32)
    right = generator.normal(size=(2000, 1536)).astype(np.float32)

    started = time.perf_counter()
    matrix = cosine_similarity_matrix(left, right)
    seconds = time.perf_counter() - started

    assert matrix.shape == (200, 2000)
    assert seconds < 2.0  # 400,000 pairs; a nested Python loop would take far longer


# === the cache ==========================================================================


def vector(*values: float) -> NDArray[np.float32]:
    return np.array(values, dtype=np.float32)


def test_a_stored_vector_comes_back() -> None:
    cache = EmbeddingCache(10)
    cache.put("python", vector(1.0, 2.0))

    stored = cache.get("python")

    assert stored is not None and stored.tolist() == [1.0, 2.0]
    assert "python" in cache and len(cache) == 1


def test_an_unknown_key_gives_none() -> None:
    assert EmbeddingCache(10).get("nothing") is None


def test_the_least_recently_used_vector_is_forgotten_first() -> None:
    cache = EmbeddingCache(2)
    cache.put("a", vector(1.0))
    cache.put("b", vector(2.0))
    assert cache.get("a") is not None  # "a" is now more recent than "b"

    cache.put("c", vector(3.0))

    assert "b" not in cache and "a" in cache and "c" in cache and len(cache) == 2


def test_putting_a_key_again_replaces_it_and_keeps_the_size() -> None:
    cache = EmbeddingCache(2)
    cache.put("a", vector(1.0))
    cache.put("a", vector(9.0))

    stored = cache.get("a")

    assert len(cache) == 1 and stored is not None and stored.tolist() == [9.0]


def test_stored_vectors_cannot_be_changed_by_anyone() -> None:
    cache = EmbeddingCache(10)
    original = vector(1.0, 2.0)
    cache.put("a", original)

    original[0] = 99.0  # the caller's array is not the cache's array
    stored = cache.get("a")

    assert stored is not None and stored.tolist() == [1.0, 2.0]
    with pytest.raises(ValueError, match="read-only"):
        stored[0] = 5.0


def test_clear_forgets_everything() -> None:
    cache = EmbeddingCache(10)
    cache.put("a", vector(1.0))

    cache.clear()

    assert len(cache) == 0 and cache.get("a") is None


@pytest.mark.parametrize("size", [0, -1])
def test_a_cache_needs_room_for_at_least_one_vector(size: int) -> None:
    with pytest.raises(ValueError, match="at least 1"):
        EmbeddingCache(size)
