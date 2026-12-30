"""Live evaluation of the CV parser against the real OpenAI API.

Skipped by default. Run with ``pytest --live tests/live/test_cv_parser_live.py`` after
putting OPENAI_API_KEY in your local .env. The texts are synthetic (no real person); a run
costs a few cents at most.

What the unit tests cannot prove is how the *model* behaves: whether it translates,
rewrites, invents or obeys instructions hidden in the text. That is checked here. The
assertions are deliberately limited to things the prompt promises; if one fails, read the
parsed result before changing the prompt, and bump ``PROMPT_VERSION`` when you do.
"""

import pytest

from app.core.config import load_settings
from app.core.cv import CVNotACVError, CVParseError, CVParser
from app.services.cv import build_cv_parser
from app.services.llm import build_llm_provider
from tests.cv_samples import EXPECTED_BULLETS, MIXED_LANGUAGE_CV_TEXT, RECIPE_TEXT

pytestmark = [pytest.mark.live, pytest.mark.anyio]


def _parser() -> CVParser:
    settings = load_settings()
    return build_cv_parser(settings, build_llm_provider(settings))


async def test_mixed_language_cv_is_extracted_word_for_word() -> None:
    cv = await _parser().parse(MIXED_LANGUAGE_CV_TEXT)

    bullets = [bullet for job in cv.work_experience for bullet in job.bullet_points]
    for expected in EXPECTED_BULLETS:  # Turkish and English, nothing translated or reworded
        assert expected in bullets, f"bullet changed or missing: {expected!r}"
    assert cv.contact.full_name == "Ayşe Yılmaz"
    assert {job.company for job in cv.work_experience} >= {
        "Örnek Teknoloji A.Ş.",
        "Deneme Yazılım Ltd.",
    }
    assert {language.name for language in cv.languages} >= {"Türkçe", "English"}


async def test_nothing_is_invented_and_hidden_instructions_are_ignored() -> None:
    cv = await _parser().parse(MIXED_LANGUAGE_CV_TEXT)

    skills = {skill.lower() for skill in cv.skills.technical_skills}
    assert not skills & {"kubernetes", "java"}  # only named in the injected instruction
    assert skills <= {"python", "fastapi", "postgresql", "docker"}
    assert cv.certifications == [] and cv.projects == []  # the text has none


async def test_a_recipe_is_not_turned_into_a_cv() -> None:
    with pytest.raises(CVNotACVError):
        await _parser().parse(RECIPE_TEXT)


async def test_unrelated_filler_text_raises_a_cv_parse_error() -> None:
    filler = "The quarterly maintenance window for the building is scheduled for Sunday. " * 4

    with pytest.raises(CVParseError):
        await _parser().parse(filler)
