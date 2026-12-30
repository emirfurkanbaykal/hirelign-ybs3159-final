"""Job posting parser on the real OpenAI adapter and the real OpenAI SDK, with a fake network.

This exercises the whole stack built so far (S0-2 adapter, S2-2 schema and parser): the HTTP
request the SDK would send, and what the parser does with each kind of answer.
"""

import json
import logging
from typing import Any

import pytest

from app.core.config import Settings
from app.core.job_posting import (
    JobPostingExtractionFailedError,
    JobPostingNoRequirementsError,
    JobPostingNotAJobPostingError,
    JobPostingParser,
    JobPostingTextTooLongError,
    JobPostingTextTooShortError,
)
from app.core.llm import LLMUnavailableError
from app.schemas.job_posting import JobPosting
from app.services.job_posting import LLMJobPostingParser, build_job_posting_parser
from app.services.job_posting.prompts import (
    BEGIN_MARKER,
    FEEDBACK_MARKER,
    JOB_POSTING_SYSTEM_PROMPT,
)
from tests.fakes import FakeLLMProvider
from tests.job_samples import (
    ENGLISH_POSTING_WITH_BOILERPLATE,
    ONLY_BOILERPLATE_TEXT,
    RECIPE_TEXT,
    english_posting_answer,
    not_a_posting_answer,
    posting_answer,
)
from tests.json_schema_rules import assert_openai_strict_compatible
from tests.openai_mocks import (
    ScriptedTransport,
    completed_response,
    error_response,
    make_provider,
    refusal_response,
)

pytestmark = pytest.mark.anyio

SECRET = "SECRET-POSTING-CONTENT-7431"
GOOD = json.dumps(english_posting_answer())
BAD_YEARS = json.dumps(posting_answer(mandatory=["Python"], years=-1))
NOT_A_POSTING = json.dumps(not_a_posting_answer())


def parser_over(transport: ScriptedTransport, *, provider_retries: int = 2) -> LLMJobPostingParser:
    provider, _ = make_provider(transport, max_retries=provider_retries)
    return LLMJobPostingParser(provider, max_retries=2, min_chars=20, max_chars=15_000)


def sent_input(transport: ScriptedTransport, index: int) -> str:
    value: str = transport.body(index)["input"]
    return value


async def test_text_goes_out_in_one_request_and_a_validated_posting_comes_back() -> None:
    transport = ScriptedTransport(completed_response(GOOD))

    posting = await parser_over(transport).parse(ENGLISH_POSTING_WITH_BOILERPLATE)

    assert isinstance(posting, JobPosting)
    assert posting.mandatory_skills == ["Python", "FastAPI", "PostgreSQL", "Docker"]
    assert posting.preferred_skills == ["Kubernetes", "AWS"]
    assert len(transport.requests) == 1
    body = transport.body()
    assert body["instructions"] == JOB_POSTING_SYSTEM_PROMPT
    assert ENGLISH_POSTING_WITH_BOILERPLATE in body["input"]
    assert body["input"].startswith("Extract the requirements of the job posting below")
    assert BEGIN_MARKER in body["input"]
    assert body["store"] is False  # the provider is asked not to keep the conversation
    assert body["text"]["format"]["type"] == "json_schema"
    assert body["text"]["format"]["strict"] is True


async def test_the_schema_in_the_request_is_small_and_strict_mode_compatible() -> None:
    transport = ScriptedTransport(completed_response(GOOD))

    await parser_over(transport).parse(ENGLISH_POSTING_WITH_BOILERPLATE)

    schema = transport.body()["text"]["format"]["schema"]
    assert_openai_strict_compatible(schema, request_schema=True)
    # Sent with every submit: small means fast (S8-2: types; issue #2: option groups and the
    # field of study add input tokens only, which cost far less time than output tokens).
    assert len(json.dumps(schema)) < 4900


async def test_schema_violation_is_retried_and_the_error_is_sent_back_to_the_model() -> None:
    transport = ScriptedTransport(completed_response(BAD_YEARS), completed_response(GOOD))

    posting = await parser_over(transport).parse(ENGLISH_POSTING_WITH_BOILERPLATE)

    assert len(transport.requests) == 2
    assert FEEDBACK_MARKER not in sent_input(transport, 0)
    second = sent_input(transport, 1)
    assert FEEDBACK_MARKER in second
    assert "job_posting.minimum_years_of_experience" in second
    assert "must be between 0 and 60" in second
    assert ENGLISH_POSTING_WITH_BOILERPLATE in second
    assert posting.minimum_years_of_experience == 3


@pytest.mark.parametrize(
    "unusable",
    [
        completed_response("this is not json"),
        completed_response('{"is_job_posting": true}'),
        completed_response('{"is_job_posting": true, "job_posting": {"soft_skills": "x"}}'),
        refusal_response(),
    ],
    ids=["not-json", "missing-posting", "wrong-type", "refusal"],
)
async def test_every_kind_of_unusable_answer_triggers_a_retry(unusable: Any) -> None:
    transport = ScriptedTransport(unusable, completed_response(GOOD))

    posting = await parser_over(transport).parse(ENGLISH_POSTING_WITH_BOILERPLATE)

    assert len(transport.requests) == 2
    assert FEEDBACK_MARKER in sent_input(transport, 1)
    assert posting.job_title == "Senior Backend Developer"


async def test_a_recipe_is_reported_as_not_a_posting_after_one_request() -> None:
    transport = ScriptedTransport(completed_response(NOT_A_POSTING))

    with pytest.raises(JobPostingNotAJobPostingError):
        await parser_over(transport).parse(RECIPE_TEXT)

    assert len(transport.requests) == 1


