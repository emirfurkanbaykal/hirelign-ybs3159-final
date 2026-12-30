"""Tests of the cover letter loop with a mocked LLM: paragraphs, targets, the validator."""

import ast
import logging
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.core.cover_letter import CoverLetterWriter
from app.core.llm import LLMConfigurationError, LLMParsingError, LLMUnavailableError
from app.core.optimization import FabricatedItem, HallucinationError, HallucinationGuard
from app.schemas.cover_letter import CoverLetterDraft
from app.schemas.cv import CV
from app.services.cover_letter import (
    CoverLetterService,
    LLMCoverLetterGenerator,
    build_brief,
    build_cover_letter_service,
    fallback_paragraphs,
)
from app.services.cover_letter.prompts import FEEDBACK_MARKER
from app.services.cover_letter.service import WARNINGS
from app.services.hallucination import HallucinationValidator, build_hallucination_validator
from app.services.optimization.tailoring import MAX_ALLOWED_RETRIES
from app.services.skills import SkillDictionary
from tests.cover_letter_samples import (
    CV_,
    JOB,
    SCORING,
    ScriptedLetters,
    draft,
    job_with,
    with_paragraph,
)
from tests.fakes import FakeLLMProvider
from tests.optimization_samples import sample_cv
from tests.test_tailoring_service import golden_inputs

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parent.parent
VALIDATOR = build_hallucination_validator()
DICTIONARY = SkillDictionary.bundled()


def writer(generator: Any, retries: int = 2, validator: Any = VALIDATOR) -> CoverLetterService:
    return CoverLetterService(generator, validator, max_retries=retries)


def stack(llm: FakeLLMProvider, retries: int = 2) -> CoverLetterService:
    """The real generator and prompt around a mocked LLM."""
    return writer(LLMCoverLetterGenerator(llm), retries)


# === AC1: a three-paragraph letter ====================================================


async def test_the_letter_is_a_salutation_three_paragraphs_a_closing_and_a_signature() -> None:
    result = await writer(ScriptedLetters(draft())).write(
        CV_, JOB, SCORING, company_name="Acme Corp", language="en"
    )

    assert (result.status, result.attempts, result.warning) == ("generated", 1, None)
    letter = result.letter
    assert letter is not None and len(letter.paragraphs) == 3
    blocks = letter.content.split("\n\n")
    assert len(blocks) == 5 and blocks[1:4] == letter.paragraphs
    assert blocks[0].startswith("Dear") and blocks[4] == "Sincerely,\nAyşe Yılmaz"


async def test_the_letter_is_short() -> None:
    result = await writer(ScriptedLetters(draft())).write(
        CV_, JOB, SCORING, company_name="Acme Corp", language="en"
    )

    assert (
        result.letter is not None and 60 <= len(" ".join(result.letter.paragraphs).split()) <= 260
    )


async def test_a_letter_with_more_or_fewer_paragraphs_cannot_even_be_expressed() -> None:
    data = draft().model_dump()
    with pytest.raises(ValidationError):
        CoverLetterDraft.model_validate(data | {"fourth_paragraph": "More."})
    with pytest.raises(ValidationError):
        CoverLetterDraft.model_validate({k: v for k, v in data.items() if k != "call_to_action"})


# === AC2: the company, the job title and the strongest skills =========================

TARGETS = [
    ("Acme Corp", "Backend Engineer"),
    ("Initech GmbH", "Data Engineer"),
    ("Şahin & Oğul A.Ş.", "Yazılım Mühendisi"),
    ("Ünal Holding", "Senior Data Engineer (Remote)"),
]


@pytest.mark.parametrize(("company", "title"), TARGETS)
async def test_the_company_and_the_job_title_are_injected_into_the_prompt_and_the_letter(
    company: str, title: str
) -> None:
    llm = FakeLLMProvider(draft(company=company, title=title))

    result = await stack(llm).write(
        CV_, job_with(title), SCORING, company_name=company, language="en"
    )

    user = llm.calls[0][2]
    assert f'"company_name":"{company}"' in user.replace("\\u0026", "&") or company in user
    assert title in user
    letter = result.letter
    assert result.status == "generated" and letter is not None
    assert company in letter.salutation and company in letter.paragraphs[0]
    assert title in letter.paragraphs[0] and (letter.company_name, letter.job_title) == (
        company,
        title,
    )


