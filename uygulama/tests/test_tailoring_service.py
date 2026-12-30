"""Integration tests of the tailoring loop (S3-3): generate -> validate -> reject/retry -> fallback.

Most tests run the whole stack with a mocked LLM (``FakeLLMProvider``): the real generator and
prompt, the real hallucination validator and the real rule checks. Some use a scripted generator
to count calls and read the feedback exactly.
"""

import ast
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from app.core.config import Settings
from app.core.llm import LLMConfigurationError, LLMParsingError, LLMUnavailableError
from app.core.optimization import CVTailor, FabricatedItem, HallucinationError, RuleViolationError
from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting
from app.schemas.optimization import OptimizedCV
from app.schemas.scoring import ScoringResult
from app.schemas.tailoring import TailoringResult
from app.services.hallucination import build_hallucination_validator
from app.services.optimization import LLMCVGenerator, TailoringService, build_cv_tailor
from app.services.optimization.guards import check_output
from app.services.optimization.prompts import FEEDBACK_MARKER
from app.services.optimization.tailoring import FALLBACK_WARNINGS, MAX_ALLOWED_RETRIES
from app.services.skills import SkillDictionary
from tests.fakes import FakeLLMProvider
from tests.golden_set.loader import bundled_golden_set
from tests.golden_set.scoring_adapter import LabelsJobParser
from tests.optimization_samples import (
    IMPROVABLE,
    MISSING_CRITICAL,
    answer_dict,
    every_sentence_with,
    first_bullet_with,
    good_answer,
    poisoned_answer,
    rewrite_all,
    sample_cv,
    sample_job,
)
from tests.test_decision_engine import scoring_result
from tests.test_decision_messages import golden_decisions

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parent.parent
CV_ = sample_cv()
JOB = sample_job()
SCORING = scoring_result(70, MISSING_CRITICAL, IMPROVABLE)
VALIDATOR = build_hallucination_validator()


def tailor_with(llm: FakeLLMProvider, retries: int = 2) -> TailoringService:
    """The real loop around a mocked LLM."""
    return TailoringService(LLMCVGenerator(llm), VALIDATOR, max_retries=retries)


class ScriptedGenerator:
    """A generator that returns scripted answers (or raises) and records the feedback it got."""

    def __init__(self, *script: OptimizedCV | Exception, repeat_last: bool = False) -> None:
        self._script = list(script)
        self._repeat = repeat_last
        self.feedback: list[tuple[str, ...]] = []

    @property
    def calls(self) -> int:
        return len(self.feedback)

    async def generate(
        self, cv: CV, job: JobPosting, scoring: ScoringResult, *, feedback: Sequence[str] = ()
    ) -> OptimizedCV:
        self.feedback.append(tuple(feedback))
        if not self._script:
            raise AssertionError("the generator was called more often than scripted")
        item = self._script[0] if self._repeat else self._script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def scripted(generator: ScriptedGenerator, retries: int = 2) -> TailoringService:
    return TailoringService(generator, VALIDATOR, max_retries=retries)


# === AC4: a clean answer ends the loop at once ========================================


async def test_a_clean_answer_on_the_first_try_is_returned_after_one_call() -> None:
    llm = FakeLLMProvider(answer_dict(good_answer(CV_)), good_answer(CV_))

    result = await tailor_with(llm).tailor(CV_, JOB, SCORING)

    assert (result.status, result.attempts, len(llm.calls)) == ("optimized", 1, 1)
    assert result.warning is None and result.fallback_reason is None
    assert result.optimized == good_answer(CV_)


async def test_the_returned_cv_has_the_rewritten_bullets_and_everything_else_original() -> None:
    result = await tailor_with(FakeLLMProvider(good_answer(CV_))).tailor(CV_, JOB, SCORING)

    tailored = result.cv
    assert tailored.work_experience[0].bullet_points[0] == (
        "Developed REST APIs in Python with FastAPI for 20 internal teams."
    )
    assert tailored.work_experience[0].bullet_points != CV_.work_experience[0].bullet_points
    for field in ("contact", "education", "skills", "certifications", "languages", "projects"):
        assert getattr(tailored, field) == getattr(CV_, field)
    assert [(p.company, p.start_date, p.end_date) for p in tailored.work_experience] == [
        (p.company, p.start_date, p.end_date) for p in CV_.work_experience
    ]


