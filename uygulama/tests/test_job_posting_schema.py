"""Tests for the job posting schemas: validation rules and the JSON schema sent to the model."""

import json
from typing import Any

import pytest
from pydantic import ValidationError

from app.schemas.base import LLMSchemaModel
from app.schemas.job_posting import (
    MAX_SKILL_CHARS,
    MAX_SKILLS_PER_LIST,
    MAX_YEARS_OF_EXPERIENCE,
    JobPosting,
)
from app.schemas.job_posting_extraction import JobPostingExtraction
from tests.job_samples import english_posting_answer, not_a_posting_answer, posting_answer
from tests.json_schema_rules import (
    assert_openai_strict_compatible,
    captured_request_schema,
    measure,
    schema_nodes,
)

# === JobPosting ======================================================================


def test_a_posting_can_be_empty_and_then_states_no_requirements() -> None:
    posting = JobPosting()

    assert posting.job_title is None
    assert posting.mandatory_skills == posting.preferred_skills == posting.soft_skills == []
    assert posting.minimum_years_of_experience is None
    assert not posting.has_requirements


def test_a_complete_posting_keeps_everything_it_was_given() -> None:
    posting = JobPosting.model_validate(english_posting_answer()["job_posting"])

    assert posting.job_title == "Senior Backend Developer"
    assert posting.mandatory_skills == ["Python", "FastAPI", "PostgreSQL", "Docker"]
    assert posting.preferred_skills == ["Kubernetes", "AWS"]
    assert posting.soft_skills == ["Team player", "Communication", "Ownership"]
    assert posting.minimum_years_of_experience == 3


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({}, False),
        ({"job_title": "Analyst"}, False),  # a title alone is nothing to match on
        ({"mandatory_skills": ["SQL"]}, True),
        ({"preferred_skills": ["AWS"]}, True),
        ({"soft_skills": ["Teamwork"]}, True),
        ({"minimum_years_of_experience": 2}, True),
        ({"minimum_years_of_experience": 0}, True),  # "no experience needed" is a statement
    ],
)
def test_has_requirements(fields: dict[str, Any], expected: bool) -> None:
    assert JobPosting.model_validate(fields).has_requirements is expected


# --- skill lists ------------------------------------------------------------------------


def test_blank_items_and_surrounding_spaces_are_removed() -> None:
    posting = JobPosting(mandatory_skills=["  Python ", "", "   ", "SQL"], soft_skills=[""])

    assert posting.mandatory_skills == ["Python", "SQL"]
    assert posting.soft_skills == []


def test_null_lists_mean_empty() -> None:
    posting = JobPosting.model_validate(
        {"mandatory_skills": None, "preferred_skills": None, "soft_skills": None}
    )

    assert posting.mandatory_skills == posting.preferred_skills == posting.soft_skills == []


def test_a_blank_title_means_not_stated() -> None:
    assert JobPosting(job_title="   ").job_title is None


def test_duplicates_are_removed_ignoring_case_and_the_first_spelling_wins() -> None:
    posting = JobPosting(mandatory_skills=["Python", "SQL", "python", "PYTHON", "Sql"])

    assert posting.mandatory_skills == ["Python", "SQL"]


def test_duplicates_are_found_across_turkish_spellings() -> None:
    posting = JobPosting(mandatory_skills=["İş Hukuku", "iş hukuku", "İŞ HUKUKU"])

    assert posting.mandatory_skills == ["İş Hukuku"]


def test_a_skill_listed_as_mandatory_and_preferred_stays_mandatory() -> None:
    posting = JobPosting(
        mandatory_skills=["Python", "SQL"],
        preferred_skills=["sql", "AWS", "PYTHON"],
        soft_skills=["Python"],  # soft skills are a separate list and not part of this rule
    )

    assert posting.mandatory_skills == ["Python", "SQL"]
    assert posting.preferred_skills == ["AWS"]
    assert posting.soft_skills == ["Python"]


def test_the_order_of_the_skills_is_kept() -> None:
    skills = ["Zeta", "Alpha", "Mid", "Beta"]

    assert JobPosting(mandatory_skills=skills).mandatory_skills == skills


def test_a_skill_may_have_exactly_the_maximum_length_but_not_more() -> None:
    assert JobPosting(mandatory_skills=["x" * MAX_SKILL_CHARS]).mandatory_skills

    with pytest.raises(ValidationError) as error:
        JobPosting(mandatory_skills=["ok", "x" * (MAX_SKILL_CHARS + 1)])

    message = error.value.errors()[0]["msg"]  # the reason that goes back to the model
    assert f"item 1 is longer than {MAX_SKILL_CHARS} characters" in message
    assert "short name, not as a sentence" in message
    assert "x" * 20 not in message  # the text itself is not echoed back


