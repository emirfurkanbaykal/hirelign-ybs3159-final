"""The OpenAI embedding adapter on the real OpenAI SDK with a fake network (no key, no cost).

Only the HTTP transport is replaced, so batching, retries and the translation of errors run
against genuine SDK exceptions.
"""

import logging
from typing import Any

import httpx2
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.core.embeddings import EmbeddingProvider
from app.core.llm import (
    LLMConfigurationError,
    LLMError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from app.services.embeddings import build_embedding_provider
from app.services.embeddings.openai_provider import OpenAIEmbeddingProvider
from tests.openai_mocks import (
    ScriptedTransport,
    embedding_response,
    error_response,
    make_embedding_provider,
)

pytestmark = pytest.mark.anyio

ONE = [[1.0, 2.0]]
TWO = [[1.0, 2.0], [3.0, 4.0]]


async def test_texts_go_out_in_one_request_and_the_vectors_come_back_in_order() -> None:
    transport = ScriptedTransport(embedding_response(TWO))
    provider, _ = make_embedding_provider(transport)

    vectors = await provider.embed(["python", "yapay zeka"])

    assert vectors == TWO
    body = transport.body()
    assert body["model"] == "text-embedding-3-small"
    assert body["input"] == ["python", "yapay zeka"]
    assert body["encoding_format"] == "float"  # plain numbers, no base64 decoding needed
    assert len(transport.requests) == 1
    assert transport.requests[0].url.path.endswith("/embeddings")


async def test_the_vectors_are_put_back_in_the_order_of_the_texts_not_of_the_response() -> None:
    transport = ScriptedTransport(embedding_response([[3.0, 4.0], [1.0, 2.0]], indexes=[1, 0]))
    provider, _ = make_embedding_provider(transport)

    vectors = await provider.embed(["first", "second"])

    assert vectors == [[1.0, 2.0], [3.0, 4.0]]


async def test_many_texts_are_split_into_batches_and_the_order_is_kept() -> None:
    answers = [[[float(n), 0.0] for n in range(start, min(start + 2, 5))] for start in (0, 2, 4)]
    transport = ScriptedTransport(*[embedding_response(vectors) for vectors in answers])
    provider, _ = make_embedding_provider(transport, batch_size=2)

    vectors = await provider.embed([f"text {n}" for n in range(5)])

    assert [len(transport.body(i)["input"]) for i in range(3)] == [2, 2, 1]
    assert [vector[0] for vector in vectors] == [0.0, 1.0, 2.0, 3.0, 4.0]


async def test_no_texts_means_no_request() -> None:
    transport = ScriptedTransport()
    provider, _ = make_embedding_provider(transport)

    assert await provider.embed([]) == []
    assert transport.requests == []


@pytest.mark.parametrize("blank", ["", "  ", "\n"])
async def test_a_blank_text_is_rejected_before_anything_is_sent(blank: str) -> None:
    transport = ScriptedTransport()
    provider, _ = make_embedding_provider(transport)

    with pytest.raises(ValueError, match="must not be blank"):
        await provider.embed(["python", blank])

    assert transport.requests == []


def test_the_adapter_satisfies_the_interface_and_knows_its_model() -> None:
    provider, _ = make_embedding_provider(ScriptedTransport())

    assert isinstance(provider, EmbeddingProvider)
    assert provider.model == "text-embedding-3-small"


# --- retries --------------------------------------------------------------------------


@pytest.mark.parametrize("status", [429, 500, 502, 503, 408, 409])
async def test_temporary_errors_are_retried_with_a_growing_delay(status: int) -> None:
    transport = ScriptedTransport(
        error_response(status), error_response(status), embedding_response(ONE)
    )
    provider, sleeps = make_embedding_provider(transport)

    vectors = await provider.embed(["python"])

    assert vectors == ONE and len(transport.requests) == 3
    assert sleeps == [1.0, 2.0]


async def test_a_timeout_or_a_lost_connection_is_retried() -> None:
    transport = ScriptedTransport(
        httpx2.ReadTimeout("slow"), httpx2.ConnectError("down"), embedding_response(ONE)
    )
    provider, _ = make_embedding_provider(transport)

    assert await provider.embed(["python"]) == ONE
    assert len(transport.requests) == 3


async def test_after_the_last_retry_the_domain_error_says_what_happened() -> None:
    cases: list[tuple[httpx2.Response | Exception, type[Exception]]] = [
        (error_response(503), LLMUnavailableError),
        (error_response(429), LLMRateLimitError),
        (httpx2.ReadTimeout("slow"), LLMTimeoutError),
    ]
    for failure, expected in cases:
        transport = ScriptedTransport(*[failure for _ in range(3)])
        provider, _ = make_embedding_provider(transport, max_retries=2)

        with pytest.raises(expected):
            await provider.embed(["python"])

        assert len(transport.requests) == 3


@pytest.mark.parametrize(
    ("status", "code", "fragment"),
    [
        (401, None, "OPENAI_API_KEY"),
        (403, None, "OPENAI_API_KEY"),
        (404, None, "EMBEDDING_MODEL"),
        (400, "invalid_request", "HTTP 400"),
        (429, "insufficient_quota", "quota"),
        (429, "credit_balance_exhausted", "quota"),
    ],
)
async def test_errors_that_retrying_cannot_fix_are_not_retried(
    status: int, code: str | None, fragment: str
) -> None:
    transport = ScriptedTransport(error_response(status, code))
    provider, sleeps = make_embedding_provider(transport)

    with pytest.raises(LLMConfigurationError, match=fragment):
        await provider.embed(["python"])

    assert len(transport.requests) == 1 and sleeps == []


# --- answers that cannot be used ------------------------------------------------------


@pytest.mark.parametrize(
    "response",
    [
        embedding_response(ONE),
        embedding_response(TWO, indexes=[0, 0]),
        embedding_response(TWO, indexes=[1, 2]),
    ],
    ids=["too-few", "repeated-index", "wrong-index"],
)
async def test_an_answer_that_does_not_fit_the_request_is_rejected(
    response: httpx2.Response,
) -> None:
    transport = ScriptedTransport(response)
    provider, _ = make_embedding_provider(transport)

    with pytest.raises(LLMError, match="unexpected set of vectors"):
        await provider.embed(["python", "java"])


# --- privacy --------------------------------------------------------------------------


async def test_neither_the_texts_nor_the_key_are_ever_logged(
    caplog: pytest.LogCaptureFixture, log_stream: Any
) -> None:
    secret = "SECRET-SKILL-7431"
    transport = ScriptedTransport(error_response(503), embedding_response(TWO))
    provider, _ = make_embedding_provider(transport)

    with caplog.at_level(logging.DEBUG):
        await provider.embed([secret, "python"])

    output = log_stream.getvalue() + caplog.text
    assert "embedding_call model=text-embedding-3-small texts=2 batches=1 attempts=2" in output
    assert (
        secret not in output and "sk-test-not-a-real-key" not in output and "python" not in output
    )


async def test_error_messages_never_contain_the_texts() -> None:
    secret = "SECRET-SKILL-7431"
    provider, _ = make_embedding_provider(ScriptedTransport(error_response(400, "bad")))

    with pytest.raises(LLMConfigurationError) as error:
        await provider.embed([secret])

    assert secret not in str(error.value)


# --- building it from settings --------------------------------------------------------


def test_without_an_api_key_the_provider_cannot_be_built(settings: Settings) -> None:
    with pytest.raises(LLMConfigurationError, match="OPENAI_API_KEY"):
        OpenAIEmbeddingProvider.from_settings(settings)
    with pytest.raises(LLMConfigurationError, match="OPENAI_API_KEY"):
        build_embedding_provider(settings)


def test_a_blank_api_key_counts_as_missing(settings: Settings) -> None:
    blank = settings.model_copy(update={"openai_api_key": SecretStr("   ")})

    with pytest.raises(LLMConfigurationError):
        build_embedding_provider(blank)


def test_the_provider_takes_its_model_from_the_settings(settings: Settings) -> None:
    configured = settings.model_copy(
        update={
            "openai_api_key": SecretStr("sk-test-not-a-real-key"),
            "embedding_model": "my-model",
        }
    )

    provider = build_embedding_provider(configured)

    assert isinstance(provider, OpenAIEmbeddingProvider) and provider.model == "my-model"
