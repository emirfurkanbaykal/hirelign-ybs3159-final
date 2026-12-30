"""Builds the decision engine from application settings."""

from app.core.config import Settings
from app.services.decision.engine import DecisionEngine


def build_decision_engine(settings: Settings) -> DecisionEngine:
    """Create the engine with ``LOCKED_THRESHOLD`` and ``APPROVED_THRESHOLD`` of the settings."""
    return DecisionEngine(
        locked_threshold=settings.locked_threshold,
        approved_threshold=settings.approved_threshold,
    )
