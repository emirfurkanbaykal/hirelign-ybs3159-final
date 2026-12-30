"""Tests for the synonym dictionary: loading rules, lookups and the bundled data."""

import json
from typing import Any

import pytest

from app.services.skills.dictionary import (
    DICTIONARY_PATH,
    DictionaryEntry,
    SkillDictionary,
    SkillDictionaryError,
)
from app.services.skills.matching import skill_key

BUNDLED = SkillDictionary.bundled()


def file_with(*skills: dict[str, Any], version: int = 1) -> str:
    return json.dumps({"version": version, "skills": list(skills)}, ensure_ascii=False)


def entry(canonical: str, *aliases: str, scope: str = "technology") -> dict[str, Any]:
    return {"canonical": canonical, "aliases": list(aliases), "scope": scope}


# === loading rules ======================================================================


def test_a_valid_dictionary_is_loaded() -> None:
    dictionary = SkillDictionary.from_json(file_with(entry("kubernetes", "k8s"), entry("docker")))

    assert len(dictionary) == 2
    assert dictionary.lookup("K8s") == dictionary.lookup("kubernetes")


def test_a_name_that_belongs_to_two_skills_is_rejected() -> None:
    text = file_with(entry("java", "js"), entry("javascript", "js"))

    with pytest.raises(SkillDictionaryError, match="'js' is ambiguous.*'java'.*'javascript'"):
        SkillDictionary.from_json(text)


def test_names_are_compared_by_key_so_spelling_cannot_hide_a_clash() -> None:
    text = file_with(entry("java", "java script"), entry("javascript"))

    with pytest.raises(SkillDictionaryError, match="ambiguous"):
        SkillDictionary.from_json(text)


def test_an_alias_equal_to_another_skills_canonical_form_is_rejected() -> None:
    with pytest.raises(SkillDictionaryError, match="ambiguous"):
        SkillDictionary.from_json(file_with(entry("python", "pandas"), entry("pandas")))


def test_the_same_canonical_form_twice_is_rejected() -> None:
    with pytest.raises(SkillDictionaryError, match="ambiguous"):
        SkillDictionary.from_json(file_with(entry("docker"), entry("docker", "container")))


def test_an_alias_repeated_inside_one_skill_is_fine() -> None:
    dictionary = SkillDictionary.from_json(file_with(entry("kubernetes", "k8s", "K8S", "k-8-s")))

    assert dictionary.lookup("k8s") is not None


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        (entry("Kubernetes"), "lowercase"),
        (entry("kubernetes "), "lowercase"),
        (entry("kubernetes", " k8s"), "trimmed"),
        (entry("kubernetes", ""), "non-blank"),
        (entry("kubernetes", "   "), "non-blank"),
        (entry(""), "at least 1"),
        ({"canonical": "x", "aliases": [], "scope": "everything"}, "scope"),
        ({"canonical": "x", "aliases": []}, "scope"),
        ({"canonical": "x", "scope": "general", "extra": 1}, "extra"),
    ],
)
def test_invalid_entries_are_rejected_with_the_place_of_the_problem(
    payload: dict[str, Any], message: str
) -> None:
    with pytest.raises(SkillDictionaryError, match=message):
        SkillDictionary.from_json(file_with(payload))


def test_a_name_that_could_never_be_looked_up_is_rejected() -> None:
    with pytest.raises(SkillDictionaryError, match="has no key"):
        SkillDictionary.from_json(file_with(entry("kubernetes", "日本語")))


@pytest.mark.parametrize(
    "text", ["", "not json", "[]", '{"version": 2, "skills": []}', '{"skills": []}']
)
def test_a_malformed_file_is_rejected(text: str) -> None:
    with pytest.raises(SkillDictionaryError, match="invalid dictionary"):
        SkillDictionary.from_json(text)


def test_an_empty_dictionary_is_valid_and_knows_nothing() -> None:
    dictionary = SkillDictionary.from_json(file_with())

    assert len(dictionary) == 0 and dictionary.lookup("python") is None


# === lookups ============================================================================

SMALL = SkillDictionary.from_json(
    file_with(
        entry("kubernetes", "k8s"),
        entry("excel", "microsoft excel"),
        entry("artificial intelligence", "yapay zeka", scope="general"),
    )
)


@pytest.mark.parametrize(
    "name",
    ["kubernetes", "Kubernetes", "KUBERNETES", "k8s", "K8S", " K8s ", "k-8-s", "Kube rnetes"],
)
def test_lookup_finds_the_canonical_form_and_the_aliases_in_any_spelling(name: str) -> None:
    found = SMALL.lookup(name)

    assert found is not None and found.canonical == "kubernetes"


@pytest.mark.parametrize(
    "name", ["Yapay Zeka", "YAPAY ZEKÂ", "yapay zekâ", "Yapay-Zeka", "yapayzeka"]
)
def test_lookup_ignores_turkish_letters_and_accents(name: str) -> None:
    found = SMALL.lookup(name)

    assert found is not None and found.canonical == "artificial intelligence"


@pytest.mark.parametrize(
    "name", ["Excel'de", "Excel’de", "MS Excel'i".replace("MS ", "Microsoft ")]
)
def test_lookup_ignores_a_turkish_apostrophe_ending_only_when_the_name_is_unknown(
    name: str,
) -> None:
    found = SMALL.lookup(name)

    assert found is not None and found.canonical == "excel"


@pytest.mark.parametrize("name", ["", "   ", "unknown tool", "kubernetes cluster", "k8", "日本語"])
def test_unknown_names_are_not_found(name: str) -> None:
    assert SMALL.lookup(name) is None