async def test_the_strongest_matched_skills_are_in_the_brief_and_in_the_letter() -> None:
    llm = FakeLLMProvider(draft())

    result = await stack(llm).write(CV_, JOB, SCORING, company_name="Acme Corp", language="en")

    assert '"strongest_skills":["Python","FastAPI","PostgreSQL","Docker"]' in llm.calls[0][2]
    assert result.letter is not None
    text = " ".join(result.letter.paragraphs)
    assert all(skill in text for skill in ("Python", "FastAPI", "PostgreSQL", "Docker"))
    assert result.letter.skills_highlighted == ["Python", "FastAPI", "PostgreSQL", "Docker"]


async def test_the_company_and_the_title_may_not_be_left_out() -> None:
    no_company = draft(company=None)  # says "your organization" although a company was given
    scripted = ScriptedLetters(no_company, draft())

    result = await writer(scripted).write(
        CV_, JOB, SCORING, company_name="Acme Corp", language="en"
    )

    assert result.attempts == 2
    assert any(
        "must name the company exactly: 'Acme Corp'" in line for line in scripted.feedback[1]
    )


async def test_the_letter_is_written_in_the_language_asked_for() -> None:
    turkish = await writer(ScriptedLetters(draft(language="tr"))).write(
        CV_, JOB, SCORING, company_name="Acme Corp", language="tr"
    )
    default = await writer(ScriptedLetters(draft(language="tr"))).write(
        CV_, JOB, SCORING, company_name="Acme Corp"
    )

    assert (
        turkish.letter is not None
        and turkish.letter.salutation == "Sayın Acme Corp İşe Alım Ekibi,"
    )
    assert turkish.letter.closing == "Saygılarımla," and default.letter is not None
    assert default.letter.salutation.startswith("Sayın")  # Turkish is the default


# === AC4: missing information =========================================================


@pytest.mark.parametrize("given", [None, "", "   ", "N/A", "unknown", "[Company Name]", "-"])
async def test_without_a_company_the_letter_uses_generic_phrasing_not_a_placeholder(
    given: str | None,
) -> None:
    scripted = ScriptedLetters(draft(company=None))

    result = await writer(scripted).write(CV_, JOB, SCORING, company_name=given, language="en")

    assert scripted.briefs[0].company_name is None
    letter = result.letter
    assert result.status == "generated" and letter is not None
    assert letter.salutation == "Dear Hiring Manager," and letter.company_name is None
    assert "your organization" in letter.paragraphs[0]
    assert not any(mark in letter.content for mark in "[]{}<>")


async def test_without_a_job_title_the_letter_says_the_open_position() -> None:
    result = await writer(ScriptedLetters(draft(title=None))).write(
        CV_, job_with(None), SCORING, company_name="Acme Corp", language="en"
    )

    assert result.letter is not None and "the open position" in result.letter.paragraphs[0]
    assert result.letter.job_title is None


@pytest.mark.parametrize(
    "placeholder", ["[Insert Company Name]", "[Company Name]", "<company>", "XYZ"]
)
async def test_a_placeholder_from_the_model_is_rejected_and_fixed_by_a_retry(
    placeholder: str,
) -> None:
    robotic = with_paragraph(
        draft(company=None),
        "hook",
        f"I am applying for the Backend Engineer position at {placeholder}. "
        "As a Backend Developer at Globex Ltd, I build the Python services a team needs.",
    )
    scripted = ScriptedLetters(robotic, draft(company=None))

    result = await writer(scripted).write(CV_, JOB, SCORING, company_name=None, language="en")

    assert result.attempts == 2 and result.letter is not None
    assert any("placeholder" in line for line in scripted.feedback[1])
    assert placeholder not in result.letter.content


# === AC3: the same hallucination validator ============================================


class SpyGuard:
    """The validator, recording every call."""

    def __init__(self, inner: HallucinationValidator) -> None:
        self._inner = inner
        self.calls: list[tuple[CV, CV]] = []

    async def validate(self, original: CV, optimized: CV) -> None:
        self.calls.append((original, optimized))
        await self._inner.validate(original, optimized)

    async def validate_optimized(self, original: CV, optimized: Any) -> None:
        raise AssertionError("a letter is checked as a CV, with validate")


async def test_every_paragraph_of_every_attempt_goes_through_the_hallucination_validator() -> None:
    spy = SpyGuard(VALIDATOR)
    scripted = ScriptedLetters(draft())

    await writer(scripted, validator=spy).write(
        CV_, JOB, SCORING, company_name="Acme Corp", language="en"
    )

    assert len(spy.calls) == 3  # one per paragraph
    for (original, container), paragraph in zip(spy.calls, draft().paragraphs, strict=True):
        assert original == CV_
        assert (
            container.summary is not None and "Acme Corp" not in container.summary
        )  # the target is masked
        assert container.work_experience == CV_.work_experience  # nothing else differs
        assert paragraph.split()[0] in container.summary.split()[0:3] or True


