"""S7-6: a skill the person confirmed may be listed, never written about (backend side).

The person adds a skill the posting asks for and confirms they have it (``skills.user_attested``).
It counts as a skill (the score, the skills list, the PDF), but the summary and the bullet points
may not be built on it, and nothing else may be added. All data is fictional.
"""

import copy
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.cv import CV, SkillSet
from app.schemas.cv_extraction import CVExtraction
from app.schemas.optimization import OptimizedBullet, OptimizedCV
from app.services.cover_letter.context import build_brief, strongest_skills
from app.services.hallucination import build_hallucination_validator
from app.services.hallucination.text import attested_skills, without_attested
from app.services.optimization import TailoringService
from app.services.optimization.context import cv_context, gap_context
from app.services.optimization.guards import check_output, forbidden_terms, usable_keywords
from app.services.rendering import build_harvard_renderer
from app.services.skills import SkillDictionary
from tests.cv_samples import complete_cv_payload
from tests.optimization_samples import IMPROVABLE, rewrite_all, sample_job, sample_payload
from tests.test_decision_engine import scoring_result

pytestmark = pytest.mark.anyio

V = build_hallucination_validator()
DICTIONARY = SkillDictionary.bundled()
JOB = sample_job()


def payload(*attested: str, extra: tuple[str, ...] = ()) -> dict[str, Any]:
    """The sample CV; the confirmed skills are in the list and marked (as the page does)."""
    data = copy.deepcopy(sample_payload())
    data["skills"]["technical_skills"] += [*attested, *extra]
    data["skills"]["user_attested"] = list(attested)
    return data


def cv_with(*attested: str) -> CV:
    return CV.model_validate(payload(*attested))


ORIGINAL = cv_with("Kubernetes", "Zentora")
SCORING = scoring_result(70, (), IMPROVABLE)  # nothing is missing any more: they are listed


def changed(cv: CV, edit: Any) -> CV:
    copy_ = cv.model_copy(deep=True)
    edit(copy_)
    return copy_


async def found(optimized: CV, original: CV = ORIGINAL) -> list[tuple[str, str]]:
    return [(item.kind, item.value) for item in await V.find(original, optimized)]


# === the schema =======================================================================


def test_a_cv_without_confirmed_skills_has_none() -> None:
    assert CV.model_validate(sample_payload()).skills.user_attested == []
    assert SkillSet().user_attested == []


def test_a_confirmed_skill_must_be_a_listed_skill() -> None:
    skills = SkillSet(technical_skills=["Python"], user_attested=["Python", "Go"])

    assert skills.user_attested == ["Python"]  # Go is not in the list: nothing to confirm


def test_a_confirmed_skill_is_confirmed_once_and_in_the_order_given() -> None:
    skills = SkillSet(
        technical_skills=["Go", "Python", "Rust"], user_attested=["python", "Go", "PYTHON", "Rust"]
    )

    assert skills.user_attested == ["python", "Go", "Rust"]


def test_taking_the_skill_out_of_the_list_takes_the_confirmation_out_too() -> None:
    skills = SkillSet(technical_skills=["Python", "Go"], user_attested=["Go"])

    again = SkillSet.model_validate(skills.model_dump() | {"technical_skills": ["Python"]})

    assert again.user_attested == []


def test_the_confirmation_survives_a_round_trip() -> None:
    cv = cv_with("Kubernetes")

    again = CV.model_validate(cv.model_dump(mode="json"))

    assert again.skills.user_attested == ["Kubernetes"]
    assert again.skills.technical_skills[-1] == "Kubernetes"


def test_the_model_that_reads_a_cv_cannot_confirm_a_skill() -> None:
    raw = copy.deepcopy(complete_cv_payload())
    raw["skills"] = {"technical_skills": ["Python"], "user_attested": ["Python"]}

    result = CVExtraction.model_validate({"is_cv": True, "cv": raw})

    assert result.cv is not None and result.cv.skills.user_attested == []
    assert result.cv.skills.technical_skills == ["Python"]


