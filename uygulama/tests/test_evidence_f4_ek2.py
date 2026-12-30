"""F4 dalga 2 Gemini bulguları (1, 3): koşullu cümle ve bitmiş olumlu fiil (E30, E102).

Kurgusal veri. Model yok, ağ yok.
"""

import pytest

from tests.test_evidence_k1 import labels, skills_of


def _raw(sentence: str) -> str:
    return f"DENEYİM\nStajyer - Örnek Yazılım A.Ş.\n• {sentence}"


def test_f1_condition_then_future_clause_gives_no_rust_but_docker() -> None:
    sentence = "Eğer fırsat olursa Rust kullanacağım ama servisi Docker ile kurdum."
    found = labels(skills_of("Docker", "Rust"), _raw(sentence))

    assert "Rust" not in found
    assert "Docker" in found


@pytest.mark.parametrize(
    "sentence, skill",
    [
        ("Borsa verilerini Python ile işledim.", "Python"),
        ("Python ile çalıştım.", "Python"),
        ("Servisi Docker ile deploy ettim.", "Docker"),
    ],
)
def test_f3_finished_positive_verb_gives_evidence(sentence: str, skill: str) -> None:
    assert skill in labels(skills_of(skill), _raw(sentence))


def test_f3_does_not_loosen_negation_or_intent() -> None:
    found = labels(
        skills_of("Python", "Rust"),
        _raw("Python ile çalışmadım. Rust ile çalışmak istiyorum."),
    )

    assert found == []
