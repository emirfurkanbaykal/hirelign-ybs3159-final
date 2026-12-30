"""F3 Gemini inceleme bulguları (ET-1, F3-T3), somut girdilerle. Veriler kurgusal."""

import pytest

from app.schemas.job_posting import FieldOfStudy, JobPosting, LanguageRequirement
from app.services.job_posting.cache import normalized_text, reading_key
from app.services.job_posting.sections import drop_out_of_context, is_condition_sentence

_CS = FieldOfStudy(fields=["Computer Science"], related_accepted=False, required=True)


def _kept(text: str, **fields: object) -> tuple[JobPosting, list[str]]:
    return drop_out_of_context(JobPosting.model_validate(fields), text)


# --- ET-1: başlıklar -----------------------------------------------------------------------


def test_benefit_block_titled_avantajlarimiz_is_not_a_requirement() -> None:
    text = "Aranan Nitelikler\n- Python bilgisi\nAvantajlarımız\n- Yemek kartı, Docker eğitimi\n"
    posting, dropped = _kept(text, mandatory_skills=["Python"], preferred_skills=["Docker"])
    assert posting.preferred_skills == []
    assert "Docker" in dropped


def test_condition_sentences_about_advantage_stay() -> None:
    text = "Docker bilgisi avantajdır.\nKubernetes tercih sebebidir.\n"
    posting, _ = _kept(text, preferred_skills=["Docker", "Kubernetes"])
    assert posting.preferred_skills == ["Docker", "Kubernetes"]


_HEADINGS = ["The role requires:", "Rolün şartları", "Rolün gereksinimleri"]


@pytest.mark.parametrize("heading", _HEADINGS)
def test_requirement_like_headings_with_role_do_not_drop_real_conditions(heading: str) -> None:
    text = f"{heading}\n- 2 yıl Python deneyimi\n- İngilizce (B2)\n"
    posting, dropped = _kept(
        text,
        minimum_years_of_experience=2,
        language_requirements=[LanguageRequirement(name="İngilizce", level="B2", required=True)],
    )
    assert posting.minimum_years_of_experience == 2
    assert [language.name for language in posting.language_requirements] == ["İngilizce"]
    assert dropped == []


def test_we_offer_mentorship_line_does_not_swallow_following_conditions() -> None:
    text = "We offer mentorship\nBS in Computer Science required.\n2-3 years of experience.\n"
    posting, _ = _kept(
        text,
        minimum_years_of_experience=2,
        field_of_study=_CS,
    )
    assert posting.minimum_years_of_experience == 2
    assert posting.field_of_study is not None


# --- ET-1: başlıksız cümleler --------------------------------------------------------------


def test_promo_sentence_is_not_a_condition() -> None:
    promo = "Yaz stajı programımızda öğrencilere proje deneyimi sunuyoruz."
    assert not is_condition_sentence(promo)


@pytest.mark.parametrize(
    "sentence",
    [
        "2 yıl Python",
        "2-3 years",
        "+2 yıl",
        "İngilizce (B2)",
        "BS in Computer Science",
        "Önlisans mezunu",
        "Work permit",
    ],
)
def test_short_headingless_real_conditions_are_conditions(sentence: str) -> None:
    assert is_condition_sentence(sentence)


def test_headingless_short_posting_keeps_real_conditions() -> None:
    text = "2 yıl Python\nİngilizce (B2)\nBS in Computer Science\n"
    posting, dropped = _kept(
        text,
        minimum_years_of_experience=2,
        language_requirements=[LanguageRequirement(name="İngilizce", level="B2", required=True)],
        field_of_study=_CS,
    )
    assert posting.minimum_years_of_experience == 2
    assert posting.language_requirements
    assert posting.field_of_study is not None
    assert dropped == []


# --- F3-T3: cache --------------------------------------------------------------------------


def test_invisible_removed_before_nfc() -> None:
    assert reading_key("g\u200b\u0306") == reading_key("\u011f")


@pytest.mark.parametrize("char", ["\u2066", "\u2069", "\u061c", "\u180e", "\U000e0041"])
def test_other_format_characters_do_not_change_the_key(char: str) -> None:
    assert reading_key(f"Py{char}thon") == reading_key("Python")


def test_different_words_keep_different_keys() -> None:
    assert reading_key("Python") != reading_key("Pythons")
    assert normalized_text("a  b") == "a b"
