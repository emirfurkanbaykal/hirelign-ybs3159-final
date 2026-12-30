"""Domain errors of scoring."""

from app.core.exceptions import ValidationAppError


class ScoringError(ValidationAppError):
    """Base class: the CV could not be scored against the posting."""

    code = "scoring_error"
    http_status = 422


class NoScorableRequirementsError(ScoringError):
    """The posting lists no mandatory or preferred skill, so there is nothing to compare."""

    code = "scoring_no_requirements"
    http_status = 422
