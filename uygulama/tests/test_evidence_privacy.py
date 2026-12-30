"""F1-T2 review fixes: sentence splitting, negation forms, symbol boundaries, personal filter."""

import pytest

from app.schemas.cv import CV
from app.services.evidence.privacy import is_personal


def skill_rows(skills: list[str], raw_text: str) -> tuple[set[str], int]:
    from app.services.evidence.rows import derive_rows

    cv = CV.model_validate({"skills": {"technical_skills": skills}})
    derived = derive_rows(cv, raw_text)
    return {r.label for r in derived.rows if r.section == "skill"}, derived.dropped_unverified


def test_sentence_split_across_lines_is_negated() -> None:
    labels, dropped = skill_rows(["Python"], "DENEYİM\n• Python\nbilmiyorum.\n")
    assert labels == set() and dropped == 1


@pytest.mark.parametrize(
    ("skill", "sentence", "kept"),
    [
        ("Python", "Python uzmanı değilim.", False),
        ("Python", "Python konusunda uzman değildir.", False),
        ("Makine öğrenmesi", "Makine öğrenmesi projesi yaptım.", True),
        ("Multimedia", "Multimedia içerik ürettim.", True),
        ("Python", "Python öğrenmeyi sürdürüyorum.", False),
        ("Python", "Python öğreniyorum.", False),
        ("Python", "Python kullanmadım.", False),
        ("Python", "Python kullanmıyorum.", False),
        ("Python", "Python ile rapor hazırladım.", True),
    ],
)
def test_negation_forms_and_false_positives(skill: str, sentence: str, kept: bool) -> None:
    labels, _ = skill_rows([skill], f"DENEYİM\n{sentence}\n")
    assert (skill in labels) is kept


@pytest.mark.parametrize(
    ("skill", "sentence", "kept"),
    [
        ("C", "C++ ile modül yazdım.", False),
        ("C", "C# ile modül yazdım.", False),
        ("C", "C ile modül yazdım.", True),
        ("R", "R&D ekibinde çalıştım.", False),
        ("Node", "Node.js ile servis yazdım.", False),
        ("NET", "Sistemi .NET ile yazdım.", False),
        ("C++", "C++ ile modül yazdım.", True),
        # E44: kalıpsız çıplak anma kanıt değil; noktalama sınırı aşağıdaki olumlu kalıpta.
        ("Python", "Rapor için Python.", False),
        ("Python", "Satış raporunu (Python) ile hazırladım.", True),
    ],
)
def test_symbols_are_not_word_boundaries(skill: str, sentence: str, kept: bool) -> None:
    labels, _ = skill_rows([skill], f"DENEYİM\n{sentence}\n")
    assert (skill in labels) is kept


@pytest.mark.parametrize(
    "text",
    [
        "15.05.1998 doğumlu",
        "0850 222 00 00 numarasını aradı",
        "+44 7911 123456 numarası",
        "TC 123 456 789 01 kayıtlı",
        "Kod gitlab.com/can-ornek/proje adresinde",
        "Kod bitbucket.org/can-ornek adresinde",
        "Profil https://www.linkedin.com/in/can adresinde",
    ],
)
def test_more_personal_forms_are_dropped(text: str) -> None:
    assert is_personal(text), text


@pytest.mark.parametrize(
    "text",
    [
        "1.250.000 TL bütçeli proje yönetti.",
        "2019–2023 yılları arasında rapor hazırladı.",
        "%12,5 artış sağladı.",
        "ISO 27001 sürecine katıldı.",
        "12.500.000.000 TL ciro",
        "netflix.com/ornek verisini inceledi",
    ],
)
def test_clean_lines_are_not_personal(text: str) -> None:
    assert not is_personal(text), text


def test_summary_and_references_are_not_evidence_for_headings() -> None:
    from app.services.evidence.rows import derive_rows

    cv = CV.model_validate({"education": [{"institution": "Örnek Üniversitesi"}]})
    derived = derive_rows(cv, "ÖZET\nÖrnek Üniversitesi mezunu analist.\nEĞİTİM\n")
    assert not [r for r in derived.rows if r.section == "education"]
    assert derived.dropped_unverified >= 1


