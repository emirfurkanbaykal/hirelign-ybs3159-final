"""Global exception handlers.

Every error path of the API answers with the same JSON body
(:class:`app.schemas.error.ErrorResponse`) and never reveals stack traces,
exception messages of unexpected errors, or submitted request data.
"""

import logging
from http import HTTPStatus
from typing import cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.exceptions import BaseAppException
from app.core.logging_config import describe_exception_origin, redact_text
from app.core.request_id import REQUEST_ID_HEADER
from app.schemas.error import ErrorDetail, ErrorResponse

logger = logging.getLogger(__name__)

INTERNAL_ERROR_MESSAGE = "Internal server error"


def _request_id(request: Request) -> str | None:
    value = getattr(request.state, "request_id", None)
    return value if isinstance(value, str) else None


def _error_response(
    request: Request,
    *,
    status: int,
    error: str,
    code: str,
    details: list[ErrorDetail] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    request_id = _request_id(request)
    body = ErrorResponse(error=error, code=code, request_id=request_id, details=details)
    response_headers = dict(headers or {})
    if request_id is not None:
        # Needed for errors answered outside the request id middleware (HTTP 500).
        response_headers[REQUEST_ID_HEADER] = request_id
    return JSONResponse(
        status_code=status,
        content=body.model_dump(exclude_none=True),
        headers=response_headers,
    )


async def handle_domain_error(request: Request, exc: Exception) -> JSONResponse:
    """Domain errors (``BaseAppException`` and subclasses) -> their own status and code."""
    error = cast(BaseAppException, exc)
    # Only the error type, code and status are logged; never the message.
    if error.http_status >= 500:
        logger.error(
            "domain_error type=%s code=%s status=%d",
            type(error).__name__,
            error.code,
            error.http_status,
        )
    else:
        logger.warning(
            "domain_error type=%s code=%s status=%d",
            type(error).__name__,
            error.code,
            error.http_status,
        )
    return _error_response(
        request,
        status=error.http_status,
        error=error.message,
        code=error.code,
        headers=dict(error.headers) or None,
    )


async def handle_validation_error(request: Request, exc: Exception) -> JSONResponse:
    """Invalid request data -> 422 listing fields and reasons, never the submitted values."""
    error = cast(RequestValidationError, exc)
    details = [
        ErrorDetail(
            field=redact_text(".".join(str(part) for part in item["loc"])),
            reason=redact_text(str(item["msg"])),
        )
        for item in error.errors()
    ]
    logger.warning("request_validation_failed problems=%d", len(details))
    return _error_response(
        request,
        status=422,
        error="Request validation failed",
        code="request_validation_error",
        details=details,
    )


async def handle_http_exception(request: Request, exc: Exception) -> JSONResponse:
    """Framework HTTP errors (404, 405, ...) -> the standard body with a fixed message."""
    error = cast(StarletteHTTPException, exc)
    try:
        message = HTTPStatus(error.status_code).phrase
    except ValueError:
        message = "HTTP error"
    logger.warning("http_error status=%d", error.status_code)
    return _error_response(
        request,
        status=error.status_code,
        error=message,
        code=f"http_{error.status_code}",
        headers=dict(error.headers) if error.headers else None,
    )


async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    """Last resort for anything unhandled: log safe facts, answer a generic 500."""
    # This handler runs outside the request id middleware, so the id is passed explicitly.
    logger.error(
        "unhandled_exception type=%s origin=%s request_id=%s",
        type(exc).__name__,
        describe_exception_origin(exc),
        _request_id(request),
    )
    return _error_response(
        request,
        status=500,
        error=INTERNAL_ERROR_MESSAGE,
        code="internal_server_error",
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Attach all global exception handlers to ``app``."""
    app.add_exception_handler(BaseAppException, handle_domain_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, handle_http_exception)
    app.add_exception_handler(Exception, handle_unexpected_error)