def test_general_entries_are_the_ones_a_model_may_match_to() -> None:
    assert [item.canonical for item in SMALL.general_entries()] == ["artificial intelligence"]


# === the bundled dictionary ===============================================================


def test_the_bundled_dictionary_is_loaded_once_and_valid() -> None:
    assert SkillDictionary.bundled() is BUNDLED
    assert SkillDictionary.from_file(DICTIONARY_PATH).entries == BUNDLED.entries


def test_the_bundled_dictionary_covers_the_most_common_tech_and_business_terms() -> None:
    assert 100 <= len(BUNDLED) <= 300
    assert sum(len(item.aliases) for item in BUNDLED.entries) >= 250


def test_every_canonical_form_is_lowercase_trimmed_and_unique() -> None:
    canonicals = [item.canonical for item in BUNDLED.entries]

    assert len(set(canonicals)) == len(canonicals)
    assert all(name == name.strip() == name.casefold() for name in canonicals)


def test_every_name_of_every_entry_finds_its_own_entry_and_no_other() -> None:
    for item in BUNDLED.entries:
        for name in (item.canonical, *item.aliases):
            assert BUNDLED.lookup(name) is item, f"{name!r} should resolve to {item.canonical!r}"


def test_the_file_has_no_name_without_a_key_and_no_duplicate_keys_inside_the_text() -> None:
    raw = json.loads(DICTIONARY_PATH.read_text(encoding="utf-8"))

    assert raw["version"] == 1
    for item in raw["skills"]:
        assert skill_key(item["canonical"])
        assert set(item) == {"canonical", "aliases", "scope"}


def test_both_scopes_are_used_and_technologies_are_kept_apart_from_general_skills() -> None:
    scopes = {item.canonical: item.scope for item in BUNDLED.entries}

    for technology in (
        "python",
        "java",
        "javascript",
        "kubernetes",
        "pandas",
        "react",
        "excel",
        "power bi",
        "sap",
        "postgresql",
        "aws",
        "docker",
        "git",
        "google ads",
    ):
        assert scopes[technology] == "technology", technology
    for general in (
        "machine learning",
        "teamwork",
        "english",
        "agile",
        "data analysis",
        "project management",
        "inventory management",
        "ci/cd",
        "erp",
        "seo",
    ):
        assert scopes[general] == "general", general
    assert {item.scope for item in BUNDLED.entries} == {"technology", "general"}


def test_the_dictionary_entries_are_immutable() -> None:
    first = BUNDLED.entries[0]

    with pytest.raises(Exception):  # noqa: B017 - pydantic's frozen model error
        first.canonical = "other"  # type: ignore[misc]
    assert isinstance(first, DictionaryEntry)


# --- similar but different skills are never one entry -------------------------------------

DISTINCT = [
    ("java", "javascript"),
    ("c", "c++"),
    ("c++", "c#"),
    ("c", "c#"),
    ("javascript", "typescript"),
    ("sql", "mysql"),
    ("sql", "postgresql"),
    ("sql", "t-sql"),
    ("sql", "pl/sql"),
    ("sql", "sql server"),
    ("react", "react native"),
    ("react", "angular"),
    ("react", "vue.js"),
    ("next.js", "react"),
    ("node.js", "express.js"),
    ("spring", "spring boot"),
    ("git", "github"),
    ("git", "gitlab"),
    ("docker", "kubernetes"),
    ("kubernetes", "terraform"),
    ("apache kafka", "rabbitmq"),
    ("pyspark", "apache spark"),
    ("excel", "vba"),
    ("power bi", "tableau"),
    ("aws", "azure"),
    ("azure", "gcp"),
    ("machine learning", "deep learning"),
    ("machine learning", "artificial intelligence"),
    ("data analysis", "data science"),
    ("data science", "data engineering"),
    ("statistics", "statistical analysis"),
    ("ux design", "ui design"),
    ("ui design", "ui/ux design"),
    ("scrum", "kanban"),
    ("agile", "scrum"),
    ("linux", "unix"),
    ("erp", "sap"),
    ("logistics", "logistics planning"),
    ("supply chain management", "logistics"),
    ("seo", "sem"),
    ("cybersecurity", "information security"),
    ("customer service", "customer support"),
    ("teamwork", "collaboration"),
    ("responsibility", "ownership"),
    ("devops", "ci/cd"),
    ("rest api", "graphql"),
    (".net", "asp.net"),
    ("python", "r"),
    ("go", "rust"),
]


@pytest.mark.parametrize(("left", "right"), DISTINCT)
def test_similar_but_different_skills_are_separate_entries(left: str, right: str) -> None:
    first, second = BUNDLED.lookup(left), BUNDLED.lookup(right)

    assert first is not None and second is not None, (left, right)
    assert first.canonical == left and second.canonical == right
    assert first is not second


@pytest.mark.parametrize(
    ("library", "language"),
    [
        ("pandas", "python"),
        ("numpy", "python"),
        ("django", "python"),
        ("flask", "python"),
        ("fastapi", "python"),
        ("scikit-learn", "python"),
        ("tensorflow", "python"),
        ("pytorch", "python"),
        ("pyspark", "python"),
        ("react", "javascript"),
        ("vue.js", "javascript"),
        ("node.js", "javascript"),
        ("angular", "typescript"),
        ("spring boot", "java"),
        ("junit", "java"),
        ("asp.net", "c#"),
        ("rails", "ruby"),
        ("ruby on rails", "ruby"),
    ],
)
def test_a_library_or_framework_is_never_reduced_to_its_language(
    library: str, language: str
) -> None:
    found = BUNDLED.lookup(library)

    assert found is not None and found.canonical != language
    assert BUNDLED.lookup(language) is not found