def test_without_attested_removes_them_from_the_lists_and_the_groups() -> None:
    data = payload("Kubernetes")
    data["skills"]["categories"] = [{"name": "Ops", "skills": ["Docker", "Kubernetes"]}]
    cv = CV.model_validate(data)

    plain = without_attested(cv)

    assert "Kubernetes" not in plain.skills.technical_skills
    assert plain.skills.categories[0].skills == ["Docker"]
    assert plain.skills.user_attested == []
    assert cv.skills.user_attested == ["Kubernetes"]  # the original is not changed
    assert attested_skills(cv) == ["Kubernetes"]


def test_without_attested_is_the_same_cv_when_nothing_is_confirmed() -> None:
    cv = CV.model_validate(sample_payload())

    assert without_attested(cv) is cv


# === the validator: listed yes, written about no ======================================


async def test_a_cv_that_only_lists_the_confirmed_skills_is_accepted() -> None:
    assert await found(ORIGINAL.model_copy(deep=True)) == []


async def test_a_skill_the_person_did_not_confirm_is_still_refused() -> None:
    optimized = changed(ORIGINAL, lambda cv: cv.skills.technical_skills.append("Terraform"))

    assert ("skill", "Terraform") in await found(optimized)


async def test_a_skill_cannot_confirm_itself() -> None:
    optimized = changed(ORIGINAL, lambda cv: cv.skills.user_attested.append("Docker"))

    assert ("skill", "Docker") in await found(optimized)


async def test_the_original_without_confirmations_cannot_gain_one() -> None:
    original = CV.model_validate(sample_payload())
    optimized = changed(original, lambda cv: cv.skills.user_attested.append("Docker"))

    assert ("skill", "Docker") in await found(optimized, original)


@pytest.mark.parametrize("tool", ["Kubernetes", "k8s"])
async def test_a_bullet_about_a_confirmed_tool_is_refused(tool: str) -> None:
    def edit(cv: CV) -> None:
        cv.work_experience[0].bullet_points[2] = f"Packaged services with Docker on {tool}."

    assert ("tool", tool) in await found(changed(ORIGINAL, edit))


async def test_a_summary_about_a_confirmed_tool_is_refused() -> None:
    def edit(cv: CV) -> None:
        cv.summary = "Backend developer who runs Kubernetes clusters."

    assert ("tool", "Kubernetes") in await found(changed(ORIGINAL, edit))


async def test_a_confirmed_skill_the_dictionary_does_not_know_is_refused_in_a_sentence() -> None:
    def edit(cv: CV) -> None:
        cv.work_experience[0].bullet_points[2] = "Packaged services with Docker for Zentora models."

    assert ("term", "Zentora") in await found(changed(ORIGINAL, edit))


async def test_a_project_description_about_a_confirmed_tool_is_refused() -> None:
    original = CV.model_validate(
        payload("Kubernetes") | {"projects": [{"name": "Tool", "description": "A small CLI."}]}
    )

    def edit(cv: CV) -> None:
        cv.projects[0].description = "A small CLI deployed on Kubernetes."

    assert ("tool", "Kubernetes") in await found(changed(original, edit), original)


async def test_a_tool_the_cv_really_shows_may_be_written_about_even_if_confirmed() -> None:
    data = payload("Docker", extra=())
    data["skills"]["technical_skills"] = [s for s in data["skills"]["technical_skills"]]
    original = CV.model_validate(data)  # Docker is in the sample's first bullets as well

    def edit(cv: CV) -> None:
        cv.work_experience[0].bullet_points[2] = "Packaged and shipped services with Docker."

    assert await found(changed(original, edit), original) == []


async def test_everything_else_is_still_refused_next_to_confirmed_skills() -> None:
    def edit(cv: CV) -> None:
        cv.work_experience[0].bullet_points[2] = "Packaged 40 services with Zorbify."

    result = await found(changed(ORIGINAL, edit))

    assert ("tool", "Zorbify") in result or ("term", "Zorbify") in result
    assert ("number", "40") in result


async def test_a_confirmed_skill_is_not_a_keyword_a_bullet_used() -> None:
    answer = rewrite_all(ORIGINAL)
    answer.work_experience[0].bullet_points[2] = OptimizedBullet(
        text="Packaged services.", source_bullets=[2], keywords_used=["Kubernetes"]
    )

    items = await V.find_optimized(ORIGINAL, answer)

    assert [(i.kind, i.value) for i in items] == [("skill", "Kubernetes")]
    assert items[0].where.endswith("keywords_used")


