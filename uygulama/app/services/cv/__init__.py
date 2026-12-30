"""CV services: parsing (LLM) and corrections (deterministic). Use the build_* factories."""

from app.services.cv.corrections import CVCorrectionService
from app.services.cv.document import CVDocumentParser
from app.services.cv.factory import (
    build_cv_correction_service,
    build_cv_document_parser,
    build_cv_parser,
)
from app.services.cv.parser import LLMCVParser, has_cv_content

__all__ = [
    "CVCorrectionService",
    "CVDocumentParser",
    "LLMCVParser",
    "build_cv_correction_service",
    "build_cv_document_parser",
    "build_cv_parser",
    "has_cv_content",
]
