"""Interfaces of the CV domain: parsing text into a CV, and correcting a parsed CV."""

from collections.abc import Mapping, Sequence
from typing import Any, Protocol, runtime_checkable

from app.schemas.cv import CV
from app.schemas.cv_corrections import CorrectionOperation, CorrectionResult


@runtime_checkable
class CVParser(Protocol):
    """Parses the raw text of a CV into a validated :class:`~app.schemas.cv.CV`."""

    async def parse(self, text: str) -> CV:
        """Extract the CV from ``text``, exactly as written, without translating or rewriting.

        Raises:
            CVTextTooShortError: ``text`` is blank or too short to be a CV.
            CVTextTooLongError: ``text`` exceeds the length limit.
            CVNotACVError: ``text`` is not a CV (recipe, blank page, ...).
            CVExtractionFailedError: The model never returned a usable answer.
            LLMUnavailableError: The LLM provider could not be used (not retried here).
            LLMConfigurationError: The LLM request or credentials were rejected.
        """
        ...


@runtime_checkable
class CVCorrector(Protocol):
    """Applies the user's corrections to a parsed CV, without LLM and without storage."""

    def apply(
        self, cv: CV, operations: Sequence[CorrectionOperation | Mapping[str, Any]]
    ) -> CorrectionResult:
        """Apply ``operations`` all together or not at all.

        ``cv`` is never modified: the result holds a new, schema-valid CV and a change log.

        Raises:
            CVCorrectionError: A path, index, operation or value is invalid (HTTP 422);
                the CV is unchanged.
        """
        ...