async def test_a_listed_keyword_is_still_a_keyword_a_bullet_may_use() -> None:
    answer = rewrite_all(ORIGINAL)
    answer.work_experience[0].bullet_points[2] = OptimizedBullet(
        text="Packaged services with Docker.", source_bullets=[2], keywords_used=["Docker"]
    )

    assert await V.find_optimized(ORIGINAL, answer) == []


async def test_a_faithful_rewrite_of_a_cv_with_confirmed_skills_is_accepted() -> None:
    await V.validate_optimized(ORIGINAL, rewrite_all(ORIGINAL))


# === the rules the model is given =====================================================


def test_a_confirmed_skill_the_cv_does_not_show_is_forbidden_in_the_text() -> None:
    items = {item.requirement: item for item in forbidden_terms(ORIGINAL, SCORING, DICTIONARY)}

    assert items["Kubernetes"].kind == "attested" and "k8s" in items["Kubernetes"].forms
    assert items["Zentora"].kind == "attested"
    assert "Terraform" in items and items["Terraform"].kind == "preferred"  # a gap stays a gap


def test_a_confirmed_skill_the_cv_shows_elsewhere_is_not_forbidden() -> None:
    cv = CV.model_validate(payload("Docker"))  # the first bullets say Docker

    kinds = {item.requirement: item.kind for item in forbidden_terms(cv, SCORING, DICTIONARY)}

    assert "Docker" not in kinds


def test_without_confirmed_skills_nothing_is_forbidden_on_their_account() -> None:
    cv = CV.model_validate(sample_payload())

    assert not [i for i in forbidden_terms(cv, SCORING, DICTIONARY) if i.kind == "attested"]


def test_a_bullet_that_mentions_a_confirmed_skill_breaks_the_rules() -> None:
    answer = rewrite_all(ORIGINAL)
    answer.work_experience[0].bullet_points[2] = OptimizedBullet(
        text="Packaged services with Docker on Kubernetes.", source_bullets=[2]
    )

    problems = check_output(answer, ORIGINAL, JOB, SCORING, DICTIONARY)

    assert any("'Kubernetes'" in p and "only listed in the skills section" in p for p in problems)


def test_a_confirmed_skill_is_not_a_usable_keyword() -> None:
    forbidden = forbidden_terms(ORIGINAL, SCORING, DICTIONARY)

    usable = usable_keywords(JOB, forbidden, DICTIONARY)

    assert "Kubernetes" not in usable and "Python" in usable


def test_the_model_does_not_see_the_confirmed_skills_in_the_cv_but_in_the_forbidden_list() -> None:
    context = cv_context(ORIGINAL)
    gaps = gap_context(forbidden_terms(ORIGINAL, SCORING, DICTIONARY), [])

    assert "Kubernetes" not in context["skills"]["technical_skills"]
    assert "user_attested" not in context["skills"]
    listed = {item["requirement"]: item["importance"] for item in gaps["forbidden_terms"]}
    assert listed["Kubernetes"] == "listed_only" and listed["Terraform"] == "preferred"


def test_the_prompt_tells_the_model_what_listed_only_means() -> None:
    from app.services.optimization.prompts import OPTIMIZATION_SYSTEM_PROMPT as SYSTEM_PROMPT

    assert "listed_only" in SYSTEM_PROMPT and "never appears" in SYSTEM_PROMPT


def test_a_letter_does_not_build_on_a_confirmed_skill() -> None:
    brief = build_brief(ORIGINAL, JOB, SCORING, "Acme", "en", DICTIONARY)

    assert "Kubernetes" not in brief.strongest_skills
    assert "Python" in brief.strongest_skills
    assert {"Kubernetes", "Zentora"} <= {item.requirement for item in brief.forbidden_terms}


def test_strongest_skills_leaves_out_what_it_is_told_to() -> None:
    plain = strongest_skills(JOB, SCORING)
    kept = strongest_skills(JOB, SCORING, unshown=["python"])

    assert "Python" in plain and "Python" not in kept


# === the whole loop ===================================================================


