"""Retry with exponential backoff for LLM provider calls, built on ``tenacity``."""

import logging
from collections.abc import Awaitable, Callable
from typing import Literal, TypeVar

from tenacity import (
    AsyncRetrying,
    RetryCallState,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
    wait_random,
)
from tenacity.wait import wait_base

from app.core.llm import (
    LLMRateLimitError,
    LLMTimeoutError,
    LLMUnavailableError,
)

logger = logging.getLogger(__name__)

ResultT = TypeVar("ResultT")

FailureKind = Literal["timeout", "rate_limit", "unavailable"]


class TransientProviderError(Exception):
    """Raised inside an adapter to say 'this failure is temporary, try again'.

    It never leaves this package: after the last attempt it is converted into a
    domain error by :func:`call_with_retry`.

    Attributes:
        kind: Failure category; decides which domain error is raised in the end.
        reason: Short, content-free label such as ``timeout`` or ``server_error_503``.
    """

    def __init__(self, kind: FailureKind, reason: str) -> None:
        super().__init__(reason)
        self.kind = kind
        self.reason = reason

    def to_domain_error(self, attempts: int) -> LLMUnavailableError:
        message = f"LLM provider unavailable after {attempts} attempt(s): {self.reason}"
        if self.kind == "timeout":
            return LLMTimeoutError(message)
        if self.kind == "rate_limit":
            return LLMRateLimitError(message)
        return LLMUnavailableError(message)


def _log_retry(state: RetryCallState) -> None:
    error = state.outcome.exception() if state.outcome else None
    reason = error.reason if isinstance(error, TransientProviderError) else "unknown"
    delay = state.next_action.sleep if state.next_action else 0.0
    logger.warning(
        "LLM call failed (%s); attempt %d done, retrying in %.1fs",
        reason,
        state.attempt_number,
        delay,
    )


async def call_with_retry(
    operation: Callable[[], Awaitable[ResultT]],
    *,
    max_retries: int,
    base_delay: float,
    max_delay: float = 20.0,
    jitter: bool = True,
    sleep: Callable[[float], Awaitable[None]],
) -> tuple[ResultT, int]:
    """Run ``operation``, retrying while it raises :class:`TransientProviderError`.

    Waits ``base_delay * 2 ** (n - 1)`` seconds after the n-th failure (capped at
    ``max_delay``), plus up to ``base_delay`` of random jitter when enabled. Any other
    exception passes through untouched and is never retried.

    Args:
        operation: Zero-argument coroutine function performing one provider call.
        max_retries: Retries after the first attempt (0 means a single attempt).
        base_delay: Delay before the first retry, in seconds.
        max_delay: Upper bound of the exponential part of a single delay.
        jitter: Add random extra wait to spread load.
        sleep: Awaitable sleep function (replaced in tests to avoid waiting).

    Returns:
        The operation's result and the number of attempts that were made.

    Raises:
        LLMUnavailableError: If every attempt failed with a transient error
            (``LLMTimeoutError`` / ``LLMRateLimitError`` when that was the cause).
    """
    attempts = 0

    async def counted() -> ResultT:
        nonlocal attempts
        attempts += 1
        return await operation()

    wait: wait_base = wait_exponential(multiplier=base_delay, max=max_delay)
    if jitter:
        wait = wait + wait_random(0, base_delay)

    retrying = AsyncRetrying(
        stop=stop_after_attempt(max_retries + 1),
        wait=wait,
        retry=retry_if_exception_type(TransientProviderError),
        before_sleep=_log_retry,
        sleep=sleep,
        reraise=True,
    )
    try:
        result: ResultT = await retrying(counted)
    except TransientProviderError as error:
        raise error.to_domain_error(attempts) from None
    return result, attempts
