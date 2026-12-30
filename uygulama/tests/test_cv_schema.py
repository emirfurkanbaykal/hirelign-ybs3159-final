"""Tests for the CV schema: instantiation, defaults, type enforcement, JSON schema."""

import json
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.cv import (
    CV,
    Certification,
    ContactInfo,
    CVModel,
    Education,
    Language,
    Project,
    SkillSet,
    WorkExperience,
)
from tests.cv_samples import OPTIONAL_SECTIONS, complete_cv_payload

REMOVE = object()


def changed(path: tuple[str | int, ...], value: object) -> dict[str, Any]:
    """The complete payload with one nested value replaced (or removed)."""
    payload = complete_cv_payload()
    node: Any = payload
    for key in path[:-1]:
        node = node[key]
    if value is REMOVE:
        del node[path[-1]]
    else:
        node[path[-1]] = value
    return payload


def error_locations(payload: object) -> list[tuple[str | int, ...]]:
    with pytest.raises(ValidationError) as info:
        CV.model_validate(payload)
    return [tuple(error["loc"]) for error in info.value.errors()]


# --- valid, complete data -----------------------------------------------------------


def test_complete_payload_instantiates_all_models() -> None:
    cv = CV.model_validate(complete_cv_payload())

    assert isinstance(cv.contact, ContactInfo)
    assert cv.contact.full_name == "Ayşe Yılmaz"
    assert cv.contact.website_url is None
    assert isinstance(cv.education[0], Education)
    assert cv.education[0].institution == "Örnek Üniversitesi"
    assert cv.education[0].highlights == ["Faculty honor list", "Thesis on distributed caching"]
    assert [type(job) for job in cv.work_experience] == [WorkExperience, WorkExperience]
    assert cv.work_experience[0].bullet_points == [
        "Led the migration to a microservice architecture.",
        "Mentored a team of five engineers.",
    ]
    assert isinstance(cv.skills, SkillSet)
    assert cv.skills.technical_skills == ["Python", "FastAPI", "PostgreSQL", "Docker"]
    assert isinstance(cv.projects[0], Project)
    assert cv.projects[0].technologies == ["Python", "scikit-learn"]
    assert isinstance(cv.certifications[0], Certification)
    assert [language.name for language in cv.languages] == ["Türkçe", "English"]
    assert all(isinstance(language, Language) for language in cv.languages)


def test_dates_of_all_notations_are_accepted_and_standardized() -> None:
    cv = CV.model_validate(complete_cv_payload())

    assert cv.education[0].start_date == "2013-09"
    assert cv.education[0].end_date == "2017-06"  # "Jun 2017"
    assert cv.work_experience[0].start_date == "2021-01"  # "Ocak 2021"
    assert cv.work_experience[0].end_date == "Present"  # "Devam ediyor"
    assert cv.work_experience[1].end_date == "2020-12"
    assert cv.certifications[0].date == "2022-03"  # "03/2022"


def test_unusual_dates_are_accepted_without_error() -> None:
    payload = changed(("work_experience", 0, "start_date"), "Spring 2020")

    cv = CV.model_validate(payload)

    assert cv.work_experience[0].start_date == "Spring 2020"


def test_round_trip_through_dict_and_json_is_lossless() -> None:
    cv = CV.model_validate(complete_cv_payload())

    assert CV.model_validate(cv.model_dump()) == cv
    assert CV.model_validate_json(cv.model_dump_json()) == cv
    assert CV.model_validate(json.loads(json.dumps(cv.model_dump()))) == cv


def test_turkish_text_is_preserved() -> None:
    cv = CV.model_validate(complete_cv_payload())

    assert cv.contact.location == "İstanbul, Türkiye"
    assert cv.work_experience[0].company == "Örnek Teknoloji A.Ş."


# --- missing optional data ----------------------------------------------------------


def test_empty_object_is_a_valid_cv_with_defaults() -> None:
    cv = CV.model_validate({})

    assert cv.summary is None
    assert cv.contact == ContactInfo()
    assert cv.skills == SkillSet()
    for name in ("education", "work_experience", "projects", "certifications", "languages"):
        assert getattr(cv, name) == []


