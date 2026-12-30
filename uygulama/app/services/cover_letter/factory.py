"""Builds the cover letter service from application settings."""

from app.core.config import Settings
from app.core.cover_letter import CoverLetterWriter
from app.core.llm import ILLMProvider
from app.core.optimization import HallucinationGuard
from app.services.cover_letter.generator import LLMCoverLetterGenerator
from app.services.cover_letter.service import CoverLetterService
from app.services.hallucination import build_hallucination_validator


def build_cover_letter_service(
    settings: Settings, llm: ILLMProvider, *, validator: HallucinationGuard | None = None
) -> CoverLetterWriter:
    """Create the letter loop with ``COVER_LETTER_MAX_RETRIES`` of the settings.

    The hallucination validator is always part of it: a deterministic, dictionary-only one by
    default.
    """
    return CoverLetterService(
        LLMCoverLetterGenerator(llm.for_writing()),
        validator if validator is not None else build_hallucination_validator(),
        max_retries=settings.cover_letter_max_retries,
    )
