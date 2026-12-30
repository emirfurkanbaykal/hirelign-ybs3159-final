"""Tests for scripts/try_skills.py."""

from pathlib import Path

import pytest

from app.core.config import ConfigurationError
from app.core.skills import SkillNormalizer
from app.services.skills import HybridSkillNormalizer, SkillDictionary
from scripts import try_skills
from tests.fakes import FakeLLMProvider


def test_skills_are_normalized_with_the_dictionary_only_by_default(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = try_skills.main(["K8s", "Yapay Zeka", "Java Script", "Acme Internal Tool"])

    output = capsys.readouterr().out
    assert code == 0
    assert "K8s" in output and "→  kubernetes  [sözlük]" in output
    assert "→  artificial intelligence  [sözlük]" in output
    assert "→  javascript  [sözlük]" in output
    assert "Acme Internal Tool" in output and "→  acme internal tool  [değişmedi]" in output


def test_synonyms_are_listed_as_merged_and_different_skills_are_not(
    capsys: pytest.CaptureFixture[str],
) -> None:
    try_skills.main(["JS", "Javascript", "Java", "C", "C++"])

    output = capsys.readouterr().out
    assert "5 beceri, 4 farklı standart hâl." in output
    assert "javascript: JS, Javascript" in output
    assert "java:" not in output.split("Aynı beceri olarak birleşenler:")[1]


def test_nothing_is_reported_as_merged_when_nothing_merged(
    capsys: pytest.CaptureFixture[str],
) -> None:
    try_skills.main(["Java", "JavaScript"])

    assert "birleşenler" not in capsys.readouterr().out


def test_skills_can_be_read_from_a_file_including_a_byte_order_mark(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "beceriler.txt"
    path.write_text("\nK8s\n  Yapay Zekâ \n\nVeri Analizi\n", encoding="utf-8-sig")

    code = try_skills.main(["--file", str(path), "Data Analysis"])

    output = capsys.readouterr().out
    assert code == 0 and "4 beceri, 3 farklı standart hâl." in output
    assert "data analysis: Data Analysis, Veri Analizi" in output


def test_a_missing_file_is_reported(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert try_skills.main(["--file", str(tmp_path / "yok.txt")]) == 1
    assert "Dosya bulunamadı" in capsys.readouterr().out


def test_a_file_that_is_not_utf8_is_explained(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "ansi.txt"
    path.write_bytes("Şirket yönetimi".encode("cp1254"))

    assert try_skills.main(["--file", str(path)]) == 1
    assert "UTF-8 olarak okunamadı" in capsys.readouterr().out


@pytest.mark.parametrize("arguments", [[], [""], ["   "]])
def test_no_skills_is_a_usage_error(
    arguments: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert try_skills.main(arguments) == 2
    assert "Beceri verilmedi" in capsys.readouterr().out


def test_the_model_is_only_used_with_the_model_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    flags: list[bool] = []

    def build(use_model: bool) -> SkillNormalizer:
        flags.append(use_model)
        return HybridSkillNormalizer(SkillDictionary.bundled())

    monkeypatch.setattr(try_skills, "_build_normalizer", build)

    try_skills.main(["K8s"])
    try_skills.main(["--model", "K8s"])

    assert flags == [False, True]


def test_a_model_match_is_shown_as_coming_from_the_model(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeLLMProvider({"matches": [{"id": 0, "standard": "agile"}]})
    monkeypatch.setattr(
        try_skills,
        "_build_normalizer",
        lambda use_model: HybridSkillNormalizer(SkillDictionary.bundled(), fake),
    )

    try_skills.main(["--model", "Çevik Metodolojiler"])

    assert "→  agile  [model]" in capsys.readouterr().out


def test_a_configuration_error_is_printed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken(use_model: bool) -> SkillNormalizer:
        raise ConfigurationError("Invalid or missing configuration: OPENAI_API_KEY")

    monkeypatch.setattr(try_skills, "_build_normalizer", broken)

    assert try_skills.main(["--model", "K8s"]) == 1
    assert "OPENAI_API_KEY" in capsys.readouterr().out


@pytest.mark.usefixtures("no_local_env")
def test_a_missing_api_key_is_reported_through_the_domain_error(
    settings: object, capsys: pytest.CaptureFixture[str]
) -> None:
    code = try_skills.main(["--model", "K8s"])  # no OPENAI_API_KEY in the test environment

    assert code == 1
    assert "HATA [llm_configuration_error]" in capsys.readouterr().out
