"""Interface of the embedding provider: turning texts into vectors."""

from collections.abc import Sequence
from typing import Protocol, runtime_checkable


@runtime_checkable
class EmbeddingProvider(Protocol):
    """Turns short texts (skills, requirements) into embedding vectors.

    Implementations wrap one embedding API or model. Provider errors are the AI provider
    errors of :mod:`app.core.llm` (``LLMUnavailableError``, ``LLMConfigurationError``, ...):
    they are the same kind of failure, so they are handled and answered the same way.
    """

    @property
    def model(self) -> str:
        """Name of the model; vectors of different models must never be mixed."""
        ...

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """One vector per text, in the same order. All vectors have the same length.

        Raises:
            ValueError: A text is blank.
            LLMUnavailableError: The provider could not be reached (after retries).
            LLMConfigurationError: The request or the credentials were rejected.
            LLMError: The provider answered with something unusable.
        """
        ...
