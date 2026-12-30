"""F3 (kırmızı iskelet): ET-1, bağlamlı uydurma denetimi (S4), F3-AC-52 … F3-AC-57.

Bir gereksinimin kelime olarak metinde geçmesi yetmez: gereksinim bölümünde ya da bir koşul
cümlesinde geçmelidir. Şirket tanıtımı, görevler ve yan haklar gereksinim kaynağı değildir.
Kurallar ``app.services.job_posting.sections`` içinde, model yok, ağ yok. Veriler kurgusal.
"""

import json
import logging
from typing import Any

import pytest

from app.core.text import fold
from app.schemas.job_posting import FieldOfStudy, JobPosting, LanguageRequirement
from tests.fakes import FakeLLMProvider
from tests.job_samples import posting_answer

pytestmark = pytest.mark.anyio

ET1_TEXT = """\
Örnek Danışmanlık A.Ş.
Örnek Danışmanlık A.Ş., psikoloji, mimarlık ve yazılım alanlarında kurumlara hizmet veren bir \
danışmanlık şirketidir.

İnsan Kaynakları Stajyeri

Aranan Nitelikler
- Lisans bölümlerinde öğrenci veya mezun olmak
- MS Office programlarını kullanabilmek
"""
ET1_FIELDS = ["Psikoloji", "Mimarlık", "Yazılım"]


def _et1_posting(fields: list[str]) -> JobPosting:
    return JobPosting(
        mandatory_skills=["MS Office"],
        other_requirements=["Öğrenci veya mezun olmak"],
        field_of_study=FieldOfStudy(fields=fields, related_accepted=True, required=True),
    )


def _folded(items: list[str]) -> list[str]:
    return [fold(item) for item in items]


# --- AC-52: istem ------------------------------------------------------------------------


def test_the_prompt_takes_requirements_only_from_requirement_text() -> None:
    from app.services.job_posting.prompts import JOB_POSTING_SYSTEM_PROMPT, PROMPT_VERSION

    assert PROMPT_VERSION == "job_posting_extraction_v7"
    prompt = " ".join(JOB_POSTING_SYSTEM_PROMPT.split())
    assert "never from the company description, the duties or the benefits" in prompt
    assert "Fields, sectors or services the company works in are never a field of study" in prompt


# --- AC-53: bölüm türleri ----------------------------------------------------------------


def test_company_benefits_and_candidate_criteria_headings_are_sections() -> None:
    from app.services.job_posting.sections import split_sections

    text = (
        "Hakkımızda\nÖrnek A.Ş. SAP danışmanlığı yapar.\n\n"
        "Aranan Nitelikler\n- Python bilen\n\n"
        "Yan Haklar\n- Yemek kartı\n\n"
        "Aday Kriterleri\nBölüm: İstatistik\n\n"
        "About us\nWe build mobile apps.\n\n"
        "Biz Kimiz\nOn yıldır lojistik yazılımı geliştiriyoruz.\n\n"
        "What we offer\n- Health insurance\n"
    )
    sections = split_sections(text)

    assert "SAP" in sections.company
    assert "mobile apps" in sections.company and "lojistik" in sections.company
    assert "Yemek kartı" in sections.benefits and "Health insurance" in sections.benefits
    assert "Python bilen" in sections.requirements and "İstatistik" in sections.requirements
    for text_part in ("SAP", "Yemek", "mobile apps", "Health"):
        assert text_part not in sections.requirements
        assert text_part not in sections.other


# --- AC-54: koşul cümlesi ----------------------------------------------------------------

