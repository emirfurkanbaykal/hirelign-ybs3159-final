"""Tests for the domain error hierarchy of the LLM layer."""

import pytest

from app.core.exceptions import BaseAppException
from app.core.llm import (
    LLMConfigurationError,
    LLMError,
    LLMParsingError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMUnavailableError,
)


@pytest.mark.parametrize(
    ("error_cls", "code", "status"),
    [
        (LLMUnavailableError, "llm_unavailable", 503),
        (LLMTimeoutError, "llm_timeout", 504),
        (LLMRateLimitError, "llm_rate_limited", 503),
        (LLMConfigurationError, "llm_configuration_error", 500),
        (LLMParsingError, "llm_parsing_error", 502),
    ],
)
def test_llm_errors_have_stable_codes_and_statuses(
    error_cls: type[LLMError], code: str, status: int
) -> None:
    error = error_cls("message")

    assert isinstance(error, BaseAppException)
    assert isinstance(error, LLMError)
    assert error.code == code
    assert error.http_status == status
    assert error.message == "message"


def test_timeout_and_rate_limit_are_kinds_of_unavailable() -> None:
    assert issubclass(LLMTimeoutError, LLMUnavailableError)
    assert issubclass(LLMRateLimitError, LLMUnavailableError)


def test_parsing_error_carries_issues() -> None:
    error = LLMParsingError("bad", issues=("experience.0.company: Field required",))

    assert error.issues == ("experience.0.company: Field required",)


def test_base_exception_allows_overriding_code_and_status() -> None:
    error = BaseAppException("x", code="custom", http_status=418)

    assert (error.code, error.http_status) == ("custom", 418)


def test_parsing_error_can_be_built_from_a_validation_error_without_input_values() -> None:
    from pydantic import BaseModel, ValidationError

    class Item(BaseModel):
        count: int

    with pytest.raises(ValidationError) as info:
        Item.model_validate({"count": "SECRET-TEXT-NOT-A-NUMBER"})

    error = LLMParsingError.from_validation_error("bad output", info.value)

    assert error.message == "bad output"
    assert len(error.issues) == 1 and error.issues[0].startswith("count: ")
    assert "SECRET-TEXT" not in " ".join(error.issues)
