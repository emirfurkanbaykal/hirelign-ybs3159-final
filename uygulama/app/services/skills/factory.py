"""Builds the configured skill normalizer and the normalizing parsers."""

from app.core.config import Settings
from app.core.llm import ILLMProvider
from app.core.skills import NormalizedCVParser, NormalizedJobPostingParser, SkillNormalizer
from app.services.cv import build_cv_parser
from app.services.job_posting import build_job_posting_parser
from app.services.skills.dictionary import SkillDictionary
from app.services.skills.normalizer import HybridSkillNormalizer
from app.services.skills.pipeline import NormalizingCVParser, NormalizingJobPostingParser


def build_skill_normalizer(settings: Settings, llm: ILLMProvider) -> SkillNormalizer:
    """Create the normalizer; the model is used only if ``SKILL_LLM_FALLBACK_ENABLED`` is on."""
    return HybridSkillNormalizer(
        SkillDictionary.bundled(),
        llm if settings.skill_llm_fallback_enabled else None,
        max_model_terms=settings.skill_llm_max_terms,
    )


def build_normalizing_cv_parser(settings: Settings, llm: ILLMProvider) -> NormalizedCVParser:
    """The CV parser of S1-3 followed by skill normalization."""
    return NormalizingCVParser(
        build_cv_parser(settings, llm), build_skill_normalizer(settings, llm)
    )


def build_normalizing_job_posting_parser(
    settings: Settings, llm: ILLMProvider
) -> NormalizedJobPostingParser:
    """The job posting parser of S2-2 followed by skill normalization."""
    return NormalizingJobPostingParser(
        build_job_posting_parser(settings, llm), build_skill_normalizer(settings, llm)
    )
