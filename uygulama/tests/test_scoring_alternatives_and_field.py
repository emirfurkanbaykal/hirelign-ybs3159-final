"""Issue #2: "Python, Java vb." is one requirement, and the field of study is scored.

Before, every option of "Python, Java vb." was a separate mandatory skill (a Python developer
missed "Java" and was capped under green), and "Bilgisayar Mühendisliği veya ilgili bölümler"
was shown but never scored.
"""

from typing import Any

import pytest

from app.core.scoring import Language
from app.schemas.cv import CV
from app.schemas.job_posting import FieldOfStudy, JobPosting, SkillAlternatives
from app.services.scoring import ScoringService
from tests.test_scoring_judge import RecordingJudge
from tests.test_scoring_service import AS_OF, JOB_ANYONE, normalized, toy_matcher

pytestmark = pytest.mark.anyio


def cv_of(skills: list[str], *studied: str) -> CV:
    education = [
        {"institution": "ODTÜ", "degree": "Lisans", "field_of_study": field} for field in studied
    ]
    return CV.model_validate(
        {
            "skills": {"technical_skills": skills},
            "work_experience": [JOB_ANYONE],
            "education": education,
        }
    )


async def score(job: JobPosting, cv: CV, judge: Any = None, language: Language = "tr") -> Any:
    service = ScoringService(toy_matcher(), judge=judge)
    return await service.score(*await normalized(job, cv), as_of=AS_OF, language=language)


# === the schema repairs what the model gets wrong ==============================================


def test_a_group_keeps_only_listed_skills_and_needs_a_choice() -> None:
    job = JobPosting(
        mandatory_skills=["Python", "Java", "SQL"],
        skill_alternatives=[
            SkillAlternatives(options=["Python", "Java", "Go"], open_ended=False),
            SkillAlternatives(options=["SQL", "Rust"], open_ended=False),  # Rust is not listed
            SkillAlternatives(options=["SQL"], open_ended=True),  # "SQL vb.": still a choice
        ],
    )

    assert [group.options for group in job.skill_alternatives] == [["Python", "Java"], ["SQL"]]


def test_a_field_of_study_without_a_short_field_is_dropped() -> None:
    job = JobPosting(
        mandatory_skills=["Python"],
        field_of_study=FieldOfStudy(fields=["x" * 81], related_accepted=True, required=True),
    )

    assert job.field_of_study is None


# === option groups ============================================================================


async def test_one_option_of_a_group_meets_the_requirement() -> None:
    job = JobPosting(
        mandatory_skills=["Python", "Java", "SQL"],
        skill_alternatives=[SkillAlternatives(options=["Python", "Java"], open_ended=True)],
    )

    result = await score(job, cv_of(["Python", "SQL"]))

    assert result.breakdown.mandatory_total == 2  # the group and SQL
    assert result.breakdown.mandatory_met == 2 and result.missing_critical_skills == []
    assert result.score >= 80


async def test_without_the_group_the_same_cv_was_held_under_green() -> None:
    job = JobPosting(mandatory_skills=["Python", "Java", "SQL"])

    result = await score(job, cv_of(["Python", "SQL"]))

    assert result.missing_critical_skills == ["Java"] and result.score < 80


async def test_a_group_with_no_option_met_is_named_with_all_its_options() -> None:
    job = JobPosting(
        mandatory_skills=["Python", "Java", "SQL"],
        skill_alternatives=[SkillAlternatives(options=["Python", "Java"], open_ended=True)],
    )

    turkish = await score(job, cv_of(["SQL"]))
    english = await score(job, cv_of(["SQL"]), language="en")

    assert turkish.missing_critical_skills == ["Python / Java veya benzeri"]
    assert english.missing_critical_skills == ["Python / Java or similar"]


async def test_an_open_group_lets_the_judge_accept_a_similar_skill() -> None:
    job = JobPosting(
        mandatory_skills=["Python", "Java"],
        skill_alternatives=[SkillAlternatives(options=["Python", "Java"], open_ended=True)],
    )
    judge = RecordingJudge({"options:python / java veya benzeri": "c#"})

    result = await score(job, cv_of(["C#"]), judge=judge)

    assert result.breakdown.mandatory_met == 1 and result.missing_critical_skills == []
    assert judge.calls[0][0] == ["options:python / java veya benzeri"]


async def test_a_group_with_a_mandatory_option_is_mandatory() -> None:
    job = JobPosting(
        mandatory_skills=["Java"],
        preferred_skills=["Kotlin"],
        skill_alternatives=[SkillAlternatives(options=["Kotlin", "Java"], open_ended=False)],
    )

    result = await score(job, cv_of(["Kotlin"]))

    assert result.breakdown.mandatory_total == 1 and result.breakdown.mandatory_met == 1
    assert result.breakdown.preferred_total == 0


# === the field of study =======================================================================


