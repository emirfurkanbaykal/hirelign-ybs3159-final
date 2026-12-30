"""Tests for the shared helpers that read a CV's own words."""

import pytest

from app.services.skills import SkillDictionary
from app.services.skills.evidence import (
    AMBIGUOUS_TOOLS,
    count_mentions,
    cv_text,
    strings_of,
    surface_forms,
)
from tests.optimization_samples import sample_cv, sample_payload

DICTIONARY = SkillDictionary.bundled()


def test_strings_of_walks_nested_data() -> None:
    assert sorted(strings_of({"a": "x", "b": ["y", {"c": "z"}], "d": 5, "e": None})) == [
        "x",
        "y",
        "z",
    ]


def test_the_cv_text_has_everything_but_the_contact_details() -> None:
    text = cv_text(sample_cv())

    assert "Built REST APIs in Python" in text and "Globex Ltd" in text and "Teamwork" in text
    for value in sample_payload()["contact"].values():
        if isinstance(value, str) and value and not value.startswith("http"):
            assert value not in text


def test_surface_forms_lists_a_skill_under_each_of_its_names_once() -> None:
    forms = surface_forms("K8s", DICTIONARY)

    assert forms[0] == "K8s" and "kubernetes" in forms
    assert len({form.casefold() for form in forms}) == len(forms)
    assert surface_forms("Some Proprietary Tool", DICTIONARY) == ("Some Proprietary Tool",)


@pytest.mark.parametrize(
    ("text", "forms", "expected"),
    [
        ("Python, python and PYTHON", ["Python"], 3),
        ("Used JavaScript daily", ["Java"], 0),
        ("Used Java and JavaScript", ["Java"], 1),
        ("Wrote C++ and C# code", ["c++"], 1),
        ("Kubernetes'te çalıştım, k8s ve Kubernetes", ["Kubernetes", "k8s"], 3),
        ("React.js apps", ["React", "React.js"], 1),
        ("no mention here", ["Python"], 0),
        ("Python", [], 0),
        ("Plan C", ["c"], 0),
    ],
)
def test_mentions_are_counted_by_whole_names_under_any_form(
    text: str, forms: list[str], expected: int
) -> None:
    assert count_mentions(text, forms) == expected


def test_two_forms_never_count_the_same_words_twice() -> None:
    assert count_mentions("Node.js", ["node.js", "node", "nodejs"]) >= 1
    assert count_mentions("React.js and React", ["React", "React.js"]) == 2


@pytest.mark.parametrize(
    ("text", "forms", "expected"),
    [
        ("Wrote Go services and more Go code", ["Go"], 2),
        ("Decided to go live, go ahead", ["Go"], 0),
        ("Dashboards in Excel, EXCEL again", ["Excel"], 2),
        ("To excel at work", ["Excel"], 0),
        ("We rest and Rest APIs", ["Rest"], 1),
    ],
)
def test_everyday_words_that_are_tools_count_only_when_written_like_a_name(
    text: str, forms: list[str], expected: int
) -> None:
    assert count_mentions(text, forms) == expected


def test_the_everyday_word_list_holds_dictionary_technologies() -> None:
    for word in AMBIGUOUS_TOOLS:
        entry = DICTIONARY.lookup(word)
        assert entry is not None and entry.scope == "technology", word
