"""Tests for the custom exception hierarchy."""

import pytest

from app.core.exceptions import BaseAppException, ParsingError, ValidationAppError
from app.core.llm import LLMError


@pytest.mark.parametrize(
    ("error_cls", "code", "status"),
    [
        (ParsingError, "parsing_error", 422),
        (ValidationAppError, "validation_error", 422),
    ],
)
def test_domain_exceptions_have_stable_code_and_status(
    error_cls: type[BaseAppException], code: str, status: int
) -> None:
    error = error_cls("safe message")

    assert isinstance(error, BaseAppException)
    assert (error.code, error.http_status, error.message) == (code, status, "safe message")
    assert str(error) == "safe message"


def test_base_exception_defaults() -> None:
    error = BaseAppException("x")

    assert (error.code, error.http_status) == ("app_error", 500)


def test_code_and_status_can_be_overridden_per_instance() -> None:
    error = ParsingError("x", code="cv_empty_result", http_status=400)

    assert (error.code, error.http_status) == ("cv_empty_result", 400)


def test_llm_errors_belong_to_the_same_hierarchy() -> None:
    assert issubclass(LLMError, BaseAppException)


def test_exceptions_are_independent_of_third_party_libraries() -> None:
    for error_cls in (BaseAppException, ParsingError, ValidationAppError):
        bases = {base.__module__.split(".")[0] for base in error_cls.__mro__}
        assert bases <= {"app", "builtins"}
