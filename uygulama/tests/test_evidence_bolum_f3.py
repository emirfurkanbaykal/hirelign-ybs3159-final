"""F3 (kırmızı iskelet): ET-3 (E77), kanıt bankasında bölüm eşleştirmesi (F3-AC-68, F3-AC-70).

Kurgusal aday Can Yalın'ın bölümü "Yönetim Bilişim Sistemleri". Elle testte bölüm CV metninde
yazılı olduğu hâlde bankaya girmedi (rows.py, ``_verified_education``) ve ilan "yazılım veya ilgili
bölüm" isterken satır "Kanıt yok" çıktı. Bölüm CV'de nasıl yazılmış olursa olsun (büyük harf ayrı
satır, satır sonu tiresi, Türkçe harfsiz) bulunmalı. Metinde hiç yoksa bugünkü gibi bankaya
girmez (F1-AC-27, ``tests/test_evidence_hidden_fields.py``); adaya nasıl gösterileceği K-F3-4.
Model yok, ağ yok.
"""

from collections.abc import Sequence
from typing import Any

import pytest

from app.core.text import ascii_fold, fold
from app.schemas.cv import CV
from app.schemas.job_posting import FieldOfStudy, JobPosting
from app.schemas.skill import Skill

pytestmark = pytest.mark.anyio

FIELD = "Yönetim Bilişim Sistemleri"


def _cv(field: str = FIELD) -> CV:
    return CV.model_validate(
        {
            "education": [
                {"institution": "Örnek Üniversitesi", "degree": "Lisans", "field_of_study": field}
            ]
        }
    )


def _read(raw_text: str, field: str = FIELD) -> Any:
    from app.services.evidence.rows import derive_rows

    return derive_rows(_cv(field), raw_text)


def _field_kept(draft: Any) -> bool:
    education = [row for row in draft.rows if row.section == "education"]
    return (
        len(draft.cv.education) == 1
        and draft.cv.education[0].field_of_study == FIELD
        and any(fold(FIELD) in fold(row.label) for row in education)
    )


# --- AC-68: CV'de yazılı bölüm bulunur ---------------------------------------------------

FOUND_TODAY = {  # koruma: bugün de bulunmalı
    "satir-kirilmasi": "Eğitim\nÖrnek Üniversitesi\nLisans, Yönetim Bilişim\nSistemleri\n",
    "turkce-harfsiz": "Eğitim\nÖrnek Üniversitesi\nLisans, Yonetim Bilisim Sistemleri\n",
    "kucuk-harf": "Eğitim\nÖrnek Üniversitesi\nLisans, yönetim bilişim sistemleri\n",
    "cumle-icinde-buyuk": "Eğitim\nÖrnek Üniversitesi, YÖNETİM BİLİŞİM SİSTEMLERİ, Lisans\n",
    "fazla-bosluk": "Eğitim\nÖrnek Üniversitesi\nLisans,  Yönetim   Bilişim  Sistemleri\n",
    "kisaltmali": "Eğitim\nÖrnek Üniversitesi\nLisans, Yönetim Bilişim Sistemleri (YBS)\n",
}
NOT_FOUND_TODAY = {  # KIRMIZI: elle testteki sessiz düşürmenin olası biçimleri
    # Büyük harfli kısa satır bugün bölüm başlığı sanılıp metinden çıkarılıyor.
    "buyuk-harf-ayri-satir": "EĞİTİM\nÖrnek Üniversitesi\nLisans\nYÖNETİM BİLİŞİM SİSTEMLERİ\n",
    # PDF'ten gelen satır sonu tiresi: "Sis-" + "temleri".
    "satir-sonu-tiresi": "Eğitim\nÖrnek Üniversitesi\nLisans, Yönetim Bilişim Sis-\ntemleri\n",
}


@pytest.mark.parametrize("raw_text", list(FOUND_TODAY.values()), ids=list(FOUND_TODAY))
def test_a_field_written_in_the_cv_is_kept(raw_text: str) -> None:
    assert _field_kept(_read(raw_text))


@pytest.mark.parametrize("raw_text", list(NOT_FOUND_TODAY.values()), ids=list(NOT_FOUND_TODAY))
def test_a_field_written_in_capitals_or_hyphenated_is_kept(raw_text: str) -> None:
    draft = _read(raw_text)

    assert _field_kept(draft)
    assert draft.dropped_unverified == 0


def test_capital_lines_still_do_not_become_evidence_of_a_skill() -> None:
    """Düzeltme büyük harfli satırı bölüm araması için okur; beceri kanıtı gevşemez (E30)."""
    from app.services.evidence.rows import derive_rows

    cv = CV.model_validate(
        {
            "education": [{"institution": "Örnek Üniversitesi", "field_of_study": FIELD}],
            "skills": {"technical_skills": ["Power BI"]},
        }
    )
    raw_text = "EĞİTİM\nÖrnek Üniversitesi\nYÖNETİM BİLİŞİM SİSTEMLERİ\nPOWER BI\n"
    draft = derive_rows(cv, raw_text)

    assert not [row for row in draft.rows if row.section == "skill"]


def test_a_field_the_cv_never_writes_still_stays_out() -> None:
    """F1-AC-27 korunur: metinde olmayan bölüm bankaya girmez (gösterimi K-F3-4)."""
    draft = _read("Eğitim\nÖrnek Üniversitesi\nLisans\n", field="Management Information Systems")

    assert draft.cv.education[0].field_of_study is None
    assert draft.dropped_unverified >= 1


# --- AC-70: YBS ile "yazılım veya ilgili bir bölüm" (sahte yargıçla sınanabilen kısım) ----


class OracleJudge:
    """Gerçek yargıç modelinin yerine kayıtlı karar: yalnız YBS'yi yazılıma ilişkili sayar."""

    async def judge(
        self, requirements: Sequence[Skill], candidates: Sequence[Skill]
    ) -> list[Skill | None]:
        related = [c for c in candidates if "bilisim" in ascii_fold(c.original)]
        return [related[0] if related else None for _ in requirements]


def _related_field_job() -> JobPosting:
    return JobPosting(
        field_of_study=FieldOfStudy(
            fields=["Yazılım", "Bilgisayar Mühendisliği"], related_accepted=True, required=True
        )
    )


async def _field_status(cv: CV) -> str:
    from app.services.scoring import ScoringService
    from tests.test_mine_build import AS_OF, prepare
    from tests.test_scoring_service import toy_matcher

    service = ScoringService(toy_matcher(), judge=OracleJudge())
    prepared = await prepare(_related_field_job(), cv)
    scored = await service.score_with_matches(*prepared, as_of=AS_OF)
    [field] = scored.mandatory
    return str(field.status)


async def test_a_related_field_in_the_bank_is_met_by_the_judge() -> None:
    """Koruma: bölüm bankadaysa ilişkili bölüm kuralı onu karşılar."""
    assert await _field_status(_cv()) == "matched"


async def test_the_field_read_from_a_capital_line_meets_the_related_field() -> None:
    """KIRMIZI: elle testin zinciri. Büyük harfli satırdaki bölüm bankaya girer, koşulu karşılar."""
    draft = _read(NOT_FOUND_TODAY["buyuk-harf-ayri-satir"])

    assert await _field_status(draft.cv) == "matched"
