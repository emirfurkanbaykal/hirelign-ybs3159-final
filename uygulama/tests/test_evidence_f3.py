"""F3 (kırmızı iskelet): K1 leftovers taken in F3 (F3-SPEC §6): YK-7, YK-9 and personal data.

One round only (V3-8): new variants after this are a known risk, the candidate approves every row
with its evidence sentence on screen (E1). Fictional data only (Can Yalın, "Örnek … A.Ş.").
"""

import pytest

from app.services.evidence.privacy import is_personal
from tests.test_evidence_k1 import labels, skills_of

# --- AC-23: YK-7, intent, wish, future, condition and question are not evidence -----------------


@pytest.mark.parametrize(
    ("sentence", "skill"),
    [
        ("Rust ile geliştirme yapmak isterdim.", "Rust"),
        ("Keşke Rust ile yazsaydım.", "Rust"),
        ("Gelecekte Rust kullanacağım.", "Rust"),
        ("I would like to work with Rust.", "Rust"),
        ("Rust ile ilgilenmekteyim.", "Rust"),
        ("Rust'ta ustalaşmak için kitap okuyorum.", "Rust"),
        ("Rust ile çalışmam gerekecek.", "Rust"),
        ("Rust ile yazılmış bir servis kullandın mı?", "Rust"),
        ("Docker ile geliştirdim mi? Hayır.", "Docker"),
    ],
)
def test_f3_ac23_yk7_wishes_plans_and_questions_are_not_evidence(sentence: str, skill: str) -> None:
    raw = f"DENEYİM\nStajyer - Örnek Yazılım A.Ş.\n• {sentence}"
    assert labels(skills_of(skill), raw) == []


# --- AC-24: YK-9, qualifiers in the skills list -------------------------------------------------


@pytest.mark.parametrize(
    "line",
    [
        "Öğrenmek istediğim beceriler: Rust",
        "Rust (planlanan)",
        "Rust - familiar only",
        "Rust | Deneyimsiz",
        "Rust | --",
        "İlerideki hedef: Rust",
    ],
)
def test_f3_ac24_yk9_a_qualified_list_item_is_not_evidence(line: str) -> None:
    raw = f"BECERİLER\nPython, SQL, Excel\n{line}\n"
    found = labels(skills_of("Python", "SQL", "Excel", "Rust"), raw)
    assert "Rust" not in found
    assert {"Python", "SQL", "Excel"} <= set(found)


# --- AC-25: personal data leftovers of K1 round 4 -----------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "Tel: beş üç iki 123 45 67",
        "0 beş 3 iki 123 45 67",
        "Personel No: 4589123",
        "Kimlik No: A12345678",
        "Öğrenci No: 20201234",
    ],
)
def test_f3_ac25_spoken_phones_and_free_id_numbers_are_personal(text: str) -> None:
    assert is_personal(text)


@pytest.mark.parametrize(
    "text",
    [
        "ISO 27001 denetimine hazırlık yaptım.",
        "Bütçe 1.250.000 TL.",
        "Maliyet %12,5 düştü.",
        "2019–2023 arası Örnek Veri A.Ş.",
    ],
)
def test_f3_ac25_numbers_that_are_work_stay(text: str) -> None:
    assert not is_personal(text)
