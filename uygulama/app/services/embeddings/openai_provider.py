"""OpenAI adapter for :class:`EmbeddingProvider` (``text-embedding-3-small`` by default).

Together with the LLM adapter this is the only module that imports the OpenAI SDK. Texts are
sent in batches (one request per ``batch_size`` texts, in order), temporary failures are
retried with the same backoff as the LLM calls, and every SDK exception becomes a domain error
from ``app.core.llm``. The SDK's own retries are switched off when its client is built.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from openai import AsyncOpenAI

from app.core.config import Settings
from app.core.context import request_id_ctx
from app.core.embeddings import EmbeddingProvider
from app.core.llm import LLMConfigurationError, LLMError
from app.services.llm.openai_provider import translate_sdk_error
from app.services.llm.retry import call_with_retry

logger = logging.getLogger(__name__)


class OpenAIEmbeddingProvider(EmbeddingProvider):
    """Adapter that implements :class:`EmbeddingProvider` with the OpenAI embeddings API."""

    def __init__(
        self,
        *,
        client: AsyncOpenAI,
        model: str,
        batch_size: int,
        max_retries: int,
        retry_base_delay: float,
        retry_jitter: bool = True,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        """Create the adapter.

        Args:
            client: Configured SDK client (built with ``max_retries=0``).
            model: Embedding model name sent with every request.
            batch_size: Texts per request.
            max_retries: Retries after the first attempt for temporary failures.
            retry_base_delay: First backoff delay in seconds (doubles each retry).
            retry_jitter: Add random extra wait between retries.
            sleep: Awaitable sleep function; replaced in tests to avoid waiting.
        """
        self._client = client
        self._model = model
        self._batch_size = batch_size
        self._max_retries = max_retries
        self._retry_base_delay = retry_base_delay
        self._retry_jitter = retry_jitter
        self._sleep = sleep

    @classmethod
    def from_settings(cls, settings: Settings) -> "OpenAIEmbeddingProvider":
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
        return cls(
            client=AsyncOpenAI(
                api_key=api_key,
                timeout=settings.llm_timeout_seconds,
                max_retries=0,  # retries are handled by tenacity, not by the SDK
            ),
            model=settings.embedding_model,
            batch_size=settings.embedding_batch_size,
            max_retries=settings.llm_max_retries,
            retry_base_delay=settings.llm_retry_base_delay_seconds,
        )

    @property
    def model(self) -> str:
        return self._model

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if any(not text.strip() for text in texts):
            raise ValueError("texts must not be blank")
        started = time.perf_counter()
        vectors: list[list[float]] = []
        attempts = tokens = batches = 0
        for start in range(0, len(texts), self._batch_size):
            batch = list(texts[start : start + self._batch_size])
            response, used = await self._execute(batch)
            data = sorted(response.data, key=lambda item: item.index)
            if [item.index for item in data] != list(range(len(batch))):
                raise LLMError("The embedding provider returned an unexpected set of vectors")
            vectors += [list(item.embedding) for item in data]
            attempts += used
            tokens += getattr(getattr(response, "usage", None), "total_tokens", 0) or 0
            batches += 1
        if texts:
            # Metadata only: the texts are never logged.
            logger.info(
                "embedding_call model=%s texts=%d batches=%d attempts=%d latency_ms=%d "
                "tokens=%d request_id=%s",
                self._model,
                len(texts),
                batches,
                attempts,
                int((time.perf_counter() - started) * 1000),
                tokens,
                request_id_ctx.get(),
            )
        return vectors

    async def _execute(self, batch: list[str]) -> tuple[Any, int]:
        """One request with retries, translating SDK errors."""

        async def attempt() -> Any:
            try:
                return await self._client.embeddings.create(
                    model=self._model, input=batch, encoding_format="float"
                )
            except Exception as error:
                raise translate_sdk_error(error, model_setting="EMBEDDING_MODEL") from None

        return await call_with_retry(
            attempt,
            max_retries=self._max_retries,
            base_delay=self._retry_base_delay,
            jitter=self._retry_jitter,
            sleep=self._sleep,
        )
