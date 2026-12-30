"""The real PDF engine: a text document with Turkish letters, clean page breaks, nothing on disk.

Skipped where WeasyPrint cannot load its native libraries (see ``tests/pdf_engine.py``).
"""

import builtins
import copy
import glob
import http.server
import io
import os
import tempfile
import threading
import unicodedata
from pathlib import Path
from typing import Any

import anyio
import pdfplumber
import pytest
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from app.schemas.cv import CV
from app.services.pdf.inspector import inspect_pdf
from app.services.rendering import HarvardHtmlRenderer, PdfResumeRenderer, WeasyPrintConverter
from app.services.skills.evidence import strings_of
from scripts.render_cv import SAMPLE_CV
from scripts.render_pdf import TURKISH_CV, long_cv
from tests.pdf_engine import real_engine

pytestmark = pytest.mark.anyio

MM = 72 / 25.4
LETTERS = "ĞÜŞİÖÇğüşıöç"
TURKISH_HEADINGS = ["ÖZET", "EĞİTİM", "DENEYİM", "PROJELER", "BECERİLER", "SERTİFİKALAR", "DİLLER"]
DATES = {
    "2014-09",
    "2018-06",
    "2010",
    "2014",
    "2022-09",
    "Present",
    "2020-03",
    "2022-08",
    "2018-07",
    "2020-02",
    "2021-05",
    "2020",
}


@pytest.fixture
def renderer() -> PdfResumeRenderer:
    real_engine()  # skips the test when WeasyPrint cannot be loaded here
    return PdfResumeRenderer(HarvardHtmlRenderer(), WeasyPrintConverter())


async def make(renderer: PdfResumeRenderer, data: dict[str, Any], language: Any = "en") -> bytes:
    return (await renderer.render_pdf(CV.model_validate(data), language=language)).getvalue()


def flat(text: str) -> str:
    return " ".join(text.split())


def words_on(data: bytes) -> list[list[dict[str, Any]]]:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return [page.extract_words() for page in pdf.pages]


def page_of(report_texts: tuple[str, ...], token: str) -> int:
    found = [index for index, text in enumerate(report_texts) if token in text]
    assert len(found) == 1, f"{token!r} found on pages {found}"
    return found[0]


# === AC1: a binary PDF with a selectable, copyable, vector text layer =================


async def test_the_pdf_is_a_binary_document_in_memory(renderer: PdfResumeRenderer) -> None:
    stream = await renderer.render_pdf(CV.model_validate(SAMPLE_CV))

    assert isinstance(stream, io.BytesIO) and stream.tell() == 0
    data = stream.getvalue()
    assert data.startswith(b"%PDF-") and data.rstrip().endswith(b"%%EOF")


async def test_the_text_is_real_vector_text_not_a_picture(renderer: PdfResumeRenderer) -> None:
    data = await make(renderer, SAMPLE_CV)
    report = inspect_pdf(data)

    assert report.images == 0 and report.chars > 1500
    assert len(data) < 150_000  # a rasterized page would be megabytes
    assert report.page_size == pytest.approx((595.28, 841.89), abs=1)  # A4


async def test_every_text_of_the_cv_can_be_selected_and_copied(renderer: PdfResumeRenderer) -> None:
    text = flat(inspect_pdf(await make(renderer, SAMPLE_CV)).text)

    for value in strings_of(SAMPLE_CV):
        if value not in DATES:
            assert flat(value) in text, value


async def test_the_text_comes_out_in_the_order_of_the_document(renderer: PdfResumeRenderer) -> None:
    text = inspect_pdf(await make(renderer, SAMPLE_CV)).text
    order = [
        "Ayşe Yılmaz", "SUMMARY", "EDUCATION", "Middle East Technical University",
        "PROFESSIONAL EXPERIENCE", "Globex Ltd", "Acme Corp", "Initech", "PROJECTS",
        "Open-source invoice parser", "SKILLS", "CERTIFICATIONS", "LANGUAGES",
    ]  # fmt: skip

    positions = [text.index(item) for item in order]

    assert positions == sorted(positions)


async def test_the_fonts_are_embedded_so_the_pdf_looks_the_same_everywhere(
    renderer: PdfResumeRenderer,
) -> None:
    report = inspect_pdf(await make(renderer, SAMPLE_CV))

    assert len(report.fonts) >= 2 and report.all_fonts_embedded


async def test_the_pdf_keeps_the_logical_structure_of_the_html(renderer: PdfResumeRenderer) -> None:
    report = inspect_pdf(await make(renderer, SAMPLE_CV))

    assert report.tagged and (report.language, report.title) == ("en", "Ayşe Yılmaz")
    assert report.roles["H1"] == 1 and report.roles["H2"] == 7 and report.roles["H3"] == 9
    assert report.roles["L"] >= 8 and report.roles["LI"] >= 18 and report.roles["P"] >= 10


