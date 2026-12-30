"""Scoring services: the formula, the experience estimate and the scoring service."""

from app.services.scoring.experience import ExperienceEstimate, estimate_experience
from app.services.scoring.factory import build_scoring_service
from app.services.scoring.formula import (
    DEFAULT_CONFIG,
    ScoringConfig,
    experience_multiplier,
    round_half_up,
    score_matches,
)
from app.services.scoring.rationale import build_rationale
from app.services.scoring.service import ScoredMatches, ScoringService

__all__ = [
    "DEFAULT_CONFIG",
    "ExperienceEstimate",
    "ScoredMatches",
    "ScoringConfig",
    "ScoringService",
    "build_rationale",
    "build_scoring_service",
    "estimate_experience",
    "experience_multiplier",
    "round_half_up",
    "score_matches",
]