async def test_the_original_cv_object_is_never_changed() -> None:
    before = CV_.model_dump()

    await tailor_with(FakeLLMProvider(good_answer(CV_))).tailor(CV_, JOB, SCORING)
    await tailor_with(FakeLLMProvider(*[poisoned_answer(CV_)] * 3)).tailor(CV_, JOB, SCORING)

    assert CV_.model_dump() == before


# === DoD: the LLM fails once and succeeds on the second try (AC2, AC4) ================


async def test_the_llm_fails_once_and_succeeds_on_the_second_try() -> None:
    llm = FakeLLMProvider(answer_dict(poisoned_answer(CV_)), answer_dict(good_answer(CV_)))

    result = await tailor_with(llm).tailor(CV_, JOB, SCORING)

    assert (result.status, result.attempts, len(llm.calls)) == ("optimized", 2, 2)
    assert result.optimized == good_answer(CV_)
    assert "Kafka" not in result.cv.model_dump_json()  # the rejected answer left no trace


async def test_the_loop_exits_at_the_first_clean_answer_and_asks_no_more() -> None:
    llm = FakeLLMProvider(
        poisoned_answer(CV_), poisoned_answer(CV_), good_answer(CV_), good_answer(CV_)
    )

    result = await tailor_with(llm, retries=3).tailor(CV_, JOB, SCORING)

    assert (result.attempts, len(llm.calls)) == (3, 3)  # the fourth scripted answer is never used


# === AC2: the model is told exactly what it hallucinated ==============================


async def test_the_retry_prompt_names_the_hallucinated_word() -> None:
    llm = FakeLLMProvider(
        poisoned_answer(CV_, "Packaged services with Docker on AWS.", one_sentence=True),
        good_answer(CV_),
    )

    await tailor_with(llm).tailor(CV_, JOB, SCORING)

    first_user, second_user = llm.calls[0][2], llm.calls[1][2]
    assert FEEDBACK_MARKER not in first_user
    feedback = second_user.split(FEEDBACK_MARKER)[1]
    assert "work_experience[0].bullet_points[2]: you hallucinated the tool 'AWS'" in feedback
    assert "Remove it" in feedback


async def test_every_fabricated_item_gets_its_own_instruction() -> None:
    generator = ScriptedGenerator(
        poisoned_answer(CV_, "Packaged services with Docker and Kafka using Zorbify in 2010."),
        good_answer(CV_),
    )

    await scripted(generator).tailor(CV_, JOB, SCORING)

    lines = generator.feedback[1]
    assert any("tool 'Kafka'" in line for line in lines)
    assert any("term 'Zorbify'" in line for line in lines)
    assert any("date '2010'" in line for line in lines)


async def test_the_first_attempt_has_no_feedback_and_each_retry_only_the_latest() -> None:
    generator = ScriptedGenerator(
        poisoned_answer(CV_, "Used Kafka."), poisoned_answer(CV_, "Used Zorbify."), good_answer(CV_)
    )

    await scripted(generator).tailor(CV_, JOB, SCORING)

    assert generator.feedback[0] == ()
    assert any("Kafka" in line for line in generator.feedback[1])
    assert any("Zorbify" in line for line in generator.feedback[2])
    assert not any("Kafka" in line for line in generator.feedback[2])


async def test_rule_problems_found_next_to_a_hallucination_are_told_too() -> None:
    both = poisoned_answer(CV_, "Spearheaded Docker packaging on Kafka!")
    generator = ScriptedGenerator(both, good_answer(CV_))

    await scripted(generator).tailor(CV_, JOB, SCORING)

    joined = " ".join(generator.feedback[1])
    assert (
        "tool 'Kafka'" in joined and "buzzword 'spearheaded'" in joined and "exclamation" in joined
    )


async def test_a_schema_violation_is_retried_with_its_issues() -> None:
    broken = answer_dict(good_answer(CV_))
    broken["work_experience"][0]["bullet_points"][0]["source_bullets"] = []
    llm = FakeLLMProvider(broken, good_answer(CV_))

    result = await tailor_with(llm).tailor(CV_, JOB, SCORING)

    assert result.status == "optimized" and result.attempts == 2
    assert "source_bullets" in llm.calls[1][2].split(FEEDBACK_MARKER)[1]


async def test_a_rule_violation_without_a_hallucination_is_retried_too() -> None:
    generator = ScriptedGenerator(
        poisoned_answer(CV_, "Packaged services with Docker!"), good_answer(CV_)
    )

    result = await scripted(generator).tailor(CV_, JOB, SCORING)

    assert result.attempts == 2 and any(
        "exclamation mark" in line for line in generator.feedback[1]
    )


