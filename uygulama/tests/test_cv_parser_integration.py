"""CV parser on top of the real OpenAI adapter and the real OpenAI SDK, with a fake network.

This exercises the whole stack built so far (S0-2 adapter, S1-2 schema, S1-3 parser):
the HTTP request the SDK would send, and what the parser does with each kind of answer.
"""

import json
import logging
from typing import Any

import pytest

from app.core.config import Settings
from app.core.cv import CVExtractionFailedError, CVNotACVError, CVParser, CVTextTooLongError
from app.core.llm import LLMUnavailableError
from app.schemas.cv import CV
from app.services.cv import LLMCVParser, build_cv_parser
from app.services.cv.prompts import BEGIN_MARKER, CV_EXTRACTION_SYSTEM_PROMPT, FEEDBACK_MARKER
from tests.cv_samples import (
    EXPECTED_BULLETS,
    MIXED_LANGUAGE_CV_TEXT,
    RECIPE_TEXT,
    extraction_answer,
    mixed_language_cv_payload,
)
from tests.fakes import FakeLLMProvider
from tests.openai_mocks import (
    ScriptedTransport,
    completed_response,
    error_response,
    make_provider,
    refusal_response,
)

pytestmark = pytest.mark.anyio

SECRET = "SECRET-CV-CONTENT-7431"
GOOD = json.dumps(extraction_answer(mixed_language_cv_payload()))
BAD_ITEM = json.dumps(extraction_answer({"work_experience": [{"bullet_points": ["x"]}]}))
NOT_A_CV = json.dumps(extraction_answer(None, is_cv=False))


def parser_over(transport: ScriptedTransport, *, provider_retries: int = 2) -> LLMCVParser:
    provider, _ = make_provider(transport, max_retries=provider_retries)
    return LLMCVParser(provider, max_retries=2, min_chars=100, max_chars=30_000)


def sent_input(transport: ScriptedTransport, index: int) -> str:
    value: str = transport.body(index)["input"]
    return value


async def test_text_goes_out_in_one_request_and_a_validated_cv_comes_back() -> None:
    transport = ScriptedTransport(completed_response(GOOD))

    cv = await parser_over(transport).parse(MIXED_LANGUAGE_CV_TEXT)

    assert isinstance(cv, CV)
    assert [b for job in cv.work_experience for b in job.bullet_points] == EXPECTED_BULLETS
    assert len(transport.requests) == 1
    body = transport.body()
    assert body["instructions"] == CV_EXTRACTION_SYSTEM_PROMPT
    assert MIXED_LANGUAGE_CV_TEXT in body["input"]
    assert body["input"].startswith("Extract the CV below")
    assert BEGIN_MARKER in body["input"]
    assert body["store"] is False  # the provider is asked not to keep the conversation
    assert body["text"]["format"]["type"] == "json_schema"
    assert body["text"]["format"]["strict"] is True


async def test_schema_violation_is_retried_and_the_error_is_sent_back_to_the_model() -> None:
    transport = ScriptedTransport(completed_response(BAD_ITEM), completed_response(GOOD))

    cv = await parser_over(transport).parse(MIXED_LANGUAGE_CV_TEXT)

    assert len(transport.requests) == 2
    assert FEEDBACK_MARKER not in sent_input(transport, 0)
    second = sent_input(transport, 1)
    assert FEEDBACK_MARKER in second
    assert "cv.work_experience.0" in second
    assert "at least one of company or job_title" in second
    assert MIXED_LANGUAGE_CV_TEXT in second
    assert cv.work_experience[0].company == "Örnek Teknoloji A.Ş."


@pytest.mark.parametrize(
    "unusable",
    [
        completed_response("this is not json"),
        completed_response('{"is_cv": true}'),
        refusal_response(),
    ],
    ids=["not-json", "missing-cv", "refusal"],
)
async def test_every_kind_of_unusable_answer_triggers_a_retry(unusable: Any) -> None:
    transport = ScriptedTransport(unusable, completed_response(GOOD))

    cv = await parser_over(transport).parse(MIXED_LANGUAGE_CV_TEXT)

    assert len(transport.requests) == 2
    assert FEEDBACK_MARKER in sent_input(transport, 1)
    assert cv.contact.full_name == "Ayşe Yılmaz"


