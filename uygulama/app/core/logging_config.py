"""PII-free logging.

Rules enforced here (defence in depth, on top of the rule "log operation statuses
and error types only, never user content"):

* Every record passes a :class:`PiiRedactingFilter` that masks e-mail addresses,
  phone numbers, Turkish national ID numbers and IBANs, and cuts very long messages
  (a typical sign of a dumped document).
* Tracebacks are never printed. Exception messages often contain the data that
  caused the error, so a record with ``exc_info`` is reduced to the exception type
  and the code location that raised it.
* The same handler also serves ``uvicorn`` loggers, because Starlette re-raises
  unhandled exceptions after answering and uvicorn would otherwise log the full
  traceback.
* Third-party HTTP/SDK loggers are kept at WARNING or above even if the application
  runs at DEBUG, so request payloads of those libraries can never reach the logs.
* PDF libraries are silenced entirely: they may log fragments of the parsed document.
"""

import logging
import re
import sys
import traceback
from pathlib import Path
from types import TracebackType
from typing import TextIO

from app.core.context import request_id_ctx

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s [%(request_id)s] %(message)s"
MAX_MESSAGE_CHARS = 1000

_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){3,7}(?:[ ]?[A-Z0-9]{1,3})?\b")
_TURKISH_ID = re.compile(r"(?<!\d)[1-9]\d{10}(?!\d)")
_TURKISH_PHONE = re.compile(
    r"(?<!\d)(?:\+?90[\s.\-]?|0[\s.\-]?)?\(?[2-5]\d{2}\)?[\s.\-]?\d{3}[\s.\-]?\d{2}[\s.\-]?\d{2}(?!\d)"
)
_INTERNATIONAL_PHONE = re.compile(r"\+\d[\d\s().\-]{7,}\d")

# Applied in this order: most specific first.
_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (_EMAIL, "[REDACTED_EMAIL]"),
    (_IBAN, "[REDACTED_IBAN]"),
    (_TURKISH_ID, "[REDACTED_ID]"),
    (_TURKISH_PHONE, "[REDACTED_PHONE]"),
    (_INTERNATIONAL_PHONE, "[REDACTED_PHONE]"),
)

# Libraries whose own debug logging may include request payloads, or what they connect to: the
# SQLite driver logs the path of the database file at DEBUG, SQLAlchemy logs every statement.
_RESTRICTED_LOGGERS = (
    "openai",
    "httpx",
    "httpx2",
    "httpcore",
    "aiosqlite",
    "sqlalchemy.engine",
    "sqlalchemy.pool",
)
# PDF libraries can log fragments of the document they parse; they are silenced
# completely. Problems are reported as domain errors instead (see app.core.pdf).
_SILENCED_LOGGERS = ("pdfminer", "pdfplumber", "PIL", "fontTools")
_UVICORN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")
_HANDLER_MARK = "_cookiez_pii_free_handler"


def redact_text(text: str) -> str:
    """Mask e-mail addresses, phone numbers, national ID numbers and IBANs."""
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def describe_exception_origin(error: BaseException | None) -> str:
    """Return ``path:line in function`` of the code that raised ``error``.

    Contains source locations only, never the exception message or variable values.
    """
    if error is None or error.__traceback__ is None:
        return "unknown"
    frame = traceback.extract_tb(error.__traceback__)[-1]
    try:
        path = str(Path(frame.filename).resolve().relative_to(Path.cwd()))
    except ValueError:
        path = Path(frame.filename).name
    return f"{path}:{frame.lineno} in {frame.name}"


def _safe_exception_summary(
    exc_info: tuple[type[BaseException], BaseException, TracebackType | None],
) -> str:
    error = exc_info[1]
    return f"exception_type={type(error).__name__} origin={describe_exception_origin(error)}"


class PiiRedactingFilter(logging.Filter):
    """Rewrites every log record so that it cannot carry user data."""

    def __init__(self, max_message_chars: int = MAX_MESSAGE_CHARS) -> None:
        super().__init__()
        self._max_message_chars = max_message_chars

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get() or "-"

        try:
            message = record.getMessage()
        except Exception:
            message = "[unformattable log message]"

        message = redact_text(message)
        if len(message) > self._max_message_chars:
            cut = len(message) - self._max_message_chars
            message = f"{message[: self._max_message_chars]}...[truncated {cut} chars]"

        if record.exc_info and record.exc_info[1] is not None:
            message = f"{message} | {_safe_exception_summary(record.exc_info)}"
        # Remove everything that could later render a traceback with the message.
        record.exc_info = None
        record.exc_text = None
        record.stack_info = None

        record.msg = message
        record.args = ()
        return True


def configure_logging(level: str = "INFO", *, stream: TextIO | None = None) -> None:
    """Install the PII-free log handler on the root logger (safe to call repeatedly).

    Args:
        level: Log level name for the root logger.
        stream: Output stream; defaults to ``sys.stderr``. Tests pass a buffer.
    """
    root = logging.getLogger()
    for existing in list(root.handlers):
        if getattr(existing, _HANDLER_MARK, False):
            root.removeHandler(existing)

    handler = logging.StreamHandler(stream if stream is not None else sys.stderr)
    setattr(handler, _HANDLER_MARK, True)
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    handler.addFilter(PiiRedactingFilter())
    root.addHandler(handler)
    root.setLevel(level.upper())

    # Route uvicorn's records (including re-raised exceptions) through our handler.
    for name in _UVICORN_LOGGERS:
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True

    for name in _RESTRICTED_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
    for name in _SILENCED_LOGGERS:
        logging.getLogger(name).setLevel(logging.CRITICAL + 1)
