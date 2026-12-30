"""CV optimization: ``build_cv_tailor`` (the loop) and ``LLMCVGenerator`` (one attempt)."""

from app.services.optimization.factory import build_cv_generator, build_cv_tailor
from app.services.optimization.generator import LLMCVGenerator
from app.services.optimization.guards import check_output, forbidden_terms, usable_keywords
from app.services.optimization.merge import apply_optimization, has_text_to_rewrite, untouched
from app.services.optimization.preservation import (
    MissingItem,
    preservation_check,
    reflect_fallback,
    restore_missing,
)
from app.services.optimization.prompts import (
    BUZZWORDS,
    OPTIMIZATION_SYSTEM_PROMPT,
    PROMPT_VERSION,
)
from app.services.optimization.tailoring import TailoringService

__all__ = [
    "BUZZWORDS",
    "LLMCVGenerator",
    "MissingItem",
    "OPTIMIZATION_SYSTEM_PROMPT",
    "PROMPT_VERSION",
    "TailoringService",
    "apply_optimization",
    "build_cv_generator",
    "build_cv_tailor",
    "check_output",
    "forbidden_terms",
    "has_text_to_rewrite",
    "preservation_check",
    "reflect_fallback",
    "restore_missing",
    "untouched",
    "usable_keywords",
]
