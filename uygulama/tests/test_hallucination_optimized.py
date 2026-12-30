"""Tests for validating the model's OptimizedCV: the CV it claims, and the keywords it names."""

from typing import Any

import pytest

from app.core.optimization import HallucinationError
from app.schemas.cv import CV
from app.schemas.optimization import OptimizedBullet, OptimizedCV, OptimizedExperience
from app.services.hallucination import build_hallucination_validator, claimed_cv
from tests.optimization_samples import answer_dict, good_answer, rewrite_all, sample_cv

pytestmark = pytest.mark.anyio

V = build_hallucination_validator()
CV_ = sample_cv()


def changed(answer: OptimizedCV, edit: Any) -> OptimizedCV:
    data = answer.model_dump()
    edit(data)
    return OptimizedCV.model_validate(data)


async def problems(answer: OptimizedCV, cv: CV = CV_) -> list[tuple[str, str]]:
    return [(item.kind, item.value) for item in await V.find_optimized(cv, answer)]


# === claimed_cv: the CV the answer describes ==========================================


def test_the_claimed_cv_takes_text_and_names_from_the_answer_and_dates_from_the_original() -> None:
    answer = good_answer(CV_)

    claimed = claimed_cv(CV_, answer)

    assert (
        claimed.work_experience[0].bullet_points[0]
        == "Developed REST APIs in Python with FastAPI for 20 internal teams."
    )
    assert claimed.work_experience[0].start_date == CV_.work_experience[0].start_date == "2022-09"
    assert claimed.work_experience[0].end_date == CV_.work_experience[0].end_date == "Present"
    assert claimed.work_experience[1].end_date == CV_.work_experience[1].end_date == "2022-08"
    assert claimed.work_experience[0].company == "Globex Ltd"
    assert claimed.skills == CV_.skills and claimed.contact == CV_.contact


def test_the_claimed_cv_carries_a_company_the_model_changed() -> None:
    answer = changed(
        rewrite_all(CV_), lambda d: d["work_experience"][0].update(company="Globex Corporation")
    )

    assert claimed_cv(CV_, answer).work_experience[0].company == "Globex Corporation"


def test_an_invented_position_has_no_dates_and_no_original() -> None:
    extra = OptimizedExperience(source_index=9, company="Hooli", job_title="CEO")
    answer = rewrite_all(CV_).model_copy(
        update={"work_experience": [*rewrite_all(CV_).work_experience, extra]}
    )

    invented = claimed_cv(CV_, answer).work_experience[-1]

    assert (invented.company, invented.start_date, invented.end_date, invented.bullet_points) == (
        "Hooli",
        None,
        None,
        [],
    )


def test_a_position_without_bullets_in_the_answer_keeps_the_original_bullets() -> None:
    data = rewrite_all(CV_).model_dump()
    data["work_experience"][1]["bullet_points"] = []

    claimed = claimed_cv(CV_, OptimizedCV.model_validate(data))

    assert claimed.work_experience[1].bullet_points == CV_.work_experience[1].bullet_points


def test_a_missing_summary_keeps_the_original_and_the_original_is_never_changed() -> None:
    before = CV_.model_dump()

    claimed = claimed_cv(CV_, rewrite_all(CV_).model_copy(update={"summary": None}))
    claimed.work_experience[0].bullet_points.append("changed copy")

    assert claimed.summary == CV_.summary and CV_.model_dump() == before


def test_a_position_the_answer_names_nothing_for_is_skipped() -> None:
    nameless = OptimizedExperience(source_index=0)
    claimed = claimed_cv(CV_, OptimizedCV(work_experience=[nameless]))

    assert [p.company for p in claimed.work_experience] == [
        "Globex Ltd"
    ]  # the original's name, no claim


# === validate_optimized ===============================================================


async def test_a_faithful_and_a_tailored_answer_pass() -> None:
    await V.validate_optimized(CV_, rewrite_all(CV_))
    await V.validate_optimized(CV_, good_answer(CV_))


async def test_a_changed_company_or_title_in_the_answer_is_blocked() -> None:
    answer = changed(
        rewrite_all(CV_),
        lambda d: (
            d["work_experience"][0].update(company="Globex Corporation"),
            d["work_experience"][1].update(job_title="Staff Engineer"),
        ),
    )

    assert await problems(answer) == [
        ("company", "Globex Corporation"),
        ("job_title", "Staff Engineer"),
    ]


async def test_an_invented_position_in_the_answer_is_blocked() -> None:
    extra = OptimizedExperience(source_index=7, company="Hooli", job_title="CEO")
    answer = rewrite_all(CV_).model_copy(
        update={"work_experience": [*rewrite_all(CV_).work_experience, extra]}
    )

    assert ("company", "Hooli") in await problems(answer)


async def test_a_tool_a_number_or_a_year_in_a_rewritten_bullet_is_blocked() -> None:
    def spoil(data: dict[str, Any]) -> None:
        data["work_experience"][0]["bullet_points"][2][
            "text"
        ] = "Packaged services with Docker and Kafka in 2010, 80%."

    assert await problems(changed(rewrite_all(CV_), spoil)) == [
        ("tool", "Kafka"),
        ("date", "2010"),
        ("number", "80"),
    ]


async def test_a_new_tool_in_the_summary_is_blocked_and_no_summary_keeps_the_original() -> None:
    spoiled = rewrite_all(CV_).model_copy(
        update={"summary": "Backend developer who ships with Terraform."}
    )

    assert await problems(spoiled) == [("tool", "Terraform")]


async def test_a_keyword_the_candidate_does_not_have_is_blocked_where_it_is_claimed() -> None:
    def claim(data: dict[str, Any]) -> None:
        data["work_experience"][0]["bullet_points"][2]["keywords_used"] = ["Docker", "Kubernetes"]

    [item] = await V.find_optimized(CV_, changed(rewrite_all(CV_), claim))

    assert (item.kind, item.value) == ("skill", "Kubernetes")
    assert item.where == "work_experience[0].bullet_points[2].keywords_used"


async def test_a_keyword_in_another_name_of_a_skill_the_candidate_has_is_fine() -> None:
    cv = sample_cv(skills={"technical_skills": ["Python", "k8s"]})
    answer = changed(
        rewrite_all(cv),
        lambda d: d["work_experience"][0]["bullet_points"][2].update(keywords_used=["Kubernetes"]),
    )

    assert await problems(answer, cv) == []


async def test_validate_optimized_raises_with_the_exact_words() -> None:
    answer = changed(
        rewrite_all(CV_),
        lambda d: d["work_experience"][0]["bullet_points"][0].update(
            text="Built APIs using Zorbify."
        ),
    )

    with pytest.raises(HallucinationError) as error:
        await V.validate_optimized(CV_, answer)

    assert "term 'Zorbify'" in error.value.message


async def test_the_answer_for_a_cv_with_nothing_to_rewrite_passes() -> None:
    cv = sample_cv(
        summary=None, work_experience=[{"company": "Globex Ltd", "job_title": "Developer"}]
    )

    await V.validate_optimized(
        cv,
        OptimizedCV(
            work_experience=[
                OptimizedExperience(source_index=0, company="Globex Ltd", job_title="Developer")
            ]
        ),
    )
    assert answer_dict(OptimizedCV())["work_experience"] == []
    assert OptimizedBullet(text="x", source_bullets=[0]).keywords_used == []