async def test_a_posting_with_only_marketing_text_is_reported_after_one_request() -> None:
    transport = ScriptedTransport(completed_response(json.dumps(posting_answer())))

    with pytest.raises(JobPostingNoRequirementsError):
        await parser_over(transport).parse(ONLY_BOILERPLATE_TEXT)

    assert len(transport.requests) == 1


async def test_invented_skills_in_a_real_answer_are_dropped_on_the_way_back() -> None:
    careless = json.dumps(
        posting_answer(mandatory=["Python", "Rust", "COBOL"], preferred=["Kubernetes"], years=9)
    )
    transport = ScriptedTransport(completed_response(careless))

    posting = await parser_over(transport).parse(ENGLISH_POSTING_WITH_BOILERPLATE)

    assert posting.mandatory_skills == ["Python"]
    assert posting.preferred_skills == ["Kubernetes"]
    assert posting.minimum_years_of_experience is None  # "9" is nowhere in the text


async def test_parser_stops_after_its_retries_and_raises_extraction_failed() -> None:
    transport = ScriptedTransport(*[completed_response(BAD_YEARS) for _ in range(3)])

    with pytest.raises(JobPostingExtractionFailedError):
        await parser_over(transport).parse(ENGLISH_POSTING_WITH_BOILERPLATE)

    assert len(transport.requests) == 3  # first attempt + 2 retries
    assert FEEDBACK_MARKER in sent_input(transport, 2)


async def test_temporary_provider_errors_are_retried_by_the_provider_not_the_parser(
    log_stream: Any,
) -> None:
    transport = ScriptedTransport(error_response(503), completed_response(GOOD))

    await parser_over(transport).parse(ENGLISH_POSTING_WITH_BOILERPLATE)

    assert len(transport.requests) == 2
    assert FEEDBACK_MARKER not in sent_input(transport, 1)  # nothing was wrong with the answer
    assert "job_posting_parsed attempts=1" in log_stream.getvalue()


async def test_provider_outage_is_not_retried_a_second_time_by_the_parser() -> None:
    transport = ScriptedTransport(*[error_response(500) for _ in range(3)])

    with pytest.raises(LLMUnavailableError):
        await parser_over(transport, provider_retries=2).parse(ENGLISH_POSTING_WITH_BOILERPLATE)

    assert len(transport.requests) == 3  # provider: 1 + 2 retries; parser added none


async def test_nothing_of_the_posting_or_the_answer_is_logged_through_the_whole_stack(
    caplog: pytest.LogCaptureFixture, log_stream: Any
) -> None:
    text = f"{SECRET} jobs@example.com 0532 123 45 67\n" + ENGLISH_POSTING_WITH_BOILERPLATE
    leaky = json.dumps(posting_answer(title=SECRET, mandatory=["x" * 100]))
    transport = ScriptedTransport(
        completed_response(leaky), completed_response(GOOD), completed_response(NOT_A_POSTING)
    )
    parser = parser_over(transport)

    with caplog.at_level(logging.DEBUG):
        await parser.parse(text)
        with pytest.raises(JobPostingNotAJobPostingError):
            await parser.parse(text)

    output = log_stream.getvalue() + caplog.text
    assert "job_posting_parsed attempts=2" in output
    for private in (SECRET, "jobs@example.com", "0532", "Initech", "FastAPI", "Kubernetes"):
        assert private not in output


# --- factory ------------------------------------------------------------------------


async def test_factory_builds_a_parser_around_the_injected_provider(settings: Settings) -> None:
    fake = FakeLLMProvider(english_posting_answer())

    parser = build_job_posting_parser(settings, fake)

    assert isinstance(parser, JobPostingParser)
    posting = await parser.parse(ENGLISH_POSTING_WITH_BOILERPLATE)
    assert posting.mandatory_skills[0] == "Python"
    assert len(fake.calls) == 1


async def test_factory_applies_the_configured_limits(settings: Settings) -> None:
    tight = settings.model_copy(
        update={"job_parse_max_retries": 0, "min_job_text_chars": 10, "max_job_text_chars": 400}
    )
    fake = FakeLLMProvider(posting_answer(mandatory=["x" * 100]))
    parser = build_job_posting_parser(tight, fake)

    with pytest.raises(JobPostingExtractionFailedError):  # zero retries: one call only
        await parser.parse("Python developer wanted")
    assert len(fake.calls) == 1

    with pytest.raises(JobPostingTextTooShortError):
        await parser.parse("abc")
    with pytest.raises(JobPostingTextTooLongError):
        await parser.parse("x" * 401)


async def test_factory_applies_the_configured_minimum_length(settings: Settings) -> None:
    lenient = settings.model_copy(update={"min_job_text_chars": 5})
    strict = settings.model_copy(update={"min_job_text_chars": 50})
    answer = posting_answer(mandatory=["abcdef"])

    posting = await build_job_posting_parser(lenient, FakeLLMProvider(answer)).parse("abcdef")
    assert posting.mandatory_skills == ["abcdef"]  # 6 characters pass a minimum of 5 ...

    with pytest.raises(JobPostingTextTooShortError):  # ... but not a minimum of 50
        await build_job_posting_parser(strict, FakeLLMProvider(answer)).parse("abcdef")


async def test_factory_uses_the_default_limits_of_the_settings(settings: Settings) -> None:
    fake = FakeLLMProvider(posting_answer(mandatory=["Python"], years=3))
    parser = build_job_posting_parser(settings, fake)

    posting = await parser.parse("Python developer, 3+ years")  # a very short real posting

    assert posting.mandatory_skills == ["Python"] and posting.minimum_years_of_experience == 3