async def test_the_pdf_carries_no_path_or_file_name_of_the_server(
    renderer: PdfResumeRenderer,
) -> None:
    with pdfplumber.open(io.BytesIO(await make(renderer, SAMPLE_CV))) as pdf:
        metadata = " ".join(str(value) for value in (pdf.metadata or {}).values())

    assert "/tmp" not in metadata and "/home" not in metadata and "\\Users" not in metadata


async def test_the_same_cv_gives_the_same_text_every_time(renderer: PdfResumeRenderer) -> None:
    first = inspect_pdf(await make(renderer, SAMPLE_CV))
    second = inspect_pdf(await make(renderer, SAMPLE_CV))

    assert first.text == second.text and first.roles == second.roles


# === AC2: Turkish characters ==========================================================

PANGRAM = "ĞÜŞİÖÇ ğüşıöç"
TURKISH_TEST_CV: dict[str, Any] = {
    "contact": {"full_name": "Çağrı Öztürk-Şahin", "location": "İstanbul, Türkiye"},
    "summary": (
        f"Türkçe karakter testi: {PANGRAM}. Işık, iğne, ığdır ve ışıl ışıl; "
        "ÇALIŞMA ÖNCELİĞİ ve GÜVENLİK."
    ),
    "work_experience": [
        {
            "company": "Güneş Yazılım A.Ş.",
            "job_title": "Kıdemli Geliştirici",
            "bullet_points": [f"Test: {PANGRAM}", "ŞİŞLİ'de ÖĞRENCİ ÇÖZÜMLERİ geliştirdim."],
        }
    ],
    "skills": {"technical_skills": ["Python"], "soft_skills": ["Çözüm odaklılık", "İletişim"]},
    "languages": [{"name": "Türkçe", "proficiency": "Ana dil"}],
}


@pytest.mark.parametrize("language", ["tr", "en"])
async def test_every_turkish_letter_is_in_the_text_layer(
    renderer: PdfResumeRenderer, language: str
) -> None:
    text = inspect_pdf(await make(renderer, TURKISH_TEST_CV, language)).text

    assert all(letter in text for letter in LETTERS)
    for word in (
        "Çağrı Öztürk-Şahin",
        "İstanbul",
        "ığdır",
        "ışıl ışıl",
        "ÇALIŞMA ÖNCELİĞİ",
        "GÜVENLİK",
        "ŞİŞLİ'de ÖĞRENCİ ÇÖZÜMLERİ",
        PANGRAM,
    ):
        assert word in text, word


async def test_the_dotted_and_dotless_i_are_not_mixed_up(renderer: PdfResumeRenderer) -> None:
    text = inspect_pdf(await make(renderer, TURKISH_TEST_CV, "tr")).text

    assert "Işık" in text and "iğne" in text and "ığdır" in text
    assert "ISIK" not in text and "Iğne" not in text and "İşık" not in text


async def test_the_turkish_headings_are_upper_cased_the_turkish_way(
    renderer: PdfResumeRenderer,
) -> None:
    lines = inspect_pdf(await make(renderer, TURKISH_CV, "tr")).text.splitlines()

    assert all(heading in lines for heading in TURKISH_HEADINGS)
    assert not {"EĞITIM", "DENEYIM", "SERTIFIKALAR", "DILLER", "BECERILER"} & set(lines)


async def test_the_text_has_no_missing_glyph_and_no_split_letters(
    renderer: PdfResumeRenderer,
) -> None:
    report = inspect_pdf(await make(renderer, TURKISH_TEST_CV, "tr"))

    assert (
        "(cid:" not in report.text and "\ufffd" not in report.text and "\u0307" not in report.text
    )
    assert (
        unicodedata.normalize("NFC", report.text) == report.text
    )  # an ATS sees one character, not two
    assert report.all_fonts_embedded


async def test_the_whole_turkish_mock_cv_survives_in_the_pdf(renderer: PdfResumeRenderer) -> None:
    report = inspect_pdf(await make(renderer, TURKISH_CV, "tr"))
    text = flat(report.text)

    for value in strings_of(TURKISH_CV):
        if not value[:4].isdigit() and value != "Present":
            assert flat(value) in text, value
    assert (report.language, report.title) == ("tr", "Çağrı Öztürk-Şahin")


# === AC3: page breaks and overflow ====================================================


def stress(positions: int = 12) -> dict[str, Any]:
    return long_cv(positions)


