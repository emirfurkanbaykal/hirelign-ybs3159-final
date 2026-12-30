"""The cover letter in the pipeline: written only after a successful optimization."""

from datetime import date
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.llm import LLMUnavailableError
from app.schemas.cover_letter import CoverLetterDraft, CoverLetterResult, LetterBrief
from app.schemas.cv import CV
from app.schemas.optimization import OptimizedCV
from app.schemas.scoring import ScoringResult
from app.schemas.uplift import OptimizationOutcome
from app.services.cover_letter import CoverLetterService, fallback_paragraphs
from app.services.hallucination import build_hallucination_validator
from app.services.optimization import TailoringService
from app.services.uplift import OptimizationPipeline, build_optimization_pipeline
from tests.cover_letter_samples import ScriptedLetters, draft
from tests.embedding_fakes import ToyMultilingualEmbedder
from tests.fakes import FakeLLMProvider
from tests.golden_set.loader import bundled_golden_set
from tests.golden_set.scoring_adapter import GOLDEN_AS_OF, LabelsJobParser
from tests.optimization_samples import answer_dict, every_sentence_with, rewrite_all, sample_cv
from tests.test_optimization_pipeline import NORMALIZER, Faithful, Generator, scorer
from tests.test_uplift_schema import BASELINE, FALLBACK, OPTIMIZED, UPLIFT
from tests.uplift_samples import uplift_job

pytestmark = pytest.mark.anyio

VALIDATOR = build_hallucination_validator()
CV_ = sample_cv()
JOB = uplift_job().model_copy(update={"job_title": "Backend Engineer"})
DAY = date(2026, 10, 1)


def letters(generator: Any, retries: int = 1) -> CoverLetterService:
    return CoverLetterService(generator, VALIDATOR, max_retries=retries)


def pipeline(generator: Any, writer: Any, *, surface: bool = True) -> OptimizationPipeline:
    return OptimizationPipeline(
        scorer(),
        TailoringService(generator, VALIDATOR, max_retries=1),
        NORMALIZER,
        VALIDATOR,
        surface_skills=surface,
        cover_letters=writer,
        today=lambda: DAY,
    )


class TemplateLetters:
    """A letter generator that answers with the plain template (always clean)."""

    async def generate(self, cv: CV, brief: LetterBrief, *, feedback: Any = ()) -> CoverLetterDraft:
        first, second, third = fallback_paragraphs(cv, brief)
        return CoverLetterDraft(
            hook=first,
            value_proposition=second,
            call_to_action=third,
            skills_highlighted=brief.strongest_skills[:4],
        )


# === the letter follows a successful optimization =====================================


async def test_the_letter_is_written_for_the_optimized_cv_after_the_uplift() -> None:
    scripted = ScriptedLetters(draft())

    outcome = await pipeline(Faithful(), letters(scripted)).run(
        CV_, JOB, company_name="Acme Corp", language="en"
    )

    assert outcome.tailoring.status == "optimized" and outcome.uplift is not None
    result = outcome.cover_letter
    assert result is not None and result.status == "generated" and result.letter is not None
    assert scripted.cvs == [outcome.cv]  # written from the final CV, with its surfaced skill
    assert "pytest" in outcome.cv.skills.technical_skills
    assert (
        result.letter.company_name == "Acme Corp" and result.letter.job_title == "Backend Engineer"
    )
    assert len(result.letter.paragraphs) == 3


async def test_the_strongest_skills_come_from_the_re_scored_cv() -> None:
    surfaced = ScriptedLetters(draft())
    plain = ScriptedLetters(draft())

    await pipeline(Faithful(), letters(surfaced)).run(
        CV_, JOB, company_name="Acme Corp", language="en"
    )
    await pipeline(Faithful(), letters(plain), surface=False).run(
        CV_, JOB, company_name="Acme Corp", language="en"
    )

    assert "pytest" in surfaced.briefs[0].strongest_skills  # now a skill of the CV
    assert "pytest" not in plain.briefs[0].strongest_skills  # still not matched


async def test_the_company_and_the_language_reach_the_letter() -> None:
    scripted = ScriptedLetters(draft(company="Initech GmbH", language="tr"))

    outcome = await pipeline(Faithful(), letters(scripted)).run(
        CV_, JOB, company_name="Initech GmbH", language="tr"
    )

    brief = scripted.briefs[0]
    assert (brief.company_name, brief.language) == ("Initech GmbH", "tr")
    assert outcome.cover_letter is not None and outcome.cover_letter.letter is not None


async def test_without_a_company_the_letter_is_generic() -> None:
    scripted = ScriptedLetters(draft(company=None))

    outcome = await pipeline(Faithful(), letters(scripted)).run(CV_, JOB, language="en")

    assert scripted.briefs[0].company_name is None
    assert outcome.cover_letter is not None and outcome.cover_letter.letter is not None
    assert outcome.cover_letter.letter.salutation == "Dear Hiring Manager,"


