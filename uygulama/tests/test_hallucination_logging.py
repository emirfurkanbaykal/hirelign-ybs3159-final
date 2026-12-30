"""What the anti-hallucination check logs: the kind of what was made up and how many, never what
(S8-1).

A rejected answer used to log only "items=1". To find out why a CV kept falling back to the
original, the person has to know whether it was a skill, a number or a date that the model added;
the words themselves are the person's (or the model's guess about them) and stay out of the log.
"""

import logging
import re

import pytest

from app.core.llm import LLMParsingError
from app.core.optimization import FabricatedItem, kind_counts
from app.schemas.cv import CV
from app.services.hallucination import build_hallucination_validator
from tests.fakes import FakeLLMProvider
from tests.optimization_samples import poisoned_answer
from tests.test_hallucination_validator import ORIGINAL, mutated
from tests.test_tailoring_service import CV_, JOB, SCORING, tailor_with

pytestmark = pytest.mark.anyio

V = build_hallucination_validator()


def item(kind: str, value: str = "x") -> FabricatedItem:
    return FabricatedItem(kind, value, "where")  # type: ignore[arg-type]


# === the counting =====================================================================


def test_kinds_are_counted_and_sorted() -> None:
    items = [item("tool"), item("number"), item("tool"), item("date"), item("tool")]

    assert kind_counts(items) == "date=1,number=1,tool=3"


def test_no_items_give_an_empty_text() -> None:
    assert kind_counts([]) == ""


def test_the_count_holds_the_kind_and_never_the_value() -> None:
    assert kind_counts([item("skill", "SECRET-SKILL"), item("company", "SECRET-CO")]) == (
        "company=1,skill=1"
    )


# === the validator's own line =========================================================


async def test_a_rejected_cv_is_logged_by_the_kinds_of_what_was_added(
    caplog: pytest.LogCaptureFixture,
) -> None:

    def add_three(cv: CV) -> None:
        cv.skills.technical_skills.append("Zorbify-Secret")
        cv.skills.technical_skills.append("Quuxify-Secret")
        cv.skills.soft_skills.append("Negotiation-Secret")

    optimized = mutated(ORIGINAL, add_three)

    with caplog.at_level(logging.WARNING), pytest.raises(Exception):  # noqa: B017
        await V.validate(ORIGINAL, optimized)

    line = next(
        m for m in (r.getMessage() for r in caplog.records) if "hallucination_detected" in m
    )
    assert line == "hallucination_detected items=3 kinds=skill=3"
    assert "Secret" not in caplog.text


# === the tailoring line ===============================================================


async def test_the_tailoring_log_names_the_kinds_of_the_rejection(
    caplog: pytest.LogCaptureFixture, log_stream: object
) -> None:
    llm = FakeLLMProvider(*[poisoned_answer(CV_, "Packaged services with Docker and Kafka.")] * 3)

    with caplog.at_level(logging.DEBUG):
        await tailor_with(llm).tailor(CV_, JOB, SCORING)

    lines = [r.getMessage() for r in caplog.records if "cv_tailoring_rejected" in r.getMessage()]
    assert lines and all(
        line.startswith("cv_tailoring_rejected attempt=") and " kinds=" in line for line in lines
    )
    checks = [r.getMessage() for r in caplog.records if "hallucination_detected" in r.getMessage()]
    assert checks and all(
        re.fullmatch(r"hallucination_detected items=\d+ kinds=\S+", c) for c in checks
    )
    assert "Kafka" not in caplog.text


async def test_a_rejection_that_is_not_a_hallucination_has_no_kinds(
    caplog: pytest.LogCaptureFixture,
) -> None:
    llm = FakeLLMProvider(*[LLMParsingError("bad", issues=("a",))] * 3)

    with caplog.at_level(logging.DEBUG):
        await tailor_with(llm).tailor(CV_, JOB, SCORING)

    lines = [r.getMessage() for r in caplog.records if "cv_tailoring_rejected" in r.getMessage()]
    assert lines and all("kinds=" not in line for line in lines)
