"""Tests for PII-free logging."""

import io
import logging
import re

import pytest
from fastapi.testclient import TestClient

from app.core.logging_config import (
    MAX_MESSAGE_CHARS,
    PiiRedactingFilter,
    configure_logging,
    redact_text,
)
from tests.conftest import SECRET_TEXT
from tests.openai_mocks import ScriptedTransport, completed_response, make_provider

# --- redaction ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "ayse.yilmaz@example.com",
        "mail me at AYSE_Y+cv@sub.example.co.uk please",
    ],
)
def test_emails_are_redacted(text: str) -> None:
    redacted = redact_text(text)

    assert "@" not in redacted
    assert "[REDACTED_EMAIL]" in redacted


@pytest.mark.parametrize(
    "phone",
    [
        "05321234567",
        "0532 123 45 67",
        "+90 532 123 45 67",
        "+905321234567",
        "(0532) 123-45-67",
        "532-123-45-67",
        "0212 345 67 89",
        "+44 20 7946 0958",
        "+1 (415) 555-0132",
    ],
)
def test_phone_numbers_are_redacted(phone: str) -> None:
    redacted = redact_text(f"phone: {phone} end")

    assert re.search(r"\d{3}", redacted) is None, redacted
    assert "[REDACTED_PHONE]" in redacted


def test_turkish_national_id_and_iban_are_redacted() -> None:
    redacted = redact_text("tc 12345678901 iban TR33 0006 1005 1978 6457 8413 26 ok")

    assert "12345678901" not in redacted
    assert "TR33" not in redacted
    assert "[REDACTED_ID]" in redacted
    assert "[REDACTED_IBAN]" in redacted


@pytest.mark.parametrize(
    "text",
    [
        "operation=parse status=ok count=3 latency_ms=120",
        "llm_call operation=generate_text model=gpt-4o-mini attempts=2 latency_ms=35 "
        "input_tokens=11 output_tokens=7 request_id=0123456789abcdef",
        "domain_error type=ParsingError code=parsing_error status=422",
        "version=0.1.0 environment=test",
    ],
)
def test_operational_messages_are_left_unchanged(text: str) -> None:
    assert redact_text(text) == text


# --- filter ------------------------------------------------------------------------


def _record(msg: str, *args: object, exc_info: object = None) -> logging.LogRecord:
    return logging.LogRecord(
        name="app.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=msg,
        args=args,
        exc_info=exc_info,  # type: ignore[arg-type]
    )


def test_filter_redacts_message_and_merged_args() -> None:
    record = _record("parsed %s for %s", "ayse@example.com", "0532 123 45 67")

    PiiRedactingFilter().filter(record)

    assert record.getMessage() == "parsed [REDACTED_EMAIL] for [REDACTED_PHONE]"


def test_filter_truncates_very_long_messages() -> None:
    record = _record("x" * (MAX_MESSAGE_CHARS + 50))

    PiiRedactingFilter().filter(record)

    message = record.getMessage()
    assert len(message) < MAX_MESSAGE_CHARS + 60
    assert message.endswith("...[truncated 50 chars]")


def test_filter_handles_unformattable_messages() -> None:
    record = _record("needs two %s %s", "only-one")

    PiiRedactingFilter().filter(record)

    assert record.getMessage() == "[unformattable log message]"


def test_filter_replaces_tracebacks_with_type_and_origin_only() -> None:
    try:
        raise ValueError(SECRET_TEXT)
    except ValueError as error:
        import sys

        record = _record("something failed", exc_info=sys.exc_info())
        del error

    PiiRedactingFilter().filter(record)
    rendered = logging.Formatter("%(message)s").format(record)

    assert record.exc_info is None
    assert "exception_type=ValueError" in rendered
    assert "test_logging.py" in rendered
    assert "SECRET-CV-TEXT" not in rendered
    assert "Traceback" not in rendered


# --- configuration -----------------------------------------------------------------


def test_configure_logging_is_idempotent_and_keeps_foreign_handlers() -> None:
    root = logging.getLogger()
    foreign = logging.NullHandler()
    root.addHandler(foreign)
    try:
        configure_logging("INFO", stream=io.StringIO())
        configure_logging("INFO", stream=io.StringIO())
        configure_logging("INFO", stream=io.StringIO())

        ours = [h for h in root.handlers if getattr(h, "_cookiez_pii_free_handler", False)]
        assert len(ours) == 1
        assert foreign in root.handlers
    finally:
        root.removeHandler(foreign)
        configure_logging("INFO")