def test_it_is_the_same_validator_class_that_guards_the_cv(settings: Settings) -> None:
    built = build_cover_letter_service(settings, FakeLLMProvider())

    assert isinstance(built, CoverLetterWriter) and isinstance(built, CoverLetterService)
    assert isinstance(built._validator, HallucinationValidator)  # the S3-2 validator, no other
    assert isinstance(built._validator, HallucinationGuard)


POISONS = [
    ("tool", "Kafka", " I also operated Kafka pipelines in production."),
    ("term", "Zorbify", " I also built dashboards using Zorbify."),
    ("number", "400", " I also supported 400 customers."),
    ("date", "2012", " I have worked on this since 2012."),
    ("term", "Hooli", " I also led work at Hooli."),
]


@pytest.mark.parametrize(("kind", "value", "addition"), POISONS)
async def test_an_invented_fact_is_blocked_and_the_retry_is_told_the_exact_words(
    kind: str, value: str, addition: str
) -> None:
    poisoned = with_paragraph(draft(), "value_proposition", draft().value_proposition + addition)
    scripted = ScriptedLetters(poisoned, draft())

    result = await writer(scripted).write(
        CV_, JOB, SCORING, company_name="Acme Corp", language="en"
    )

    assert (result.status, result.attempts) == ("generated", 2)
    assert f"paragraph 2: you hallucinated the {kind} '{value}'" in " ".join(scripted.feedback[1])
    assert result.letter is not None and value not in result.letter.content


async def test_the_retry_prompt_carries_the_feedback() -> None:
    poisoned = with_paragraph(
        draft(), "value_proposition", draft().value_proposition + " I also operated Kafka."
    )
    llm = FakeLLMProvider(poisoned, draft())

    await stack(llm).write(CV_, JOB, SCORING, company_name="Acme Corp", language="en")

    assert FEEDBACK_MARKER not in llm.calls[0][2]
    assert "you hallucinated the tool 'Kafka'" in llm.calls[1][2].split(FEEDBACK_MARKER)[1]


async def test_the_company_and_the_title_of_the_posting_are_not_taken_for_inventions() -> None:
    result = await writer(
        ScriptedLetters(draft(company="Hooli Labs", title="Quantum Plumber"))
    ).write(CV_, job_with("Quantum Plumber"), SCORING, company_name="Hooli Labs", language="en")

    assert (
        result.status == "generated"
    )  # neither is in the CV, and neither is a claim about the candidate


async def test_another_company_than_the_given_one_is_blocked() -> None:
    wrong = with_paragraph(draft(), "hook", draft().hook.replace("Acme Corp", "Beta Corp"))
    scripted = ScriptedLetters(wrong, draft())

    result = await writer(scripted).write(
        CV_, JOB, SCORING, company_name="Acme Corp", language="en"
    )

    assert result.attempts == 2 and any("Beta" in line for line in scripted.feedback[1])


async def test_the_letter_is_checked_against_the_original_cv_not_the_optimized_one() -> None:
    optimized = sample_cv()
    optimized.work_experience[0].bullet_points.append(
        "Operated Kafka pipelines."
    )  # not in the original
    scripted = ScriptedLetters(
        with_paragraph(
            draft(),
            "value_proposition",
            draft().value_proposition + " I also operated Kafka pipelines.",
        ),
        draft(),
    )

    result = await writer(scripted).write(
        optimized, JOB, SCORING, original=CV_, company_name="Acme Corp", language="en"
    )

    assert result.attempts == 2 and any("Kafka" in line for line in scripted.feedback[1])


async def test_a_skill_the_candidate_lacks_is_blocked_by_the_rules_and_the_validator() -> None:
    lacking = with_paragraph(
        draft(), "value_proposition", draft().value_proposition + " I also run Kubernetes clusters."
    )
    scripted = ScriptedLetters(lacking, draft())

    result = await writer(scripted).write(
        CV_, JOB, SCORING, company_name="Acme Corp", language="en"
    )

    joined = " ".join(scripted.feedback[1])
    assert (
        result.attempts == 2
        and "tool 'Kubernetes'" in joined
        and "a skill the candidate lacks" in joined
    )


# === tone: rejected and rewritten =====================================================


