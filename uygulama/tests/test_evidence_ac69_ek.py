"""F3-AC-69 ek (Gemini, F3-duzeltme): kurum CV metninde yokken bulunamayan bölüm de söylenir.

Eğitim satırı kurumu doğrulanamadığı için bütünüyle elenince bölüm sessizce düşmemeli:
bölüm de metinde yoksa ``unfound_fields``'te satırsız (``education_row_id`` None) döner.
Model sahte, ağ yok. Kurgusal aday Can Yalın.
"""

from app.schemas.cv import CV
from app.services.evidence.rows import derive_rows

MISSING = "Yönetim Bilişim Sistemleri"
RAW = "Python, SQL\n2019 - 2023 Lisans\n"


def _cv(field: str) -> CV:
    return CV.model_validate(
        {
            "education": [
                {"institution": "Örnek Üniversitesi", "degree": "Lisans", "field_of_study": field}
            ]
        }
    )


def test_unstated_institution_still_reports_unfound_field() -> None:
    draft = derive_rows(_cv(MISSING), RAW)

    assert draft.cv.education == []
    assert [(u.name, u.education_row_id) for u in draft.unfound_fields] == [(MISSING, None)]


def test_unstated_institution_with_stated_field_has_no_note() -> None:
    draft = derive_rows(_cv("Python"), RAW)

    assert draft.unfound_fields == []
