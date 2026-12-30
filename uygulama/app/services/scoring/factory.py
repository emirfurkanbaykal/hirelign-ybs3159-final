"""Builds the scoring service from application settings."""

from app.core.config import Settings
from app.core.embeddings import EmbeddingProvider
from app.core.llm import ILLMProvider
from app.core.scoring import ScoringEngine
from app.services.embeddings import build_semantic_matcher
from app.services.judge import build_requirement_judge
from app.services.judge.memory import DecisionMemory
from app.services.scoring.service import ScoringService
from app.services.scoring.settings_config import scoring_config


def build_scoring_service(
    settings: Settings,
    provider: EmbeddingProvider | None = None,
    llm: ILLMProvider | None = None,
    *,
    memory: DecisionMemory | None = None,
) -> ScoringEngine:
    """Create the scoring service around a new semantic matcher.

    Build it **once** and share it: the matcher's embedding cache is what saves the API calls.
    With an ``llm`` (and ``MATCH_JUDGE_ENABLED``) the requirements the embeddings leave open get
    a verified second look; without one the score uses embeddings only. ``memory`` holds what the
    judge decided before for the same CV and posting.

    Raises:
        LLMConfigurationError: If no ``provider`` is given and ``OPENAI_API_KEY`` is missing.
    """
    config = scoring_config(settings)
    judge = build_requirement_judge(settings, llm, memory) if llm is not None else None
    return ScoringService(build_semantic_matcher(settings, provider), config=config, judge=judge)
