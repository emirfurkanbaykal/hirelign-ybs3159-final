"""OpenAI adapter for :class:`ILLMProvider`.

This is the ONLY module in the application that imports the OpenAI SDK. It
translates every SDK exception into a domain error from ``app.core.llm``, uses
OpenAI's Structured Outputs with a Pydantic model, and sends ``store=False`` so
the provider is asked not to keep the conversation. Retries run through
``tenacity`` (the SDK's own retries are disabled when its client is built) so
that attempts can be counted and every error type handled explicitly.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AsyncOpenAI,
    RateLimitError,
)
from pydantic import ValidationError

from app.core.config import Settings
from app.core.context import request_id_ctx
from app.core.llm import (
    ILLMProvider,
    LLMConfigurationError,
    LLMError,
    LLMParsingError,
    LLMResult,
)
from app.core.llm.base import SchemaT
from app.services.llm.retry import TransientProviderError, call_with_retry

logger = logging.getLogger(__name__)

# HTTP statuses that are temporary by nature (the SDK treats them the same way).
_RETRYABLE_STATUSES = {408, 409}


class OpenAIProvider(ILLMProvider):
    """Adapter that implements :class:`ILLMProvider` with the OpenAI Responses API."""

    def __init__(
        self,
        *,
        client: AsyncOpenAI,
        model: str,
        max_output_tokens: int,
        temperature: float | None,
        max_retries: int,
        retry_base_delay: float,
        retry_jitter: bool = True,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        reasoning_effort: str | None = None,
        model_setting: str = "LLM_MODEL",
        writer: "OpenAIProvider | None" = None,
    ) -> None:
        """Create the adapter.

        Args:
            client: Configured SDK client (built with ``max_retries=0``).
            model: Model name sent with every request.
            max_output_tokens: Upper bound for generated tokens per call.
            temperature: Sampling temperature, or ``None`` to omit the parameter
                (some newer models reject it).
            max_retries: Retries after the first attempt for temporary failures.
            retry_base_delay: First backoff delay in seconds (doubles each retry).
            retry_jitter: Add random extra wait between retries.
            sleep: Awaitable sleep function; replaced in tests to avoid waiting.
            reasoning_effort: How much the model thinks first, or ``None`` to omit it. A model
                that thinks rejects a temperature, so none is sent with it.
            model_setting: The name of the setting that chose ``model``, for error messages.
            writer: The provider of the model that writes the CV and the letter, if another.
        """
        self._client = client
        self._model = model
        self._max_output_tokens = max_output_tokens
        self._temperature = temperature
        self._max_retries = max_retries
        self._retry_base_delay = retry_base_delay
        self._retry_jitter = retry_jitter
        self._sleep = sleep
        self._reasoning_effort = reasoning_effort
        self._model_setting = model_setting
        self._writer = writer

    def for_writing(self) -> ILLMProvider:
        return self if self._writer is None else self._writer

    @classmethod
    def from_settings(cls, settings: Settings) -> "OpenAIProvider":
        """Build the provider (and its SDK client) from application settings.

        Raises:
            LLMConfigurationError: If ``OPENAI_API_KEY`` is missing or empty.
        """
        secret = settings.openai_api_key
        api_key = secret.get_secret_value().strip() if secret else ""
        if not api_key:
            raise LLMConfigurationError(
                "OPENAI_API_KEY is not set. Put it in your local .env file (never in code)."
            )
        sdk_client = AsyncOpenAI(
            api_key=api_key,
            timeout=settings.llm_timeout_seconds,
            max_retries=0,  # retries are handled by tenacity, not by the SDK
        )
        writer = cls(
            client=sdk_client,
            model=settings.cv_writer_model,
            max_output_tokens=settings.llm_max_output_tokens,
            temperature=settings.llm_temperature,
            max_retries=settings.llm_max_retries,
            retry_base_delay=settings.llm_retry_base_delay_seconds,
            reasoning_effort=settings.cv_writer_reasoning_effort,
            model_setting="CV_WRITER_MODEL",
        )
        return cls(
            client=sdk_client,
            model=settings.llm_model,
            max_output_tokens=settings.llm_max_output_tokens,
            temperature=settings.llm_temperature,
            max_retries=settings.llm_max_retries,
            retry_base_delay=settings.llm_retry_base_delay_seconds,
            writer=writer,
        )

    async def generate_text(self, *, system: str, user: str) -> LLMResult[str]:
        started = time.perf_counter()
        response, attempts = await self._execute(
            lambda: self._client.responses.create(**self._request_kwargs(system, user))
        )
        if response.status == "incomplete":
            raise self._rejected(
                LLMParsingError("LLM response was cut off (max output tokens reached)"), response
            )
        text: str = response.output_text
        if not text.strip():
            raise self._rejected(LLMParsingError("LLM returned an empty response"), response)
        return self._finish("generate_text", text, response, attempts, started)

    async def generate_structured(
        self, *, system: str, user: str, schema: type[SchemaT]
    ) -> LLMResult[SchemaT]:
        started = time.perf_counter()
        response, attempts = await self._execute(lambda: self._parse(system, user, schema))
        parsed = response.output_parsed
        if parsed is None:
            raise self._rejected(
                LLMParsingError("LLM returned no structured output (refusal or empty response)"),
                response,
            )
        return self._finish("generate_structured", parsed, response, attempts, started)

    async def _parse(self, system: str, user: str, schema: type[SchemaT]) -> Any:
        """Ask for a structured answer and validate it.

        The answer is received raw and parsed in a second step: the SDK's validation error does
        not carry the response, and with it the tokens OpenAI billed would be lost.
        """
        raw = await self._client.responses.with_raw_response.parse(
            **self._request_kwargs(system, user), text_format=schema
        )
        try:
            return raw.parse()
        except ValidationError as error:
            # Field paths and reasons only: the raw model output can contain
            # user data and must never end up in an error message or a log.
            rejected = LLMParsingError.from_validation_error(
                "LLM output did not match the expected schema", error
            )
            body = raw.http_response.json()  # (it was valid JSON: the SDK has read it already)
            usage = body.get("usage") if isinstance(body, dict) else None
            usage = usage if isinstance(usage, dict) else {}
            raise rejected.billed(
                model=self._model,
                input_tokens=usage.get("input_tokens"),
                output_tokens=usage.get("output_tokens"),
            ) from None

    def _rejected(self, error: LLMParsingError, response: Any) -> LLMParsingError:
        """Note on ``error`` what the answer that is being rejected cost."""
        usage = getattr(response, "usage", None)
        return error.billed(
            model=self._model,
            input_tokens=getattr(usage, "input_tokens", None),
            output_tokens=getattr(usage, "output_tokens", None),
        )

    def _request_kwargs(self, system: str, user: str) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": self._model,
            "instructions": system,
            "input": user,
            "max_output_tokens": self._max_output_tokens,
            "store": False,
        }
        if self._reasoning_effort is not None:
            kwargs["reasoning"] = {"effort": self._reasoning_effort}
        if self._temperature is not None and self._reasoning_effort in (None, "none"):
            kwargs["temperature"] = self._temperature
        return kwargs

    async def _execute(self, call: Callable[[], Awaitable[Any]]) -> tuple[Any, int]:
        """Run one provider call with retries, translating SDK errors."""

        async def attempt() -> Any:
            try:
                return await call()
            except LLMParsingError:
                raise  # an answer that was received and rejected: never retried here
            except Exception as error:
                raise _translate_sdk_error(error, model_setting=self._model_setting) from None

        return await call_with_retry(
            attempt,
            max_retries=self._max_retries,
            base_delay=self._retry_base_delay,
            jitter=self._retry_jitter,
            sleep=self._sleep,
        )

    def _finish(
        self,
        operation: str,
        content: Any,
        response: Any,
        attempts: int,
        started: float,
    ) -> LLMResult[Any]:
        latency_ms = int((time.perf_counter() - started) * 1000)
        usage = getattr(response, "usage", None)
        input_tokens = getattr(usage, "input_tokens", None)
        output_tokens = getattr(usage, "output_tokens", None)
        # Metadata only: prompts and generated content are never logged.
        logger.info(
            "llm_call operation=%s model=%s attempts=%d latency_ms=%d "
            "input_tokens=%s output_tokens=%s request_id=%s",
            operation,
            self._model,
            attempts,
            latency_ms,
            input_tokens,
            output_tokens,
            request_id_ctx.get(),
        )
        return LLMResult(
            content=content,
            model=self._model,
            attempts=attempts,
            latency_ms=latency_ms,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )


def _translate_sdk_error(error: Exception, *, model_setting: str = "LLM_MODEL") -> Exception:
    """Map an SDK (or unexpected) exception to the exception to raise instead.

    Temporary failures become :class:`TransientProviderError` (retried); everything
    else becomes a domain error. Messages contain status codes and provider error
    codes only, never request or response content.
    """
    if isinstance(error, APITimeoutError):
        return TransientProviderError("timeout", "timeout")
    if isinstance(error, APIConnectionError):
        return TransientProviderError("unavailable", "connection_error")
    if isinstance(error, RateLimitError):
        # No credit left is not a busy moment: trying again cannot help.
        # The code of it has changed before; the type has not.
        no_credit = ("insufficient_quota", "credit_balance_exhausted")
        if error.code in no_credit or error.type == "insufficient_quota":
            return LLMConfigurationError(
                "OpenAI quota exhausted or billing not active; check your OpenAI account"
            )
        return TransientProviderError("rate_limit", "rate_limited")
    if isinstance(error, APIStatusError):
        status = error.status_code
        if status >= 500 or status in _RETRYABLE_STATUSES:
            return TransientProviderError("unavailable", f"server_error_{status}")
        if status in (401, 403):
            return LLMConfigurationError(
                f"OpenAI authentication failed (HTTP {status}); check OPENAI_API_KEY"
            )
        if status == 404:
            return LLMConfigurationError(
                f"OpenAI model or endpoint not found (HTTP 404); check {model_setting}"
            )
        code = f", code={error.code}" if error.code else ""
        return LLMConfigurationError(f"OpenAI rejected the request (HTTP {status}{code})")
    # Anything else must not leak as a raw exception either.
    return LLMError(f"Unexpected error while calling the LLM provider ({type(error).__name__})")


# The embedding adapter reuses the same translation (with its own setting name in the message).
translate_sdk_error = _translate_sdk_error
