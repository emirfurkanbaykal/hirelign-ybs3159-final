"""Tests for the generator: one attempt, a prompt, an answer. It checks and retries nothing."""

import ast
import json
import logging
from pathlib import Path
from typing import Any

import pytest

from app.core.llm import LLMConfigurationError, LLMParsingError, LLMUnavailableError
from app.core.optimization import CVGenerator
from app.schemas.optimization import OptimizedCV
from app.services.optimization import LLMCVGenerator, build_cv_generator
from app.services.optimization.prompts import (
    FEEDBACK_MARKER,
    GAP_BEGIN,
    GAP_END,
    OPTIMIZATION_SYSTEM_PROMPT,
)
from tests.fakes import FakeLLMProvider
from tests.optimization_samples import (
    IMPROVABLE,
    MISSING_CRITICAL,
    answer_dict,
    good_answer,
    poisoned_answer,
    sample_cv,
    sample_job,
    sample_payload,
)
from tests.test_decision_engine import scoring_result

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parent.parent
CV_ = sample_cv()
JOB = sample_job()
SCORING = scoring_result(70, MISSING_CRITICAL, IMPROVABLE)


async def test_the_generator_returns_the_models_answer_as_an_optimized_cv() -> None:
    llm = FakeLLMProvider(answer_dict(good_answer(CV_)))

    result = await LLMCVGenerator(llm).generate(CV_, JOB, SCORING)

    assert isinstance(result, OptimizedCV) and result == good_answer(CV_)


async def test_one_structured_call_is_made_with_the_prompt_and_the_three_blocks() -> None:
    llm = FakeLLMProvider(good_answer(CV_))

    await LLMCVGenerator(llm).generate(CV_, JOB, SCORING)

    [(operation, system, user, schema)] = llm.calls
    assert operation == "generate_structured" and schema is OptimizedCV
    assert system == OPTIMIZATION_SYSTEM_PROMPT
    assert GAP_BEGIN in user and "Kubernetes" in user and FEEDBACK_MARKER not in user


async def test_the_model_is_told_exactly_which_requirements_the_candidate_lacks() -> None:
    llm = FakeLLMProvider(good_answer(CV_))

    await LLMCVGenerator(llm).generate(CV_, JOB, SCORING)

    gaps = json.loads(llm.calls[0][2].split(GAP_BEGIN + "\n")[1].split("\n" + GAP_END)[0])
    lacking = {item["requirement"]: item for item in gaps["forbidden_terms"]}
    assert set(lacking) == {"Kubernetes", "Terraform"}
    assert "k8s" in lacking["Kubernetes"]["also_written_as"]
    assert gaps["usable_keywords"] == ["Python", "FastAPI", "PostgreSQL", "Docker"]


async def test_feedback_is_put_into_the_message_for_the_model() -> None:
    llm = FakeLLMProvider(good_answer(CV_))
    lines = ("work_experience[0].bullet_points[2]: you hallucinated the tool 'AWS'.",)

    await LLMCVGenerator(llm).generate(CV_, JOB, SCORING, feedback=lines)

    user = llm.calls[0][2]
    assert user.split(FEEDBACK_MARKER)[1].count("- ") == 1
    assert "you hallucinated the tool 'AWS'" in user.split(FEEDBACK_MARKER)[1]


async def test_the_model_is_not_sent_the_contact_details() -> None:
    llm = FakeLLMProvider(good_answer(CV_))

    await LLMCVGenerator(llm).generate(CV_, JOB, SCORING)

    for value in sample_payload()["contact"].values():
        if isinstance(value, str) and value and not value.startswith("http"):
            assert value not in llm.calls[0][2]


async def test_each_call_makes_exactly_one_request_and_never_retries() -> None:
    llm = FakeLLMProvider(poisoned_answer(CV_), good_answer(CV_))

    result = await LLMCVGenerator(llm).generate(CV_, JOB, SCORING)

    assert len(llm.calls) == 1 and result == poisoned_answer(CV_)  # the second answer is untouched


async def test_the_generator_does_not_judge_the_answer() -> None:
    hallucinated = poisoned_answer(CV_, "Operated Kubernetes and Kafka for 99 teams!")

    assert (
        await LLMCVGenerator(FakeLLMProvider(hallucinated)).generate(CV_, JOB, SCORING)
        == hallucinated
    )


async def test_an_answer_that_breaks_the_schema_surfaces_with_its_issues() -> None:
    broken = answer_dict(good_answer(CV_))
    broken["work_experience"][0]["bullet_points"][0]["source_bullets"] = []

    with pytest.raises(LLMParsingError) as error:
        await LLMCVGenerator(FakeLLMProvider(broken)).generate(CV_, JOB, SCORING)

    assert any("source_bullets" in issue for issue in error.value.issues)


@pytest.mark.parametrize("error", [LLMUnavailableError("down"), LLMConfigurationError("bad key")])
async def test_infrastructure_errors_pass_through(error: Exception) -> None:
    llm = FakeLLMProvider(error, good_answer(CV_))

    with pytest.raises(type(error)):
        await LLMCVGenerator(llm).generate(CV_, JOB, SCORING)

    assert len(llm.calls) == 1


async def test_only_counts_are_logged(caplog: pytest.LogCaptureFixture, log_stream: Any) -> None:
    llm = FakeLLMProvider(good_answer(CV_))

    with caplog.at_level(logging.DEBUG):
        await LLMCVGenerator(llm).generate(CV_, JOB, SCORING, feedback=("one",))

    output = log_stream.getvalue() + caplog.text
    assert "cv_generated" in output
    assert "positions=3 projects=0 bullets=5 forbidden=2 feedback=1" in output
    for secret in ("Globex", "REST APIs", "Kubernetes", "report generation"):
        assert secret not in output


def test_the_generator_satisfies_its_interface_and_the_factory_builds_one() -> None:
    assert isinstance(LLMCVGenerator(FakeLLMProvider()), CVGenerator)
    assert isinstance(build_cv_generator(FakeLLMProvider()), CVGenerator)


def test_the_loop_does_not_live_in_the_generator() -> None:
    tree = ast.parse(
        (ROOT / "app" / "services" / "optimization" / "generator.py").read_text("utf-8")
    )
    names = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}

    assert "tenacity" not in names
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.For | ast.While)]
