"""Builds the generator and the tailoring service from application settings."""

from app.core.config import Settings
from app.core.llm import ILLMProvider
from app.core.optimization import CVGenerator, CVTailor, HallucinationGuard
from app.services.hallucination import build_hallucination_validator
from app.services.optimization.generator import LLMCVGenerator
from app.services.optimization.tailoring import TailoringService


def build_cv_generator(llm: ILLMProvider) -> CVGenerator:
    """Create the generator (one attempt per call) around the injected ``llm``."""
    return LLMCVGenerator(llm)


def build_cv_tailor(
    settings: Settings, llm: ILLMProvider, *, validator: HallucinationGuard | None = None
) -> CVTailor:
    """Create the tailoring loop with ``OPTIMIZE_MAX_RETRIES`` of the settings.

    The hallucination validator is always part of it: a deterministic, dictionary-only one by
    default.
    """
    return TailoringService(
        build_cv_generator(llm.for_writing()),
        validator if validator is not None else build_hallucination_validator(),
        max_retries=settings.optimize_max_retries,
        max_keyword_mentions=settings.stuffing_max_mentions_per_position,
    )
