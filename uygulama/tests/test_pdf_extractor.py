"""End-to-end tests of PdfPlumberExtractor on synthetic PDFs."""

import asyncio
import builtins
import logging
import tempfile
import threading
import unicodedata
from pathlib import Path
from typing import Any

import pytest
from pdfplumber.page import Page
from pydantic import ValidationError

from app.core.config import Settings
from app.core.pdf import (
    PdfCorruptError,
    PdfEncryptedError,
    PdfScannedError,
    PdfTextExtractor,
    PdfTooLargeError,
    PdfTooManyPagesError,
    PdfUnsupportedTypeError,
)
from app.schemas.document import ExtractedDocument
from app.services.pdf import PdfValidator, build_pdf_extractor
from app.services.pdf.layout import LayoutConfig
from app.services.pdf.pdfplumber_extractor import PdfPlumberExtractor
from tests import pdf_factory as pf

pytestmark = pytest.mark.anyio

SECRET = "SECRET-CV-CONTENT-7431"


def make_extractor(
    *, max_size_bytes: int = 10_000_000, max_pages: int = 10, min_chars: int = 100
) -> PdfPlumberExtractor:
    validator = PdfValidator(max_size_bytes=max_size_bytes, max_pages=max_pages)
    return PdfPlumberExtractor(validator, min_chars_per_page=min_chars)


@pytest.fixture
def extractor() -> PdfPlumberExtractor:
    return make_extractor()


