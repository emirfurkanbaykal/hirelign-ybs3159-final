"""The projects are tailored like the positions, by the same rules (fictional data, no model).

A student's CV has one job and four projects: when only positions were rewritten, the strongest
part of the CV stayed as it was.
"""

import pytest

from app.core.optimization import HallucinationError
from app.schemas.cv import CV
from app.schemas.optimization import OptimizedBullet, OptimizedCV, OptimizedProject
from app.services.hallucination import build_hallucination_validator
from app.services.optimization.context import cv_context, gap_context
from app.services.optimization.guards import check_output
from app.services.optimization.merge import apply_optimization, has_text_to_rewrite
from app.services.optimization.preservation import preservation_check, summary_must_keep
from app.services.optimization.tailoring import TailoringService
from app.services.skills import SkillDictionary
from tests.optimization_samples import rewrite_all, sample_cv, sample_job
from tests.test_decision_engine import scoring_result

pytestmark = pytest.mark.anyio

VALIDATOR = build_hallucination_validator()
SCORING = scoring_result(70, ("Kubernetes",), ("Terraform",))
BULLETS = ["Built a dashboard in Python for 6000 customers.", "Wrote SQL queries for the reports."]


def student() -> CV:
    return sample_cv(
        projects=[
            {"name": "Shop Dashboard", "technologies": ["Python"], "bullet_points": BULLETS},
            {"name": "Notes", "description": "A small notes app."},
        ]
    )


def answer(cv: CV, *texts: str, name: str = "Shop Dashboard", index: int = 0) -> OptimizedCV:
    result = rewrite_all(cv)
    bullets = [OptimizedBullet(text=text, source_bullets=[n]) for n, text in enumerate(texts)]
    result.projects = [OptimizedProject(source_index=index, name=name, bullet_points=bullets)]
    return result


def problems(cv: CV, optimized: OptimizedCV) -> list[str]:
    return check_output(optimized, cv, sample_job(), SCORING, SkillDictionary.bundled())


class Scripted:
    def __init__(self, *answers: OptimizedCV) -> None:
        self.answers = list(answers)

    async def generate(self, *args: object, **kwargs: object) -> OptimizedCV:
        return self.answers.pop(0)


GOOD = ("Developed a Python dashboard for 6000 customers.", "Prepared SQL queries for the reports.")


async def test_a_project_is_rewritten_and_everything_else_of_it_stays() -> None:
    cv = student()
    result = await TailoringService(Scripted(answer(cv, *GOOD)), VALIDATOR, max_retries=0).tailor(
        cv, sample_job(), SCORING
    )
    assert result.status == "optimized" and result.fallback_items == 0
    assert result.cv.projects[0].bullet_points == list(GOOD)
    assert result.cv.projects[0].technologies == ["Python"]
    assert result.cv.projects[1] == cv.projects[1]


def test_an_answer_without_projects_leaves_them_alone() -> None:
    cv = student()
    assert problems(cv, rewrite_all(cv)) == []
    assert apply_optimization(cv, rewrite_all(cv)).projects == cv.projects


@pytest.mark.parametrize(
    ("optimized", "part"),
    [
        (("Ran Kubernetes for 6000 customers.", GOOD[1]), "mentions 'Kubernetes'"),
        (("Developed a dashboard for 9000 customers.", GOOD[1]), "contains number(s) 9000"),
        ((GOOD[0],), "original bullet point(s) [1] are not covered"),
    ],
)
def test_the_rules_of_positions_hold_for_projects(optimized: tuple[str, ...], part: str) -> None:
    cv = student()
    found = problems(cv, answer(cv, *optimized))
    assert any(item.startswith("projects[0]") and part in item for item in found)


async def test_a_renamed_or_invented_project_is_found() -> None:
    cv = student()
    assert problems(cv, answer(cv, *GOOD, name="Bank Dashboard"))
    with pytest.raises(HallucinationError):
        await VALIDATOR.validate_optimized(cv, answer(cv, *GOOD, name="Bank Dashboard"))
    assert problems(cv, answer(cv, *GOOD, index=7))
    with pytest.raises(HallucinationError):
        await VALIDATOR.validate_optimized(cv, answer(cv, *GOOD, name="Bank", index=7))


async def test_only_the_bad_sentence_of_a_project_goes_back() -> None:
    cv = student()
    bad = answer(cv, "Developed a dashboard with Kafka for 6000 customers.", GOOD[1])
    result = await TailoringService(Scripted(bad), VALIDATOR, max_retries=0).tailor(
        cv, sample_job(), SCORING
    )
    assert result.status == "optimized"
    assert result.cv.projects[0].bullet_points == [BULLETS[0], GOOD[1]]
    assert result.fallback_where == ("projects[0].bullet_points[0]",)


async def test_a_project_that_lost_a_number_goes_back_and_the_log_says_where(
    caplog: pytest.LogCaptureFixture,
) -> None:
    cv = student()
    lost = answer(cv, "Developed a Python dashboard for customers.", GOOD[1])
    with caplog.at_level("INFO"):
        result = await TailoringService(Scripted(lost), VALIDATOR, max_retries=0).tailor(
            cv, sample_job(), SCORING
        )
    assert result.cv.projects[0].bullet_points == BULLETS
    assert result.optimized is not None
    assert [b.text for b in result.optimized.projects[0].bullet_points] == BULLETS
    assert "where=projects[0]" in caplog.text
    assert "6000" not in caplog.text


def test_a_cv_with_only_project_bullets_can_be_tailored() -> None:
    assert has_text_to_rewrite(
        sample_cv(
            summary=None, work_experience=[], projects=[{"name": "Shop", "bullet_points": BULLETS}]
        )
    )


def test_the_model_sees_the_indexes_and_what_the_summary_must_keep() -> None:
    cv = student()
    cv.summary = "Python developer, 3 internships."
    shown = cv_context(cv)["projects"][0]
    assert shown["index"] == 0
    assert shown["bullet_points"][1] == {"index": 1, "text": BULLETS[1]}
    assert summary_must_keep(cv) == ["Python", "3"]
    assert gap_context([], [], summary_must_keep(cv))["summary_must_keep"] == ["Python", "3"]


def test_another_name_of_the_same_skill_keeps_the_summary() -> None:
    cv = student()
    cv.skills.technical_skills = ["PowerBI"]
    cv.summary = "Analyst who works with PowerBI."
    other = cv.model_copy(update={"summary": "Analyst who reports with Power BI."}, deep=True)
    gone = cv.model_copy(update={"summary": "Analyst who reports."}, deep=True)
    assert preservation_check(cv, other) == []
    assert [item.where for item in preservation_check(cv, gone)] == ["summary"]
