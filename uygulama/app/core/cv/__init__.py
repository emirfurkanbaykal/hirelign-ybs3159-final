"""CV parsing domain contract: interface and errors. No LLM or provider code here."""

from app.core.cv.base import CVCorrector, CVParser
from app.core.cv.errors import (
    CVCorrectionError,
    CVExtractionFailedError,
    CVNotACVError,
    CVParseError,
    CVTextTooLongError,
    CVTextTooShortError,
)

__all__ = [
    "CVCorrectionError",
    "CVCorrector",
    "CVExtractionFailedError",
    "CVNotACVError",
    "CVParseError",
    "CVParser",
    "CVTextTooLongError",
    "CVTextTooShortError",
]
