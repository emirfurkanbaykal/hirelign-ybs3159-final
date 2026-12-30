"""F4 dalga 1 Gemini bulguları (B1, B2, B5): yan cümle sınırları ve kanıt (E30, E102).

Kurgusal veri (Can Yalın, "Örnek … A.Ş."). Model yok, ağ yok.
"""

import pytest

from tests.test_evidence_k1 import labels, skills_of


def _raw(sentence: str) -> str:
    return f"DENEYİM\nStajyer - Örnek Yazılım A.Ş.\n• {sentence}"


@pytest.mark.parametrize(
    "sentence",
    [
        "Servisi Docker ile kurdum; Rust kullanacağım.",  # B1: noktalı virgül ayraç
        "Servisi Docker ile kurdum; Rust ile geliştireceğiz.",
        "Servisi Docker ile kurdum, Rust kullanılacak.",  # B2: edilgen gelecek
        "Servisi Docker ile kurdum ve Rust kullanacak.",  # B2: 3. tekil
        "Servisi Docker ile kurdum; eğer ekip izin verirse, Rust da kullanırız.",  # B2
        "Servisi Docker ile kurdum, ekip büyürse, Rust ile servis yazarız.",  # B2
        "Python, SQL ile kurdum ve Rust kullanacağım.",  # B5 (Rust kanıtsız)
    ],
)
def test_future_or_conditional_clause_gives_no_evidence_but_done_clause_does(
    sentence: str,
) -> None:
    found = labels(skills_of("Docker", "Rust"), _raw(sentence))

    assert "Rust" not in found
    if "Docker" in sentence:
        assert "Docker" in found


def test_b5_a_list_in_front_of_the_done_verb_keeps_its_items() -> None:
    sentence = "Python, SQL ile kurdum ve Rust kullanacağım."
    found = labels(skills_of("Python", "SQL", "Rust"), _raw(sentence))

    assert {"Python", "SQL"} <= set(found)
    assert "Rust" not in found
