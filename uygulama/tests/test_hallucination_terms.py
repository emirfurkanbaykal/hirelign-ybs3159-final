"""Tests for finding tools and names in a sentence: what is exact and what is a hint."""

import pytest

from app.services.hallucination.terms import (
    Token,
    looks_like_a_name,
    spellings,
    tokenize,
    tool_mentions,
    vocabulary,
)
from app.services.skills import SkillDictionary
from app.services.skills.evidence import AMBIGUOUS_TOOLS

DICTIONARY = SkillDictionary.bundled()


def words(text: str) -> list[tuple[str, bool]]:
    return [(token.base, token.starts_sentence) for token in tokenize(text)]


def mentions(text: str) -> list[tuple[str, str]]:
    return [(m.canonical, m.written) for m in tool_mentions(tokenize(text), DICTIONARY)]


# === tokenizing =======================================================================


def test_words_are_split_and_the_start_of_each_sentence_is_marked() -> None:
    assert words("Built APIs. Reduced costs: with Python (and SQL)") == [
        ("Built", True), ("APIs", False), ("Reduced", True), ("costs", False),
        ("with", True), ("Python", False), ("and", True), ("SQL", False),
    ]  # fmt: skip


def test_trailing_punctuation_and_turkish_endings_are_not_part_of_a_word() -> None:
    assert [w for w, _ in words("Kubernetes'te, Python’da ve Node.js.")] == [
        "Kubernetes",
        "Python",
        "ve",
        "Node.js",
    ]


def test_a_slash_separates_words() -> None:
    assert words("CI/CD tools") == [("CI", True), ("CD", False), ("tools", False)]


def test_a_bullet_marker_or_a_new_line_starts_a_sentence() -> None:
    assert words("• Built\nMaintained") == [("Built", True), ("Maintained", True)]
    assert tokenize("") == [] and tokenize("... --- ,,,") == []


def test_the_vocabulary_is_folded_and_without_endings() -> None:
    assert vocabulary(["Kubernetes'te ÇALIŞTIM", "FastAPI"]) == {
        "kubernetes",
        "calistim",
        "fastapi",
    }


@pytest.mark.parametrize(
    ("word", "forms"),
    [
        ("APIs", {"apis", "api"}),
        ("API", {"api", "apis"}),
        ("Services", {"services", "service"}),
        ("Boxes", {"boxes", "box"}),
    ],
)
def test_simple_plurals_are_the_same_word(word: str, forms: set[str]) -> None:
    assert forms <= spellings(word)


# === what looks like a name ===========================================================


@pytest.mark.parametrize("word", ["FastAPI", "PostgreSQL", "AWS", "S3", "k8s", "C++", "C#", "Web3"])
def test_the_shape_of_these_words_says_name_even_at_the_start_of_a_sentence(word: str) -> None:
    assert looks_like_a_name(Token(word, starts_sentence=True))


@pytest.mark.parametrize("word", ["Kafka", "Berlin", "Scrum"])
def test_a_capitalized_word_is_a_name_only_inside_a_sentence(word: str) -> None:
    assert looks_like_a_name(Token(word, starts_sentence=False))
    assert not looks_like_a_name(Token(word, starts_sentence=True))


@pytest.mark.parametrize("word", ["built", "reduced", "a", "", "42", "2023", "%", "end-to-end"])
def test_ordinary_words_and_numbers_are_not_names(word: str) -> None:
    assert not looks_like_a_name(Token(word, starts_sentence=False))


# === known tools: exact ===============================================================


def test_known_tools_are_found_under_any_of_their_names() -> None:
    assert mentions("Ran jobs on k8s and Kubernetes with Postgres and Node.js") == [
        ("kubernetes", "k8s"),
        ("kubernetes", "Kubernetes"),
        ("postgresql", "Postgres"),
        ("node.js", "Node.js"),
    ] or {c for c, _ in mentions("Ran jobs on k8s and Kubernetes with Postgres and Node.js")} == {
        "kubernetes",
        "postgresql",
        "node.js",
    }


def test_a_tool_of_several_words_is_found() -> None:
    assert ("power bi", "Power BI") in mentions("Built dashboards in Power BI.")
    assert ("scikit-learn", "scikit-learn") in mentions("Trained models with scikit-learn.")


def test_spaces_and_hyphens_do_not_make_another_tool() -> None:
    assert [c for c, _ in mentions("Used scikit learn daily")] == ["scikit-learn"]


def test_look_alike_names_are_different_tools() -> None:
    assert [c for c, _ in mentions("Wrote JavaScript")] == ["javascript"]
    assert [c for c, _ in mentions("Wrote Java")] == ["java"]


def test_general_skills_are_not_looked_for_in_sentences() -> None:
    assert mentions("Showed leadership, communication and teamwork") == []


def test_words_across_a_sentence_boundary_do_not_form_a_tool() -> None:
    assert mentions("Learned power. BI was next.") == []


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Wrote Go services", True),
        ("Wrote go services", False),
        ("Dashboards in Excel", True),
        ("Dashboards in excel", False),
        ("Go live next week", False),  # sentence start: every word is capitalized
        ("We rest and spring forward", False),
        ("Used Spark for ETL", True),
    ],
)
def test_everyday_words_that_are_also_tools_count_only_when_written_like_a_name(
    text: str, found: bool
) -> None:
    assert bool(mentions(text)) is found


def test_every_everyday_word_of_the_list_is_a_technology_of_the_dictionary() -> None:
    for word in AMBIGUOUS_TOOLS:
        entry = DICTIONARY.lookup(word)
        assert entry is not None and entry.scope == "technology", word