@pytest.fixture
def forbid_text_extraction(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail the test if any page text is extracted: proves an early rejection."""

    def refuse(*_: Any, **__: Any) -> None:
        raise AssertionError("text extraction must not start for a rejected file")

    monkeypatch.setattr(Page, "extract_words", refuse)


@pytest.fixture
def forbid_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail the test if the PDF parser is even opened."""

    def refuse(*_: Any, **__: Any) -> None:
        raise AssertionError("the PDF parser must not be opened for a rejected file")

    monkeypatch.setattr("pdfplumber.open", refuse)


# --- AC 1: type by content ----------------------------------------------------------


@pytest.mark.parametrize("content", [b"", b"plain text resume", b"<html></html>", b"PK\x03\x04zip"])
async def test_non_pdf_content_is_rejected_before_parsing(
    extractor: PdfPlumberExtractor, forbid_parsing: None, content: bytes
) -> None:
    with pytest.raises(PdfUnsupportedTypeError):
        await extractor.extract(content)


# --- AC 2: limits are enforced before text extraction -------------------------------


async def test_oversized_file_is_rejected_before_parsing(forbid_parsing: None) -> None:
    data = pf.text_pdf([pf.body_lines("A", 20)])
    extractor = make_extractor(max_size_bytes=len(data) - 1)

    with pytest.raises(PdfTooLargeError):
        await extractor.extract(data)


async def test_file_exactly_at_the_size_limit_is_accepted() -> None:
    data = pf.text_pdf([pf.body_lines("A", 20)])
    extractor = make_extractor(max_size_bytes=len(data))

    document = await extractor.extract(data)

    assert document.page_count == 1


async def test_too_many_pages_are_rejected_before_text_extraction(
    forbid_text_extraction: None,
) -> None:
    data = pf.text_pdf([pf.body_lines("P", 20)] * 11)

    with pytest.raises(PdfTooManyPagesError) as error:
        await make_extractor(max_pages=10).extract(data)

    assert "11" in error.value.message


async def test_document_with_exactly_the_maximum_pages_is_accepted() -> None:
    data = pf.text_pdf([pf.body_lines(f"P{n}_", 20) for n in range(10)])

    document = await make_extractor(max_pages=10).extract(data)

    assert document.page_count == 10
    assert len(document.pages) == 10


# --- AC 3: encrypted ----------------------------------------------------------------


async def test_password_protected_pdf_raises_encrypted_error(
    extractor: PdfPlumberExtractor, forbid_text_extraction: None
) -> None:
    with pytest.raises(PdfEncryptedError) as error:
        await extractor.extract(pf.encrypted_pdf(user_password="secret"))

    assert error.value.code == "pdf_encrypted"


async def test_pdf_with_only_an_owner_password_is_also_refused(
    extractor: PdfPlumberExtractor, forbid_text_extraction: None
) -> None:
    with pytest.raises(PdfEncryptedError):
        await extractor.extract(pf.encrypted_pdf(user_password=""))


# --- AC 4: corrupt ------------------------------------------------------------------


@pytest.mark.parametrize(
    "data",
    [
        pf.corrupt_pdf(),
        pf.truncated_pdf(pf.text_pdf([pf.body_lines("T", 30)])),
        b"%PDF-1.4\n",
    ],
    ids=["garbage-after-header", "truncated", "header-only"],
)
async def test_corrupt_pdf_raises_corrupt_error_without_leaking_library_errors(
    extractor: PdfPlumberExtractor, data: bytes
) -> None:
    with pytest.raises(PdfCorruptError) as error:
        await extractor.extract(data)

    assert type(error.value).__module__.startswith("app.")
    assert error.value.__cause__ is None
    assert "pdfminer" not in error.value.message.lower()
    assert "pdfplumber" not in error.value.message.lower()


# --- AC 5: scanned / image only -----------------------------------------------------


async def test_image_only_pdf_raises_scanned_error(extractor: PdfPlumberExtractor) -> None:
    with pytest.raises(PdfScannedError) as error:
        await extractor.extract(pf.image_only_pdf(pages=2))

    assert error.value.code == "pdf_scanned"


async def test_text_below_the_per_page_minimum_raises_scanned_error() -> None:
    data = pf.text_pdf([["abcde fghij"]])  # 10 readable characters

    assert (await make_extractor(min_chars=10).extract(data)).page_count == 1
    with pytest.raises(PdfScannedError):
        await make_extractor(min_chars=11).extract(data)


async def test_average_over_all_pages_decides_and_blank_pages_get_a_warning() -> None:
    data = pf.text_pdf([pf.body_lines("T", 12), []])  # one text page, one blank page
    text_chars = sum(len(line.replace(" ", "")) for line in pf.body_lines("T", 12))

    document = await make_extractor(min_chars=text_chars // 2 - 1).extract(data)

    assert document.pages[1] == ""
    assert any(
        "Page 2" in warning and "no readable text" in warning for warning in document.warnings
    )
    with pytest.raises(PdfScannedError):
        await make_extractor(min_chars=text_chars // 2 + 1).extract(data)


# --- AC 6: reading order ------------------------------------------------------------


async def test_single_column_page_is_read_in_order(extractor: PdfPlumberExtractor) -> None:
    lines = pf.body_lines("S", 25)

    document = await extractor.extract(pf.text_pdf([lines]))

    assert document.pages[0].splitlines() == lines
    assert document.warnings == []


async def test_two_columns_are_read_column_by_column(extractor: PdfPlumberExtractor) -> None:
    left, right = pf.body_lines("L", 20), pf.body_lines("R", 20)

    document = await extractor.extract(pf.two_column_pdf(left, right))

    assert document.full_text.splitlines() == left + right
    assert document.warnings == []


async def test_columns_with_shifted_baselines_are_not_interleaved(
    extractor: PdfPlumberExtractor,
) -> None:
    left, right = pf.body_lines("L", 20), pf.body_lines("R", 20)

    document = await extractor.extract(pf.two_column_pdf(left, right, right_offset=5))

    assert document.full_text.splitlines() == left + right


async def test_full_width_header_comes_first_then_both_columns(
    extractor: PdfPlumberExtractor,
) -> None:
    header = ["Ayşe Yılmaz - Yazılım Mühendisi", "Istanbul | ayse.yilmaz@example.com"]
    left, right = pf.body_lines("L", 18), pf.body_lines("R", 18)

    document = await extractor.extract(pf.two_column_pdf(left, right, header=header))

    assert document.full_text.splitlines() == header + left + right


async def test_narrow_sidebar_layout_is_read_sidebar_first(
    extractor: PdfPlumberExtractor,
) -> None:
    sidebar = [f"S{i:02d} skill" for i in range(1, 21)]
    main = pf.body_lines("M", 20)

    document = await extractor.extract(pf.two_column_pdf(sidebar, main, left_x=36, right_x=200))

    assert document.full_text.splitlines() == sidebar + main


async def test_pages_keep_their_order_and_are_joined_in_full_text(
    extractor: PdfPlumberExtractor,
) -> None:
    pages = [pf.body_lines("A", 12), pf.body_lines("B", 12), pf.body_lines("C", 12)]

    document = await extractor.extract(pf.text_pdf(pages))

    assert document.pages == ["\n".join(lines) for lines in pages]
    assert document.full_text == "\n\n".join(document.pages)
    assert document.page_count == 3


async def test_realistic_resume_with_header_sidebar_and_wrapped_paragraphs(
    extractor: PdfPlumberExtractor,
) -> None:
    header = [
        "Ayşe Yılmaz",
        "Yazılım Mühendisi | İstanbul | ayse.yilmaz@example.com | +90 532 000 00 00",
    ]
    sidebar = [
        ("İletişim", ["Kadıköy İstanbul", "linkedin.com/in/ayse-test", "github.com/ayse-test"]),
        (
            "Beceriler",
            ["Python FastAPI Django", "PostgreSQL ve Redis", "Docker Kubernetes CI/CD"],
        ),
        ("Diller", ["Türkçe anadil", "İngilizce ileri seviye", "Almanca başlangıç"]),
    ]
    main = [
        (
            "Deneyim",
            [
                "Örnek Teknoloji A.Ş. Kıdemli Yazılım Mühendisi 2021 – Devam ediyor: Mikroservis "
                "mimarisine geçişi yönetti ve dağıtım süresini yüzde otuz kısalttı.",
                "Ödeme sistemi için gerçek zamanlı bir bildirim servisi tasarladı, günlük bir "
                "milyon isteği karşılayacak şekilde ölçeklendirdi.",
            ],
        ),
        (
            "Eğitim",
            [
                "Örnek Üniversitesi, Bilgisayar Mühendisliği Lisans, 2013 – 2017, "
                "not ortalaması 3.4."
            ],
        ),
        ("Projeler", ["Şehir bisikleti istasyonları için talep tahmin modeli geliştirdi."]),
    ]

    document = await extractor.extract(pf.realistic_cv_pdf(header, sidebar, main))

    def words(texts: list[str]) -> list[str]:
        return " ".join(texts).replace("•", " ").split()

    expected = (
        words(header)
        + words([text for title, items in sidebar for text in [title, *items]])
        + words([text for title, items in main for text in [title, *items]])
    )
    assert words([document.full_text]) == expected
    assert document.full_text.splitlines()[:2] == header
    assert "• Kadıköy İstanbul" in document.full_text.splitlines()
    assert document.warnings == []


async def test_unclear_column_layout_falls_back_to_single_column_with_a_warning(
    extractor: PdfPlumberExtractor,
) -> None:
    left, right = pf.body_lines("L", 40), pf.body_lines("R", 4)

    document = await extractor.extract(pf.two_column_pdf(left, right))

    assert any(
        "Page 1" in warning and "not clearly detected" in warning for warning in document.warnings
    )
    # Fallback keeps every word: nothing is dropped, only the order may be less natural.
    expected_words = sorted(word for line in left + right for word in line.split())
    assert sorted(document.full_text.split()) == expected_words


async def test_disabled_column_detection_would_interleave_columns() -> None:
    """Guards the two-column tests above: they fail if detection stops working."""
    left, right = pf.body_lines("L", 20), pf.body_lines("R", 20)
    no_detection = PdfPlumberExtractor(
        PdfValidator(max_size_bytes=10_000_000, max_pages=10),
        min_chars_per_page=100,
        layout=LayoutConfig(min_words=10**6),
    )

    document = await no_detection.extract(pf.two_column_pdf(left, right))

    assert document.full_text.splitlines() != left + right
    assert (
        document.full_text.splitlines()[0]
        == "L01 alpha beta gamma delta R01 alpha beta gamma delta"
    )


# --- AC 7: Turkish characters, NFC --------------------------------------------------


async def test_turkish_characters_are_preserved_and_nfc(extractor: PdfPlumberExtractor) -> None:
    turkish = [
        "Ayşe Yılmaz İstanbul Çalışkan Öğrenci",
        "ĞÜŞİÖÇ ğüşiöç ıI",
        "Yazılım Mühendisliği Bölümü, Bilişim Teknolojileri",
    ]

    document = await extractor.extract(pf.text_pdf([turkish + pf.body_lines("T", 6)]))

    assert document.pages[0].splitlines()[:3] == turkish
    assert document.full_text == unicodedata.normalize("NFC", document.full_text)


# --- AC 8: links --------------------------------------------------------------------


async def test_link_annotations_are_returned_in_a_separate_list(
    extractor: PdfPlumberExtractor,
) -> None:
    data = pf.link_pdf(
        [
            ("LinkedIn", "https://www.linkedin.com/in/test-person"),
            ("GitHub", "https://github.com/test-person"),
            ("E-mail", "mailto:test.person@example.com"),
        ]
    )

    document = await extractor.extract(data)

    assert document.links == [
        "https://www.linkedin.com/in/test-person",
        "https://github.com/test-person",
        "mailto:test.person@example.com",
    ]
    assert "LinkedIn" in document.full_text
    assert "linkedin.com" not in document.full_text  # the URL lives only in the annotation


async def test_duplicate_links_are_removed_and_unsafe_ones_dropped_with_a_warning(
    extractor: PdfPlumberExtractor,
) -> None:
    data = pf.link_pdf(
        [
            ("One", "https://example.com/a"),
            ("Again", "https://example.com/a"),
            ("Script", "javascript:alert(1)"),
            ("File", "file:///etc/passwd"),
        ]
    )

    document = await extractor.extract(data)

    assert document.links == ["https://example.com/a"]
    assert any("2 link(s) were ignored" in warning for warning in document.warnings)


async def test_document_without_links_has_an_empty_list(extractor: PdfPlumberExtractor) -> None:
    document = await extractor.extract(pf.text_pdf([pf.body_lines("A", 12)]))

    assert document.links == []


# --- AC 9: bullets ------------------------------------------------------------------


async def test_bullet_markers_are_normalized(extractor: PdfPlumberExtractor) -> None:
    lines = ["• Led a team of five", "– Reduced costs by 20%", "- Built a reporting tool"]

    document = await extractor.extract(pf.text_pdf([lines + pf.body_lines("B", 8)]))

    assert document.pages[0].splitlines()[:3] == [
        "• Led a team of five",
        "• Reduced costs by 20%",
        "• Built a reporting tool",
    ]


# --- result object ------------------------------------------------------------------


async def test_result_has_the_documented_fields(extractor: PdfPlumberExtractor) -> None:
    document = await extractor.extract(pf.text_pdf([pf.body_lines("A", 12)]))

    assert isinstance(document, ExtractedDocument)
    assert set(ExtractedDocument.model_fields) == {
        "pages",
        "full_text",
        "page_count",
        "has_text_layer",
        "links",
        "warnings",
    }
    assert document.has_text_layer is True
    with pytest.raises(ValidationError):
        document.page_count = 99  # type: ignore[misc]


async def test_warnings_describe_problems_but_never_contain_document_text(
    extractor: PdfPlumberExtractor,
) -> None:
    data = pf.text_pdf([[SECRET] + pf.body_lines("A", 12), []])

    document = await extractor.extract(data)

    assert document.warnings
    assert all(SECRET not in warning for warning in document.warnings)


# --- async behaviour ----------------------------------------------------------------


async def test_parsing_runs_in_a_worker_thread_not_on_the_event_loop(
    monkeypatch: pytest.MonkeyPatch, extractor: PdfPlumberExtractor
) -> None:
    seen: list[bool] = []
    original = PdfPlumberExtractor._extract_sync

    def spy(self: PdfPlumberExtractor, data: bytes) -> ExtractedDocument:
        seen.append(threading.current_thread() is not threading.main_thread())
        return original(self, data)

    monkeypatch.setattr(PdfPlumberExtractor, "_extract_sync", spy)

    await extractor.extract(pf.text_pdf([pf.body_lines("A", 12)]))

    assert seen == [True]


async def test_concurrent_extractions_do_not_interfere(extractor: PdfPlumberExtractor) -> None:
    inputs = [pf.body_lines(f"D{n}_", 12) for n in range(6)]

    documents = await asyncio.gather(*(extractor.extract(pf.text_pdf([lines])) for lines in inputs))

    for lines, document in zip(inputs, documents, strict=True):
        assert document.pages[0].splitlines() == lines


async def test_same_input_gives_the_same_result(extractor: PdfPlumberExtractor) -> None:
    data = pf.two_column_pdf(pf.body_lines("L", 20), pf.body_lines("R", 20))

    first = await extractor.extract(data)
    second = await extractor.extract(data)

    assert first == second


# --- AC 10: nothing is written to disk or logs --------------------------------------


@pytest.fixture
def disk_guard(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Path]:
    """Make any attempt to write a file fail, and watch the working and temp folders."""
    workdir = tmp_path / "cwd"
    tempdir = tmp_path / "tmp"
    workdir.mkdir()
    tempdir.mkdir()
    monkeypatch.chdir(workdir)
    monkeypatch.setattr(tempfile, "tempdir", str(tempdir))
    real_open = builtins.open

    def guarded_open(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        if any(flag in mode for flag in "wax+"):
            raise AssertionError(f"attempt to open a file for writing: {file!r}")
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", guarded_open)
    return {"workdir": workdir, "tempdir": tempdir}


@pytest.mark.parametrize(
    "data",
    [
        pf.text_pdf([pf.body_lines("A", 12)]),
        pf.two_column_pdf(pf.body_lines("L", 20), pf.body_lines("R", 20)),
        pf.image_only_pdf(),
        pf.corrupt_pdf(),
        pf.encrypted_pdf(user_password="x"),
        b"not a pdf",
    ],
    ids=["text", "two-column", "scanned", "corrupt", "encrypted", "not-pdf"],
)
async def test_nothing_is_written_to_disk_on_success_or_failure(
    extractor: PdfPlumberExtractor, disk_guard: dict[str, Path], data: bytes
) -> None:
    try:
        await extractor.extract(data)
    except Exception as error:
        assert type(error).__module__.startswith("app.")

    assert list(disk_guard["workdir"].iterdir()) == []
    assert list(disk_guard["tempdir"].iterdir()) == []


def test_disk_guard_really_detects_writes(disk_guard: dict[str, Path]) -> None:
    """Guards the no-disk-write tests: the guard fails on any write attempt."""
    with pytest.raises(AssertionError, match="open a file for writing"):
        open(disk_guard["workdir"] / "leak.txt", "w")  # noqa: SIM115


async def test_document_text_and_links_never_reach_the_logs(
    extractor: PdfPlumberExtractor,
    caplog: pytest.LogCaptureFixture,
    log_stream: Any,
) -> None:
    data = pf.link_pdf([(SECRET, "https://example.com/private-profile-7431")])

    with caplog.at_level(logging.DEBUG):
        await extractor.extract(data)
        for bad in (pf.corrupt_pdf(), pf.image_only_pdf()):
            with pytest.raises(Exception):  # noqa: B017
                await extractor.extract(bad)

    output = log_stream.getvalue() + caplog.text
    assert "pdf_extracted pages=1" in output
    assert SECRET not in output
    assert "private-profile-7431" not in output


def test_pdf_libraries_cannot_log_anything(log_stream: Any) -> None:
    for name in ("pdfminer", "pdfplumber", "pdfminer.pdfpage"):
        logging.getLogger(name).error("fragment of the document: %s", SECRET)

    assert SECRET not in log_stream.getvalue()


# --- interface and factory ----------------------------------------------------------


def test_adapter_satisfies_the_extractor_protocol(extractor: PdfPlumberExtractor) -> None:
    assert isinstance(extractor, PdfTextExtractor)


async def test_factory_builds_an_extractor_with_the_configured_limits(settings: Settings) -> None:
    configured = settings.model_copy(
        update={"max_pdf_size_mb": 0.001, "max_pdf_pages": 2, "min_chars_per_page": 50}
    )
    built = build_pdf_extractor(configured)

    assert isinstance(built, PdfTextExtractor)
    with pytest.raises(PdfTooLargeError):
        await built.extract(pf.text_pdf([pf.body_lines("A", 40)]))


async def test_factory_uses_default_limits_from_settings(settings: Settings) -> None:
    built = build_pdf_extractor(settings)

    with pytest.raises(PdfTooManyPagesError):
        await built.extract(pf.text_pdf([pf.body_lines("P", 12)] * (settings.max_pdf_pages + 1)))


async def test_a_space_left_under_a_letter_does_not_cut_the_word() -> None:
    """An edited PDF kept the space of its old text under the "n" of "an"."""

    def page(ghost: bool) -> bytes:
        canvas, buffer = pf._new_canvas()  # noqa: SLF001
        pf._draw_lines(canvas, pf.body_lines("L", 12), 72, pf.TOP - 40)  # noqa: SLF001
        if ghost:  # drawn first, as the leftover of the older text is
            width = pf.pdfmetrics.stringWidth("wrote a", pf.FONT, pf.FONT_SIZE)
            canvas.drawString(72 + width + 0.2, pf.TOP, " ")
        canvas.drawString(72, pf.TOP, "wrote an upcoming paper")
        canvas.save()
        return buffer.getvalue()

    for ghost in (False, True):
        document = await make_extractor().extract(page(ghost))
        assert "wrote an upcoming paper" in document.full_text
