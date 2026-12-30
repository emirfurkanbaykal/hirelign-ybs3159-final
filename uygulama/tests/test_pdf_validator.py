"""Tests for PdfValidator: type by content, size limit, page limit."""

import pytest

from app.core.exceptions import BaseAppException
from app.core.pdf import PdfError, PdfTooLargeError, PdfTooManyPagesError, PdfUnsupportedTypeError
from app.services.pdf import PdfValidator
from tests import pdf_factory as pf

LIMIT = 100


def _validator(max_size_bytes: int = LIMIT, max_pages: int = 3) -> PdfValidator:
    return PdfValidator(max_size_bytes=max_size_bytes, max_pages=max_pages)


def test_real_pdf_passes_validation() -> None:
    _validator(max_size_bytes=10_000_000).validate(pf.text_pdf([pf.body_lines("A", 5)]))


def test_signature_may_follow_a_few_leading_bytes() -> None:
    data = b"\r\n  " + pf.text_pdf([pf.body_lines("A", 5)])

    _validator(max_size_bytes=10_000_000).validate(data)


@pytest.mark.parametrize(
    "content",
    [
        b"",
        b"just some text, not a pdf",
        b"<html><body>CV</body></html>",
        b"PK\x03\x04 zip archive",
        b"\x89PNG\r\n\x1a\n image",
        b"x" * 2000 + b"%PDF-1.4",  # signature far outside the allowed header window
    ],
)
def test_anything_without_pdf_signature_is_unsupported(content: bytes) -> None:
    with pytest.raises(PdfUnsupportedTypeError) as error:
        _validator(max_size_bytes=10_000).validate(content)

    assert error.value.code == "pdf_unsupported_type"
    assert error.value.http_status == 415


def test_file_name_or_extension_plays_no_role() -> None:
    """The validator only sees bytes: a text file is rejected however it was named."""
    with pytest.raises(PdfUnsupportedTypeError):
        _validator().validate(b"resume.pdf")


def test_file_exactly_at_size_limit_is_accepted() -> None:
    _validator().validate(b"%PDF-" + b"a" * (LIMIT - 5))


def test_file_above_size_limit_is_rejected() -> None:
    with pytest.raises(PdfTooLargeError) as error:
        _validator().validate(b"%PDF-" + b"a" * (LIMIT - 4))

    assert error.value.http_status == 413
    assert "MB" in error.value.message


def test_size_is_checked_before_content() -> None:
    with pytest.raises(PdfTooLargeError):
        _validator().validate(b"not a pdf " * 50)


def test_page_count_at_limit_is_accepted() -> None:
    _validator(max_pages=3).validate_page_count(3)


def test_page_count_above_limit_is_rejected_and_reported() -> None:
    with pytest.raises(PdfTooManyPagesError) as error:
        _validator(max_pages=3).validate_page_count(4)

    assert "4" in error.value.message
    assert "3" in error.value.message
    assert error.value.http_status == 413


def test_validation_errors_belong_to_the_application_hierarchy() -> None:
    for error_cls in (PdfUnsupportedTypeError, PdfTooLargeError, PdfTooManyPagesError):
        assert issubclass(error_cls, PdfError)
        assert issubclass(error_cls, BaseAppException)
