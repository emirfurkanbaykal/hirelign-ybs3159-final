"""Domain errors of the LLM layer.

Business code catches only these. The adapter translates every provider-specific
exception into one of them, so no provider type ever leaks upward.
No message may contain prompt or document content.
"""

from typing import TypeVar

from pydantic import ValidationError

from app.core.exceptions import BaseAppException

ErrorT = TypeVar("ErrorT", bound="LLMError")


class LLMError(BaseAppException):
    """Base class for every LLM-related error.

    An answer that was received but rejected was still billed: the adapter then notes its
    numbers here with :meth:`billed`, so that a meter can count them. They are for the usage
    log only and are no part of the message or of the API's answer.

    Attributes:
        billed_model: Model of the rejected answer; ``None`` when no answer was received.
        input_tokens: Prompt tokens of the rejected answer, if the provider reported them.
        output_tokens: Completion tokens of the rejected answer, if reported.
    """

    code = "llm_error"
    http_status = 502
    billed_model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None

    def billed(self: ErrorT, *, model: str, input_tokens: object, output_tokens: object) -> ErrorT:
        """Note what the rejected answer cost and return the error itself.

        Anything that is not a count (the provider's answer is not to be trusted here) is
        dropped, so only numbers can ever be kept.
        """
        self.billed_model = model
        self.input_tokens = _token_count(input_tokens)
        self.output_tokens = _token_count(output_tokens)
        return self


def _token_count(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return None


class LLMUnavailableError(LLMError):
    """The provider could not be used after all retries (connection, server, overload)."""

    code = "llm_unavailable"
    http_status = 503


class LLMTimeoutError(LLMUnavailableError):
    """The provider kept timing out after all retries."""

    code = "llm_timeout"
    http_status = 504


class LLMRateLimitError(LLMUnavailableError):
    """The provider kept answering with rate limits (HTTP 429) after all retries."""

    code = "llm_rate_limited"
    http_status = 503


class LLMConfigurationError(LLMError):
    """Missing/invalid credentials, unknown model, quota problem, rejected request.

    Retrying will not help; a human has to fix configuration or the request.
    """

    code = "llm_configuration_error"
    http_status = 500


class LLMParsingError(LLMError):
    """The model answered, but the answer is unusable.

    Covers schema mismatch, refusal, empty or truncated output. The provider does
    not retry this; whether and how to retry (for example by feeding the issues
    back into the prompt) is the calling service's decision.

    Attributes:
        issues: Field paths and short reasons only, never the model's content.
    """

    code = "llm_parsing_error"
    http_status = 502

    def __init__(self, message: str, *, issues: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.issues = issues

    @classmethod
    def from_validation_error(cls, message: str, error: ValidationError) -> "LLMParsingError":
        """Build the error from a Pydantic error, keeping field paths and reasons only.

        The raw model output can contain user data, so the offending input values are
        never copied into the error (``include_input=False``).
        """
        items = error.errors(include_input=False, include_url=False, include_context=False)
        issues = tuple(
            f"{'.'.join(str(part) for part in item['loc']) or '<root>'}: {item['msg']}"
            for item in items
        )
        return cls(message, issues=issues)
