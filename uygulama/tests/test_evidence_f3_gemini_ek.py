"""F3-T4 / ET-3 Gemini review findings, each checked with a concrete input (fictional data)."""

import pytest

from app.schemas.cv import CV
from app.services.evidence.privacy import is_personal
from app.services.evidence.rows import derive_rows
from tests.test_evidence_k1 import HEAD, labels, skills_of, work_cv

# --- 1: question mark / "eğer" / "olursa" must not drop honest evidence --------------------------

KEPT_BULLETS = [
    "Neden yavaşladı? Python ile analiz ettim.",
    "Eğer gecikme 200 ms'yi aşarsa Python ile otomatik uyarı üreten servisi kurdum.",
    "Müşteri talepleriyle ilgilendim ve Python ile otomasyon kurdum.",
    "Müşteriye teslim edeceğiz dediğimiz servisi Python ile kurdum.",
    "Planlanan göçü Python ile yaptım.",
]


@pytest.mark.parametrize("bullet", KEPT_BULLETS)
def test_honest_bullet_with_weak_marker_is_kept_as_work_bullet(bullet: str) -> None:
    rows = derive_rows(work_cv([bullet]), HEAD + f"• {bullet}\n").rows
    assert [r.evidence for r in rows if r.section == "work_bullet"] == [bullet]


@pytest.mark.parametrize("bullet", KEPT_BULLETS)
def test_honest_bullet_with_weak_marker_gives_the_skill(bullet: str) -> None:
    assert labels(skills_of("Python"), HEAD + f"• {bullet}\n") == ["Python"]


@pytest.mark.parametrize(
    "sentence",
    [
        "Eğer işe girersem Rust ile yazarım.",
        "Rust ile yazılmış bir servis kullandın mı?",
        "Gelecekte Rust kullanacağım.",
        "Rust ile ilgilenmekteyim.",
        "Rust ile ilgileniyorum.",
    ],
)
def test_wishes_and_questions_stay_out(sentence: str) -> None:
    assert labels(skills_of("Rust"), HEAD + f"• {sentence}\n") == []


# --- 3: a qualifier takes only its own item --------------------------------------------------


@pytest.mark.parametrize(
    "line",
    ["Python, SQL, Rust (planlanan)", "Python | SQL | Rust | Deneyimsiz"],
)
def test_qualified_item_does_not_take_the_list_with_it(line: str) -> None:
    found = labels(skills_of("Python", "SQL", "Rust"), f"BECERİLER\n{line}\n")
    assert set(found) == {"Python", "SQL"}


# --- 4: year ranges and spoken numbers --------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "2019–2023 dört beş kişilik ekipte Python ile çalıştım.",
        "2021 2022 iki üç fazda göç yönettim.",
    ],
)
def test_year_range_with_spoken_numbers_is_not_personal(text: str) -> None:
    assert not is_personal(text)


@pytest.mark.parametrize("text", ["Tel: beş üç iki 1 2 3 4 5 6 7", "5 3 2 1 2 3 4 5 6 7"])
def test_spread_phone_still_personal(text: str) -> None:
    assert is_personal(text)


# --- ET-3 5: a heading is not text of the CV --------------------------------------------------


def _edu(field: str, raw: str) -> list[str | None]:
    education = {"institution": "Örnek Üniversitesi", "field_of_study": field}
    cv = CV.model_validate({"education": [education]})
    return [e.field_of_study for e in derive_rows(cv, raw).cv.education]


def test_heading_word_is_no_education_field() -> None:
    raw = "Örnek Üniversitesi\nBİLGİSAYAR BECERİLERİ\nPython, SQL\n"
    assert _edu("Bilgisayar", raw) == [None]


def test_field_written_in_capitals_is_still_found() -> None:
    raw = "EĞİTİM\nÖrnek Üniversitesi\nBİLGİSAYAR MÜHENDİSLİĞİ\n"
    assert _edu("Bilgisayar Mühendisliği", raw) == ["Bilgisayar Mühendisliği"]


# --- ET-3 6: capital hyphen break, split summary ----------------------------------------------


def test_capital_hyphen_break_is_joined() -> None:
    raw = "EĞİTİM\nÖrnek Üniversitesi\nYÖNETİM BİLİŞİM SİS-\nTEMLERİ\n"
    assert _edu("Yönetim Bilişim Sistemleri", raw) == ["Yönetim Bilişim Sistemleri"]


def test_summary_split_in_short_lines_is_no_evidence() -> None:
    summary = "Bilgisayar sever, takım çalışmasına yatkın biriyim."
    education = {"institution": "Örnek Üniversitesi", "field_of_study": "Bilgisayar"}
    cv = CV.model_validate({"summary": summary, "education": [education]})
    raw = "Örnek Üniversitesi\n\n" + "Bilgisayar\nsever, takım çalışmasına yatkın biriyim.\n"
    assert [e.field_of_study for e in derive_rows(cv, raw).cv.education] == [None]
