"""Builds the optimization pipeline from application settings."""

from app.core.config import Settings
from app.core.embeddings import EmbeddingProvider
from app.core.llm import ILLMProvider
from app.core.optimization import HallucinationGuard
from app.core.scoring import ScoringEngine
from app.core.skills import SkillNormalizer
from app.core.uplift import OptimizationRunner
from app.services.cover_letter import build_cover_letter_service
from app.services.hallucination import build_hallucination_validator
from app.services.optimization import build_cv_tailor
from app.services.scoring import build_scoring_service
from app.services.skills import build_skill_normalizer
from app.services.uplift.pipeline import OptimizationPipeline
from app.services.uplift.stuffing import StuffingConfig


def build_optimization_pipeline(
    settings: Settings,
    llm: ILLMProvider,
    *,
    embedding_provider: EmbeddingProvider | None = None,
    normalizer: SkillNormalizer | None = None,
    validator: HallucinationGuard | None = None,
    cover_letters: bool = True,
    scoring: ScoringEngine | None = None,
) -> OptimizationRunner:
    """Create the pipeline: one scoring engine for both scores, the tailoring loop, the limits.

    Build it **once** and share it (the scoring engine owns the embedding cache), or give it the
    ``scoring`` engine to use (a caller that scores the CV first shares its engine and its cache).
    With
    ``cover_letters`` (the default) a cover letter is written after every successful optimization.

    Raises:
        LLMConfigurationError: Without an ``embedding_provider`` and without ``OPENAI_API_KEY``.
    """
    guard = validator if validator is not None else build_hallucination_validator()
    return OptimizationPipeline(
        (
            scoring
            if scoring is not None
            else build_scoring_service(settings, embedding_provider, llm)
        ),
        build_cv_tailor(settings, llm, validator=guard),
        normalizer if normalizer is not None else build_skill_normalizer(settings, llm),
        guard,
        stuffing=StuffingConfig(
            max_mentions_per_position=settings.stuffing_max_mentions_per_position,
            max_density=settings.stuffing_max_density,
            penalty_per_keyword=settings.stuffing_penalty_points,
            max_penalty=settings.stuffing_max_penalty,
        ),
        surface_skills=settings.surface_evidenced_skills,
        cover_letters=(
            build_cover_letter_service(settings, llm, validator=guard) if cover_letters else None
        ),
    )
