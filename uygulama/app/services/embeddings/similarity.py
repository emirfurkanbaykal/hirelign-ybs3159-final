"""Cosine similarity of embedding vectors, fully vectorized with numpy.

Every function works on whole matrices: comparing 50 requirements with 400 CV items is one
matrix product, not 20,000 Python iterations. (A test checks that this module contains no
``for`` or ``while`` loop at all.)

Cosine similarity of two vectors is the dot product of their unit-length versions. It is
1.0 for the same direction, 0.0 for unrelated ones and negative for opposite ones. A similarity
score of a skill pair is reported from 0.0 to 1.0, so negative values are clipped to 0.0.
"""

from collections.abc import Sequence

import numpy as np
from numpy.typing import ArrayLike, NDArray

Vectors = NDArray[np.float32]


def as_matrix(vectors: ArrayLike) -> Vectors:
    """``vectors`` as a 2-D float32 matrix (one row per vector).

    Raises:
        ValueError: The input is not two-dimensional, or holds non-finite numbers.
    """
    matrix = np.asarray(vectors, dtype=np.float32)
    if matrix.ndim != 2:
        raise ValueError(
            f"expected a matrix with one vector per row, got {matrix.ndim} dimension(s)"
        )
    if not np.isfinite(matrix).all():
        raise ValueError("vectors must not contain NaN or infinity")
    return matrix


def normalize_rows(vectors: ArrayLike) -> Vectors:
    """Scale every row to length 1. A row of zeros stays zeros (it is similar to nothing)."""
    matrix = as_matrix(vectors)
    lengths = np.linalg.norm(matrix, axis=1, keepdims=True)
    unit: Vectors = np.divide(matrix, lengths, out=np.zeros_like(matrix), where=lengths > 0)
    return unit


def cosine_similarity_matrix(left: ArrayLike, right: ArrayLike) -> Vectors:
    """Similarity of every row of ``left`` with every row of ``right``, from 0.0 to 1.0.

    The result has shape ``(rows of left, rows of right)``.

    Raises:
        ValueError: The vectors of the two sides have different lengths.
    """
    first, second = normalize_rows(left), normalize_rows(right)
    if first.shape[0] == 0 or second.shape[0] == 0:
        return np.zeros((first.shape[0], second.shape[0]), dtype=np.float32)
    if first.shape[1] != second.shape[1]:
        raise ValueError(
            f"vectors of different length cannot be compared "
            f"({first.shape[1]} and {second.shape[1]})"
        )
    return np.clip(first @ second.T, 0.0, 1.0).astype(np.float32, copy=False)


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    """Similarity of two vectors, from 0.0 to 1.0."""
    return float(cosine_similarity_matrix([left], [right])[0, 0])
