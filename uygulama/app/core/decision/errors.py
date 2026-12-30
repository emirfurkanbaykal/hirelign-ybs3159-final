"""Domain errors of the decision engine."""

from app.core.exceptions import ValidationAppError


class DecisionError(ValidationAppError):
    """Base class: no decision could be made."""

    code = "decision_error"
    http_status = 422


class InvalidScoreError(DecisionError):
    """The score is not a whole number (or not a scoring result at all)."""

    code = "decision_invalid_score"
    http_status = 422
