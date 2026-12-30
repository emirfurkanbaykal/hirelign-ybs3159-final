"""Tests for scripts/try_job.py: summary, command line, files, and error reporting."""

import builtins
import json
from pathlib import Path

import pytest

from app.core.config import ConfigurationError, Settings
from app.core.job_posting import JobPostingParser
from app.schemas.job_posting import JobPosting
from app.services.job_posting import LLMJobPostingParser
from scripts import try_job
from tests.fakes import FakeLLMProvider
from tests.job_samples import (
    ENGLISH_POSTING_WITH_BOILERPLATE,
    RECIPE_TEXT,
    TURKISH_POSTING_WITH_BOILERPLATE,
    english_posting_answer,
    not_a_posting_answer,
    posting_answer,
    turkish_posting_answer,
)


def install_parser(monkeypatch: pytest.MonkeyPatch, fake: FakeLLMProvider) -> None:
    def build(_: Settings) -> JobPostingParser:
        return LLMJobPostingParser(fake, max_retries=1, min_chars=20, max_chars=15_000)

    monkeypatch.setattr(try_job, "_build_parser", build)


@pytest.fixture
def workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def posting_file(workdir: Path) -> Path:
    path = workdir / "ilan.txt"
    path.write_text(ENGLISH_POSTING_WITH_BOILERPLATE, encoding="utf-8")
    return path


# === summary ==========================================================================


def test_summary_lists_title_years_and_the_three_skill_lists() -> None:
    posting = JobPosting.model_validate(english_posting_answer()["job_posting"])

    text = "\n".join(try_job.summarize(posting))

    assert "İlan unvanı: Senior Backend Developer" in text
    assert "En az deneyim: 3 yıl" in text
    assert "Zorunlu beceriler (4): Python, FastAPI, PostgreSQL, Docker" in text
    assert "Tercih edilen beceriler (2): Kubernetes, AWS" in text
    assert "Kişisel beceriler (3): Team player, Communication, Ownership" in text


def test_summary_says_so_when_nothing_was_found() -> None:
    text = "\n".join(try_job.summarize(JobPosting(mandatory_skills=["SQL"])))

    assert "İlan unvanı: belirtilmemiş" in text
    assert "En az deneyim: belirtilmemiş" in text
    assert "Tercih edilen beceriler (0): yok" in text


def test_summary_shows_zero_years_as_zero_not_as_missing() -> None:
    text = "\n".join(try_job.summarize(JobPosting(minimum_years_of_experience=0)))

    assert "En az deneyim: 0 yıl" in text


# === the run ==========================================================================


