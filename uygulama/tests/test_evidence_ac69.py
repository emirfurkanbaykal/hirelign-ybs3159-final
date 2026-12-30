"""F3-AC-69 (K-F3-4 = A): CV metninde birebir bulunamayan bölüm bankaya girmez, adaya söylenir.

Bölüm bankada ve eğitim satırında yok (F1-AC-27 aynen); okunan ad taslak yanıtında ayrı bir
alanda (``unfound_fields``) döner, hangi eğitim satırına ait olduğu ``education_row_id`` ile
belli. Ad loglanmaz, sunucuda saklanmaz. Model sahte, ağ yok. Kurgusal aday Can Yalın.
"""

from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from app.schemas.cv import CV
from app.schemas.cv_extraction import CVExtraction
from tests.cv_samples import extraction_answer
from tests.evidence_helpers import VAULT_KEY, can_payload
from tests.match_helpers import make_match_app, model_answers

MISSING = "Yönetim Bilişim Sistemleri"
RAW_MISSING = "Örnek Üniversitesi, Lisans (2019 - 2023)\nPython, SQL\n"
RAW_FOUND = "Örnek Üniversitesi, Lisans, Yönetim Bilişim Sistemleri (2019 - 2023)\nPython, SQL\n"


def _cv(field: str | None = MISSING, institution: str | None = "Örnek Üniversitesi") -> CV:
    return CV.model_validate(
        {
            "education": [
                {"institution": institution, "degree": "Lisans", "field_of_study": field}
            ]
        }
    )


def test_missing_field_not_in_bank_but_returned_with_its_row() -> None:
    from app.services.evidence.rows import derive_rows

    draft = derive_rows(_cv(), RAW_MISSING)

    assert draft.cv.education[0].field_of_study is None
    assert all(MISSING not in row.label + row.evidence for row in draft.rows)
    assert len(draft.unfound_fields) == 1
    unfound = draft.unfound_fields[0]
    assert unfound.name == MISSING
    education = [row for row in draft.rows if row.section == "education"]
    assert [row.id for row in education] == [unfound.education_row_id]


def test_found_field_has_no_note() -> None:
    from app.services.evidence.rows import derive_rows

    draft = derive_rows(_cv(), RAW_FOUND)

    assert draft.cv.education[0].field_of_study == MISSING
    assert draft.unfound_fields == []


def test_no_field_read_has_no_note() -> None:
    from app.services.evidence.rows import derive_rows

    assert derive_rows(_cv(field=None), RAW_MISSING).unfound_fields == []


def test_without_education_row_the_note_has_no_row() -> None:
    from app.services.evidence.rows import derive_rows

    cv = _cv(institution=None).model_copy(deep=True)
    cv.education[0].degree = None
    draft = derive_rows(cv, RAW_MISSING)

    assert [row for row in draft.rows if row.section == "education"] == []
    assert [(item.name, item.education_row_id) for item in draft.unfound_fields] == [
        (MISSING, None)
    ]


def _app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    answers = model_answers()
    answers[CVExtraction] = [extraction_answer(can_payload())]
    return make_match_app(
        tmp_path, monkeypatch, answers, consent=True, vault_key=SecretStr(VAULT_KEY)
    )