def inside_the_margins(data: bytes) -> bool:
    return all(
        word["x0"] >= 15 * MM - 2 and word["x1"] <= 595.3 - 15 * MM + 2
        and word["top"] >= 16 * MM - 2 and word["bottom"] <= 841.9 - 16 * MM + 2
        for page in words_on(data)
        for word in page
    )  # fmt: skip


async def test_a_long_cv_flows_onto_more_pages_and_every_bullet_point_stays_whole(
    renderer: PdfResumeRenderer,
) -> None:
    report = inspect_pdf(await make(renderer, stress()))

    assert report.pages >= 4
    for number in range(1, 13):
        for bullet in range(1, 6):
            first = page_of(report.page_texts, f"Entry {number:02d} bullet {bullet} ")
            last = page_of(report.page_texts, f"END{number:02d}X{bullet}")
            assert (
                first == last
            ), f"bullet {number}.{bullet} is cut between page {first + 1} and page {last + 1}"


async def test_an_experience_block_is_not_split_across_pages(renderer: PdfResumeRenderer) -> None:
    report = inspect_pdf(await make(renderer, stress()))

    for number in range(1, 13):
        heading = page_of(report.page_texts, f"Company {number:02d} | Ankara")
        last = page_of(report.page_texts, f"END{number:02d}X5")
        assert heading == last, f"entry {number} runs from page {heading + 1} to {last + 1}"


async def test_the_text_never_leaves_the_page_margins(renderer: PdfResumeRenderer) -> None:
    assert inside_the_margins(await make(renderer, stress()))


async def test_no_page_ends_with_a_heading(renderer: PdfResumeRenderer) -> None:
    report = inspect_pdf(await make(renderer, stress()))

    for text in report.page_texts[:-1]:
        last = text.strip().splitlines()[-1]
        assert not last.startswith("Company ") and last != last.upper()


async def test_an_entry_longer_than_a_page_still_loses_nothing_and_cuts_no_bullet(
    renderer: PdfResumeRenderer,
) -> None:
    data = copy.deepcopy(SAMPLE_CV)
    data["work_experience"] = [
        {
            "company": "Big Company",
            "job_title": "Developer",
            "bullet_points": [
                f"Bullet {n:03d} " + "does a lot of work and explains it " * 3 + f"END{n:03d}"
                for n in range(1, 131)
            ],
        }
    ]

    pdf = await make(renderer, data)
    report = inspect_pdf(pdf)

    assert report.pages >= 3 and inside_the_margins(pdf)
    for number in range(1, 131):
        assert page_of(report.page_texts, f"Bullet {number:03d} ") == page_of(
            report.page_texts, f"END{number:03d}"
        )
    order = [report.text.index(f"END{number:03d}") for number in range(1, 131)]
    assert order == sorted(order)


async def test_a_very_long_word_wraps_inside_the_margin(renderer: PdfResumeRenderer) -> None:
    data = copy.deepcopy(SAMPLE_CV)
    data["work_experience"][0]["bullet_points"] = ["https://example.com/" + "a" * 600]

    with pdfplumber.open(io.BytesIO(await make(renderer, data))) as pdf:
        chars = [char for page in pdf.pages for char in page.chars]

    assert max(char["x1"] for char in chars) <= 595.3 - 15 * MM + 2
    assert sum(1 for char in chars if char["text"] == "a") >= 600  # nothing was cut off


async def test_a_long_paragraph_flows_across_pages_without_losing_a_word(
    renderer: PdfResumeRenderer,
) -> None:
    tokens = [f"alpha{n:04d}" for n in range(1, 1500)]
    data = {"contact": {"full_name": "Ayşe Yılmaz"}, "summary": " ".join(tokens)}

    report = inspect_pdf(await make(renderer, data))

    assert report.pages >= 3
    found = [word for word in report.text.split() if word.startswith("alpha")]
    assert found == tokens


# === zero disk persistence, with the real engine ======================================


def recording(name: str, original: Any, calls: list[str]) -> Any:
    """``original``, noting in ``calls`` that it was asked for."""

    def inner(*args: Any, **kwargs: Any) -> Any:
        calls.append(name)
        return original(*args, **kwargs)

    return inner


