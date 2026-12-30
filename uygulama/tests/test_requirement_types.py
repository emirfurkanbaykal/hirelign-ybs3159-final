"""The posting's requirements are typed: skill, spoken language, or other (S8-2)."""

import pytest

from app.schemas.job_posting import JobPosting, LanguageRequirement
from app.services.job_posting import ground_posting
from app.services.job_posting.requirement_types import (
    is_other_requirement,
    language_from_item,
    split_requirement_types,
)
from tests.match_failures import REQUIREMENT_TYPES, TypedItem


def kind_of(item: str) -> str:
    if language_from_item(item, required=True) is not None:
        return "language"
    return "other" if is_other_requirement(item) else "skill"


@pytest.mark.parametrize("case", REQUIREMENT_TYPES, ids=[c.text for c in REQUIREMENT_TYPES])
def test_each_item_of_the_failure_set_gets_its_type(case: TypedItem) -> None:
    assert kind_of(case.text) == case.kind, case.why


def test_a_language_in_the_skill_lists_moves_to_the_language_list() -> None:
    posting = JobPosting(
        mandatory_skills=["Python", "B2 Almanca"], preferred_skills=["İngilizce", "Docker"]
    )

    typed = split_requirement_types(posting)

    assert typed.mandatory_skills == ["Python"] and typed.preferred_skills == ["Docker"]
    assert [(i.name, i.level, i.required) for i in typed.language_requirements] == [
        ("Almanca", "B2", True),
        ("İngilizce", None, False),
    ]


def test_a_non_skill_in_the_skill_lists_moves_to_the_other_list() -> None:
    posting = JobPosting(
        mandatory_skills=["Python", "Bilgisayar Mühendisliği öğrencisi"],
        preferred_skills=["Kaggle portföyü", "Hackathon deneyimi"],
    )

    typed = split_requirement_types(posting)

    assert typed.mandatory_skills == ["Python"] and typed.preferred_skills == []
    assert typed.other_requirements == [
        "Bilgisayar Mühendisliği öğrencisi",
        "Kaggle portföyü",
        "Hackathon deneyimi",
    ]


def test_nothing_is_dropped_by_the_split() -> None:
    items = ["Python", "B2 Almanca", "Kaggle portföyü", "SQL", "İngilizce"]
    posting = JobPosting(mandatory_skills=items)

    typed = split_requirement_types(posting)

    total = (
        len(typed.mandatory_skills)
        + len(typed.language_requirements)
        + len(typed.other_requirements)
    )
    assert total == len(items)


def test_a_posting_that_needs_no_split_is_returned_as_it_is() -> None:
    posting = JobPosting(mandatory_skills=["Python", "SQL"], preferred_skills=["Docker"])

    assert split_requirement_types(posting) is posting


def test_a_language_written_twice_is_one_requirement_and_the_stricter_wins() -> None:
    posting = JobPosting(
        language_requirements=[
            LanguageRequirement(name="English", level=None, required=False),
            LanguageRequirement(name="english", level="B2", required=True),
        ]
    )

    assert [(i.level, i.required) for i in posting.language_requirements] == [("B2", True)]


def test_a_level_that_is_not_a_cefr_code_is_no_level() -> None:
    assert LanguageRequirement(name="English", level="fluent", required=True).level is None
    assert LanguageRequirement(name="English", level="b2", required=True).level == "B2"


# --- grounding: a language and a level must be in the text ---------------------------------

TEXT = "Requirements: Python. Almanca (B2) tercih sebebi. Bachelor's degree in engineering."


def test_a_language_the_text_never_names_is_removed() -> None:
    posting = JobPosting(
        mandatory_skills=["Python"],
        language_requirements=[LanguageRequirement(name="French", level=None, required=True)],
    )

    result = ground_posting(posting, TEXT)

    assert result.posting.language_requirements == [] and result.removed == 1


def test_a_level_the_text_never_writes_is_dropped_but_the_language_stays() -> None:
    posting = JobPosting(
        language_requirements=[LanguageRequirement(name="Almanca", level="C1", required=False)],
        mandatory_skills=["Python"],
    )

    result = ground_posting(posting, TEXT)

    (language,) = result.posting.language_requirements
    assert language.level is None and language.name == "Almanca" and result.removed == 1


def test_a_stated_level_is_kept_and_another_name_of_the_language_is_accepted() -> None:
    posting = JobPosting(
        language_requirements=[LanguageRequirement(name="German", level="B2", required=False)],
        mandatory_skills=["Python"],
    )

    result = ground_posting(posting, TEXT)

    assert [(i.name, i.level) for i in result.posting.language_requirements] == [("German", "B2")]
    assert result.removed == 0


def test_an_other_requirement_the_text_never_states_is_removed() -> None:
    posting = JobPosting(
        mandatory_skills=["Python"], other_requirements=["PhD in physics", "Bachelor's degree"]
    )

    result = ground_posting(posting, TEXT)

    assert result.posting.other_requirements == ["Bachelor's degree"] and result.removed == 1


def test_a_reading_of_the_old_kind_is_typed_by_the_grounding() -> None:
    """A model that still lists a language and a degree as skills gets the same typed result."""
    posting = JobPosting(mandatory_skills=["Python", "Almanca", "Bachelor's degree"])

    typed = ground_posting(posting, TEXT).posting

    assert typed.mandatory_skills == ["Python"]
    assert [i.name for i in typed.language_requirements] == ["Almanca"]
    assert typed.other_requirements == ["Bachelor's degree"]


def test_a_language_in_the_soft_skills_is_a_plus() -> None:
    typed = split_requirement_types(JobPosting(soft_skills=["İngilizce", "Teamwork"]))

    assert typed.soft_skills == ["Teamwork"]
    assert [(i.name, i.required) for i in typed.language_requirements] == [("İngilizce", False)]


def test_an_other_requirement_found_in_two_places_is_listed_once() -> None:
    posting = JobPosting(mandatory_skills=["Portfolio"], other_requirements=["portfolio"])

    assert len(split_requirement_types(posting).other_requirements) == 1
