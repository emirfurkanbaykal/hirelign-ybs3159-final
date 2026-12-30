"""K3 düzeltme turu 1, motor kümesi (K3-03, 11, 12, 15, 21, 23). Kurgusal veri."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.schemas.cv import CV
from app.schemas.job_posting import JobPosting, LanguageRequirement
from app.services.evidence.privacy import is_personal
from app.services.job_posting.sections import (
    _heading_kind,
    drop_out_of_context,
    is_condition_sentence,
)
from tests.test_jobs import FakeHttp
from tests.test_saved_jobs_f3 import JOBS, panel_body
from tests.test_vault import vault_app

# --- K3-11 ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "Genel Nitelikler",
        "Genel Nitelikler:",
        "Aranan Nitelikler ve Yetkinlikler",
        "2. Aranan Nitelikler ve Yetkinlikler (Zorunlu)",
        "2. Aday Kriterleri Listesi",
    ],
)
def test_k3_11_more_requirement_headings_are_recognised(line: str) -> None:
    found = _heading_kind(line)
    assert found is not None and found[0] == "requirements"


@pytest.mark.parametrize(
    "line",
    [
        "Deneyimli adaylar için genel nitelikler arıyoruz ve bunları listeliyoruz",
        "Aday kriterleri sayfamızda yer alır",
        "2. Aday kriterlerini bilmek gerekir",
    ],
)
def test_k3_11_plain_sentences_are_not_headings(line: str) -> None:
    assert _heading_kind(line) is None


def test_k3_11_a_language_under_a_general_qualifications_heading_is_kept() -> None:
    posting = JobPosting(
        language_requirements=[LanguageRequirement(name="İngilizce", required=True)]
    )
    text = "Örnek Veri A.Ş.\nGenel Nitelikler\n- İngilizce\n- Excel\n"
    kept, dropped = drop_out_of_context(posting, text)
    assert dropped == [] and kept.language_requirements


# --- K3-12 ----------------------------------------------------------------------------------


def test_k3_12_health_management_is_a_condition_but_a_perk_is_not() -> None:
    assert is_condition_sentence("Sağlık Yönetimi bölümünden mezun adaylar aranmaktadır.")
    assert is_condition_sentence("İş sağlığı ve güvenliği sertifikasına sahip olmak.")
    assert not is_condition_sentence("Özel sağlık sigortası sağlıyoruz.")
    assert not is_condition_sentence("Sağlık sigortası ve yemek veriyoruz.")


# --- K3-23 / K3-15 --------------------------------------------------------------------------


def skill_rows(skills: list[str], raw_text: str) -> set[str]:
    from app.services.evidence.rows import derive_rows

    cv = CV.model_validate({"skills": {"technical_skills": skills}})
    return {r.label for r in derive_rows(cv, raw_text).rows if r.section == "skill"}


@pytest.mark.parametrize(
    "heading",
    [
        "İŞ TECRÜBESİ", "İŞ DENEYİMİ", "KARİYER GEÇMİŞİ", "PROFESYONEL DENEYİM",
        "WORK EXPERIENCE", "PROFESSIONAL EXPERIENCE", "EMPLOYMENT HISTORY",
    ],
)  # fmt: skip
def test_k3_23_experience_headings_end_the_summary(heading: str) -> None:
    raw = f"ÖZET\nAnaliz meraklısı biriyim.\n{heading}\n- Python ile satış raporları hazırladım.\n"
    assert "Python" in skill_rows(["Python"], raw)


def test_k3_23_the_summary_itself_is_still_no_evidence() -> None:
    raw = "ÖZET\nPython ile satış raporları hazırladım.\nEĞİTİM\nÖrnek Üniversite\n"
    assert skill_rows(["Python"], raw) == set()


@pytest.mark.parametrize(
    "sentence",
    [
        "We will build the next service using Rust.",
        "We can develop with Rust if needed.",
        "I would use Rust for this.",
        "If the budget allows, I could work using Rust.",
    ],
)
def test_k3_15_english_future_or_condition_gives_no_evidence(sentence: str) -> None:
    raw = f"DENEYİM\n- {sentence}\n"
    assert skill_rows(["Rust"], raw) == set()


def test_k3_15_a_plain_english_done_sentence_still_counts() -> None:
    assert "Rust" in skill_rows(["Rust"], "EXPERIENCE\n- Built a parser using Rust.\n")


# --- K3-03 ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "TCKN: 123.456.78.901",
        "TCKN: 123 456 78 901",
        "TC Kimlik No: 123–456–78–901",
        "98 doğumlu",
        "1998 doğumlu",
    ],
)
def test_k3_03_identity_and_birth_forms_are_personal(text: str) -> None:
    assert is_personal(text)


@pytest.mark.parametrize(
    "text",
    [
        "2019 yılında 98 kişilik ekibi yönettim",
        "ISO 27001 ve 9001 standartları",
        "Bütçe 1.250.000 TL, 98 doğrulama testi yazdım",
        "2020-2023 arası 12 proje teslim ettim",
    ],
)
def test_k3_03_harmless_numbers_stay_clean(text: str) -> None:
    assert not is_personal(text)


# --- K3-21 ----------------------------------------------------------------------------------


@pytest.mark.usefixtures("documented_formula")
def test_k3_21_a_broken_address_is_422_not_500(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        assert client.put(JOBS, headers=match.headers, json=panel_body()).status_code == 200
        bad = panel_body() | {"url": "https://[::1/"}
        assert client.put(JOBS, headers=match.headers, json=bad).status_code == 422
