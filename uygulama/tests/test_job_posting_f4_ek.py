"""F4 dalga 1 Gemini bulgusu B4: numaralı gereksinim maddesi başlık sayılmaz.

"1. Sorumluluklarını bilmek" bir maddedir; başlık sanılırsa sonraki maddeler görev bölümüne kayar.
Kurgusal veri ("Örnek … A.Ş.").
"""

from app.services.job_posting.sections import split_sections

TEXT = """\
Örnek Lojistik A.Ş. – Veri Analisti

Aranan Nitelikler
1. Sorumluluklarını bilmek
2. Python ve SQL bilgisi

Yapacakların
- Docker üzerinde çalışan servisleri izlemek
"""


def test_b4_numbered_requirement_item_is_not_a_heading() -> None:
    sections = split_sections(TEXT)

    assert "Python ve SQL" in sections.requirements
    assert "Sorumluluklarını bilmek" in sections.requirements
    assert "Python" not in sections.duties


def test_b4_numbered_real_heading_is_still_a_heading() -> None:
    sections = split_sections("1. Sorumluluklar\n- Docker izlemek\n2. Aranan Nitelikler\n- SQL\n")

    assert "Docker" in sections.duties
    assert "SQL" in sections.requirements
