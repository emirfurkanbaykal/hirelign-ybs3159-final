"""F4 (kırmızı iskelet, architect): gelecek kipli yan cümle kanıt değildir (spec/F4-SPEC.md §5.3).

F4-AC-41, E102. E68'deki T4 riski: zayıf işaret ("-acağım") cümlede bitmiş bir fiil ("kurdum")
olduğu için yok sayılıyor, "…Docker ile kurdum ve Rust kullanacağım." Rust'a kanıt veriyordu.
Kural yan cümle düzeyinde; E30 (şüphede at) gevşemez. Kurgusal veri (Can Yalın, "Örnek … A.Ş.").
"""

import pytest

from tests.test_evidence_k1 import labels, skills_of


def _raw(sentence: str) -> str:
    return f"DENEYİM\nStajyer - Örnek Yazılım A.Ş.\n• {sentence}"


@pytest.mark.parametrize(
    "sentence",
    [
        "Servisi Docker ile kurdum ve Rust kullanacağım.",
        "Rust kullanacağım ama servisi Docker ile kurdum.",
        "Servisi Docker ile kurdum, Rust ile geliştireceğiz.",
    ],
)
def test_f4_ac41_a_future_clause_gives_no_evidence_but_the_done_clause_does(sentence: str) -> None:
    found = labels(skills_of("Docker", "Rust"), _raw(sentence))

    assert "Rust" not in found
    assert "Docker" in found


def test_f4_ac41_two_done_clauses_keep_both_skills() -> None:
    sentence = "Servisi Docker ile kurdum ve Rust ile geliştirdim."
    found = labels(skills_of("Docker", "Rust"), _raw(sentence))

    assert {"Docker", "Rust"} <= set(found)