class Scripted:
    def __init__(self, *answers: OptimizedCV) -> None:
        self._answers = list(answers)
        self.calls = 0

    async def generate(self, cv: CV, job: Any, scoring: Any, *, feedback: Any = ()) -> OptimizedCV:
        self.calls += 1
        return self._answers[min(self.calls, len(self._answers)) - 1]


def service(*answers: OptimizedCV) -> tuple[TailoringService, Scripted]:
    generator = Scripted(*answers)
    return TailoringService(generator, V, max_retries=1), generator


async def test_a_good_rewrite_keeps_the_confirmed_skills_listed_and_unwritten() -> None:
    answer = rewrite_all(ORIGINAL, lambda text: text.replace("Built", "Developed"))
    tailoring, _ = service(answer)

    result = await tailoring.tailor(ORIGINAL, JOB, SCORING)

    assert result.status == "optimized" and result.fallback_items == 0
    assert result.cv.skills.user_attested == ["Kubernetes", "Zentora"]
    assert {"Kubernetes", "Zentora"} <= set(result.cv.skills.technical_skills)
    text = " ".join(
        [result.cv.summary or "", *[b for p in result.cv.work_experience for b in p.bullet_points]]
    )
    assert "Kubernetes" not in text and "Zentora" not in text


async def test_a_rewrite_that_writes_about_a_confirmed_skill_is_never_used() -> None:
    bad = rewrite_all(ORIGINAL)
    bad.work_experience[0].bullet_points[2] = OptimizedBullet(
        text="Packaged services with Docker on Kubernetes.", source_bullets=[2]
    )
    tailoring, generator = service(bad)

    result = await tailoring.tailor(ORIGINAL, JOB, SCORING)

    assert generator.calls == 2  # the first try and the one retry, both refused
    # S8-3: only the refused sentence goes back to the original; the rest of the answer is kept
    assert result.status == "optimized"
    assert result.fallback_where == ("work_experience[0].bullet_points[2]",)
    assert result.cv.work_experience[0].bullet_points[2] == (
        ORIGINAL.work_experience[0].bullet_points[2]
    )
    assert "Kubernetes" not in " ".join(result.cv.work_experience[0].bullet_points)
    assert result.cv.skills == ORIGINAL.skills  # the confirmed skills stay listed, nothing more


async def test_a_retry_that_leaves_the_skill_out_is_accepted() -> None:
    bad = rewrite_all(ORIGINAL)
    bad.work_experience[0].bullet_points[2] = OptimizedBullet(
        text="Packaged services with Docker on Kubernetes.", source_bullets=[2]
    )
    tailoring, generator = service(bad, rewrite_all(ORIGINAL))

    result = await tailoring.tailor(ORIGINAL, JOB, SCORING)

    assert generator.calls == 2 and result.status == "optimized"


async def test_the_pdf_lists_the_confirmed_skills_and_only_there() -> None:
    tailoring, _ = service(rewrite_all(ORIGINAL))
    result = await tailoring.tailor(ORIGINAL, JOB, SCORING)

    html = build_harvard_renderer().render_html(result.cv)

    assert "Kubernetes" in html and "Zentora" in html
    assert html.count("Kubernetes") == 1 and html.count("Zentora") == 1  # the skills line only
    assert "Technical skills: Python, FastAPI, PostgreSQL, Docker, Kubernetes, Zentora" in " ".join(
        html.split()
    ).replace("<em>", "").replace("</em>", "")


async def test_a_skill_that_was_not_confirmed_never_reaches_the_output() -> None:
    plain = CV.model_validate(sample_payload())
    scoring = scoring_result(55, ("Kubernetes",), IMPROVABLE)
    sneaky = rewrite_all(plain)
    sneaky.work_experience[0].bullet_points[2] = OptimizedBullet(
        text="Packaged services with Docker on Kubernetes.", source_bullets=[2]
    )
    tailoring, _ = service(sneaky)

    result = await tailoring.tailor(plain, JOB, scoring)

    assert result.status == "optimized" and result.fallback_items == 1
    assert "Kubernetes" not in " ".join(result.cv.skills.technical_skills)
    assert "Kubernetes" not in " ".join(result.cv.work_experience[0].bullet_points)


def test_a_cv_with_a_confirmed_skill_validates_like_any_cv() -> None:
    with pytest.raises(ValidationError):
        CV.model_validate({"skills": {"user_attested": "not a list"}})