async def test_a_refusal_is_retried_like_a_broken_answer() -> None:
    generator = ScriptedGenerator(LLMParsingError("The model refused"), good_answer(CV_))

    result = await scripted(generator).tailor(CV_, JOB, SCORING)

    assert result.attempts == 2 and generator.feedback[1] == ("The model refused",)


# === AC1: validated before anything is returned =======================================


class RecordingGuard:
    """A validator that records the order of events and can be told to refuse."""

    def __init__(self, refuse_final: bool = False) -> None:
        self.events: list[str] = []
        self.seen: list[Any] = []
        self.refuse_final = refuse_final

    async def validate_optimized(self, original: CV, optimized: OptimizedCV) -> None:
        self.events.append("validate_optimized")
        self.seen.append(optimized)

    async def validate(self, original: CV, optimized: CV) -> None:
        self.events.append("validate")
        if self.refuse_final:
            raise HallucinationError([FabricatedItem("skill", "AWS", "skills.technical_skills")])


async def test_the_answer_goes_to_the_validator_before_anything_is_returned() -> None:
    guard = RecordingGuard()
    generator = ScriptedGenerator(good_answer(CV_))

    result = await TailoringService(generator, guard, max_retries=2).tailor(CV_, JOB, SCORING)

    assert guard.events == ["validate_optimized", "validate"]
    assert guard.seen == [good_answer(CV_)] and result.optimized is guard.seen[0]


async def test_the_validator_sees_every_attempt_even_one_a_rule_check_rejects() -> None:
    guard = RecordingGuard()
    # "Kubernetes" is a requirement the candidate lacks: the rule checks reject this answer.
    generator = ScriptedGenerator(poisoned_answer(CV_, "Operated Kubernetes."), good_answer(CV_))

    result = await TailoringService(generator, guard, max_retries=2).tailor(CV_, JOB, SCORING)

    assert result.attempts == 2
    assert guard.events == ["validate_optimized", "validate_optimized", "validate"]


async def test_the_merged_cv_is_validated_one_last_time_and_never_returned_if_refused() -> None:
    guard = RecordingGuard(refuse_final=True)
    generator = ScriptedGenerator(good_answer(CV_), repeat_last=True)

    result = await TailoringService(generator, guard, max_retries=1).tailor(CV_, JOB, SCORING)

    assert result.status == "fallback" and result.cv == CV_ and generator.calls == 2
    assert guard.events == ["validate_optimized", "validate", "validate_optimized", "validate"]


# === DoD: the LLM always fails: the safe fallback and the attempt limit (AC3) =========


async def test_a_model_that_always_hallucinates_gets_the_original_cv_back_with_a_warning() -> None:
    llm = FakeLLMProvider(*[answer_dict(poisoned_answer(CV_)) for _ in range(3)])

    result = await tailor_with(llm, retries=2).tailor(CV_, JOB, SCORING)

    assert result.status == "fallback" and result.fallback_reason == "hallucination"
    assert result.cv == CV_ and result.cv is not CV_  # the original, untouched, as a copy
    assert result.optimized is None and result.attempts == 3 and len(llm.calls) == 3
    assert result.warning == FALLBACK_WARNINGS[("tr", True)]


async def test_the_rejected_data_never_appears_in_the_fallback() -> None:
    llm = FakeLLMProvider(*[poisoned_answer(CV_, "Packaged services with Docker and Kafka.")] * 3)

    result = await tailor_with(llm).tailor(CV_, JOB, SCORING)

    dumped = result.model_dump_json()
    assert "Kafka" not in dumped and "Developed REST APIs" not in dumped  # nor the other rewrites


@pytest.mark.parametrize("retries", range(MAX_ALLOWED_RETRIES + 1))
async def test_the_model_is_asked_at_most_max_retries_plus_one_times(retries: int) -> None:
    generator = ScriptedGenerator(poisoned_answer(CV_), repeat_last=True)  # would answer forever

    result = await scripted(generator, retries).tailor(CV_, JOB, SCORING)

    assert generator.calls == retries + 1 == result.attempts
    assert result.status == "fallback" and result.cv == CV_


