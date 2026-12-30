"""The scoring configuration the engine runs with, built from the application settings.

One place for both the scoring service and the saved-snapshot check (K3-05, E112), so the
check never judges a snapshot by a different formula than the one that produced it.
"""

from app.core.config import Settings
from app.services.scoring.formula import ScoringConfig


def scoring_config(settings: Settings) -> ScoringConfig:
    """The formula configuration for ``settings``."""
    # A missing critical skill must never reach the green band, wherever the threshold is set.
    threshold = settings.semantic_match_threshold
    return ScoringConfig(
        critical_gap_ceiling=float(settings.approved_threshold - 1),
        critical_penalty=settings.missing_mandatory_points,
        critical_penalty_max=max(
            settings.missing_mandatory_points, settings.missing_mandatory_max_points
        ),
        preferred_penalty=settings.missing_preferred_points,
        preferred_penalty_max=max(
            settings.missing_preferred_points, settings.missing_preferred_max_points
        ),
        match_threshold=threshold,
        partial_credit_floor=settings.partial_credit_floor,
        # A threshold at or under the floor leaves no band between "similar" and "matched".
        partial_credit_max=(
            settings.partial_credit_max if settings.partial_credit_floor < threshold else 0.0
        ),
    )