def test_log_lines_contain_timestamp_level_module_and_request_id() -> None:
    buffer = io.StringIO()
    configure_logging("INFO", stream=buffer)
    try:
        logging.getLogger("app.example").info("operation=parse status=ok")
    finally:
        configure_logging("INFO")

    line = buffer.getvalue().strip()
    assert re.fullmatch(
        r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} INFO app\.example \[-\] "
        r"operation=parse status=ok",
        line,
    ), line


def test_uvicorn_loggers_use_our_handler() -> None:
    configure_logging("INFO", stream=io.StringIO())
    try:
        for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
            uvicorn_logger = logging.getLogger(name)
            assert uvicorn_logger.handlers == []
            assert uvicorn_logger.propagate is True
    finally:
        configure_logging("INFO")


def test_third_party_http_loggers_stay_at_warning_even_at_debug() -> None:
    configure_logging("DEBUG", stream=io.StringIO())
    try:
        for name in ("openai", "httpx", "httpx2", "httpcore"):
            assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING
    finally:
        configure_logging("INFO")


def test_pdf_libraries_are_silenced_at_every_level() -> None:
    configure_logging("DEBUG", stream=io.StringIO())
    try:
        for name in ("pdfminer", "pdfplumber", "PIL", "fontTools"):
            assert logging.getLogger(name).getEffectiveLevel() > logging.CRITICAL
    finally:
        configure_logging("INFO")


# --- end to end: nothing sensitive reaches the log output --------------------------


def test_handled_domain_error_logs_type_and_code_only(
    error_client: TestClient, log_stream: io.StringIO
) -> None:
    error_client.get("/__test__/parsing-error", headers={"X-Request-ID": "trace-me-000002"})

    output = log_stream.getvalue()
    assert "domain_error type=ParsingError code=parsing_error status=422" in output
    assert "[trace-me-000002]" in output
    assert "Could not parse the CV" not in output


def test_unhandled_exception_logs_type_and_origin_but_not_message(
    error_client: TestClient, log_stream: io.StringIO
) -> None:
    error_client.get("/__test__/boom", headers={"X-Request-ID": "trace-me-000003"})

    output = log_stream.getvalue()
    assert "unhandled_exception type=RuntimeError" in output
    assert "request_id=trace-me-000003" in output
    assert "in boom" in output
    assert "SECRET-CV-TEXT" not in output
    assert "ayse.yilmaz@example.com" not in output
    assert "0532" not in output
    assert "Traceback" not in output


def test_validation_error_logs_counts_only(
    error_client: TestClient, log_stream: io.StringIO
) -> None:
    error_client.post("/__test__/typed", json={"email": SECRET_TEXT, "age": SECRET_TEXT})

    output = log_stream.getvalue()
    assert "request_validation_failed problems=1" in output
    assert "SECRET-CV-TEXT" not in output


def test_pii_in_arbitrary_log_calls_is_masked(log_stream: io.StringIO) -> None:
    logging.getLogger("app.example").info("parsed cv: %s", SECRET_TEXT)

    output = log_stream.getvalue()
    assert "ayse.yilmaz@example.com" not in output
    assert "0532 123 45 67" not in output
    assert "[REDACTED_EMAIL]" in output


def test_exception_logged_by_uvicorn_after_a_500_is_sanitised(log_stream: io.StringIO) -> None:
    """Starlette re-raises unhandled errors; uvicorn then logs them with a traceback."""
    try:
        raise RuntimeError(SECRET_TEXT)
    except RuntimeError as error:
        logging.getLogger("uvicorn.error").error(
            "Exception in ASGI application\n", exc_info=(type(error), error, error.__traceback__)
        )

    output = log_stream.getvalue()
    assert "Exception in ASGI application" in output
    assert "exception_type=RuntimeError" in output
    assert "SECRET-CV-TEXT" not in output
    assert "ayse.yilmaz" not in output
    assert "Traceback" not in output


@pytest.mark.anyio
async def test_debug_level_never_logs_prompts_or_model_output(log_stream: io.StringIO) -> None:
    transport = ScriptedTransport(completed_response("SECRET-MODEL-OUTPUT ayse@example.com"))
    provider, _ = make_provider(transport)

    await provider.generate_text(system="SECRET-SYSTEM", user=SECRET_TEXT)

    output = log_stream.getvalue()
    assert "llm_call operation=generate_text" in output
    for secret in ("SECRET-SYSTEM", "SECRET-CV-TEXT", "SECRET-MODEL-OUTPUT", "ayse"):
        assert secret not in output