async def test_the_limit_holds_for_every_kind_of_rejection() -> None:
    for answer in (
        poisoned_answer(CV_),  # hallucination
        poisoned_answer(CV_, "Packaged services with Docker!"),  # rule violation
        LLMParsingError("broken"),  # invalid output
    ):
        generator = ScriptedGenerator(answer, repeat_last=True)

        result = await scripted(generator, 3).tailor(CV_, JOB, SCORING)

        assert generator.calls == 4 and result.status == "fallback"


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (poisoned_answer(CV_), "hallucination"),
        (poisoned_answer(CV_, "Packaged services with Docker!"), "rule_violation"),
        (LLMParsingError("broken"), "invalid_output"),
    ],
)
async def test_the_fallback_says_why(answer: Any, reason: str) -> None:
    result = await scripted(ScriptedGenerator(answer, repeat_last=True), 1).tailor(
        CV_, JOB, SCORING
    )

    assert result.fallback_reason == reason


async def test_the_warning_is_in_the_language_asked_for_and_names_the_cause() -> None:
    always = poisoned_answer(CV_)
    always_wrong_tone = poisoned_answer(CV_, "Packaged services with Docker!")

    async def run(answer: OptimizedCV, language: Any) -> str:
        result = await scripted(ScriptedGenerator(answer, repeat_last=True), 0).tailor(
            CV_, JOB, SCORING, language=language
        )
        assert result.warning is not None
        return result.warning

    assert (await run(always, "tr")).startswith("CV'n bu ilana göre otomatik olarak uyarlanamadı")
    assert "orijinal, değiştirilmemiş CV" in await run(always, "tr")
    assert "original, unchanged CV" in await run(always, "en")
    assert await run(always, "en") != await run(always_wrong_tone, "en")
    assert "yapay zeka kurallara uygun" in await run(always_wrong_tone, "tr")


async def test_the_default_language_of_the_warning_is_turkish() -> None:
    result = await scripted(ScriptedGenerator(poisoned_answer(CV_), repeat_last=True), 0).tailor(
        CV_, JOB, SCORING
    )

    assert result.warning is not None and result.warning.startswith("CV'n ")


async def test_a_late_success_after_failures_is_not_a_fallback() -> None:
    generator = ScriptedGenerator(
        poisoned_answer(CV_),
        LLMParsingError("broken"),
        poisoned_answer(CV_, "Used Zorbify."),
        good_answer(CV_),
    )

    result = await scripted(generator, 3).tailor(CV_, JOB, SCORING)

    assert (result.status, result.attempts) == ("optimized", 4)


# === the loop is a tenacity loop with hard limits =====================================


def test_the_retry_loop_is_built_with_tenacity_and_nothing_else() -> None:
    tree = ast.parse(
        (ROOT / "app" / "services" / "optimization" / "tailoring.py").read_text("utf-8")
    )
    imported = {
        a.name
        for n in ast.walk(tree)
        if isinstance(n, ast.ImportFrom) and n.module == "tenacity"
        for a in n.names
    }

    assert {"AsyncRetrying", "stop_after_attempt", "retry_if_exception_type"} <= imported
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.While)]  # no hand-made loop
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.For)]


def test_the_hard_limit_is_the_upper_bound_of_the_setting() -> None:
    limit = next(
        m for m in Settings.model_fields["optimize_max_retries"].metadata if hasattr(m, "le")
    )

    assert (
        MAX_ALLOWED_RETRIES == 5 == limit.le
    )  # a setting can never ask for more than the loop allows


@pytest.mark.parametrize("retries", [-1, MAX_ALLOWED_RETRIES + 1, 100])
def test_a_limit_outside_the_allowed_range_is_refused(retries: int) -> None:
    with pytest.raises(ValueError, match="max_retries"):
        TailoringService(ScriptedGenerator(), VALIDATOR, max_retries=retries)


async def test_the_limit_comes_from_the_settings(settings: Settings) -> None:
    for retries in (0, 1, 4):
        llm = FakeLLMProvider(*[poisoned_answer(CV_) for _ in range(retries + 1)])
        tailor = build_cv_tailor(settings.model_copy(update={"optimize_max_retries": retries}), llm)

        result = await tailor.tailor(CV_, JOB, SCORING)

        assert (result.status, len(llm.calls)) == ("fallback", retries + 1)


async def test_the_default_setting_allows_three_attempts(settings: Settings) -> None:
    llm = FakeLLMProvider(*[poisoned_answer(CV_) for _ in range(3)])

    result = await build_cv_tailor(settings, llm).tailor(CV_, JOB, SCORING)

    assert settings.optimize_max_retries == 2 and result.attempts == 3