def test_uppercase_line_does_not_close_summary() -> None:
    labels, dropped = skill_rows(
        ["Excel"], "ÖZET\nSQL / EXCEL\nExcel konusunda deneyimli analist.\nDENEYİM\n"
    )
    assert labels == set() and dropped == 1


def test_categories_technologies_and_dates_pass_personal_filter() -> None:
    from app.services.evidence.rows import derive_rows

    mail = "can.yalin@ornek.com"
    cv = CV.model_validate(
        {
            "skills": {
                "technical_skills": ["Python"],
                "categories": [{"name": mail, "skills": ["Python"]}],
            },
            "projects": [{"name": "Panel", "technologies": [mail, "Python"], "start_date": mail}],
        }
    )
    text = f"PROJELER\nPanel\nPython ile yazdım {mail}\nPython\n"
    derived = derive_rows(cv, text)
    assert derived.dropped_personal >= 1
    assert not [r for r in derived.rows if mail in r.label or mail in r.evidence]
    from app.services.evidence.bank import bank_rows

    assert not [r for r in bank_rows(cv) if mail in r.label or mail in r.evidence]


def test_free_text_and_dates_in_the_bank_are_clean() -> None:
    from app.services.evidence.rows import derive_rows

    mail = "can.yalin@ornek.com"
    cv = CV.model_validate(
        {
            "certifications": [{"name": "Python", "date": mail}],
            "work_experience": [
                {
                    "company": "Örnek Veri A.Ş.",
                    "job_title": "Veri Analisti",
                    "start_date": "2023-06",
                    "end_date": mail,
                }
            ],
            "education": [
                {"institution": "Örnek Üniversitesi", "start_date": "ilk gün 0532 123 45 67"}
            ],
        }
    )
    text = (
        "SERTİFİKALAR\nPython\nDENEYİM\nVeri Analisti - Örnek Veri A.Ş. (2023-06 - 2023-09)\n"
        "EĞİTİM\nÖrnek Üniversitesi\n"
    )
    from app.services.evidence.bank import bank_rows

    for rows in (derive_rows(cv, text).rows, bank_rows(cv)):
        shown = " ".join(f"{row.label} {row.evidence}" for row in rows)
        assert mail not in shown and "0532" not in shown
        assert "Python" in shown and "2023-06" in shown


def test_evidence_never_a_negated_or_intent_sentence() -> None:
    from app.services.evidence.rows import derive_rows

    cv = CV.model_validate(
        {
            "work_experience": [
                {
                    "company": "Örnek Veri A.Ş.",
                    "job_title": "Veri Analisti",
                    "bullet_points": ["Python öğrenmeyi hedefliyorum."],
                }
            ],
            "skills": {"technical_skills": ["Python"]},
        }
    )
    text = (
        "DENEYİM\nVeri Analisti - Örnek Veri A.Ş.\n• Python öğrenmeyi hedefliyorum.\n"
        "YETENEKLER\nPython\n"
    )
    rows = derive_rows(cv, text).rows
    skill = next(r for r in rows if r.section == "skill")
    assert skill.evidence == "Python"


@pytest.mark.parametrize(
    ("skill", "sentence", "kept"),
    [
        ("C", "Objective-C ile uygulama yazdım.", False),
        ("C", "C-level yöneticilerle çalıştım.", False),
        ("SQL", "SQL-Python ile rapor yazdım.", False),
        ("Python", "SQL-Python ile rapor yazdım.", False),
        ("Python", "SQL - Python ile rapor yazdım.", True),
        ("Python", "Machine learning modelini Python ile kurdum.", True),
        ("Python", "Python ile yoklama sistemi geliştirdim.", True),
        ("Python", "Python ile yoktur kalıbını yazdım, Python kullanmıyorum.", False),
        ("Python", "I am currently learning Python.", False),
    ],
)
def test_hyphen_compounds_and_false_positives(skill: str, sentence: str, kept: bool) -> None:
    labels, _ = skill_rows([skill], f"DENEYİM\n{sentence}\n")
    assert (skill in labels) is kept


def test_double_zero_international_phone_and_year_ranges() -> None:
    assert is_personal("Arayın 0044 7911 123456")
    assert not is_personal("2019-2023 yılları arasında 15 kişilik ekip")
    assert not is_personal("2019-2023 15 kişilik ekip")