class SpyWriter:
    """A letter writer that records what the pipeline hands it."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def write(
        self, cv: CV, job: Any, scoring: ScoringResult, **kwargs: Any
    ) -> CoverLetterResult:
        self.calls.append({"cv": cv, "job": job, "scoring": scoring, **kwargs})
        return CoverLetterResult.model_validate(
            {
                "status": "unavailable",
                "attempts": 1,
                "warning": "spy",
                "fallback_reason": "invalid_output",
            }
        )


async def test_the_pipeline_hands_the_writer_the_final_cv_the_original_and_the_new_scoring() -> (
    None
):
    spy = SpyWriter()

    outcome = await pipeline(Faithful(), spy).run(CV_, JOB, company_name="Acme Corp", language="en")

    [call] = spy.calls
    assert outcome.uplift is not None
    assert (
        call["cv"] == outcome.cv and call["original"] == CV_
    )  # based on one, checked against the other
    assert call["scoring"] == outcome.uplift.optimized_scoring  # the scoring of the final CV
    assert (call["company_name"], call["language"], call["job"]) == ("Acme Corp", "en", JOB)


# === it does not run when nothing was optimized =======================================


async def test_after_a_fallback_there_is_no_letter_and_no_call() -> None:
    scripted = ScriptedLetters(draft())
    poisoned = Generator(every_sentence_with(CV_, "using Zorbify and Kafka."), repeat=True)

    outcome = await pipeline(poisoned, letters(scripted)).run(CV_, JOB, company_name="Acme Corp")

    assert outcome.tailoring.status == "fallback" and outcome.cover_letter is None
    assert scripted.calls == 0


async def test_a_cv_with_nothing_to_rewrite_gets_no_letter() -> None:
    scripted = ScriptedLetters(draft())
    cv = sample_cv(
        summary=None,
        work_experience=[{"company": "Globex Ltd", "job_title": "Developer"}],
        projects=[{"name": "Notes"}],
    )

    outcome = await pipeline(Generator(), letters(scripted)).run(cv, JOB)

    assert (
        outcome.tailoring.status == "unchanged"
        and outcome.cover_letter is None
        and scripted.calls == 0
    )


async def test_with_no_letter_service_there_is_no_letter() -> None:
    outcome = await pipeline(Faithful(), None).run(CV_, JOB)

    assert outcome.uplift is not None and outcome.cover_letter is None


# === the letter cannot hurt the rest ==================================================


async def test_a_letter_that_cannot_be_written_safely_falls_back_without_touching_the_cv() -> None:
    poisoned = draft().model_copy(
        update={"value_proposition": draft().value_proposition + " I use Kafka."}
    )
    reference = await pipeline(Faithful(), None).run(CV_, JOB, language="en")

    outcome = await pipeline(Faithful(), letters(ScriptedLetters(poisoned, repeat_last=True))).run(
        CV_, JOB, company_name="Acme Corp", language="en"
    )

    assert outcome.cover_letter is not None and outcome.cover_letter.status == "fallback"
    assert outcome.cv == reference.cv and outcome.uplift == reference.uplift
    assert (
        outcome.cover_letter.letter is not None
        and "Kafka" not in outcome.cover_letter.letter.content
    )


async def test_an_outage_while_writing_the_letter_is_not_hidden() -> None:
    with pytest.raises(LLMUnavailableError):
        await pipeline(Faithful(), letters(ScriptedLetters(LLMUnavailableError("down")))).run(
            CV_, JOB
        )


def test_an_outcome_cannot_carry_a_letter_without_an_uplift() -> None:
    letter = CoverLetterResult.model_validate(
        {"status": "unavailable", "attempts": 1, "warning": "x", "fallback_reason": "hallucination"}
    )

    with pytest.raises(ValidationError, match="only written for an optimized CV"):
        OptimizationOutcome(cv=CV_, tailoring=FALLBACK, baseline=BASELINE, cover_letter=letter)
    assert OptimizationOutcome(
        cv=CV_, tailoring=OPTIMIZED, baseline=BASELINE, uplift=UPLIFT, cover_letter=letter
    )


# === the factory and the whole chain with a mocked LLM ================================


async def test_the_pipeline_built_from_the_settings_writes_a_letter_with_a_mocked_llm(
    settings: Settings,
) -> None:
    llm = FakeLLMProvider(answer_dict(rewrite_all(CV_)), draft().model_dump(mode="json"))

    runner = build_optimization_pipeline(
        settings, llm, embedding_provider=ToyMultilingualEmbedder()
    )
    outcome = await runner.run(CV_, JOB, company_name="Acme Corp", language="en", as_of=DAY)

    assert len(llm.calls) == 2  # the tailoring, then the letter
    assert outcome.cover_letter is not None and outcome.cover_letter.status == "generated"
    assert (
        outcome.cover_letter.letter is not None
        and "Acme Corp" in outcome.cover_letter.letter.content
    )


async def test_the_letter_can_be_switched_off_in_the_factory(settings: Settings) -> None:
    llm = FakeLLMProvider(answer_dict(rewrite_all(CV_)))

    runner = build_optimization_pipeline(
        settings, llm, embedding_provider=ToyMultilingualEmbedder(), cover_letters=False
    )
    outcome = await runner.run(CV_, JOB, as_of=DAY)

    assert len(llm.calls) == 1 and outcome.cover_letter is None


# === the 15 golden CVs ================================================================


async def test_every_golden_cv_gets_a_letter_after_its_optimization() -> None:
    golden = bundled_golden_set()
    parser = LabelsJobParser(golden)

    for case in golden.cases:
        job = await parser.parse(case.job.description)

        outcome = await pipeline(Faithful(), letters(TemplateLetters())).run(
            case.cv, job, company_name="Acme Corp", language="en", as_of=GOLDEN_AS_OF
        )

        result = outcome.cover_letter
        assert result is not None and result.status == "generated", case.id
        assert result.letter is not None and len(result.letter.paragraphs) == 3, case.id
        assert job.job_title is not None and job.job_title in result.letter.content, case.id
        assert "Acme Corp" in result.letter.content, case.id


def test_the_pipeline_helpers_are_the_ones_of_the_uplift_tests() -> None:
    assert isinstance(ScoringResult.model_fields, dict) and OptimizedCV.model_fields