async def test_the_tailor_built_by_the_factory_has_the_validator_and_satisfies_the_interface(
    settings: Settings,
) -> None:
    llm = FakeLLMProvider(poisoned_answer(CV_, "Used Terraform and Kafka."), good_answer(CV_))

    tailor = build_cv_tailor(settings, llm)
    result = await tailor.tailor(CV_, JOB, SCORING)

    assert isinstance(tailor, CVTailor) and result.attempts == 2


# === what is not hidden ===============================================================


@pytest.mark.parametrize("error", [LLMUnavailableError("down"), LLMConfigurationError("bad key")])
async def test_infrastructure_errors_are_not_turned_into_a_fallback(error: Exception) -> None:
    generator = ScriptedGenerator(error, good_answer(CV_))

    with pytest.raises(type(error)):
        await scripted(generator).tailor(CV_, JOB, SCORING)

    assert generator.calls == 1  # no retry: the model is not to blame


async def test_an_outage_after_a_rejection_still_raises() -> None:
    generator = ScriptedGenerator(poisoned_answer(CV_), LLMUnavailableError("down"))

    with pytest.raises(LLMUnavailableError):
        await scripted(generator).tailor(CV_, JOB, SCORING)

    assert generator.calls == 2


# === nothing to rewrite ===============================================================


async def test_a_cv_with_nothing_to_rewrite_needs_no_model() -> None:
    cv = sample_cv(
        summary=None,
        work_experience=[{"company": "Globex Ltd", "job_title": "Developer"}],
        projects=[{"name": "Notes"}],
    )
    generator = ScriptedGenerator()  # a call would fail the test

    result = await scripted(generator).tailor(cv, JOB, SCORING)

    assert (result.status, result.attempts, generator.calls) == ("unchanged", 0, 0)
    assert result.cv == cv and result.optimized is not None and result.warning is None


# === privacy ==========================================================================


async def test_only_counts_and_reasons_are_logged(
    caplog: pytest.LogCaptureFixture, log_stream: Any
) -> None:
    llm = FakeLLMProvider(*[poisoned_answer(CV_, "Packaged services with Docker and Kafka.")] * 3)

    with caplog.at_level(logging.DEBUG):
        await tailor_with(llm).tailor(CV_, JOB, SCORING)

    output = log_stream.getvalue() + caplog.text
    assert "cv_tailoring_rejected attempt=1 reason=hallucination" in output
    assert "cv_tailoring_fallback attempts=3 reason=hallucination" in output
    for secret in ("Kafka", "Globex", "REST APIs", "report generation", "Docker"):
        assert secret not in output


# === the 15 golden CVs ================================================================


async def golden_inputs() -> list[tuple[str, CV, Any, Any]]:
    golden = bundled_golden_set()
    decisions = await golden_decisions()
    parser = LabelsJobParser(golden)
    return [
        (case.id, case.cv, await parser.parse(case.job.description), decisions[case.id][0])
        for case in golden.cases
    ]


async def test_a_faithful_rewrite_of_every_golden_cv_is_accepted_on_the_first_try() -> None:
    for case_id, cv, job, scoring in await golden_inputs():
        generator = ScriptedGenerator(rewrite_all(cv))

        result = await scripted(generator).tailor(cv, job, scoring)

        assert (result.status, result.attempts) == ("optimized", 1), case_id
        assert result.cv == cv, case_id


async def test_a_poisoned_first_answer_is_replaced_in_every_golden_case() -> None:
    for case_id, cv, job, scoring in await golden_inputs():
        generator = ScriptedGenerator(first_bullet_with(cv, "using Zorbify."), rewrite_all(cv))

        result = await scripted(generator).tailor(cv, job, scoring)

        assert (result.status, result.attempts) == ("optimized", 2), case_id
        assert "Zorbify" not in result.cv.model_dump_json(), case_id
        assert any("term 'Zorbify'" in line for line in generator.feedback[1]), case_id


async def test_a_model_that_always_hallucinates_gets_the_original_back_in_every_golden_case() -> (
    None
):
    for case_id, cv, job, scoring in await golden_inputs():
        generator = ScriptedGenerator(
            every_sentence_with(cv, "using Zorbify and Kafka."), repeat_last=True
        )

        result = await scripted(generator, 2).tailor(cv, job, scoring)

        assert result.status == "fallback" and result.cv == cv and generator.calls == 3, case_id
        assert "Zorbify" not in result.model_dump_json(), case_id


