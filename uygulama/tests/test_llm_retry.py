"""Tests for the tenacity-based retry helper (no network, no real waiting)."""

import pytest

from app.core.llm import LLMRateLimitError, LLMTimeoutError, LLMUnavailableError
from app.services.llm.retry import TransientProviderError, call_with_retry

pytestmark = pytest.mark.anyio


class Recorder:
    def __init__(self) -> None:
        self.delays: list[float] = []

    async def sleep(self, seconds: float) -> None:
        self.delays.append(seconds)


async def test_success_on_first_attempt_makes_one_attempt() -> None:
    recorder = Recorder()

    async def operation() -> str:
        return "ok"

    result, attempts = await call_with_retry(
        operation, max_retries=3, base_delay=1.0, jitter=False, sleep=recorder.sleep
    )

    assert (result, attempts) == ("ok", 1)
    assert recorder.delays == []


async def test_retries_with_exponential_backoff_then_succeeds() -> None:
    recorder = Recorder()
    outcomes: list[Exception | str] = [
        TransientProviderError("timeout", "timeout"),
        TransientProviderError("rate_limit", "rate_limited"),
        "ok",
    ]

    async def operation() -> str:
        outcome = outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    result, attempts = await call_with_retry(
        operation, max_retries=3, base_delay=1.0, jitter=False, sleep=recorder.sleep
    )

    assert (result, attempts) == ("ok", 3)
    assert recorder.delays == [1.0, 2.0]


async def test_retries_exhausted_raises_unavailable_with_attempt_count() -> None:
    recorder = Recorder()

    async def operation() -> str:
        raise TransientProviderError("unavailable", "server_error_503")

    with pytest.raises(LLMUnavailableError) as error:
        await call_with_retry(
            operation, max_retries=2, base_delay=1.0, jitter=False, sleep=recorder.sleep
        )

    assert "3 attempt(s)" in str(error.value)
    assert "server_error_503" in str(error.value)
    assert recorder.delays == [1.0, 2.0]


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        ("timeout", LLMTimeoutError),
        ("rate_limit", LLMRateLimitError),
        ("unavailable", LLMUnavailableError),
    ],
)
async def test_final_error_type_follows_the_failure_kind(kind: str, expected: type) -> None:
    recorder = Recorder()

    async def operation() -> str:
        raise TransientProviderError(kind, "x")  # type: ignore[arg-type]

    with pytest.raises(expected) as error:
        await call_with_retry(
            operation, max_retries=0, base_delay=1.0, jitter=False, sleep=recorder.sleep
        )

    assert type(error.value) is expected


async def test_zero_retries_means_single_attempt() -> None:
    recorder = Recorder()
    calls = 0

    async def operation() -> str:
        nonlocal calls
        calls += 1
        raise TransientProviderError("timeout", "timeout")

    with pytest.raises(LLMTimeoutError):
        await call_with_retry(
            operation, max_retries=0, base_delay=1.0, jitter=False, sleep=recorder.sleep
        )

    assert calls == 1
    assert recorder.delays == []


async def test_other_exceptions_are_not_retried() -> None:
    recorder = Recorder()
    calls = 0

    async def operation() -> str:
        nonlocal calls
        calls += 1
        raise ValueError("boom")

    with pytest.raises(ValueError):
        await call_with_retry(
            operation, max_retries=5, base_delay=1.0, jitter=False, sleep=recorder.sleep
        )

    assert calls == 1


async def test_delay_is_capped_by_max_delay() -> None:
    recorder = Recorder()

    async def operation() -> str:
        raise TransientProviderError("unavailable", "x")

    with pytest.raises(LLMUnavailableError):
        await call_with_retry(
            operation,
            max_retries=5,
            base_delay=1.0,
            max_delay=5.0,
            jitter=False,
            sleep=recorder.sleep,
        )

    assert recorder.delays == [1.0, 2.0, 4.0, 5.0, 5.0]


async def test_jitter_adds_at_most_one_base_delay() -> None:
    recorder = Recorder()

    async def operation() -> str:
        raise TransientProviderError("unavailable", "x")

    with pytest.raises(LLMUnavailableError):
        await call_with_retry(
            operation, max_retries=4, base_delay=2.0, jitter=True, sleep=recorder.sleep
        )

    expected_base = [2.0, 4.0, 8.0, 16.0]
    assert len(recorder.delays) == 4
    for delay, base in zip(recorder.delays, expected_base, strict=True):
        assert base <= delay <= base + 2.0