CONDITIONS = [
    "Bilgisayar veya yazılım mühendisliği bölümlerinden mezun adaylar arıyoruz.",
    "Bachelor's degree in Computer Science or a related field",
    "İngilizce okuduğunu anlayabilen",
    "Üniversitelerin 3. veya 4. sınıfında öğrenci olmak",
    "Python is a must.",
    "En az 2 yıl mobil uygulama deneyimi olan adaylar tercih sebebidir.",
    "Takım çalışmasına yatkın olmak gerekir.",
]
NOT_CONDITIONS = [
    "Örnek Danışmanlık A.Ş., psikoloji, mimarlık ve yazılım alanlarında kurumlara hizmet veren "
    "bir danışmanlık şirketidir.",
    "Örnek Bulut A.Ş. builds cloud software for clients in healthcare, finance and architecture.",
    "Örnek Lojistik A.Ş. 10 yıldır depo ve dağıtım alanında hizmet veriyor.",
    "Çalışma saatleri esnektir, yemek kartı sağlanır.",
    "Our teams work in English and German.",
]


@pytest.mark.parametrize("sentence", CONDITIONS)
def test_a_condition_sentence_is_recognised(sentence: str) -> None:
    from app.services.job_posting.sections import is_condition_sentence

    assert is_condition_sentence(sentence)


@pytest.mark.parametrize("sentence", NOT_CONDITIONS)
def test_company_and_benefit_sentences_are_not_conditions(sentence: str) -> None:
    from app.services.job_posting.sections import is_condition_sentence

    assert not is_condition_sentence(sentence)


# --- AC-55: bağlam denetimi --------------------------------------------------------------


def test_fields_named_only_in_the_company_text_are_dropped() -> None:
    from app.services.job_posting.sections import drop_out_of_context

    kept, dropped = drop_out_of_context(_et1_posting(ET1_FIELDS), ET1_TEXT)

    assert kept.field_of_study is None
    assert kept.mandatory_skills == ["MS Office"]
    assert kept.other_requirements == ["Öğrenci veya mezun olmak"]
    assert _folded(dropped) == _folded(ET1_FIELDS)


def test_a_real_field_stays_and_keeps_its_flags() -> None:
    from app.services.job_posting.sections import drop_out_of_context

    text = ET1_TEXT + "- Bilgisayar Mühendisliği bölümlerinden mezun olmak\n"
    kept, dropped = drop_out_of_context(
        _et1_posting(["Psikoloji", "Bilgisayar Mühendisliği"]), text
    )

    assert kept.field_of_study is not None
    assert kept.field_of_study.fields == ["Bilgisayar Mühendisliği"]
    assert kept.field_of_study.related_accepted and kept.field_of_study.required
    assert _folded(dropped) == _folded(["Psikoloji"])


def test_a_field_in_a_condition_sentence_counts_without_any_heading() -> None:
    from app.services.job_posting.sections import drop_out_of_context

    text = (
        "Örnek Yazılım A.Ş., perakende ve bankacılık sektörlerine uygulama geliştirir. "
        "Bilgisayar veya yazılım mühendisliği bölümlerinden mezun adaylar arıyoruz.\n"
    )
    posting = JobPosting(
        field_of_study=FieldOfStudy(
            fields=["Bilgisayar Mühendisliği", "Bankacılık"], related_accepted=False, required=True
        )
    )
    kept, _ = drop_out_of_context(posting, text)

    assert kept.field_of_study is not None
    assert kept.field_of_study.fields == ["Bilgisayar Mühendisliği"]


def test_languages_from_the_company_text_or_benefits_are_dropped() -> None:
    from app.services.job_posting.sections import drop_out_of_context

    text = (
        "About us\nOur teams work in English and German.\n\n"
        "Requirements\n- English at B2 level\n- Python\n\n"
        "Yan Haklar\n- Fransızca kursu desteği\n"
    )
    posting = JobPosting(
        mandatory_skills=["Python"],
        language_requirements=[
            LanguageRequirement(name="English", level="B2", required=True),
            LanguageRequirement(name="German", level=None, required=True),
            LanguageRequirement(name="Fransızca", level=None, required=False),
        ],
    )
    kept, dropped = drop_out_of_context(posting, text)

    assert [language.name for language in kept.language_requirements] == ["English"]
    assert set(_folded(dropped)) == set(_folded(["German", "Fransızca"]))