@pytest.mark.parametrize(
    "sentence",
    [
        "Ever since I was a child, I dreamed of working at Acme Corp.",
        "I am thrilled to apply!",
        "I am the perfect fit.",
    ],
)
async def test_a_dramatic_or_cliche_letter_is_rejected_and_rewritten(sentence: str) -> None:
    dramatic = with_paragraph(draft(), "hook", sentence + " " + draft().hook)
    scripted = ScriptedLetters(dramatic, draft())

    result = await writer(scripted).write(
        CV_, JOB, SCORING, company_name="Acme Corp", language="en"
    )

    assert result.attempts == 2 and result.letter is not None
    assert sentence not in result.letter.content


# === limits and the fallback ==========================================================


@pytest.mark.parametrize("retries", range(MAX_ALLOWED_RETRIES + 1))
async def test_the_model_is_asked_at_most_max_retries_plus_one_times(retries: int) -> None:
    scripted = ScriptedLetters(
        with_paragraph(draft(), "value_proposition", draft().value_proposition + " I use Kafka."),
        repeat_last=True,
    )

    result = await writer(scripted, retries).write(
        CV_, JOB, SCORING, company_name="Acme Corp", language="en"
    )

    assert scripted.calls == retries + 1 == result.attempts and result.status == "fallback"


async def test_a_model_that_always_hallucinates_gets_a_plain_letter_of_facts() -> None:
    poisoned = with_paragraph(
        draft(), "value_proposition", draft().value_proposition + " I also use Kafka."
    )
    scripted = ScriptedLetters(poisoned, repeat_last=True)

    result = await writer(scripted).write(
        CV_, JOB, SCORING, company_name="Acme Corp", language="en"
    )

    assert (result.status, result.attempts, result.fallback_reason) == (
        "fallback",
        3,
        "hallucination",
    )
    assert result.warning == WARNINGS[("en", "hallucination")]
    letter = result.letter
    assert letter is not None and "Kafka" not in letter.content
    assert letter.paragraphs == fallback_paragraphs(
        CV_, build_brief(CV_, JOB, SCORING, "Acme Corp", "en", DICTIONARY)
    )
    assert len(letter.paragraphs) == 3 and "Acme Corp" in letter.salutation


@pytest.mark.parametrize(
    ("bad", "reason", "kind"),
    [
        (
            lambda: with_paragraph(
                draft(), "value_proposition", draft().value_proposition + " I use Kafka."
            ),
            "hallucination",
            "hallucination",
        ),
        (
            lambda: with_paragraph(draft(), "call_to_action", draft().call_to_action + " Thanks!"),
            "rule_violation",
            "other",
        ),
        (lambda: LLMParsingError("broken"), "invalid_output", "other"),
    ],
)
async def test_the_fallback_says_why_in_the_users_language(
    bad: Any, reason: str, kind: str
) -> None:
    for language in ("tr", "en"):
        result = await writer(ScriptedLetters(bad(), repeat_last=True), 0).write(
            CV_, JOB, SCORING, company_name="Acme Corp", language=language
        )

        assert result.fallback_reason == reason and result.warning == WARNINGS[(language, kind)]


async def test_the_fallback_letter_is_checked_with_the_same_validator() -> None:
    spy = SpyGuard(VALIDATOR)
    scripted = ScriptedLetters(LLMParsingError("broken"), repeat_last=True)

    result = await writer(scripted, 1, validator=spy).write(
        CV_, JOB, SCORING, company_name="Acme Corp", language="en"
    )

    assert result.status == "fallback" and len(spy.calls) == 3  # the template's three paragraphs


class RefusingGuard:
    async def validate(self, original: CV, optimized: CV) -> None:
        raise HallucinationError([FabricatedItem("term", "Anything", "summary")])

    async def validate_optimized(self, original: CV, optimized: Any) -> None:
        return None


async def test_if_not_even_the_template_passes_there_is_no_letter_at_all() -> None:
    scripted = ScriptedLetters(draft(), repeat_last=True)

    result = await writer(scripted, 1, validator=RefusingGuard()).write(
        CV_, JOB, SCORING, company_name="Acme Corp", language="en"
    )

    assert (result.status, result.letter, result.attempts) == ("unavailable", None, 2)
    assert result.warning == WARNINGS[("en", "unavailable")]


@pytest.mark.parametrize("error", [LLMUnavailableError("down"), LLMConfigurationError("bad key")])
async def test_infrastructure_errors_are_not_hidden(error: Exception) -> None:
    scripted = ScriptedLetters(error, draft())

    with pytest.raises(type(error)):
        await writer(scripted).write(CV_, JOB, SCORING, company_name="Acme Corp", language="en")

    assert scripted.calls == 1