def test_main_prints_the_result_and_writes_one_json_file(
    posting_file: Path,
    workdir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    install_parser(monkeypatch, FakeLLMProvider(english_posting_answer()))

    code = try_job.main([str(posting_file), "--yes", "--out-dir", str(workdir / "out")])

    output = capsys.readouterr().out
    assert code == 0
    assert "[İlan] ayrıştırıldı" in output and "Zorunlu beceriler (4)" in output
    written = json.loads((workdir / "out" / "ilan.job.json").read_text(encoding="utf-8"))
    assert written["mandatory_skills"] == ["Python", "FastAPI", "PostgreSQL", "Docker"]
    assert written["minimum_years_of_experience"] == 3
    assert [path.name for path in (workdir / "out").iterdir()] == ["ilan.job.json"]


def test_main_writes_nothing_outside_the_output_folder(
    posting_file: Path, workdir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_parser(monkeypatch, FakeLLMProvider(english_posting_answer()))
    before = {path.name for path in workdir.iterdir()}

    try_job.main([str(posting_file), "--yes", "--out-dir", str(workdir / "out")])

    assert {path.name for path in workdir.iterdir()} == before | {"out"}


def test_a_turkish_file_with_a_byte_order_mark_is_read_correctly(
    workdir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = workdir / "tedarik.txt"
    path.write_text(TURKISH_POSTING_WITH_BOILERPLATE, encoding="utf-8-sig")  # as Notepad saves it
    fake = FakeLLMProvider(turkish_posting_answer())
    install_parser(monkeypatch, fake)

    code = try_job.main([str(path), "--yes", "--out-dir", str(workdir / "out")])

    assert code == 0
    assert fake.calls[0][2].count("\ufeff") == 0  # the byte order mark is not sent to the model
    assert "Stok yönetimi" in capsys.readouterr().out
    written = (workdir / "out" / "tedarik.job.json").read_text(encoding="utf-8")
    assert "Tedarikçi yönetimi" in written  # Turkish letters are kept, not escaped


def test_main_can_show_the_text_it_read(
    posting_file: Path,
    workdir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    install_parser(monkeypatch, FakeLLMProvider(english_posting_answer()))

    try_job.main([str(posting_file), "--yes", "--show-text", "--out-dir", str(workdir / "out")])

    output = capsys.readouterr().out
    assert "--- okunan metin ---" in output and "About Initech Labs" in output


# === problems =========================================================================


def test_a_missing_file_is_reported(workdir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = try_job.main([str(workdir / "yok.txt"), "--yes"])

    assert code == 1
    assert "Dosya bulunamadı" in capsys.readouterr().out


def test_a_file_that_is_not_utf8_is_explained(
    workdir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = workdir / "ansi.txt"
    path.write_bytes("Şirket gereksinimleri".encode("cp1254"))

    code = try_job.main([str(path), "--yes"])

    assert code == 1
    assert "UTF-8 olarak okunamadı" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("text", "answer", "code"),
    [
        (RECIPE_TEXT, not_a_posting_answer(), "job_posting_not_a_job_posting"),
        ("Python", posting_answer(), "job_posting_text_too_short"),
        (
            ENGLISH_POSTING_WITH_BOILERPLATE,
            posting_answer(mandatory=["Rust"]),
            "job_posting_no_requirements",
        ),
    ],
    ids=["recipe", "too-short", "nothing-left"],
)
def test_domain_errors_are_reported_with_their_code_and_write_nothing(
    workdir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    text: str,
    answer: dict[str, object],
    code: str,
) -> None:
    path = workdir / "metin.txt"
    path.write_text(text, encoding="utf-8")
    install_parser(monkeypatch, FakeLLMProvider(answer))

    exit_code = try_job.main([str(path), "--yes", "--out-dir", str(workdir / "out")])

    assert exit_code == 1
    assert f"HATA [{code}]" in capsys.readouterr().out
    assert not (workdir / "out").exists()


def test_a_configuration_error_is_printed(
    posting_file: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken() -> Settings:
        raise ConfigurationError("Invalid or missing configuration: OPENAI_API_KEY")

    monkeypatch.setattr(try_job, "load_settings", broken)

    code = try_job.main([str(posting_file), "--yes"])

    assert code == 1
    assert "OPENAI_API_KEY" in capsys.readouterr().out


def test_a_missing_api_key_is_reported_through_the_domain_error(
    posting_file: Path, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    code = try_job.main([str(posting_file), "--yes"])  # no OPENAI_API_KEY in the test environment

    assert code == 1
    assert "HATA [llm_configuration_error]" in capsys.readouterr().out


# === confirmation =====================================================================


@pytest.mark.parametrize("answer", ["", "h", "hayır", "n", "x"])
def test_without_yes_anything_but_yes_cancels_before_any_work(
    posting_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    answer: str,
) -> None:
    monkeypatch.setattr(builtins, "input", lambda _: answer)
    monkeypatch.setattr(try_job, "_build_parser", lambda _: pytest.fail("must not be built"))

    code = try_job.main([str(posting_file)])

    output = capsys.readouterr().out
    assert code == 0 and "İptal edildi" in output
    assert "OpenAI API'sine gönderir" in output  # the privacy notice came first


def test_confirming_with_yes_continues(
    posting_file: Path, workdir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_parser(monkeypatch, FakeLLMProvider(english_posting_answer()))
    monkeypatch.setattr(builtins, "input", lambda _: "e")

    code = try_job.main([str(posting_file), "--out-dir", str(workdir / "local_data")])

    assert code == 0
    assert (workdir / "local_data" / "ilan.job.json").exists()


def test_a_non_default_output_folder_gets_a_gitignore_warning(
    posting_file: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(builtins, "input", lambda _: "h")

    try_job.main([str(posting_file), "--out-dir", "somewhere_else"])

    assert "yok sayılan bir klasör olmayabilir" in capsys.readouterr().out
