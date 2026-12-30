"""F4 dalga 2 Gemini bulgusu 2: ekli numaralı başlık tanınır, numaralı madde başlık sayılmaz."""

import pytest

from app.services.job_posting.sections import split_sections


@pytest.mark.parametrize(
    "heading",
    [
        "2. Aranan Nitelikler (Zorunlu)",
        "2) Aranan Nitelikler (Zorunlu)",
        "2. Aranan Nitelikler - Zorunlu",
        "2. Gereksinimler (Zorunlu Olanlar)",
    ],
)
def test_numbered_heading_with_a_trailing_note_is_a_heading(heading: str) -> None:
    text = f"1. Sorumluluklar\n- Docker izlemek\n{heading}\n- SQL bilgisi\n"
    sections = split_sections(text)

    assert "SQL" in sections.requirements
    assert "SQL" not in sections.duties
    assert "Docker" in sections.duties


def test_numbered_item_with_words_after_the_phrase_is_still_no_heading() -> None:
    sections = split_sections("Aranan Nitelikler\n1. Sorumluluklarını bilmek\n2. SQL bilgisi\n")

    assert "SQL" in sections.requirements
    assert "Sorumluluklarını bilmek" in sections.requirements
    assert not sections.duties.strip()