def study(*fields: str, related: bool = True, required: bool = True) -> FieldOfStudy:
    return FieldOfStudy(fields=list(fields), related_accepted=related, required=required)


async def test_the_same_department_meets_the_field_of_study() -> None:
    job = JobPosting(mandatory_skills=["Python"], field_of_study=study("Bilgisayar Mühendisliği"))

    result = await score(job, cv_of(["Python"], "Bilgisayar Mühendisliği"))

    assert result.breakdown.mandatory_total == 2 and result.breakdown.mandatory_met == 2


async def test_a_related_department_is_accepted_by_the_judge_when_the_posting_allows_it() -> None:
    job = JobPosting(mandatory_skills=["Python"], field_of_study=study("Bilgisayar Mühendisliği"))
    label = "field_of_study:bölüm: bilgisayar mühendisliği veya ilgili bir bölüm"
    judge = RecordingJudge({label: "yazılım mühendisliği"})

    result = await score(job, cv_of(["Python"], "Yazılım Mühendisliği"), judge=judge)

    assert result.breakdown.mandatory_met == 2 and result.missing_critical_skills == []


async def test_a_closed_field_of_study_is_not_given_to_the_judge() -> None:
    job = JobPosting(
        mandatory_skills=["Python"],
        field_of_study=study("Bilgisayar Mühendisliği", related=False),
    )
    judge = RecordingJudge({})

    result = await score(job, cv_of(["Python"], "Tarih"), judge=judge)

    assert result.missing_critical_skills == ["Bölüm: Bilgisayar Mühendisliği"]
    assert all("bölüm" not in name for call in judge.calls for name in call[0])


async def test_a_cv_without_education_misses_a_required_field_and_says_which() -> None:
    job = JobPosting(
        mandatory_skills=["Python"],
        field_of_study=study("Computer Science", required=True),
    )

    result = await score(job, cv_of(["Python"]), language="en")

    assert result.missing_critical_skills == ["Field of study: Computer Science or a related field"]


async def test_a_preferred_field_of_study_is_a_plus_not_a_gate() -> None:
    job = JobPosting(
        mandatory_skills=["Python"],
        field_of_study=study("Bilgisayar Mühendisliği", required=False),
    )

    result = await score(job, cv_of(["Python"], "Tarih"))

    assert result.missing_critical_skills == []
    assert result.breakdown.preferred_total == 1 and result.breakdown.preferred_met == 0


async def test_a_posting_with_only_a_field_of_study_can_be_scored() -> None:
    job = JobPosting(field_of_study=study("Bilgisayar Mühendisliği"))

    result = await score(job, cv_of(["Python"], "Bilgisayar Mühendisliği"))

    assert result.breakdown.mandatory_met == 1


async def test_a_group_and_a_field_are_reported_with_their_own_type_never_as_a_skill() -> None:
    job = JobPosting(
        mandatory_skills=["Python", "Java", "SQL"],
        skill_alternatives=[SkillAlternatives(options=["Python", "Java"], open_ended=True)],
        field_of_study=study("Bilgisayar Mühendisliği", related=False),
    )

    result = await score(job, cv_of(["Excel"], "Tarih"))

    kinds = {gap.requirement: gap.type for gap in result.breakdown.gaps}
    assert kinds == {
        "Python / Java veya benzeri": "options",
        "SQL": "skill",
        "Bölüm: Bilgisayar Mühendisliği": "field_of_study",
    }


# === review issue: "vb." means another tool of the same kind counts ============================


def _group_match(similarity: float, label: str = "AutoCAD / SolidWorks veya benzeri") -> Any:
    from app.schemas.matching import RequirementMatch
    from app.schemas.skill import Skill
    from app.services.scoring.service import OPTIONS_CANONICAL_PREFIX

    return RequirementMatch(
        requirement=Skill(
            original=label,
            canonical=OPTIONS_CANONICAL_PREFIX + label.casefold(),
            resolution="unchanged",
        ),
        candidate=Skill(original="FreeCAD", canonical="freecad", resolution="unchanged"),
        similarity=similarity,
        status="missing",
        method="semantic",
    )


def test_without_a_judge_a_close_tool_meets_an_open_group_and_a_far_one_does_not() -> None:
    from app.services.scoring.service import _similar_enough

    assert _similar_enough(_group_match(0.74), "tr").status == "matched"
    assert _similar_enough(_group_match(0.55), "tr").status == "missing"
    closed = _group_match(0.95, "AutoCAD / SolidWorks")
    assert _similar_enough(closed, "tr").status == "missing"  # a closed choice stays closed


def test_the_judge_is_told_that_or_similar_and_a_related_field_are_kinds_not_names() -> None:
    from app.services.judge.prompts import REQUIREMENT_JUDGE_SYSTEM_PROMPT as prompt

    assert '"or similar" or "veya benzeri"' in prompt and "rule 4 does not apply" in prompt
    assert "veya ilgili bir bölüm" in prompt and "rule 3 does not apply" in prompt