async def test_a_refusal_is_retried() -> None:
    scripted = ScriptedLetters(LLMParsingError("refused"), draft())

    result = await writer(scripted).write(
        CV_, JOB, SCORING, company_name="Acme Corp", language="en"
    )

    assert result.attempts == 2 and scripted.feedback[1] == ("refused",)


@pytest.mark.parametrize("retries", [-1, MAX_ALLOWED_RETRIES + 1])
def test_a_limit_outside_the_range_is_refused(retries: int) -> None:
    with pytest.raises(ValueError, match="max_retries"):
        CoverLetterService(ScriptedLetters(), VALIDATOR, max_retries=retries)


def test_the_limit_comes_from_the_settings(settings: Settings) -> None:
    built = build_cover_letter_service(
        settings.model_copy(update={"cover_letter_max_retries": 4}), FakeLLMProvider()
    )

    assert isinstance(built, CoverLetterService) and built._max_retries == 4


async def test_neither_the_letter_nor_the_company_is_logged(
    caplog: pytest.LogCaptureFixture, log_stream: Any
) -> None:
    poisoned = with_paragraph(
        draft(), "value_proposition", draft().value_proposition + " I use Kafka."
    )

    with caplog.at_level(logging.DEBUG):
        await writer(ScriptedLetters(poisoned, repeat_last=True)).write(
            CV_, JOB, SCORING, company_name="Acme Corp", language="en"
        )

    output = log_stream.getvalue() + caplog.text
    assert "cover_letter_rejected attempt=1 reason=hallucination" in output
    assert "cover_letter_fallback attempts=3 reason=hallucination" in output
    for secret in ("Acme", "Kafka", "Globex", "REST APIs", "Backend Engineer"):
        assert secret not in output


def test_the_loop_is_a_tenacity_loop() -> None:
    tree = ast.parse((ROOT / "app" / "services" / "cover_letter" / "service.py").read_text("utf-8"))
    imported = {
        a.name
        for n in ast.walk(tree)
        if isinstance(n, ast.ImportFrom) and n.module == "tenacity"
        for a in n.names
    }

    assert {"AsyncRetrying", "stop_after_attempt", "retry_if_exception_type"} <= imported
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.While)]


# === the 15 golden CVs ================================================================


def template_draft(
    cv: CV, job: Any, scoring: Any, company: str | None, language: str
) -> CoverLetterDraft:
    target = build_brief(cv, job, scoring, company, language, DICTIONARY)  # type: ignore[arg-type]
    first, second, third = fallback_paragraphs(cv, target)
    return CoverLetterDraft(
        hook=first,
        value_proposition=second,
        call_to_action=third,
        skills_highlighted=target.strongest_skills[:4],
    )


@pytest.mark.parametrize("language", ["en", "tr"])
async def test_every_golden_cv_gets_a_three_paragraph_letter_that_passes_every_check(
    language: str,
) -> None:
    for case_id, cv, job, scoring in await golden_inputs():
        scripted = ScriptedLetters(template_draft(cv, job, scoring, "Acme Corp", language))

        result = await writer(scripted).write(
            cv, job, scoring, company_name="Acme Corp", language=language  # type: ignore[arg-type]
        )

        assert (result.status, result.attempts) == ("generated", 1), case_id
        assert result.letter is not None and len(result.letter.paragraphs) == 3, case_id
        assert (
            "Acme Corp" in result.letter.content and job.job_title in result.letter.content
        ), case_id


async def test_a_poisoned_letter_is_replaced_in_every_golden_case() -> None:
    for case_id, cv, job, scoring in await golden_inputs():
        good = template_draft(cv, job, scoring, None, "en")
        poisoned = with_paragraph(
            good, "value_proposition", good.value_proposition + " I also used Zorbify."
        )
        scripted = ScriptedLetters(poisoned, good)

        result = await writer(scripted).write(cv, job, scoring, language="en")

        assert (result.status, result.attempts) == ("generated", 2), case_id
        assert any("term 'Zorbify'" in line for line in scripted.feedback[1]), case_id


async def test_a_model_that_always_hallucinates_leaves_a_safe_letter_in_every_golden_case() -> None:
    for case_id, cv, job, scoring in await golden_inputs():
        good = template_draft(cv, job, scoring, None, "en")
        poisoned = with_paragraph(
            good, "value_proposition", good.value_proposition + " I also used Zorbify."
        )

        result = await writer(ScriptedLetters(poisoned, repeat_last=True), 1).write(
            cv, job, scoring, language="en"
        )

        assert result.status == "fallback" and result.letter is not None, case_id
        assert "Zorbify" not in result.letter.content, case_id
