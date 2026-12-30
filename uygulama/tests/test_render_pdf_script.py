"""Tests for the developer script that renders a CV to a PDF and reports what is inside it."""

from pathlib import Path

import pytest

from app.core.rendering import PdfEngineUnavailableError
from app.schemas.cv import CV
from app.services.pdf.inspector import inspect_pdf
from scripts import render_pdf
from scripts.render_cv import SAMPLE_CV
from scripts.render_pdf import DEFAULT_OUTPUT, TURKISH_CV, long_cv, main, mock_cv
from tests.pdf_engine import real_engine


def test_the_mock_cvs_are_valid_against_the_cv_schema() -> None:
    for data in (TURKISH_CV, long_cv(), long_cv(3), SAMPLE_CV):
        CV.model_validate(data)
    assert len(long_cv(14)["work_experience"]) == 14 and len(long_cv(3)["work_experience"]) == 3


def test_the_mock_cv_is_chosen_by_the_flags() -> None:
    assert mock_cv() is SAMPLE_CV and mock_cv(turkish=True) is TURKISH_CV
    assert len(mock_cv(long=True)["work_experience"]) == 14


def test_the_default_output_is_in_the_untracked_local_data_folder() -> None:
    assert DEFAULT_OUTPUT.parts[0] == "local_data"


def test_a_missing_pdf_engine_is_explained(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    async def broken(*_: object) -> bytes:
        raise PdfEngineUnavailableError("no pango. Windows: install MSYS2")

    monkeypatch.setattr(render_pdf, "_render", broken)

    assert main(["--output", str(tmp_path / "cv.pdf")]) == 1
    assert main(["--check"]) == 1
    output = capsys.readouterr().out
    assert output.count("HATA: PDF motoru yüklenemedi") == 2 and "MSYS2" in output
    assert not (tmp_path / "cv.pdf").exists()


@pytest.mark.parametrize("content", ["{not json", '{"contact": {"email": 5}}'])
def test_a_json_file_that_is_no_valid_cv_is_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: str
) -> None:
    source, output = tmp_path / "cv.json", tmp_path / "cv.pdf"
    source.write_text(content, encoding="utf-8")

    assert main(["--input", str(source), "--output", str(output)]) == 1
    assert "HATA" in capsys.readouterr().out and not output.exists()


def test_a_missing_input_file_is_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        main(["--input", str(tmp_path / "missing.json"), "--output", str(tmp_path / "o.pdf")]) == 1
    )
    assert "HATA: dosya okunamadı" in capsys.readouterr().out


# === with the real engine ===================================================================


def test_the_engine_check_passes_and_reports_the_turkish_letters(
    capsys: pytest.CaptureFixture[str],
) -> None:
    real_engine()

    assert main(["--check"]) == 0
    output = capsys.readouterr().out
    assert (
        "PDF motoru çalışıyor" in output
        and "ĞÜŞİÖÇ ğüşıöç" in output
        and "tagged PDF     : yes" in output
    )


def test_the_script_writes_a_pdf_and_reports_what_is_inside(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    real_engine()
    output = tmp_path / "out" / "cv.pdf"

    assert main(["--output", str(output)]) == 0

    report = inspect_pdf(output.read_bytes())
    assert report.pages >= 2 and report.tagged and report.all_fonts_embedded and report.images == 0
    text = capsys.readouterr().out
    assert "embedded" in text and "NOT EMBEDDED" not in text and "H1 x1" in text


def test_the_turkish_and_the_long_options(tmp_path: Path) -> None:
    real_engine()
    turkish, long = tmp_path / "tr.pdf", tmp_path / "long.pdf"

    assert (
        main(["--turkish", "--output", str(turkish)]) == 0
        and main(["--long", "--output", str(long)]) == 0
    )

    assert "EĞİTİM" in inspect_pdf(turkish.read_bytes()).text.splitlines()
    assert inspect_pdf(long.read_bytes()).pages >= 4
