"""Helpers that fake the OpenAI HTTP API at the transport level.

The real OpenAI SDK and the real adapter run unchanged; only the network is
replaced, so retry and error-mapping behaviour is tested against genuine SDK
exceptions.
"""

import json
from typing import Any, cast

import httpx2
from openai import AsyncOpenAI

from app.services.embeddings.openai_provider import OpenAIEmbeddingProvider
from app.services.llm.openai_provider import OpenAIProvider


def completed_response(text: str, *, status: str = "completed") -> httpx2.Response:
    """A minimal valid 200 response of the Responses API containing ``text``."""
    body = {
        "id": "resp_test",
        "object": "response",
        "created_at": 1,
        "status": status,
        "model": "gpt-4o-mini",
        "output": [
            {
                "id": "msg_test",
                "type": "message",
                "status": "completed",
                "role": "assistant",
                "content": [{"type": "output_text", "text": text, "annotations": []}],
            }
        ],
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "usage": {
            "input_tokens": 11,
            "output_tokens": 7,
            "total_tokens": 18,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 0},
        },
    }
    return httpx2.Response(200, json=body)


def refusal_response() -> httpx2.Response:
    response = completed_response("")
    payload = json.loads(response.content)
    payload["output"][0]["content"] = [{"type": "refusal", "refusal": "I cannot help with that."}]
    return httpx2.Response(200, json=payload)


def error_response(status: int, code: str | None = None) -> httpx2.Response:
    error = {"message": "provider message", "type": "test_error", "param": None, "code": code}
    return httpx2.Response(status, json={"error": error})


class ScriptedTransport:
    """Hands out the scripted responses (or raises scripted exceptions) in order."""

    def __init__(self, *steps: httpx2.Response | Exception) -> None:
        self._steps = list(steps)
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if not self._steps:
            raise AssertionError("more HTTP requests than scripted")
        step = self._steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step

    def body(self, index: int = 0) -> dict[str, Any]:
        return cast(dict[str, Any], json.loads(self.requests[index].content))


def make_provider(
    transport: ScriptedTransport,
    *,
    max_retries: int = 2,
    temperature: float | None = 0.0,
) -> tuple[OpenAIProvider, list[float]]:
    """Build the real adapter on top of the scripted transport.

    Returns the provider and the list that records every backoff delay (no real waiting).
    """
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    sdk_client = AsyncOpenAI(
        api_key="sk-test-not-a-real-key",
        max_retries=0,
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(transport)),
    )
    provider = OpenAIProvider(
        client=sdk_client,
        model="gpt-4o-mini",
        max_output_tokens=500,
        temperature=temperature,
        max_retries=max_retries,
        retry_base_delay=1.0,
        retry_jitter=False,
        sleep=fake_sleep,
    )
    return provider, sleeps


def embedding_response(
    vectors: list[list[float]], *, indexes: list[int] | None = None
) -> httpx2.Response:
    """A minimal valid 200 response of the embeddings API (items in the given index order)."""
    order = indexes if indexes is not None else list(range(len(vectors)))
    body = {
        "object": "list",
        "data": [
            {"object": "embedding", "index": index, "embedding": vectors[position]}
            for position, index in enumerate(order)
        ],
        "model": "text-embedding-3-small",
        "usage": {"prompt_tokens": 5, "total_tokens": 5},
    }
    return httpx2.Response(200, json=body)


def make_embedding_provider(
    transport: ScriptedTransport, *, batch_size: int = 256, max_retries: int = 2
) -> tuple[OpenAIEmbeddingProvider, list[float]]:
    """Build the real embedding adapter on top of the scripted transport (no real waiting)."""
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    sdk_client = AsyncOpenAI(
        api_key="sk-test-not-a-real-key",
        max_retries=0,
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(transport)),
    )
    provider = OpenAIEmbeddingProvider(
        client=sdk_client,
        model="text-embedding-3-small",
        batch_size=batch_size,
        max_retries=max_retries,
        retry_base_delay=1.0,
        retry_jitter=False,
        sleep=fake_sleep,
    )
    return provider, sleeps
