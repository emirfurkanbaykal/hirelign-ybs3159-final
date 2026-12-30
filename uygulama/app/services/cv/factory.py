"""Builds the configured CV parser and CV correction service."""

from app.core.config import Settings
from app.core.cv import CVCorrector, CVParser
from app.core.llm import ILLMProvider
from app.core.pdf import PdfTextExtractor
from app.core.usage import UsageMeter
from app.services.cv.corrections import CVCorrectionService
from app.services.cv.document import CVDocumentParser
from app.services.cv.parser import LLMCVParser
from app.services.llm.metered import MeteredLLMProvider


def build_cv_parser(settings: Settings, llm: ILLMProvider) -> CVParser:
    """Create the CV parser with the limits from ``settings``, using the injected ``llm``."""
    return LLMCVParser(
        llm,
        max_retries=settings.cv_parse_max_retries,
        min_chars=settings.min_cv_text_chars,
        max_chars=settings.max_cv_text_chars,
    )


def build_cv_correction_service(settings: Settings) -> CVCorrector:
    """Create the correction service with the limits from ``settings`` (no LLM involved)."""
    return CVCorrectionService(max_operations=settings.max_correction_operations)


def build_cv_document_parser(
    settings: Settings, extractor: PdfTextExtractor, llm: ILLMProvider, meter: UsageMeter
) -> CVDocumentParser:
    """A PDF-to-CV parser whose LLM calls report their tokens to ``meter`` (one per operation)."""
    parser = build_cv_parser(settings, MeteredLLMProvider(llm, meter))
    return CVDocumentParser(extractor, parser)
