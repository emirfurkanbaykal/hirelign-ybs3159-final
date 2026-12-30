"""F1 (kırmızı iskelet): the rows of the evidence bank, derived from a CV by plain functions.

``derive_rows(cv, raw_text)`` (module ``app.services.evidence.rows``) gives an object with
``rows`` (``EvidenceRow``: ``id``, ``section``, ``label``, ``evidence``, ``parent``),
``dropped_unverified`` and ``dropped_personal``. Nothing here asks a model.
"""

from typing import Any

from app.schemas.cv import CV
from tests.evidence_helpers import (
    CAN_EMAIL,
    CAN_LINKEDIN,
    CAN_PHONE,
    CAN_PROJECT_URL,
    CAN_SUMMARY,
    CAN_TEXT,
    REFERENCE_EMAIL,
    REFERENCE_NAME,
    can_cv,
)


def everything(rows: list[Any]) -> str:
    return "\n".join(f"{row.label}\n{row.evidence}" for row in rows)


def test_rows_exclude_contact_summary_references_and_urls() -> None:
    from app.services.evidence.rows import derive_rows

    derived = derive_rows(can_cv(), CAN_TEXT)

    text = everything(derived.rows)
    assert derived.rows  # the CV has skills and bullets: there is something to approve
    assert {"skill", "work", "work_bullet"} <= {row.section for row in derived.rows}
    for left_out in (
        CAN_EMAIL, CAN_PHONE, CAN_LINKEDIN, "linkedin.com/in", CAN_PROJECT_URL, "github.com/",
        CAN_SUMMARY, "Can Yalın", "İstanbul, Türkiye", REFERENCE_NAME, REFERENCE_EMAIL,
    ):  # fmt: skip
        assert left_out not in text, left_out


PERSONAL_LINES = [
    f"Raporları {CAN_EMAIL} adresine gönderdi.",
    "Ekip iletişimi için +90 (555) 000 00 03 numarasını kullandı.",
    "Kimlik numarası 12345678901 olarak kayıtlıydı.",
    "Doğum tarihi: 01.02.1999 olarak belirtildi.",
    "Profil linkedin.com/in/can-yalin-ornek adresinde paylaşıldı.",
]
CLEAN_LINE = "Python ile raporlama otomasyonu yaptı."


def cv_with_bullets(bullets: list[str], skills: list[str]) -> tuple[CV, str]:
    cv = CV.model_validate(
        {
            "work_experience": [
                {
                    "company": "Örnek Veri A.Ş.",
                    "job_title": "Veri Analisti",
                    "start_date": "2023-06",
                    "end_date": "2023-09",
                    "bullet_points": bullets,
                }
            ],
            "skills": {"technical_skills": skills},
        }
    )
    text = "Veri Analisti - Örnek Veri A.Ş.\n" + "\n".join(f"• {b}" for b in bullets)
    return cv, text + "\nYETENEKLER\n" + ", ".join(skills) + "\n"


def test_personal_rows_are_dropped_and_counted() -> None:
    from app.services.evidence.rows import derive_rows

    cv, text = cv_with_bullets([*PERSONAL_LINES, CLEAN_LINE], ["Python"])

    derived = derive_rows(cv, text)

    assert derived.dropped_personal == 5  # e-mail, phone, 11-digit number, birth date, linkedin
    assert derived.dropped_unverified == 0
    kept = everything(derived.rows)
    for line in PERSONAL_LINES:
        assert line not in kept
    for fragment in (CAN_EMAIL, "000 00 03", "12345678901", "01.02.1999", "linkedin.com/in"):
        assert fragment not in kept
    assert CLEAN_LINE in kept  # the clean bullet stays


def test_row_not_in_source_text_is_dropped() -> None:
    from app.services.evidence.rows import derive_rows

    cv, _ = cv_with_bullets([CLEAN_LINE], ["Python", "Power BI"])  # the model made "Power BI" up
    _, text = cv_with_bullets([CLEAN_LINE], ["Python"])  # the CV text itself never names it
    assert "Power BI" not in text

    derived = derive_rows(cv, text)

    assert derived.dropped_unverified >= 1
    labels = {row.label for row in derived.rows}
    assert "Power BI" not in labels and "Python" in labels
    assert "Power BI" not in everything(derived.rows)


def test_rows_are_deterministic_and_ids_are_12_hex() -> None:
    import re

    from app.services.evidence.rows import derive_rows

    first = derive_rows(can_cv(), CAN_TEXT)
    second = derive_rows(can_cv(), CAN_TEXT)

    assert [r.id for r in first.rows] == [r.id for r in second.rows]
    assert first.rows == second.rows
    assert len({r.id for r in first.rows}) == len(first.rows)
    assert all(re.fullmatch(r"[0-9a-f]{12}", r.id) for r in first.rows)


PHONES = [
    "Müşteriyi 0532 123 45 67 numarasından aradı.",
    "Ekibe +90 (532) 123-45-67 hattından ulaştı.",
    "Destek hattı 5321234567 olarak verildi.",
    "Ofis telefonu 0212 555 00 00 idi.",
]
AMOUNTS = [
    "1.250.000 TL bütçeli proje yönetti.",
    "2019–2023 yılları arasında rapor hazırladı.",
    "%12,5 artış sağladı.",
    "ISO 27001 sürecine katıldı.",
]


def test_turkish_phone_formats_dropped_amounts_kept() -> None:
    from app.services.evidence.rows import derive_rows

    cv, text = cv_with_bullets([*PHONES, *AMOUNTS], ["Python"])

    derived = derive_rows(cv, text)

    assert derived.dropped_personal == 4
    assert derived.dropped_unverified == 0
    kept = {row.evidence for row in derived.rows}
    for line in AMOUNTS:
        assert line in kept, line
    for line in PHONES:
        assert line not in kept, line


NEGATION_TEXT = """\
ÖZET
R ile istatistik çalışmaları yapan analist.

DENEYİM
Veri Analisti - Örnek Veri A.Ş.
Python bilmiyorum.
Power BI öğrenmeyi hedefliyorum.
Tableau kullanmadım.
SQL ile Docker sorgu yazdım
Excel ve Pandas ile rapor hazırladım.
"""


def test_negated_intent_and_summary_only_skills_are_dropped() -> None:
    from app.services.evidence.rows import derive_rows

    cv = CV.model_validate(
        {
            "work_experience": [{"company": "Örnek Veri A.Ş.", "job_title": "Veri Analisti"}],
            "skills": {
                "technical_skills": [
                    "Python", "Power BI", "Tableau", "R", "SQL", "Docker", "Excel", "Pandas",
                ]  # fmt: skip
            },
        }
    )

    derived = derive_rows(cv, NEGATION_TEXT)

    skills = {row.label for row in derived.rows if row.section == "skill"}
    assert skills == {"SQL", "Docker", "Excel", "Pandas"}
    assert derived.dropped_unverified == 4  # Python, Power BI, Tableau, R
