"""Domain errors of CV parsing.

They extend :class:`app.core.exceptions.ParsingError`, so the global handlers answer
them with the standard JSON error body. Messages are safe to show to the user: they
describe the problem and the configured limits, never CV content.
"""

from app.core.exceptions import ParsingError, ValidationAppError


class CVParseError(ParsingError):
    """Base class: the CV text could not be turned into structured data."""

    code = "cv_parse_error"
    http_status = 422


class CVTextTooShortError(CVParseError):
    """The text is empty or too short to be a CV (checked before any LLM call)."""

    code = "cv_text_too_short"
    http_status = 422


class CVTextTooLongError(CVParseError):
    """The text exceeds the configured length limit (checked before any LLM call)."""

    code = "cv_text_too_long"
    http_status = 413


class CVNotACVError(CVParseError):
    """The text is not a CV (for example a recipe or a blank page): nothing was extracted."""

    code = "cv_not_a_cv"
    http_status = 422


class CVExtractionFailedError(CVParseError):
    """The model kept returning unusable answers, even after retrying with feedback."""

    code = "cv_extraction_failed"
    http_status = 502


# --- corrections made by the user (S1-4) -------------------------------------------------

CORRECTION_INVALID_OPERATION = "cv_correction_invalid_operation"
CORRECTION_INVALID_PATH = "cv_correction_invalid_path"
CORRECTION_INDEX_OUT_OF_RANGE = "cv_correction_index_out_of_range"
CORRECTION_INVALID_VALUE = "cv_correction_invalid_value"
CORRECTION_TOO_MANY_OPERATIONS = "cv_correction_too_many_operations"


class CVCorrectionError(ValidationAppError):
    """A batch of corrections could not be applied. Nothing was changed.

    It is a :class:`~app.core.exceptions.ValidationAppError` (HTTP 422) that always names
    the exact path of the problem. The ``code`` tells the kind of problem:
    ``cv_correction_invalid_operation`` (malformed operation or path syntax),
    ``cv_correction_invalid_path`` (no such field, wrong kind of target),
    ``cv_correction_index_out_of_range``, ``cv_correction_invalid_value`` (the result would
    not be a valid CV, for example a value of the wrong type) and
    ``cv_correction_too_many_operations``.

    Messages describe the problem and the path only, never the submitted values.

    Attributes:
        path: JSON Pointer of the problem (for example ``/work_experience/0/company``).
        operation_index: Position of the failing operation in the batch, if one caused it.
        issues: ``(path, reason)`` of every problem when the final CV was invalid.
    """

    code = "cv_correction_error"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        path: str | None = None,
        operation_index: int | None = None,
        issues: tuple[tuple[str, str], ...] = (),
    ) -> None:
        super().__init__(message, code=code)
        self.path = path
        self.operation_index = operation_index
        self.issues = issues
