"""Tests for HallucinationError: it names the exact words, and only what the model made up."""

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from app.core.exceptions import BaseAppException
from app.core.optimization import FabricatedItem, HallucinationError, OptimizationError

KAFKA = FabricatedItem("tool", "Kafka", "work_experience[0].bullet_points[1]")
DATE = FabricatedItem("date", "2015-03", "work_experience[1].start_date", expected="2022-09")


def many(count: int) -> list[FabricatedItem]:
    return [FabricatedItem("skill", f"Skill {n}", "skills.technical_skills") for n in range(count)]


def test_an_item_describes_itself_with_its_exact_words_and_place() -> None:
    assert KAFKA.describe() == "tool 'Kafka' (work_experience[0].bullet_points[1])"
    assert DATE.describe() == "date '2015-03' (work_experience[1].start_date)"


def test_the_instruction_says_exactly_what_the_model_made_up_and_what_to_do() -> None:
    assert KAFKA.instruction() == (
        "work_experience[0].bullet_points[1]: you hallucinated the tool 'Kafka', which is not in "
        "the original CV. Remove it, or use only wording the original CV already contains."
    )
    assert DATE.instruction() == (
        "work_experience[1].start_date: you changed the date '2015-03'; the original is "
        "'2022-09'. Use the original."
    )
    skill = FabricatedItem("skill", "AWS", "skills.technical_skills")
    assert "you hallucinated the skill 'AWS'" in skill.instruction()


def test_the_error_lists_every_item_in_its_message() -> None:
    error = HallucinationError([KAFKA, DATE])

    assert error.message == (
        "The optimized CV contains information that is not in the original CV: "
        "tool 'Kafka' (work_experience[0].bullet_points[1]); "
        "date '2015-03' (work_experience[1].start_date)."
    )
    assert str(error) == error.message and error.fabricated == (KAFKA, DATE)


def test_the_message_never_contains_what_the_original_cv_says() -> None:
    error = HallucinationError([DATE])

    assert "2022-09" not in error.message  # the original's date stays out of messages and logs
    assert "2022-09" in error.feedback()[0]  # but the model is told what to use


def test_a_long_list_is_shortened_in_the_message_but_complete_in_the_error() -> None:
    error = HallucinationError(many(25))

    assert len(error.fabricated) == 25
    assert "Skill 19" in error.message and "Skill 20" not in error.message
    assert error.message.endswith("and 5 more.")


def test_the_feedback_has_one_instruction_per_item_up_to_a_limit() -> None:
    assert len(HallucinationError(many(3)).feedback()) == 3
    assert len(HallucinationError(many(40)).feedback()) == 15


def test_an_error_without_items_is_a_programming_error() -> None:
    with pytest.raises(ValueError, match="at least one"):
        HallucinationError([])


def test_the_error_is_part_of_the_hierarchy_with_a_stable_code() -> None:
    error = HallucinationError([KAFKA])

    assert isinstance(error, OptimizationError) and isinstance(error, BaseAppException)
    assert (error.code, error.http_status) == ("hallucination_detected", 502)


def test_the_api_answers_with_the_standard_json_body(app: FastAPI) -> None:
    router = APIRouter(prefix="/__test__/hallucination")

    @router.get("/raise")
    def raise_error() -> None:
        raise HallucinationError([KAFKA])

    app.include_router(router)
    response = TestClient(app, raise_server_exceptions=False).get("/__test__/hallucination/raise")
    body = response.json()

    assert response.status_code == 502
    assert body["code"] == "hallucination_detected" and "tool 'Kafka'" in body["error"]
