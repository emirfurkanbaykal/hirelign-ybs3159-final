"""What the long, model-calling endpoints share: a clean error for an AI failure, and a deadline.

Both are about the edge of the application: what a client is told, and how long it waits.
"""

import logging
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from types import MappingProxyType
from typing import ClassVar

import anyio

from app.core.llm import LLMConfigurationError, LLMError, LLMTimeoutError, LLMUnavailableError

logger = logging.getLogger(__name__)

UNAVAILABLE_MESSAGE = "The AI service is temporarily unavailable. Please try again in a moment."
MISCONFIGURED_MESSAGE = (
    "The AI service is not set up correctly on this server. Tell the administrator."
)


class AiServiceUnavailableError(LLMUnavailableError):
    """What a client is told when a model or embedding provider fails: always this, always a 503."""

    headers: ClassVar[Mapping[str, str]] = MappingProxyType({"Retry-After": "30"})


@contextmanager
def masked_ai_failures() -> Iterator[None]:
    """Turn every failure of the AI providers into one clean ``503 llm_unavailable``.

    A provider can answer 502, 504, a rate limit, a timeout or nonsense, and each has a class of
    its own (and a status of its own). The client is told one thing, with a fixed message: no
    provider text, no status of the provider, no trace. (The operation is logged with the real
    code: put this *outside* ``UsageService.track``.) A rejected credential or model is not
    masked: that is a fault of this installation, and says so (500).
    """
    try:
        yield
    except LLMConfigurationError as error:
        logger.error("ai_misconfigured type=%s", type(error).__name__)
        raise LLMConfigurationError(MISCONFIGURED_MESSAGE) from None
    except LLMError as error:
        logger.warning("ai_failure_masked type=%s code=%s", type(error).__name__, error.code)
        raise AiServiceUnavailableError(UNAVAILABLE_MESSAGE) from None


@contextmanager
def time_limit(seconds: float) -> Iterator[None]:
    """Give the work ``seconds``; past that it is an AI timeout (the models are the slow part)."""
    try:
        with anyio.fail_after(seconds):
            yield
    except TimeoutError:
        raise LLMTimeoutError("The request took longer than the time allowed.") from None