async def test_after_the_engine_is_loaded_a_conversion_touches_no_file(
    renderer: PdfResumeRenderer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    await make(
        renderer, SAMPLE_CV
    )  # warm-up: WeasyPrint opens its own libraries once, empty and for no document
    writes: list[str] = []
    temps: list[str] = []
    real_open, real_io_open = builtins.open, io.open

    def watching(opener: Any) -> Any:
        def inner(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
            if any(flag in str(mode) for flag in "wax+"):
                writes.append(str(file))
            return opener(file, mode, *args, **kwargs)

        return inner

    monkeypatch.setattr(builtins, "open", watching(real_open))
    monkeypatch.setattr(io, "open", watching(real_io_open))
    for name in (
        "mkstemp",
        "mkdtemp",
        "NamedTemporaryFile",
        "TemporaryFile",
        "SpooledTemporaryFile",
        "TemporaryDirectory",
    ):
        monkeypatch.setattr(tempfile, name, recording(name, getattr(tempfile, name), temps))
    monkeypatch.chdir(tmp_path)
    before = set(glob.glob(f"{tempfile.gettempdir()}/**/*", recursive=True)) - {str(tmp_path)}

    for data in (SAMPLE_CV, TURKISH_CV, stress(6)):
        await make(renderer, data, "tr")

    after = set(glob.glob(f"{tempfile.gettempdir()}/**/*", recursive=True)) - {str(tmp_path)}
    assert writes == [] and temps == [] and list(tmp_path.iterdir()) == []
    assert not [path for path in after - before if not path.startswith(str(tmp_path))]
    with open(
        tmp_path / "canary", "w"
    ) as handle:  # the watcher does see writes: this test can fail
        handle.write("x")
    assert writes == [str(tmp_path / "canary")]
    assert os.path.exists(tmp_path / "canary")


# === closed to the outside ============================================================


class Counter(http.server.BaseHTTPRequestHandler):
    hits: list[str] = []

    def do_GET(self) -> None:
        Counter.hits.append(self.path)
        self.send_response(404)
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:
        return None


async def test_a_document_cannot_make_the_engine_fetch_a_web_address(
    renderer: PdfResumeRenderer,
) -> None:
    Counter.hits = []
    server = http.server.HTTPServer(("127.0.0.1", 0), Counter)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{server.server_port}"
    html = (
        f'<html><body><p>Hello</p><img src="{address}/a.png">'
        f'<link rel="stylesheet" href="{address}/s.css"></body></html>'
    )
    try:
        # the control: the engine's default fetcher does go and ask
        engine = real_engine()
        engine._weasyprint.HTML(string=html).write_pdf()
        assert Counter.hits, "the control request was not made: this test would prove nothing"
        Counter.hits = []

        stream = await renderer._converter.convert(html)

        assert Counter.hits == [] and stream.getvalue().startswith(b"%PDF-")
    finally:
        server.shutdown()
        server.server_close()


async def test_a_document_cannot_pull_a_local_file_into_the_pdf(
    renderer: PdfResumeRenderer, tmp_path: Path
) -> None:
    picture = tmp_path / "secret.png"
    picture.write_bytes(
        bytes.fromhex(
            "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
            "0000000d49444154789c6360f8ffff3f0005fe02fea75d3d530000000049454e44ae426082"
        )
    )
    html = (
        f'<html><body><p>Hello</p><img src="{picture.as_uri()}" width="60" height="60">'
        "</body></html>"
    )

    control = real_engine()._weasyprint.HTML(string=html).write_pdf()
    ours = (await renderer._converter.convert(html)).getvalue()

    assert inspect_pdf(control).images == 1 and inspect_pdf(ours).images == 0


# === isolation between people =========================================================


async def test_documents_made_at_the_same_time_do_not_mix(renderer: PdfResumeRenderer) -> None:
    names = ["Ayşe Yılmaz", "Çağrı Öztürk", "Mehmet Şahin", "Zeynep Kaya"]
    results: dict[str, str] = {}

    async def run(name: str) -> None:
        data = copy.deepcopy(SAMPLE_CV)
        data["contact"] = {"full_name": name}
        data["summary"] = f"Summary of {name}"
        data["work_experience"] = [{"company": f"Employer of {name}", "job_title": "Dev"}]
        results[name] = inspect_pdf(await make(renderer, data)).text

    async with anyio.create_task_group() as group:
        for name in names:
            group.start_soon(run, name)

    for name in names:
        assert f"Summary of {name}" in results[name]
        assert not any(f"of {other}" in results[name] for other in names if other != name)


# === served as a stream ===============================================================


def test_the_pdf_can_be_streamed_by_fastapi(renderer: PdfResumeRenderer) -> None:
    app = FastAPI()

    @app.post("/cv.pdf")
    async def download(cv: CV) -> StreamingResponse:
        stream = await renderer.render_pdf(cv, language="tr")
        return StreamingResponse(
            stream,
            media_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="cv.pdf"'},
        )

    response = TestClient(app).post("/cv.pdf", json=TURKISH_CV)

    assert response.status_code == 200 and response.headers["content-type"] == "application/pdf"
    report = inspect_pdf(response.content)
    assert "Çağrı Öztürk-Şahin" in report.text and "İstanbul" in report.text
    assert all(heading in report.text.splitlines() for heading in TURKISH_HEADINGS)
    assert report.tagged and report.all_fonts_embedded
