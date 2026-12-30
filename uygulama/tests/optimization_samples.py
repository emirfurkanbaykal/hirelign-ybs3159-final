"""Shared builders for the optimization tests: a CV, a job, its gaps and model answers."""

import copy
from collections.abc import Callable
from typing import Any

from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.optimization import OptimizedBullet, OptimizedCV, OptimizedExperience
from tests.cv_samples import complete_cv_payload

SUMMARY = "Backend developer with experience building Python APIs."
FIRST_BULLETS = [
    "Built REST APIs in Python with FastAPI, serving 20 internal teams.",
    "Cut report generation time from 12 minutes to 3 minutes by rewriting SQL queries.",
    "Packaged services with Docker.",
]
SECOND_BULLETS = [
    "Maintained internal REST APIs written in Python.",
    "Wrote unit tests with pytest.",
]


def sample_payload() -> dict[str, Any]:
    payload = copy.deepcopy(complete_cv_payload())  # a test may change it: never share state
    payload["summary"] = SUMMARY
    payload["work_experience"] = [
        {
            "company": "Globex Ltd",
            "job_title": "Backend Developer",
            "start_date": "2022-09",
            "end_date": "Present",
            "bullet_points": list(FIRST_BULLETS),
        },
        {
            "company": "Acme Corp",
            "job_title": "Junior Developer",
            "start_date": "2021-06",
            "end_date": "2022-08",
            "bullet_points": list(SECOND_BULLETS),
        },
        {
            "company": "Initech",
            "job_title": "Intern",
            "start_date": "2021-01",
            "end_date": "2021-05",
        },
    ]
    payload["skills"] = {
        "technical_skills": ["Python", "FastAPI", "PostgreSQL", "Docker"],
        "soft_skills": ["Teamwork"],
    }
    return payload


def sample_cv(**changes: Any) -> CV:
    return CV.model_validate(sample_payload() | changes)


def sample_job() -> JobPosting:
    return JobPosting(
        job_title="Backend Engineer",
        mandatory_skills=["Python", "FastAPI", "PostgreSQL", "Kubernetes"],
        preferred_skills=["Docker", "Terraform"],
        soft_skills=["Teamwork"],
        minimum_years_of_experience=3,
    )


MISSING_CRITICAL = ("Kubernetes",)
IMPROVABLE = ("Terraform",)


def rewrite_all(cv: CV, transform: Callable[[str], str] = lambda text: text) -> OptimizedCV:
    """A faithful answer: every bullet and the summary carried over (optionally transformed)."""
    return OptimizedCV(
        summary=transform(cv.summary) if cv.summary else None,
        work_experience=[
            OptimizedExperience(
                source_index=index,
                company=position.company,
                job_title=position.job_title,
                bullet_points=[
                    OptimizedBullet(text=transform(text), source_bullets=[number])
                    for number, text in enumerate(position.bullet_points)
                ],
            )
            for index, position in enumerate(cv.work_experience)
        ],
    )


def good_answer(cv: CV) -> OptimizedCV:
    """A realistic tailored answer for the sample CV: reworded, job keywords, nothing invented."""
    answer = rewrite_all(cv)
    first = answer.work_experience[0].bullet_points
    first[0] = OptimizedBullet(
        text="Developed REST APIs in Python with FastAPI for 20 internal teams.",
        source_bullets=[0],
        keywords_used=["Python", "FastAPI"],
    )
    first[1] = OptimizedBullet(
        text="Reduced report generation from 12 minutes to 3 minutes by rewriting SQL queries.",
        source_bullets=[1],
    )
    first[2] = OptimizedBullet(
        text="Packaged services with Docker.", source_bullets=[2], keywords_used=["Docker"]
    )
    return answer


def answer_dict(answer: OptimizedCV) -> dict[str, Any]:
    return answer.model_dump(mode="json")


def poisoned_answer(
    cv: CV, text: str = "Packaged services with Docker and Kafka.", *, one_sentence: bool = False
) -> OptimizedCV:
    """The good answer with what a hallucinating model returns.

    By default the summary and every bullet carry ``text``: nothing of the answer is worth
    keeping, so a rejection has to send the whole CV back. With ``one_sentence=True`` only one
    bullet is poisoned and the rest of the answer is good (S8-3: only that sentence may go back
    to the original).
    """
    data = answer_dict(good_answer(cv))
    if one_sentence:
        data["work_experience"][0]["bullet_points"][2]["text"] = text
        return OptimizedCV.model_validate(data)
    if data["summary"]:
        data["summary"] = text
    for position in data["work_experience"]:
        for bullet in position["bullet_points"]:
            bullet["text"] = text
            bullet["keywords_used"] = []
    return OptimizedCV.model_validate(data)


def first_bullet_with(cv: CV, addition: str) -> OptimizedCV:
    """A faithful rewrite of any CV with ``addition`` added to its first bullet."""
    data = rewrite_all(cv).model_dump()
    for position in data["work_experience"]:
        if position["bullet_points"]:
            position["bullet_points"][0]["text"] = (
                position["bullet_points"][0]["text"].rstrip(".") + " " + addition
            )
            break
    return OptimizedCV.model_validate(data)


def every_sentence_with(cv: CV, addition: str) -> OptimizedCV:
    """A faithful rewrite of any CV with ``addition`` added to the summary and every bullet.

    Nothing of it can be kept: a rejection has to send the whole CV back.
    """
    data = rewrite_all(cv).model_dump()
    if data["summary"]:
        data["summary"] = data["summary"].rstrip(".") + " " + addition
    for position in data["work_experience"]:
        for bullet in position["bullet_points"]:
            bullet["text"] = bullet["text"].rstrip(".") + " " + addition
    return OptimizedCV.model_validate(data)
