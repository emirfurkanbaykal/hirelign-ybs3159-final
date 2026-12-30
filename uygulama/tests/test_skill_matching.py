"""Tests for how skill names are compared: the key, apostrophe endings and the safety check."""

import pytest

from app.services.skills.matching import (
    ascii_fold,
    is_safe_match,
    skill_key,
    without_apostrophe_ending,
)


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("Java Script", "javascript"),
        ("JavaScript", "java-script"),
        ("JAVASCRIPT", "java_script"),
        ("Node.js", "NodeJS"),
        ("Node JS", "node.js"),
        ("CI/CD", "CI CD"),
        ("CI/CD", "cicd"),
        ("Power BI", "PowerBI"),
        ("Yapay Zekâ", "yapay zeka"),
        ("İş Zekâsı", "iş zekası"),
        ("İş Zekâsı", "IS ZEKASI"),
        ("ÖĞRENME", "ogrenme"),
        ("Müşteri İlişkileri", "musteri iliskileri"),
        ("S.Q.L.", "sql"),
        ("C ++", "c++"),
        ("C #", "c#"),
        ("Postgre SQL", "PostgreSQL"),
        ("E-posta", "eposta"),
        ("R&D", "r and d"),
        ("Machine_Learning", "machine learning"),
        ("  Machine   Learning  ", "machinelearning"),
        ("Python 3", "python3"),
    ],
)
def test_names_that_differ_only_in_spelling_share_a_key(left: str, right: str) -> None:
    assert skill_key(left) == skill_key(right)


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("C", "C++"),
        ("C++", "C#"),
        ("C", "C#"),
        ("Java", "JavaScript"),
        ("Java", "Java Script"),
        ("SQL", "T-SQL"),
        ("SQL", "MySQL"),
        ("Go", "Golang"),
        ("Python", "Python3"),
        ("Kubernetes", "K8s"),
        ("React", "React Native"),
        ("Data Analysis", "Data Science"),
        ("Yapay Zeka", "Artificial Intelligence"),
    ],
)
def test_different_names_keep_different_keys(left: str, right: str) -> None:
    assert skill_key(left) != skill_key(right)


def test_plus_and_hash_are_part_of_the_name() -> None:
    assert skill_key("C") == "c"
    assert skill_key("C++") == "c++"
    assert skill_key("C#") == "c#"
    assert skill_key("F#") == "f#"


@pytest.mark.parametrize("text", ["", "   ", "***", "日本語", "---/---"])
def test_a_name_without_latin_letters_or_digits_has_an_empty_key(text: str) -> None:
    assert skill_key(text) == ""


def test_ascii_fold_removes_turkish_marks_and_lowercases() -> None:
    assert ascii_fold("ÇalIşma Öğrenme Ğ Ü Â") == "calisma ogrenme g u a"
    assert ascii_fold("İSTANBUL") == "istanbul"


@pytest.mark.parametrize(
    ("text", "base"),
    [
        ("Excel'de", "Excel"),
        ("Python’da", "Python"),
        ("SQL'e", "SQL"),
        ("Kubernetes'in", "Kubernetes"),
        ("  Power BI'da ", "Power BI"),
    ],
)
def test_turkish_apostrophe_endings_are_found(text: str, base: str) -> None:
    assert without_apostrophe_ending(text) == base


@pytest.mark.parametrize(
    "text", ["Excel", "O'Reilly Media", "'de", "Excel'", "Excel'de kullanım", "Rock'nrollmachines"]
)
def test_text_without_such_an_ending_is_left_alone(text: str) -> None:
    assert without_apostrophe_ending(text) is None


@pytest.mark.parametrize(
    ("skill", "standard"),
    [
        ("yapay zeka teknolojileri", "artificial intelligence"),
        ("veri analizi", "data analysis"),
        ("iletişim becerileri", "communication"),
        ("çevik metodolojiler", "agile"),
        ("karar alma", "decision making"),
        ("pandas", "pandas"),
    ],
)
def test_translations_and_variants_are_safe_matches(skill: str, standard: str) -> None:
    assert is_safe_match(skill, standard)


@pytest.mark.parametrize(
    ("skill", "standard"),
    [
        ("java", "javascript"),
        ("javascript", "java"),
        ("c", "c++"),
        ("c++", "c"),
        ("c#", "c"),
        ("sql", "sql server"),
        ("data", "data science"),
        ("machine learning algorithms", "machine learning"),
        ("deep learning models", "deep learning"),
        ("machine learning", "machine learning engineering"),
        ("python pandas", "python"),
        ("pandas python", "python"),  # no shared start: only the word check sees it
        ("data", "big data"),  # a part is not the whole (the skill is a subset of the standard)
        ("technologies for big data", "big data"),  # more specific (the standard is a subset)
        ("analysis of data science", "data science"),
        ("", "agile"),
        ("agile", ""),
        ("", ""),
        ("日本語", "agile"),
        ("日本語", "日本語"),
    ],
)
def test_merges_of_similar_names_and_generalizations_are_never_accepted(
    skill: str, standard: str
) -> None:
    assert not is_safe_match(skill, standard)