def test_years_named_only_in_the_company_text_are_dropped() -> None:
    from app.services.job_posting.sections import drop_out_of_context

    text = (
        "Örnek Lojistik A.Ş. 10 yıldır depo ve dağıtım alanında hizmet veriyor.\n\n"
        "Aranan Nitelikler\n- Excel bilen\n"
    )
    company_years = JobPosting(mandatory_skills=["Excel"], minimum_years_of_experience=10)
    kept, _ = drop_out_of_context(company_years, text)
    assert kept.minimum_years_of_experience is None

    stated = text + "- En az 2 yıl deneyimli olmak\n"
    required_years = JobPosting(mandatory_skills=["Excel"], minimum_years_of_experience=2)
    kept, _ = drop_out_of_context(required_years, stated)
    assert kept.minimum_years_of_experience == 2


def test_a_skill_named_only_under_the_company_heading_is_dropped() -> None:
    from app.services.job_posting.sections import drop_out_of_context

    text = (
        "Hakkımızda\nÖrnek Yazılım A.Ş. olarak SAP danışmanlığı yapıyoruz.\n\n"
        "Aranan Nitelikler\n- Python bilen\n\n"
        "Sunduklarımız\n- Salesforce eğitimi\n"
    )
    posting = JobPosting(mandatory_skills=["SAP", "Python"], preferred_skills=["Salesforce"])
    kept, dropped = drop_out_of_context(posting, text)

    assert kept.mandatory_skills == ["Python"]
    assert kept.preferred_skills == []
    assert set(_folded(dropped)) == set(_folded(["SAP", "Salesforce"]))


def test_other_requirements_from_the_company_text_are_dropped() -> None:
    from app.services.job_posting.sections import drop_out_of_context

    text = (
        "Hakkımızda\nÖrnek Mimarlık A.Ş. ISO 9001 sertifikası ile çalışır.\n\n"
        "Aranan Nitelikler\n- AutoCAD bilen\n- Mimarlık bölümü mezunu olmak\n"
    )
    posting = JobPosting(
        mandatory_skills=["AutoCAD"],
        other_requirements=["ISO 9001 sertifikası", "Mimarlık bölümü mezunu olmak"],
    )
    kept, dropped = drop_out_of_context(posting, text)

    assert kept.other_requirements == ["Mimarlık bölümü mezunu olmak"]
    assert _folded(dropped) == _folded(["ISO 9001 sertifikası"])


# --- AC-57: parser bağlantısı, modele görünmeyen alan, log --------------------------------


def _et1_answer() -> dict[str, Any]:
    answer = posting_answer(
        title="İnsan Kaynakları Stajyeri",
        mandatory=["MS Office"],
        other=["Öğrenci veya mezun olmak"],
    )
    answer["job_posting"]["field_of_study"] = {
        "fields": ET1_FIELDS,
        "related_accepted": True,
        "required": True,
    }
    return answer


async def test_the_parser_drops_out_of_context_items_and_logs_only_the_count(
    caplog: pytest.LogCaptureFixture,
) -> None:
    from app.services.job_posting import LLMJobPostingParser

    caplog.set_level(logging.INFO)
    parser = LLMJobPostingParser(
        FakeLLMProvider(_et1_answer()), max_retries=0, min_chars=20, max_chars=15_000
    )
    posting = await parser.parse(ET1_TEXT)

    assert posting.field_of_study is None
    assert set(_folded(list(posting.not_counted))) == set(_folded(ET1_FIELDS))
    assert "not_counted=3" in caplog.text
    logged = caplog.text.casefold()
    for name in ("psikoloji", "mimarlık", "yazılım", "öğrenci"):
        assert name not in logged


def test_not_counted_is_empty_by_default_and_hidden_from_the_model() -> None:
    from app.schemas.job_posting_extraction import JobPostingExtraction

    assert JobPosting().not_counted == []
    assert "not_counted" not in json.dumps(JobPostingExtraction.model_json_schema())
