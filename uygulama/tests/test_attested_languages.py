"""S8-3: a language the person confirmed is listed in Languages, never written about.

The person adds a language the posting asks for, with the level they chose
(``skills.user_attested_languages``). It is in the Languages section only: no summary line, bullet
point or project text may mention it. All data is fictional.
"""

import copy
from typing import Any

import pytest

from app.schemas.cv import CV, SkillSet
from app.schemas.cv_extraction import CVExtraction
from app.schemas.optimization import OptimizedBullet
from app.services.hallucination import build_hallucination_validator
from app.services.hallucination.text import attested_languages, without_attested
from app.services.optimization.context import cv_context
from app.services.optimization.guards import check_output, forbidden_terms
from app.services.skills import SkillDictionary
from tests.cv_samples import complete_cv_payload
from tests.optimization_samples import IMPROVABLE, rewrite_all, sample_job, sample_payload
from tests.test_decision_engine import scoring_result

pytestmark = pytest.mark.anyio

V = build_hallucination_validator()
DICTIONARY = SkillDictionary.bundled()
JOB = sample_job()
SCORING = scoring_result(70, (), IMPROVABLE)


def payload(*confirmed: tuple[str, str]) -> dict[str, Any]:
    """The sample CV; each ``(name, level)`` is in Languages and marked confirmed."""
    data = copy.deepcopy(sample_payload())
    data["languages"] = [{"name": "Türkçe", "proficiency": "Ana dil (C2)"}]
    for name, level in confirmed:
        data["languages"].append({"name": name, "proficiency": level})
    data["skills"]["user_attested_languages"] = [name for name, _level in confirmed]
    return data


def cv_with(*confirmed: tuple[str, str]) -> CV:
    return CV.model_validate(payload(*confirmed))


GERMAN = ("Almanca", "Orta-üstü (B2)")
ORIGINAL = cv_with(GERMAN)


# === the schema ========================================================================


def test_a_cv_without_confirmed_languages_has_none() -> None:
    assert CV.model_validate(sample_payload()).skills.user_attested_languages == []
    assert SkillSet().user_attested_languages == []


def test_a_confirmed_language_must_be_a_listed_language() -> None:
    data = payload(GERMAN)
    data["skills"]["user_attested_languages"] = ["Almanca", "Fransızca"]

    assert CV.model_validate(data).skills.user_attested_languages == ["Almanca"]


def test_a_confirmed_language_is_confirmed_once() -> None:
    data = payload(GERMAN)
    data["skills"]["user_attested_languages"] = ["almanca", "Almanca", "ALMANCA"]

    assert CV.model_validate(data).skills.user_attested_languages == ["almanca"]


def test_the_confirmation_survives_a_round_trip() -> None:
    again = CV.model_validate(ORIGINAL.model_dump(mode="json"))

    assert again.skills.user_attested_languages == ["Almanca"]
    assert [item.name for item in again.languages] == ["Türkçe", "Almanca"]


def test_the_model_that_reads_a_cv_cannot_confirm_a_language() -> None:
    raw = copy.deepcopy(complete_cv_payload())
    raw["skills"] = {"technical_skills": ["Python"], "user_attested_languages": ["English"]}

    result = CVExtraction.model_validate({"is_cv": True, "cv": raw})

    assert result.cv is not None and result.cv.skills.user_attested_languages == []
    assert [item.name for item in result.cv.languages] == ["Türkçe", "English"]


def test_attested_languages_are_read_as_written() -> None:
    assert attested_languages(ORIGINAL) == ["Almanca"]
    assert attested_languages(CV.model_validate(sample_payload())) == []


def test_without_attested_takes_the_language_out_of_what_the_cv_shows() -> None:
    plain = without_attested(ORIGINAL)

    assert [item.name for item in plain.languages] == ["Türkçe"]
    assert plain.skills.user_attested_languages == []
    assert [item.name for item in ORIGINAL.languages] == ["Türkçe", "Almanca"]  # not changed


# === the rules the model is given ======================================================


def test_a_confirmed_language_is_forbidden_in_the_text_in_every_name() -> None:
    items = {item.requirement: item for item in forbidden_terms(ORIGINAL, SCORING, DICTIONARY)}

    assert items["Almanca"].kind == "attested"
    assert {"almanca", "german"} <= {form.casefold() for form in items["Almanca"].forms}


def test_without_confirmed_languages_nothing_is_forbidden_on_their_account() -> None:
    cv = CV.model_validate(sample_payload())

    assert not [i for i in forbidden_terms(cv, SCORING, DICTIONARY) if i.kind == "attested"]


@pytest.mark.parametrize(
    "sentence", ["Worked with German clients.", "Almanca bilen ekiple çalıştı."]
)
def test_a_bullet_that_mentions_a_confirmed_language_breaks_the_rules(sentence: str) -> None:
    answer = rewrite_all(ORIGINAL)
    answer.work_experience[0].bullet_points[2] = OptimizedBullet(text=sentence, source_bullets=[2])

    problems = check_output(answer, ORIGINAL, JOB, SCORING, DICTIONARY)

    assert any("only listed" in p and "work_experience[0].bullet_points[2]" in p for p in problems)


def test_a_summary_that_mentions_it_breaks_the_rules_too() -> None:
    answer = rewrite_all(ORIGINAL)
    answer.summary = (answer.summary or "").rstrip(".") + " and fluent in German."

    problems = check_output(answer, ORIGINAL, JOB, SCORING, DICTIONARY)

    assert any(p.startswith("summary") for p in problems)


def test_the_model_is_not_shown_the_confirmed_language_as_something_the_cv_says() -> None:
    context = cv_context(ORIGINAL)

    assert "Almanca" not in str(context) and "user_attested_languages" not in str(context)
    assert "Türkçe" in str(context)


# === the hallucination check ===========================================================


async def test_a_model_that_confirms_a_language_on_its_own_is_caught() -> None:
    original = CV.model_validate(payload())
    forged = original.model_copy(deep=True)
    forged.languages = [
        *forged.languages,
        original.languages[0].model_copy(update={"name": "Rusça"}),
    ]
    forged.skills = forged.skills.model_copy(update={"user_attested_languages": ["Rusça"]})

    items = [(i.kind, i.value) for i in await V.find(original, forged)]

    assert ("language", "Rusça") in items


async def test_the_confirmed_language_itself_is_not_a_finding() -> None:
    assert await V.find(ORIGINAL, ORIGINAL) == []


def test_a_confirmed_language_the_cv_shows_elsewhere_is_not_forbidden() -> None:
    data = payload(GERMAN)
    data["work_experience"][0]["bullet_points"][0] = "Supported German clients in Python projects."
    cv = CV.model_validate(data)

    kinds = {item.requirement: item.kind for item in forbidden_terms(cv, SCORING, DICTIONARY)}

    assert "Almanca" not in kinds


def test_a_language_not_in_the_list_is_not_confirmed_and_one_in_it_stays_confirmed() -> None:
    data = payload(GERMAN)
    data["skills"]["user_attested_languages"] = ["Rusça", "Almanca"]

    assert CV.model_validate(data).skills.user_attested_languages == ["Almanca"]