@pytest.mark.parametrize("section", OPTIONAL_SECTIONS)
def test_any_single_section_can_be_missing(section: str) -> None:
    payload = complete_cv_payload()
    del payload[section]

    cv = CV.model_validate(payload)

    assert section in CV.model_fields
    default = CV.model_fields[section].get_default(call_default_factory=True)
    assert getattr(cv, section) == default


def test_contact_info_fields_are_all_optional() -> None:
    contact = ContactInfo()

    assert contact.model_dump() == {
        "full_name": None,
        "email": None,
        "phone": None,
        "location": None,
        "linkedin_url": None,
        "github_url": None,
        "website_url": None,
    }
    assert ContactInfo.model_validate({"email": "only@example.com"}).full_name is None


def test_every_list_field_defaults_to_an_empty_list_not_none() -> None:
    models_and_lists: dict[type[CVModel], list[str]] = {
        Education: ["highlights"],
        WorkExperience: ["bullet_points"],
        SkillSet: ["technical_skills", "soft_skills"],
        Project: ["technologies", "bullet_points"],
        CV: ["education", "work_experience", "projects", "certifications", "languages"],
    }
    for model, names in models_and_lists.items():
        for name in names:
            assert model.model_fields[name].default_factory is list, f"{model.__name__}.{name}"


def test_default_lists_are_not_shared_between_instances() -> None:
    first, second = CV(), CV()
    first.education.append(Education(institution="X"))
    first.skills.technical_skills.append("Python")
    first.contact.full_name = "Someone"

    assert second.education == []
    assert second.skills.technical_skills == []
    assert second.contact.full_name is None


def test_iterating_default_lists_is_always_safe() -> None:
    cv = CV.model_validate({"work_experience": [{"company": "Acme"}]})

    assert [bullet for bullet in cv.work_experience[0].bullet_points] == []
    assert [skill for skill in cv.skills.technical_skills] == []


# --- lenient inputs -----------------------------------------------------------------


@pytest.mark.parametrize("section", ["education", "work_experience", "projects", "certifications"])
def test_null_list_sections_become_empty_lists(section: str) -> None:
    assert getattr(CV.model_validate({section: None}), section) == []


def test_null_and_blank_text_lists_become_clean_lists() -> None:
    payload = {
        "work_experience": [{"company": "Acme", "bullet_points": None}],
        "skills": {"technical_skills": ["Python", "", "  ", "SQL"], "soft_skills": None},
    }

    cv = CV.model_validate(payload)

    assert cv.work_experience[0].bullet_points == []
    assert cv.skills.technical_skills == ["Python", "SQL"]
    assert cv.skills.soft_skills == []


def test_blank_text_means_not_stated_and_text_is_stripped() -> None:
    cv = CV.model_validate(
        {
            "summary": "   ",
            "contact": {"email": "", "full_name": "  Ayşe Yılmaz  "},
            "work_experience": [
                {"company": " Acme ", "job_title": "", "bullet_points": [" Did x "]}
            ],
        }
    )

    assert cv.summary is None
    assert cv.contact.email is None
    assert cv.contact.full_name == "Ayşe Yılmaz"
    assert cv.work_experience[0].company == "Acme"
    assert cv.work_experience[0].job_title is None
    assert cv.work_experience[0].bullet_points == ["Did x"]


def test_experience_may_have_only_a_company_or_only_a_title() -> None:
    cv = CV.model_validate(
        {"work_experience": [{"company": "Acme"}, {"job_title": "Freelance Developer"}]}
    )

    assert [job.company for job in cv.work_experience] == ["Acme", None]


# --- invalid data is rejected -------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("contact", "email"), 123),
        (("contact", "full_name"), ["Ayşe"]),
        (("contact",), "Ayşe Yılmaz"),
        (("summary",), 42),
        (("education",), "BSc Computer Engineering"),
        (("education", 0), "BSc"),
        (("education", 0, "highlights"), "one string, not a list"),
        (("work_experience",), {"company": "Acme"}),
        (("work_experience", 0, "bullet_points"), "single bullet as a string"),
        (("work_experience", 0, "bullet_points"), [1, 2]),
        (("work_experience", 0, "bullet_points"), [{"text": "x"}]),
        (("work_experience", 0, "company"), 99),
        (("skills",), ["Python"]),
        (("skills", "technical_skills"), "Python, SQL"),
        (("skills", "soft_skills"), [True]),
        (("projects", 0, "technologies"), "Python"),
        (("certifications", 0, "issuer"), 7),
        (("languages", 0, "proficiency"), 5),
    ],
)
def test_wrong_types_raise_validation_error_with_the_field_path(
    path: tuple[str | int, ...], value: object
) -> None:
    locations = error_locations(changed(path, value))

    assert any(location[: len(path)] == path for location in locations), locations


