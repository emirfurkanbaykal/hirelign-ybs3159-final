"""Tests for the OpenAI adapter, run against a scripted fake HTTP transport.

The real OpenAI SDK and the real adapter run unchanged; only the network is faked.
"""

import json
import logging
from typing import Any

import httpx2
import pytest
from pydantic import BaseModel

from app.core.llm import (
    LLMConfigurationError,
    LLMError,
    LLMParsingError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from app.core.usage import UsageMeter
from app.services.llm.metered import MeteredLLMProvider
from tests.openai_mocks import (
    ScriptedTransport,
    completed_response,
    error_response,
    make_provider,
    refusal_response,
)

pytestmark = pytest.mark.anyio


class Pong(BaseModel):
    reply: str


class CvStub(BaseModel):
    """Dummy model standing in for the real CV schema."""

    full_name: str
    skills: list[str]
    years_of_experience: int | None


# --- structured output -------------------------------------------------------------


async def test_generate_structured_returns_typed_validated_object() -> None:
    payload = '{"full_name": "Test Person", "skills": ["Python", "SQL"], "years_of_experience": 3}'
    transport = ScriptedTransport(completed_response(payload))
    provider, _ = make_provider(transport)

    result = await provider.generate_structured(system="sys", user="usr", schema=CvStub)

    assert isinstance(result.content, CvStub)
    assert result.content.full_name == "Test Person"
    assert result.content.skills == ["Python", "SQL"]
    assert result.content.years_of_experience == 3


async def test_request_uses_structured_outputs_with_the_schema() -> None:
    transport = ScriptedTransport(completed_response('{"reply": "pong"}'))
    provider, _ = make_provider(transport)

    await provider.generate_structured(system="sys", user="usr", schema=Pong)
    text_format: dict[str, Any] = transport.body()["text"]["format"]

    assert text_format["type"] == "json_schema"
    assert text_format["strict"] is True
    assert "reply" in text_format["schema"]["properties"]


@pytest.mark.parametrize("bad_output", ["not json at all", '{"wrong_field": 1}'])
async def test_output_not_matching_schema_raises_parsing_error_without_retry(
    bad_output: str,
) -> None:
    transport = ScriptedTransport(completed_response(bad_output))
    provider, _ = make_provider(transport)

    with pytest.raises(LLMParsingError) as error:
        await provider.generate_structured(system="sys", user="usr", schema=Pong)

    assert len(transport.requests) == 1
    assert error.value.issues
    assert bad_output not in str(error.value)
    assert all(bad_output not in issue for issue in error.value.issues)


async def test_schema_issue_lists_field_path() -> None:
    transport = ScriptedTransport(completed_response('{"wrong_field": 1}'))
    provider, _ = make_provider(transport)

    with pytest.raises(LLMParsingError) as error:
        await provider.generate_structured(system="sys", user="usr", schema=Pong)

    assert any(issue.startswith("reply:") for issue in error.value.issues)


async def test_refusal_raises_parsing_error() -> None:
    transport = ScriptedTransport(refusal_response())
    provider, _ = make_provider(transport)

    with pytest.raises(LLMParsingError):
        await provider.generate_structured(system="sys", user="usr", schema=Pong)


# --- what a rejected answer cost ----------------------------------------------------


@pytest.mark.parametrize(
    "answer",
    [
        completed_response("SECRET-not json"),
        completed_response('{"wrong_field": "SECRET"}'),
        completed_response('{"reply": "SECRET cut o', status="incomplete"),
        refusal_response(),
    ],
    ids=["not json", "wrong schema", "cut off", "refusal"],
)
async def test_a_rejected_structured_answer_says_what_it_cost(
    answer: httpx2.Response, caplog: pytest.LogCaptureFixture
) -> None:
    transport = ScriptedTransport(answer)
    provider, _ = make_provider(transport)
    meter = UsageMeter()

    with caplog.at_level(logging.DEBUG), pytest.raises(LLMParsingError) as error:
        await MeteredLLMProvider(provider, meter).generate_structured(
            system="sys", user="usr", schema=Pong
        )

    assert (error.value.billed_model, error.value.input_tokens, error.value.output_tokens) == (
        "gpt-4o-mini",
        11,
        7,
    )
    assert (meter.calls, meter.input_tokens, meter.output_tokens) == (1, 11, 7)
    assert meter.model == "gpt-4o-mini"
    assert "SECRET" not in caplog.text + str(error.value) + repr(vars(error.value))


@pytest.mark.parametrize(
    "answer", [completed_response("  "), completed_response("partial", status="incomplete")]
)
async def test_a_rejected_text_answer_is_counted(answer: httpx2.Response) -> None:
    provider, _ = make_provider(ScriptedTransport(answer))
    meter = UsageMeter()

    with pytest.raises(LLMParsingError):
        await MeteredLLMProvider(provider, meter).generate_text(system="sys", user="usr")

    assert (meter.calls, meter.input_tokens, meter.output_tokens) == (1, 11, 7)


async def test_only_the_attempt_that_was_answered_is_counted() -> None:
    transport = ScriptedTransport(
        error_response(503), httpx2.ReadTimeout("slow"), completed_response("not json")
    )
    provider, _ = make_provider(transport)
    meter = UsageMeter()

    with pytest.raises(LLMParsingError):
        await MeteredLLMProvider(provider, meter).generate_structured(
            system="sys", user="usr", schema=Pong
        )

    assert len(transport.requests) == 3
    assert (meter.calls, meter.input_tokens, meter.output_tokens) == (1, 11, 7)


async def test_rejected_answers_and_the_good_one_after_them_are_each_counted_once() -> None:
    transport = ScriptedTransport(
        completed_response("not json"),
        completed_response('{"wrong_field": 1}'),
        completed_response('{"reply": "pong"}'),
    )
    provider, _ = make_provider(transport)
    meter = UsageMeter()
    metered = MeteredLLMProvider(provider, meter)

    for _ in range(2):
        with pytest.raises(LLMParsingError):
            await metered.generate_structured(system="sys", user="usr", schema=Pong)
    await metered.generate_structured(system="sys", user="usr", schema=Pong)

    assert (meter.calls, meter.input_tokens, meter.output_tokens) == (3, 33, 21)


@pytest.mark.parametrize(
    "scripted",
    [error_response(401, "invalid_api_key"), error_response(500), httpx2.ReadTimeout("slow")],
)
async def test_a_call_without_an_answer_counts_nothing(
    scripted: httpx2.Response | Exception,
) -> None:
    provider, _ = make_provider(ScriptedTransport(scripted), max_retries=0)
    meter = UsageMeter()

    with pytest.raises(LLMError) as error:
        await MeteredLLMProvider(provider, meter).generate_structured(
            system="sys", user="usr", schema=Pong
        )

    assert error.value.billed_model is None
    assert (meter.calls, meter.input_tokens, meter.output_tokens) == (0, 0, 0)


@pytest.mark.parametrize("usage", [None, "SECRET", {"input_tokens": -5, "output_tokens": "x"}])
async def test_a_rejected_answer_with_unusable_numbers_is_a_call_of_zero_tokens(
    usage: object,
) -> None:
    payload = json.loads(completed_response("not json").content)
    payload["usage"] = usage
    provider, _ = make_provider(ScriptedTransport(httpx2.Response(200, json=payload)))
    meter = UsageMeter()

    with pytest.raises(LLMParsingError):
        await MeteredLLMProvider(provider, meter).generate_structured(
            system="sys", user="usr", schema=Pong
        )

    assert (meter.calls, meter.input_tokens, meter.output_tokens) == (1, 0, 0)


# --- text generation ---------------------------------------------------------------


async def test_generate_text_returns_text_and_metadata() -> None:
    transport = ScriptedTransport(completed_response("pong"))
    provider, _ = make_provider(transport)

    result = await provider.generate_text(system="sys", user="usr")

    assert result.content == "pong"
    assert result.model == "gpt-4o-mini"
    assert result.attempts == 1
    assert (result.input_tokens, result.output_tokens) == (11, 7)
    assert result.latency_ms >= 0


async def test_empty_text_raises_parsing_error() -> None:
    transport = ScriptedTransport(completed_response("   "))
    provider, _ = make_provider(transport)

    with pytest.raises(LLMParsingError):
        await provider.generate_text(system="sys", user="usr")


async def test_truncated_text_raises_parsing_error() -> None:
    transport = ScriptedTransport(completed_response("partial answer", status="incomplete"))
    provider, _ = make_provider(transport)

    with pytest.raises(LLMParsingError):
        await provider.generate_text(system="sys", user="usr")


# --- request parameters / data retention -------------------------------------------


async def test_request_disables_storage_and_sends_configured_parameters() -> None:
    transport = ScriptedTransport(completed_response("pong"))
    provider, _ = make_provider(transport, temperature=0.2)

    await provider.generate_text(system="sys", user="usr")
    body = transport.body()

    assert body["store"] is False
    assert body["model"] == "gpt-4o-mini"
    assert body["max_output_tokens"] == 500
    assert body["temperature"] == 0.2
    assert body["instructions"] == "sys"
    assert body["input"] == "usr"


async def test_temperature_is_omitted_when_not_configured() -> None:
    transport = ScriptedTransport(completed_response("pong"))
    provider, _ = make_provider(transport, temperature=None)

    await provider.generate_text(system="sys", user="usr")

    assert "temperature" not in transport.body()


# --- retries -----------------------------------------------------------------------


async def test_retries_rate_limit_then_succeeds() -> None:
    transport = ScriptedTransport(
        error_response(429, "rate_limit_exceeded"), completed_response("pong")
    )
    provider, sleeps = make_provider(transport)

    result = await provider.generate_text(system="sys", user="usr")

    assert result.attempts == 2
    assert sleeps == [1.0]


@pytest.mark.parametrize("status", [500, 502, 503])
async def test_server_errors_exhaust_retries_and_raise_unavailable(status: int) -> None:
    transport = ScriptedTransport(*[error_response(status) for _ in range(3)])
    provider, sleeps = make_provider(transport, max_retries=2)

    with pytest.raises(LLMUnavailableError) as error:
        await provider.generate_text(system="sys", user="usr")

    assert "3 attempt(s)" in str(error.value)
    assert len(transport.requests) == 3
    assert sleeps == [1.0, 2.0]


async def test_persistent_rate_limit_raises_rate_limit_error() -> None:
    transport = ScriptedTransport(*[error_response(429, "rate_limit_exceeded") for _ in range(2)])
    provider, _ = make_provider(transport, max_retries=1)

    with pytest.raises(LLMRateLimitError):
        await provider.generate_text(system="sys", user="usr")


async def test_timeout_is_retried() -> None:
    transport = ScriptedTransport(httpx2.ReadTimeout("slow"), completed_response("pong"))
    provider, _ = make_provider(transport)

    result = await provider.generate_text(system="sys", user="usr")

    assert result.attempts == 2


async def test_persistent_timeout_raises_timeout_error() -> None:
    transport = ScriptedTransport(httpx2.ReadTimeout("slow"), httpx2.ReadTimeout("slow"))
    provider, _ = make_provider(transport, max_retries=1)

    with pytest.raises(LLMTimeoutError):
        await provider.generate_text(system="sys", user="usr")


async def test_connection_error_is_retried_then_unavailable() -> None:
    transport = ScriptedTransport(httpx2.ConnectError("down"), httpx2.ConnectError("down"))
    provider, _ = make_provider(transport, max_retries=1)

    with pytest.raises(LLMUnavailableError):
        await provider.generate_text(system="sys", user="usr")

    assert len(transport.requests) == 2


@pytest.mark.parametrize(
    ("status", "code", "expected_hint"),
    [
        (401, "invalid_api_key", "OPENAI_API_KEY"),
        (403, None, "OPENAI_API_KEY"),
        (404, "model_not_found", "LLM_MODEL"),
        (400, "invalid_request_error", "rejected the request"),
        (429, "insufficient_quota", "quota"),
        (429, "credit_balance_exhausted", "quota"),
    ],
)
async def test_non_retryable_errors_raise_configuration_error_without_retry(
    status: int, code: str | None, expected_hint: str
) -> None:
    transport = ScriptedTransport(error_response(status, code))
    provider, sleeps = make_provider(transport)

    with pytest.raises(LLMConfigurationError) as error:
        await provider.generate_text(system="sys", user="usr")

    assert expected_hint in str(error.value)
    assert len(transport.requests) == 1
    assert sleeps == []


# --- abstraction leakage and resilience --------------------------------------------


async def test_unexpected_errors_are_wrapped_in_a_domain_error() -> None:
    transport = ScriptedTransport()
    provider, _ = make_provider(transport)

    async def explode(**_: object) -> None:
        raise RuntimeError("something odd")

    provider._client.responses.create = explode  # type: ignore[method-assign,assignment]

    with pytest.raises(LLMError) as error:
        await provider.generate_text(system="sys", user="usr")

    assert "RuntimeError" in str(error.value)
    assert "something odd" not in str(error.value)


async def test_a_failed_call_does_not_break_the_provider() -> None:
    transport = ScriptedTransport(
        error_response(500), error_response(500), completed_response("pong")
    )
    provider, _ = make_provider(transport, max_retries=1)

    with pytest.raises(LLMUnavailableError):
        await provider.generate_text(system="sys", user="usr")
    result = await provider.generate_text(system="sys", user="usr")

    assert result.content == "pong"


@pytest.mark.parametrize(
    "scripted",
    [
        error_response(401, "invalid_api_key"),
        error_response(500),
        httpx2.ReadTimeout("slow"),
        completed_response("not json"),
    ],
)
async def test_only_domain_errors_escape_the_provider(
    scripted: httpx2.Response | Exception,
) -> None:
    transport = ScriptedTransport(scripted, scripted, scripted)
    provider, _ = make_provider(transport, max_retries=1)

    with pytest.raises(LLMError):
        await provider.generate_structured(system="sys", user="usr", schema=Pong)


# --- privacy -----------------------------------------------------------------------


async def test_logs_contain_metadata_but_never_prompt_or_output(
    caplog: pytest.LogCaptureFixture,
) -> None:
    transport = ScriptedTransport(
        error_response(503), completed_response("SECRET-MODEL-OUTPUT-Ayşe-Yılmaz")
    )
    provider, _ = make_provider(transport)

    with caplog.at_level(logging.DEBUG):
        await provider.generate_text(
            system="SECRET-SYSTEM-PROMPT", user="SECRET-CV-TEXT 05321234567 ayse@example.com"
        )

    log_text = caplog.text
    assert "llm_call" in log_text
    assert "model=gpt-4o-mini" in log_text
    assert "attempts=2" in log_text
    for secret in ("SECRET-SYSTEM-PROMPT", "SECRET-CV-TEXT", "05321234567", "SECRET-MODEL-OUTPUT"):
        assert secret not in log_text


async def test_failure_logs_do_not_contain_prompt(caplog: pytest.LogCaptureFixture) -> None:
    transport = ScriptedTransport(error_response(500), error_response(500))
    provider, _ = make_provider(transport, max_retries=1)

    with caplog.at_level(logging.DEBUG), pytest.raises(LLMUnavailableError):
        await provider.generate_text(system="sys", user="SECRET-CV-TEXT")

    assert "SECRET-CV-TEXT" not in caplog.text


def test_no_credit_is_told_by_its_type_whatever_the_code_is() -> None:
    import httpx2
    from openai import RateLimitError

    from app.services.llm.openai_provider import translate_sdk_error

    request = httpx2.Request("POST", "https://api.openai.com/v1/chat/completions")
    body = {"code": "a_new_code", "type": "insufficient_quota"}
    error = RateLimitError("no", response=httpx2.Response(429, request=request), body=body)
    assert isinstance(translate_sdk_error(error), LLMConfigurationError)
