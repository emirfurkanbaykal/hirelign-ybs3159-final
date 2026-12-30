"""Standard error response returned by every error path of the API."""

from pydantic import BaseModel


class ErrorDetail(BaseModel):
    """One problem inside a request validation error. Never contains submitted values."""

    field: str
    reason: str


class ErrorResponse(BaseModel):
    """Uniform JSON error body.

    Attributes:
        error: Short, human-readable message (safe to show).
        code: Stable machine-readable error code.
        request_id: Correlates the response with server log lines.
        details: Only present for request validation errors.
    """

    error: str
    code: str
    request_id: str | None = None
    details: list[ErrorDetail] | None = None