def test_the_result_type_is_exported_for_callers() -> None:
    assert TailoringResult.model_fields["cv"].annotation is CV
    assert RuleViolationError.code == "optimization_rule_violation"


# === S8-3b: a keyword named too often is refused by the rule check ======================


def _with_text(text: str) -> OptimizedCV:
    data = answer_dict(good_answer(CV_))
    data["work_experience"][0]["bullet_points"][0]["text"] = text
    return OptimizedCV.model_validate(data)


def test_a_keyword_named_three_times_in_a_position_is_a_problem() -> None:
    answer = _with_text("Built Python APIs: Python services and Python tests for 20 teams.")

    problems = check_output(answer, CV_, JOB, SCORING, SkillDictionary.bundled())

    assert any("work_experience[0]: names the keyword 'Python' 3 times" in p for p in problems)


def test_two_mentions_in_a_position_are_fine() -> None:
    answer = _with_text("Built Python APIs and Python services for 20 internal teams.")

    problems = check_output(answer, CV_, JOB, SCORING, SkillDictionary.bundled())

    assert not [p for p in problems if "names the keyword" in p]


def test_the_limit_is_the_one_given() -> None:
    answer = _with_text("Built Python APIs: Python services and Python tests for 20 teams.")

    relaxed = check_output(answer, CV_, JOB, SCORING, SkillDictionary.bundled(), 3)

    assert not [p for p in relaxed if "names the keyword" in p]


def test_a_repetition_the_original_already_had_is_allowed() -> None:
    cv = sample_cv()
    cv.work_experience[0].bullet_points[0] = "Python, Python, Python and Python again for 20 teams."
    answer = rewrite_all(cv)

    problems = check_output(answer, cv, JOB, SCORING, SkillDictionary.bundled())

    assert not [p for p in problems if "names the keyword" in p]


def test_a_summary_that_repeats_a_keyword_is_a_problem() -> None:
    answer = good_answer(CV_).model_copy(
        update={"summary": "Python developer: Python, Python and Python for APIs."}
    )

    problems = check_output(answer, CV_, JOB, SCORING, SkillDictionary.bundled())

    assert any(p.startswith("summary: names the keyword 'Python'") for p in problems)


def test_a_keyword_named_under_two_of_its_names_is_one_problem() -> None:
    job = JobPosting(
        job_title="Data Engineer",
        mandatory_skills=["Machine Learning"],
        preferred_skills=["Makine öğrenmesi"],
    )
    cv = sample_cv()
    cv.work_experience[0].bullet_points[0] = "Built machine learning APIs for 20 internal teams."
    answer = rewrite_all(cv)
    answer.work_experience[0].bullet_points[
        0
    ].text = "Built machine learning, ML and makine öğrenmesi APIs for 20 teams."

    problems = check_output(answer, cv, job, SCORING, SkillDictionary.bundled())

    assert len([p for p in problems if "names the keyword" in p]) == 1


def test_mentions_in_different_bullets_of_one_position_add_up() -> None:
    answer = _with_text("Built Python APIs and Python services for 20 internal teams.")
    answer.work_experience[0].bullet_points[1].text = (
        answer.work_experience[0].bullet_points[1].text.rstrip(".") + " in Python."
    )

    problems = check_output(answer, CV_, JOB, SCORING, SkillDictionary.bundled())

    assert any("work_experience[0]: names the keyword 'Python' 3 times" in p for p in problems)


async def test_the_service_gives_the_limit_to_the_loop_and_to_the_salvage() -> None:
    data = answer_dict(
        poisoned_answer(CV_, "Packaged services with Docker on AWS.", one_sentence=True)
    )
    data["work_experience"][0]["bullet_points"][0][
        "text"
    ] = "Built Python APIs: Python services and Python tests for 20 teams."
    data["work_experience"][0]["bullet_points"][0]["keywords_used"] = ["Python"]
    answer = OptimizedCV.model_validate(data)

    async def where(limit: int) -> tuple[str, ...]:
        service = TailoringService(
            LLMCVGenerator(FakeLLMProvider(answer, answer)),
            VALIDATOR,
            max_retries=1,
            max_keyword_mentions=limit,
        )
        return (await service.tailor(CV_, JOB, SCORING)).fallback_where

    assert await where(3) == ("work_experience[0].bullet_points[2]",)  # only the invented tool
    assert "work_experience[0]" in await where(2)  # the repetition costs the whole position
