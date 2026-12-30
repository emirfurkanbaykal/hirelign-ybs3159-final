"""Tests for RequirementMatch: its fields must agree with each other."""

from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.matching import RequirementMatch
from app.schemas.skill import Skill

REQUIREMENT = Skill(original="K8s", canonical="kubernetes", resolution="dictionary")
CANDIDATE = Skill(original="Kubernetes", canonical="kubernetes", resolution="dictionary")


def build(**fields: Any) -> RequirementMatch:
    base: dict[str, Any] = {"requirement": REQUIREMENT, "similarity": 0.0, "status": "missing"}
    return RequirementMatch.model_validate(base | fields)


def test_an_exact_match() -> None:
    match = build(candidate=CANDIDATE, similarity=1.0, status="matched", method="exact")

    assert match.candidate == CANDIDATE and match.method == "exact"


def test_a_semantic_match_and_a_close_miss() -> None:
    assert (
        build(candidate=CANDIDATE, similarity=0.9, status="matched", method="semantic").status
        == "matched"
    )
    assert build(candidate=CANDIDATE, similarity=0.4, status="missing", method="semantic").candidate


def test_nothing_to_compare() -> None:
    match = build(method="none")

    assert match.candidate is None and match.similarity == 0.0


@pytest.mark.parametrize(
    "fields",
    [
        {"method": "none", "candidate": CANDIDATE},
        {"method": "none", "similarity": 0.3},
        {"method": "none", "status": "matched"},
        {"method": "exact", "candidate": None, "similarity": 1.0, "status": "matched"},
        {"method": "exact", "candidate": CANDIDATE, "similarity": 0.9, "status": "matched"},
        {"method": "exact", "candidate": CANDIDATE, "similarity": 1.0, "status": "missing"},
        {"method": "semantic", "candidate": None, "similarity": 0.5},
        {"method": "semantic", "candidate": None, "similarity": 0.9, "status": "matched"},
        {"method": "other", "similarity": 0.0},
        {"method": "none", "status": "unknown"},
    ],
)
def test_fields_that_contradict_each_other_are_rejected(fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        build(**fields)


@pytest.mark.parametrize("similarity", [-0.01, 1.01, 5.0])
def test_a_similarity_outside_zero_to_one_is_rejected(similarity: float) -> None:
    with pytest.raises(ValidationError):
        build(candidate=CANDIDATE, similarity=similarity, method="semantic")


def test_a_match_cannot_be_changed_and_has_no_extra_fields() -> None:
    match = build(method="none")

    with pytest.raises(ValidationError):
        match.status = "matched"  # type: ignore[misc]
    with pytest.raises(ValidationError):
        build(method="none", score=1)


def test_a_judged_match_needs_a_candidate_and_a_matched_status() -> None:
    match = build(candidate=CANDIDATE, similarity=0.3, status="matched", method="judge")
    assert match.method == "judge" and match.similarity == 0.3  # the embedding similarity stays


@pytest.mark.parametrize(
    "fields",
    [
        {"method": "judge", "similarity": 0.3, "status": "matched"},  # no candidate
        {"method": "judge", "candidate": CANDIDATE, "similarity": 0.3, "status": "missing"},
    ],
)
def test_a_judged_match_that_contradicts_itself_is_refused(fields: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        build(**fields)
