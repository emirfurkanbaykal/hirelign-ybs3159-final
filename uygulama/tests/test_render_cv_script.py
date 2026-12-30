"""Tests for the dummy script that injects a mock CV into the Harvard template."""

from pathlib import Path

import pytest

from app.schemas.cv import CV
from scripts.render_cv import DEFAULT_OUTPUT, LONG_BULLET, SAMPLE_CV, main
from tests.html_tools import parse


def test_the_mock_cv_is_valid_against_the_cv_schema_and_has_long_texts_and_many_projects() -> None:
    cv = CV.model_validate(SAMPLE_CV)

    assert len(cv.work_experience) >= 3 and len(cv.projects) >= 4 and len(LONG_BULLET) > 250
    assert any(LONG_BULLET in p.bullet_points for p in cv.work_experience)
    assert cv.contact.full_name == "Ayşe Yılmaz"


def test_the_script_injects_the_mock_cv_into_the_template(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "out" / "cv.html"

    code = main(["--output", str(output)])

    assert code == 0 and output.is_file()
    document = parse(output.read_text("utf-8"))
    assert document.of("h1") == ["Ayşe Yılmaz"] and document.errors == []
    assert "Globex Ltd | Ankara" in document.of("h3")
    assert str(output) in capsys.readouterr().out


def test_the_default_output_is_in_the_untracked_local_data_folder() -> None:
    assert DEFAULT_OUTPUT.parts[0] == "local_data"
    assert "local_data" in (Path(__file__).resolve().parent.parent / ".gitignore").read_text(
        "utf-8"
    )


def test_the_language_can_be_chosen(tmp_path: Path) -> None:
    output = tmp_path / "cv.html"

    assert main(["--output", str(output), "--language", "tr"]) == 0
    assert parse(output.read_text("utf-8")).of("h2")[:2] == ["Özet", "Eğitim"]


def test_a_cv_from_a_json_file_is_rendered(tmp_path: Path) -> None:
    source = tmp_path / "cv.json"
    source.write_text(CV.model_validate(SAMPLE_CV).model_dump_json(), encoding="utf-8")
    output = tmp_path / "cv.html"

    assert main(["--input", str(source), "--output", str(output)]) == 0
    assert "Open-source invoice parser" in output.read_text("utf-8")


@pytest.mark.parametrize(
    "content", ["{not json", '{"contact": {"email": 5}}', '{"unknown_field": 1}']
)
def test_a_json_file_that_is_no_valid_cv_is_reported_and_nothing_is_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: str
) -> None:
    source, output = tmp_path / "cv.json", tmp_path / "cv.html"
    source.write_text(content, encoding="utf-8")

    assert main(["--input", str(source), "--output", str(output)]) == 1
    assert "HATA" in capsys.readouterr().out and not output.exists()


def test_a_missing_input_file_is_reported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        main(["--input", str(tmp_path / "missing.json"), "--output", str(tmp_path / "o.html")]) == 1
    )
    assert "HATA: dosya okunamadı" in capsys.readouterr().out
