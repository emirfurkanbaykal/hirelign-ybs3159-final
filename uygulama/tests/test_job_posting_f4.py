"""F4 (kırmızı iskelet, architect): ET-1 kalanları, okuyucu kuralları (spec/F4-SPEC.md §5.2, E101).

F4-AC-37 (numaralı başlık), F4-AC-38 (iki satıra bölünmüş koşul cümlesi), F4-AC-39 (yalnız
görevde geçen kişisel beceri koşul sayılmaz). Kurallar ``app.services.job_posting.sections``
içinde; model yok, ağ yok. Veriler kurgusal ("Örnek … A.Ş.").
"""

from app.core.text import fold
from app.schemas.job_posting import FieldOfStudy, JobPosting
from app.services.job_posting.sections import drop_out_of_context, split_duties, split_sections


def _folded(items: list[str]) -> list[str]:
    return [fold(item) for item in items]


# --- AC-37: numaralı başlık (KIRMIZI) ----------------------------------------------------

NUMBERED = """\
Örnek Lojistik A.Ş. – Veri Analisti

1. Görev ve Sorumluluklar
- Docker üzerinde çalışan servisleri izlemek

2. Aranan Nitelikler
- Python ve SQL bilgisi

3) Yan Haklar
- Yemek kartı

10) Hakkımızda
Örnek Lojistik A.Ş. sağlık sektörüne hizmet verir.
"""


def test_numbered_headings_are_headings() -> None:
    sections = split_sections(NUMBERED)

    assert "Docker" in sections.duties
    assert "Python ve SQL" in sections.requirements
    assert "Yemek kartı" in sections.benefits
    assert "sağlık sektörüne" in sections.company
    for part in ("Docker", "Python ve SQL", "Yemek kartı", "sağlık sektörüne"):
        assert part not in sections.other


def test_a_numbered_item_without_a_heading_phrase_is_not_a_heading() -> None:
    text = (
        "Aranan Nitelikler\n"
        "1. Python bilgisi\n"
        "2. SQL bilgisi\n"
        "3. sınıf öğrencisi olmak\n"
    )
    sections = split_sections(text)

    for line in ("1. Python bilgisi", "2. SQL bilgisi", "3. sınıf öğrencisi olmak"):
        assert line in sections.requirements
    assert not sections.has_duties
    assert sections.other.strip() == ""


# --- AC-38: iki satıra bölünmüş koşul cümlesi (KIRMIZI) ----------------------------------


def _fields_posting(fields: list[str]) -> JobPosting:
    return JobPosting(
        mandatory_skills=["Python"],
        field_of_study=FieldOfStudy(fields=fields, related_accepted=False, required=True),
    )


def test_a_condition_sentence_split_over_two_lines_keeps_its_fields() -> None:
    text = (
        "Örnek Yazılım A.Ş. Python geliştiricisi arıyor.\n"
        "Bilgisayar Mühendisliği ya da Yazılım Mühendisliği\n"
        "bölümlerinden mezun olmak.\n"
    )
    posting, dropped = drop_out_of_context(
        _fields_posting(["Bilgisayar Mühendisliği", "Yazılım Mühendisliği"]), text
    )

    assert posting.field_of_study is not None
    assert _folded(posting.field_of_study.fields) == _folded(
        ["Bilgisayar Mühendisliği", "Yazılım Mühendisliği"]
    )
    assert dropped == []


def test_a_company_sentence_split_over_two_lines_still_drops_its_fields() -> None:
    text = (
        "Örnek Danışmanlık A.Ş. kurumlara psikoloji ve mimarlık\n"
        "alanlarında hizmet verir.\n"
        "Python bilgisi aranır.\n"
    )
    posting, dropped = drop_out_of_context(_fields_posting(["Psikoloji", "Mimarlık"]), text)

    assert posting.field_of_study is None
    assert _folded(dropped) == _folded(["Psikoloji", "Mimarlık"])


def test_a_next_line_starting_with_a_capital_letter_is_not_joined() -> None:
    text = (
        "Bilgisayar Mühendisliği\n"
        "Takım çalışmasına yatkın olmak gerekir.\n"
        "Python bilgisi aranır.\n"
    )
    posting, dropped = drop_out_of_context(_fields_posting(["Bilgisayar Mühendisliği"]), text)

    assert posting.field_of_study is None
    assert _folded(dropped) == _folded(["Bilgisayar Mühendisliği"])


# --- AC-39: yalnız görevde geçen kişisel beceri (KIRMIZI) --------------------------------

DUTIES_AND_REQUIREMENTS = """\
Görevler
- İletişim becerisi ile iş birimlerinden talep toplamak
- Takım çalışması içinde Python ile raporlar hazırlamak

Aranan Nitelikler
- Python bilgisi
- Takım çalışması becerisi
"""


def test_a_soft_skill_named_only_in_the_duties_is_not_a_condition() -> None:
    posting = JobPosting(
        mandatory_skills=["Python"], soft_skills=["İletişim becerisi", "Takım çalışması"]
    )
    result, _moved, dropped = split_duties(posting, DUTIES_AND_REQUIREMENTS)

    assert _folded(result.soft_skills) == _folded(["Takım çalışması"])
    assert _folded(result.mandatory_skills) == _folded(["Python"])
    assert fold("İletişim becerisi") in _folded(dropped)
    assert fold("Takım çalışması") not in _folded(dropped)


def test_without_a_requirements_section_the_soft_skill_stays() -> None:
    text = (
        "Görevler\n"
        "- İletişim becerisi ile iş birimlerinden talep toplamak\n"
        "- Python ile raporlar hazırlamak\n"
    )
    posting = JobPosting(mandatory_skills=["Python"], soft_skills=["İletişim becerisi"])
    result, _moved, dropped = split_duties(posting, text)

    assert _folded(result.soft_skills) == _folded(["İletişim becerisi"])
    assert dropped == []
