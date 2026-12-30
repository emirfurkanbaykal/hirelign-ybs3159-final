"""Tests for the scoring result schema and for the CV evidence added to NormalizedCV."""

from typing import Any

import pytest
from pydantic import ValidationError

from app.core.exceptions import BaseAppException
from app.core.scoring import NoScorableRequirementsError, ScoringError
from app.schemas.cv import CV
from app.schemas.normalized import NormalizedCV
from app.schemas.scoring import ExperienceCheck, ScoreBreakdown, ScoringResult, SkillGap
from app.schemas.skill import Skill
from app.services.skills import HybridSkillNormalizer, SkillDictionary, normalize_cv

pytestmark = pytest.mark.anyio

NORMALIZER = HybridSkillNormalizer(SkillDictionary.bundled())
EXPERIENCE = {"required_years": 3, "found_years": 5.0, "verified": True, "multiplier": 1.0}
BREAKDOWN: dict[str, Any] = {
    "mandatory_total": 4,
    "mandatory_met": 3,
    "preferred_total": 2,
    "preferred_met": 1,
    "skill_score": 70.0,
    "critical_penalty": 10.0,
    "experience": EXPERIENCE,
    "ceiling_applied": False,
    "cap_applied": False,
    "raw_score": 60.0,
    "gaps": [
        {"requirement": "Kubernetes", "kind": "mandatory", "closest": "Docker", "similarity": 0.5}
    ],
}
RESULT: dict[str, Any] = {
    "score": 60,
    "missing_critical_skills": ["Kubernetes"],
    "improvable_points": ["Redis"],
    "rationale": "Score is 60%.",
    "breakdown": BREAKDOWN,
}


def build(**changes: Any) -> ScoringResult:
    return ScoringResult.model_validate(RESULT | changes)


def test_a_valid_result_has_exactly_the_documented_fields() -> None:
    result = build()

    assert (result.score, result.missing_critical_skills, result.improvable_points) == (
        60,
        ["Kubernetes"],
        ["Redis"],
    )
    assert set(ScoringResult.model_fields) == {
        "score",
        "missing_critical_skills",
        "improvable_points",
        "rationale",
        "breakdown",
    }


@pytest.mark.parametrize("score", [-1, 101, 50.5, "high", None])
def test_the_score_must_be_a_whole_number_from_zero_to_one_hundred(score: Any) -> None:
    with pytest.raises(ValidationError):
        build(score=score)


@pytest.mark.parametrize("score", [0, 1, 99, 100])
def test_the_edges_of_the_range_are_valid(score: int) -> None:
    assert build(score=score).score == score


def test_the_rationale_cannot_be_empty() -> None:
    with pytest.raises(ValidationError):
        build(rationale="")


def test_unknown_fields_are_rejected_and_the_result_cannot_be_changed() -> None:
    with pytest.raises(ValidationError):
        build(black_box_score=1)
    with pytest.raises(ValidationError):
        build().score = 99  # type: ignore[misc]


def test_the_result_survives_a_json_round_trip() -> None:
    result = build()

    assert ScoringResult.model_validate_json(result.model_dump_json()) == result


@pytest.mark.parametrize(
    "bad",
    [{"similarity": 1.5}, {"similarity": -0.1}, {"kind": "optional"}, {"unknown": 1}],
)
def test_a_gap_is_validated(bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        SkillGap.model_validate({"requirement": "x", "kind": "mandatory", "similarity": 0.0} | bad)


@pytest.mark.parametrize("multiplier", [-0.1, 1.1])
def test_the_experience_multiplier_stays_between_zero_and_one(multiplier: float) -> None:
    with pytest.raises(ValidationError):
        ExperienceCheck.model_validate(EXPERIENCE | {"multiplier": multiplier})


@pytest.mark.parametrize("field", ["mandatory_met", "critical_penalty", "skill_score", "raw_score"])
def test_the_breakdown_rejects_negative_numbers(field: str) -> None:
    with pytest.raises(ValidationError):
        ScoreBreakdown.model_validate(BREAKDOWN | {field: -1})


# === errors ===========================================================================


def test_scoring_errors_have_stable_codes_and_belong_to_the_hierarchy() -> None:
    error = NoScorableRequirementsError("nothing to score")

    assert (error.code, error.http_status) == ("scoring_no_requirements", 422)
    assert isinstance(error, ScoringError) and isinstance(error, BaseAppException)
    assert (ScoringError("x").code, ScoringError("x").http_status) == ("scoring_error", 422)


# === the evidence a CV offers =========================================================


def skill(name: str) -> Skill:
    return Skill(original=name, canonical=name.casefold(), resolution="unchanged")


def test_a_normalized_cv_can_still_be_built_without_additional_skills() -> None:
    cv = NormalizedCV(cv=CV(), technical_skills=[skill("python")], soft_skills=[])

    assert cv.additional_skills == [] and [item.canonical for item in cv.all_skills()] == ["python"]


def test_all_skills_lists_every_canonical_form_once_in_a_fixed_order() -> None:
    cv = NormalizedCV(
        cv=CV(),
        technical_skills=[skill("python"), skill("sql")],
        soft_skills=[skill("teamwork"), skill("python")],
        additional_skills=[skill("english"), skill("sql")],
    )

    assert [item.canonical for item in cv.all_skills()] == ["python", "sql", "teamwork", "english"]


async def test_languages_and_project_technologies_are_normalized_with_the_skills() -> None:
    cv = CV.model_validate(
        {
            "skills": {"technical_skills": ["Python"], "soft_skills": ["Takım Çalışması"]},
            "languages": [{"name": "İngilizce"}, {"name": "Türkçe"}],
            "projects": [
                {"name": "A", "technologies": ["K8s", "Docker"]},
                {"name": "B", "technologies": ["k8s"]},
            ],
        }
    )

    result = await normalize_cv(cv, NORMALIZER)

    assert [item.canonical for item in result.additional_skills] == [
        "english",
        "turkish",
        "kubernetes",
        "docker",
    ]
    assert [item.original for item in result.additional_skills][2] == "K8s"
    assert [item.canonical for item in result.all_skills()][:3] == ["python", "teamwork", "english"]


async def test_evidence_already_listed_as_a_skill_is_not_repeated() -> None:
    cv = CV.model_validate(
        {
            "skills": {"technical_skills": ["Docker"]},
            "projects": [{"name": "A", "technologies": ["docker", "Redis"]}],
        }
    )

    result = await normalize_cv(cv, NORMALIZER)

    assert [item.canonical for item in result.additional_skills] == ["redis"]


async def test_all_the_evidence_of_a_cv_goes_to_the_normalizer_in_one_batch() -> None:
    calls: list[list[str]] = []

    class Spy:
        async def normalize(self, skills: Any) -> list[Skill]:
            calls.append(list(skills))
            return await NORMALIZER.normalize(skills)

    cv = CV.model_validate(
        {
            "skills": {"technical_skills": ["JS"], "soft_skills": ["Teamwork"]},
            "languages": [{"name": "English"}],
            "projects": [{"name": "A", "technologies": ["Go"]}],
        }
    )

    await normalize_cv(cv, Spy())

    assert calls == [["JS", "Teamwork", "English", "Go"]]
