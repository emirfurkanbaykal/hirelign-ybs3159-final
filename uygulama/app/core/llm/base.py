"""Provider-agnostic LLM interface (core domain).

Business logic depends on :class:`ILLMProvider` only. Concrete providers live in
``app.services.llm`` and are the only place that may import a provider SDK.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Generic, TypeVar

from pydantic import BaseModel

SchemaT = TypeVar("SchemaT", bound=BaseModel)
ContentT = TypeVar("ContentT")


@dataclass(frozen=True, slots=True)
class LLMResult(Generic[ContentT]):
    """Result of one LLM operation together with call metadata.

    Attributes:
        content: Generated text, or the validated Pydantic model.
        model: Model name that produced the answer.
        attempts: Number of provider calls made (1 means no retry was needed).
        latency_ms: Total wall time including retries and waiting.
        input_tokens: Prompt tokens reported by the provider, if available.
        output_tokens: Completion tokens reported by the provider, if available.
    """

    content: ContentT
    model: str
    attempts: int
    latency_ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None


class ILLMProvider(ABC):
    """Operations every LLM provider adapter must offer."""

    def for_writing(self) -> "ILLMProvider":
        """The provider to write the CV and the cover letter with: this one, unless overridden."""
        return self

    @abstractmethod
    async def generate_text(self, *, system: str, user: str) -> LLMResult[str]:
        """Generate free text.

        Raises:
            LLMUnavailableError: Provider unreachable or failing after all retries
                (``LLMTimeoutError`` and ``LLMRateLimitError`` are subclasses).
            LLMConfigurationError: Credentials, model or request rejected (no retry).
            LLMParsingError: The provider returned no usable text.
        """

    @abstractmethod
    async def generate_structured(
        self, *, system: str, user: str, schema: type[SchemaT]
    ) -> LLMResult[SchemaT]:
        """Generate output that is validated against ``schema`` (structured output).

        Raises:
            LLMUnavailableError: Provider unreachable or failing after all retries
                (``LLMTimeoutError`` and ``LLMRateLimitError`` are subclasses).
            LLMConfigurationError: Credentials, model or request rejected (no retry).
            LLMParsingError: Refusal, empty answer or answer not matching ``schema``.
        """