async def test_a_recipe_is_reported_as_not_a_cv_after_one_request() -> None:
    transport = ScriptedTransport(completed_response(NOT_A_CV))

    with pytest.raises(CVNotACVError):
        await parser_over(transport).parse(RECIPE_TEXT)

    assert len(transport.requests) == 1


async def test_parser_stops_after_its_retries_and_raises_cv_extraction_failed() -> None:
    transport = ScriptedTransport(*[completed_response(BAD_ITEM) for _ in range(3)])

    with pytest.raises(CVExtractionFailedError):
        await parser_over(transport).parse(MIXED_LANGUAGE_CV_TEXT)

    assert len(transport.requests) == 3  # first attempt + 2 retries
    assert FEEDBACK_MARKER in sent_input(transport, 2)


async def test_temporary_provider_errors_are_retried_by_the_provider_not_the_parser(
    log_stream: Any,
) -> None:
    transport = ScriptedTransport(error_response(503), completed_response(GOOD))

    await parser_over(transport).parse(MIXED_LANGUAGE_CV_TEXT)

    assert len(transport.requests) == 2
    assert FEEDBACK_MARKER not in sent_input(transport, 1)  # no "feedback": nothing was wrong
    assert "cv_parsed attempts=1" in log_stream.getvalue()


async def test_provider_outage_is_not_retried_a_second_time_by_the_parser() -> None:
    transport = ScriptedTransport(*[error_response(500) for _ in range(3)])

    with pytest.raises(LLMUnavailableError):
        await parser_over(transport, provider_retries=2).parse(MIXED_LANGUAGE_CV_TEXT)

    assert len(transport.requests) == 3  # provider: 1 + 2 retries; parser added none


async def test_nothing_of_the_cv_or_the_answer_is_logged_through_the_whole_stack(
    caplog: pytest.LogCaptureFixture, log_stream: Any
) -> None:
    text = f"{SECRET} ayse.yilmaz@example.com 0532 123 45 67\n" + MIXED_LANGUAGE_CV_TEXT
    leaky = json.dumps(
        extraction_answer({"summary": SECRET, "work_experience": [{"bullet_points": []}]})
    )
    transport = ScriptedTransport(
        completed_response(leaky), completed_response(GOOD), completed_response(NOT_A_CV)
    )
    parser = parser_over(transport)

    with caplog.at_level(logging.DEBUG):
        await parser.parse(text)
        with pytest.raises(CVNotACVError):
            await parser.parse(text)

    output = log_stream.getvalue() + caplog.text
    assert "cv_parsed attempts=2" in output
    for private in (SECRET, "ayse.yilmaz", "0532", "Örnek Teknoloji", "Ayşe", "mentorluk"):
        assert private not in output


# --- factory ------------------------------------------------------------------------


async def test_factory_builds_a_parser_around_the_injected_provider(settings: Settings) -> None:
    fake = FakeLLMProvider(extraction_answer(mixed_language_cv_payload()))

    parser = build_cv_parser(settings, fake)

    assert isinstance(parser, CVParser)
    assert (await parser.parse(MIXED_LANGUAGE_CV_TEXT)).contact.full_name == "Ayşe Yılmaz"
    assert len(fake.calls) == 1


async def test_factory_applies_the_configured_limits(settings: Settings) -> None:
    tight = settings.model_copy(
        update={"cv_parse_max_retries": 0, "min_cv_text_chars": 10, "max_cv_text_chars": 400}
    )
    bad = extraction_answer({"work_experience": [{"bullet_points": ["x"]}]})
    fake = FakeLLMProvider(bad)
    parser = build_cv_parser(tight, fake)

    with pytest.raises(CVExtractionFailedError):  # zero retries: one call only
        await parser.parse("x" * 50)
    assert len(fake.calls) == 1

    with pytest.raises(CVTextTooLongError):
        await parser.parse("x" * 401)