@pytest.mark.parametrize(
    "path",
    [
        ("work_experience", 0, "start_date"),
        ("work_experience", 0, "end_date"),
        ("education", 0, "start_date"),
        ("education", 0, "end_date"),
        ("certifications", 0, "date"),
    ],
)
@pytest.mark.parametrize("not_a_string", [2020, 2020.5, ["2020"], {"year": 2020}])
def test_dates_must_be_strings(path: tuple[str | int, ...], not_a_string: object) -> None:
    locations = error_locations(changed(path, not_a_string))

    assert any(location[: len(path)] == path for location in locations)


@pytest.mark.parametrize(
    ("path", "value"),
    [
        (("languages", 0, "name"), REMOVE),
        (("languages", 0, "name"), ""),
        (("languages", 0, "name"), "   "),
        (("languages", 0, "name"), None),
        (("projects", 0, "name"), REMOVE),
        (("projects", 0, "name"), ""),
        (("certifications", 0, "name"), REMOVE),
        (("certifications", 0, "name"), None),
    ],
)
def test_items_must_have_a_name(path: tuple[str | int, ...], value: object) -> None:
    locations = error_locations(changed(path, value))

    assert any(location == path for location in locations), locations


@pytest.mark.parametrize(
    ("section", "empty_item"),
    [
        ("work_experience", {}),
        ("work_experience", {"location": "Istanbul", "bullet_points": ["Did something"]}),
        ("education", {}),
        ("education", {"gpa": "3.0", "highlights": ["Honors"]}),
    ],
)
def test_experience_and_education_items_must_identify_themselves(
    section: str, empty_item: dict[str, Any]
) -> None:
    locations = error_locations({section: [empty_item]})

    assert (section, 0) in locations


@pytest.mark.parametrize(
    "payload",
    [
        {"nationality": "Turkish"},
        {"contact": {"date_of_birth": "1990-01-01"}},
        {"work_experience": [{"company": "Acme", "salary": "1000"}]},
        {"skills": {"hobbies": ["Chess"]}},
    ],
)
def test_unknown_fields_are_rejected(payload: dict[str, Any]) -> None:
    with pytest.raises(ValidationError) as info:
        CV.model_validate(payload)

    assert {error["type"] for error in info.value.errors()} == {"extra_forbidden"}


@pytest.mark.parametrize("payload", [[], [1, 2], "a CV as text", 42, None])
def test_payload_must_be_an_object(payload: object) -> None:
    with pytest.raises(ValidationError):
        CV.model_validate(payload)


def test_invalid_json_text_is_rejected() -> None:
    with pytest.raises(ValidationError):
        CV.model_validate_json("{not valid json")


def test_error_messages_do_not_echo_the_submitted_text() -> None:
    secret = "SECRET-CV-CONTENT-7431 ayse@example.com"

    with pytest.raises(ValidationError) as info:
        CV.model_validate({"work_experience": [{"company": "Acme", "bullet_points": secret}]})

    safe = [
        {"loc": error["loc"], "type": error["type"], "msg": error["msg"]}
        for error in info.value.errors(include_input=False)
    ]
    assert secret not in json.dumps(safe)


# --- data minimization --------------------------------------------------------------


def _all_property_names(schema: dict[str, Any]) -> set[str]:
    names = set(schema.get("properties", {}))
    for definition in schema.get("$defs", {}).values():
        names |= set(definition.get("properties", {}))
    return names


def test_schema_collects_no_sensitive_personal_attributes() -> None:
    names = _all_property_names(CV.model_json_schema())
    forbidden = {
        "date_of_birth",
        "birth_date",
        "birthday",
        "age",
        "gender",
        "sex",
        "nationality",
        "marital_status",
        "photo",
        "picture",
        "national_id",
        "tc_kimlik_no",
        "passport_number",
        "religion",
        "salary",
    }

    assert not names & forbidden