def test_a_list_may_hold_exactly_the_maximum_number_of_skills_but_not_more() -> None:
    skills = [f"skill {n}" for n in range(MAX_SKILLS_PER_LIST)]

    assert len(JobPosting(preferred_skills=skills).preferred_skills) == MAX_SKILLS_PER_LIST
    with pytest.raises(ValidationError, match=f"more than {MAX_SKILLS_PER_LIST} items"):
        JobPosting(preferred_skills=[*skills, "one too many"])


def test_duplicates_do_not_count_towards_the_maximum() -> None:
    skills = [f"skill {n}" for n in range(MAX_SKILLS_PER_LIST)] * 2

    assert len(JobPosting(mandatory_skills=skills).mandatory_skills) == MAX_SKILLS_PER_LIST


# --- years --------------------------------------------------------------------------------


@pytest.mark.parametrize("years", [0, 1, 3, 10, MAX_YEARS_OF_EXPERIENCE])
def test_valid_years_are_accepted(years: int) -> None:
    assert JobPosting(minimum_years_of_experience=years).minimum_years_of_experience == years


@pytest.mark.parametrize(
    ("years", "message"),
    [
        (-1, "between 0 and 60"),
        (MAX_YEARS_OF_EXPERIENCE + 1, "between 0 and 60"),
        (True, "not true/false"),
        (False, "not true/false"),
        (3.5, "valid integer"),
        ("three", "valid integer"),
        ([3], "valid integer"),
    ],
)
def test_invalid_years_are_rejected(years: object, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        JobPosting.model_validate({"minimum_years_of_experience": years})


def test_years_default_to_none_and_none_is_accepted() -> None:
    assert JobPosting(minimum_years_of_experience=None).minimum_years_of_experience is None
    assert JobPosting.model_validate({}).minimum_years_of_experience is None


# --- strictness -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [
        {"unknown_field": 1},
        {"required_skills": ["Python"]},  # a plausible wrong name
        {"mandatory_skills": "Python"},  # a string where a list is expected
        {"mandatory_skills": [3]},  # a number where text is expected
        {"preferred_skills": {"a": "b"}},
        {"job_title": ["Analyst"]},
    ],
)
def test_wrong_fields_and_types_are_rejected(payload: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        JobPosting.model_validate(payload)


def test_models_share_the_llm_schema_base() -> None:
    assert issubclass(JobPosting, LLMSchemaModel)
    assert issubclass(JobPostingExtraction, LLMSchemaModel)


# === JobPostingExtraction ============================================================


def test_a_posting_answer_is_valid() -> None:
    extraction = JobPostingExtraction.model_validate(english_posting_answer())

    assert extraction.is_job_posting is True
    assert extraction.job_posting is not None
    assert extraction.job_posting.mandatory_skills[0] == "Python"


def test_a_not_a_posting_answer_has_no_posting() -> None:
    extraction = JobPostingExtraction.model_validate(not_a_posting_answer())

    assert extraction.is_job_posting is False and extraction.job_posting is None


def test_the_posting_defaults_to_none() -> None:
    assert JobPostingExtraction(is_job_posting=False).job_posting is None


def test_a_posting_is_required_when_the_text_is_one() -> None:
    with pytest.raises(ValidationError, match="job_posting must be provided"):
        JobPostingExtraction(is_job_posting=True)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"job_posting": None},
        {"is_job_posting": "maybe"},
        {"is_job_posting": True, "job_posting": {"mandatory_skills": "SQL"}},
        {"is_job_posting": True, "job_posting": {"minimum_years_of_experience": -2}},
        {"is_job_posting": True, "job_posting": None},
        {"is_job_posting": False, "extra": 1},
    ],
)
def test_invalid_answers_are_rejected(payload: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        JobPostingExtraction.model_validate(payload)


def test_errors_inside_the_posting_carry_the_full_field_path() -> None:
    with pytest.raises(ValidationError) as error:
        JobPostingExtraction.model_validate(posting_answer(years=-1))

    assert error.value.errors()[0]["loc"] == ("job_posting", "minimum_years_of_experience")


# === JSON schema sent to the model =====================================================


def test_is_job_posting_is_the_first_property_so_the_model_decides_before_it_extracts() -> None:
    assert list(JobPostingExtraction.model_json_schema()["properties"]) == [
        "is_job_posting",
        "job_posting",
    ]


def test_the_posting_has_exactly_the_fields_of_the_cards() -> None:
    properties = JobPostingExtraction.model_json_schema()["$defs"]["JobPosting"]["properties"]

    assert list(properties) == [
        "job_title",
        "mandatory_skills",
        "preferred_skills",
        "soft_skills",
        "language_requirements",
        "other_requirements",
        "minimum_years_of_experience",
        # Issue #2: skills offered as options ("Python, Java vb.") and the field of study.
        "skill_alternatives",
        "field_of_study",
    ]


def test_descriptions_tell_the_model_what_to_do_when_there_is_no_posting() -> None:
    properties = JobPostingExtraction.model_json_schema()["properties"]

    assert "recipe" in properties["is_job_posting"]["description"]
    assert "null" in properties["job_posting"]["description"]
    assert "Never create requirements" in properties["job_posting"]["description"]


def test_every_field_has_a_description_and_none_has_a_generated_title() -> None:
    schema = JobPostingExtraction.model_json_schema()
    posting = schema["$defs"]["JobPosting"]

    for properties in (schema["properties"], posting["properties"]):
        for name, prop in properties.items():
            assert prop.get("description"), f"{name} has no description"
            assert "title" not in prop, f"{name} has a generated title"


def test_field_descriptions_carry_the_key_rules_for_the_model() -> None:
    properties = JobPostingExtraction.model_json_schema()["$defs"]["JobPosting"]["properties"]

    assert "nice to have" in properties["preferred_skills"]["description"]
    assert "Never repeat a mandatory skill" in properties["preferred_skills"]["description"]
    assert "never guess" in properties["minimum_years_of_experience"]["description"]
    assert "senior" in properties["minimum_years_of_experience"]["description"]
    assert "null" in properties["job_title"]["description"]
    assert "teamwork" in properties["soft_skills"]["description"]


def test_years_are_a_nullable_integer_without_range_keywords() -> None:
    years = JobPostingExtraction.model_json_schema()["$defs"]["JobPosting"]["properties"][
        "minimum_years_of_experience"
    ]

    assert {"type": "integer"} in years["anyOf"] and {"type": "null"} in years["anyOf"]
    assert not {"minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum"} & set(years)


def test_skill_lists_are_plain_arrays_of_strings() -> None:
    properties = JobPostingExtraction.model_json_schema()["$defs"]["JobPosting"]["properties"]

    for name in ("mandatory_skills", "preferred_skills", "soft_skills"):
        assert properties[name]["type"] == "array"
        assert properties[name]["items"] == {"type": "string"}
        assert not {"minItems", "maxItems", "uniqueItems"} & set(properties[name])


def test_exported_schema_meets_the_openai_structured_output_rules() -> None:
    assert_openai_strict_compatible(JobPostingExtraction.model_json_schema(), request_schema=False)


def test_schema_stays_small_and_shallow_so_the_real_time_parse_stays_fast() -> None:
    schema = JobPostingExtraction.model_json_schema()
    properties, depth = measure(schema)

    # 100 is the OpenAI limit; the CV schema needs 50+ (S8-2: types; issue #2: option groups and
    # the field of study).
    assert properties <= 20
    assert depth <= 3  # S8-2: a list of language objects is one level deeper
    assert len(json.dumps(schema)) <= 4700  # the schema is sent with every request


def test_the_schema_is_json_serializable_and_stable() -> None:
    first = JobPostingExtraction.model_json_schema()

    assert json.dumps(first) == json.dumps(JobPostingExtraction.model_json_schema())


@pytest.mark.anyio
async def test_schema_sent_by_the_real_sdk_is_strict_mode_compatible() -> None:
    schema = await captured_request_schema(JobPostingExtraction, english_posting_answer())

    assert_openai_strict_compatible(schema, request_schema=True)
    for node in schema_nodes(schema):
        assert "default" not in node
    assert json.dumps(schema)


@pytest.mark.anyio
async def test_every_property_is_required_in_the_request_schema() -> None:
    schema = await captured_request_schema(JobPostingExtraction, english_posting_answer())

    posting = schema["$defs"]["JobPosting"]
    assert sorted(posting["required"]) == sorted(posting["properties"])
    assert sorted(schema["required"]) == ["is_job_posting", "job_posting"]
