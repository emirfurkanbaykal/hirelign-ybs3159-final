"""Text from a posting is shown as text: no image, link, color or formula can come out of it."""

import re

import pytest

from frontend import markdown

HOSTILE = [
    "![tracker](https://evil.example/pixel.png)",
    "[click me](javascript:alert(1))",
    "<script>alert(1)</script>",
    "<img src=x onerror=alert(1)>",
    ":red[shouting] and :smile:",
    "$$\\frac{a}{b}$$ and $x$",
    "https://evil.example/login and www.evil.example",
    "# a heading\n> a quote\n- a list\n1. numbered",
    "**bold** _italic_ ~~gone~~ `code`",
    "| a | b |\n|---|---|",
    "a & b &amp; c",
    "@mention and 100% sure",
]
# characters markdown can act on: after the escaping, every one of them must be behind a backslash
ACTIVE = set("\\`*_{}[]()#+-.!|<>~$:&^@=%\"'/")


@pytest.mark.parametrize("text", HOSTILE)
def test_no_character_with_a_markdown_meaning_is_left_bare(text: str) -> None:
    out = markdown.escape(text)
    bare = re.sub(r"\\.", "", out)  # drop every backslash and the character it protects
    assert not set(bare) & ACTIVE, (text, out)
    assert "\n" not in out


def test_plain_words_and_turkish_letters_are_untouched() -> None:
    assert (
        markdown.escape("Veri Analizi ve Şirket İçi Eğitim") == "Veri Analizi ve Şirket İçi Eğitim"
    )


def test_each_special_character_is_escaped_once() -> None:
    assert markdown.escape("C++ (3.11)") == r"C\+\+ \(3\.11\)"
    assert markdown.escape("a\\b") == "a\\\\b"


def test_whitespace_is_flattened_and_trimmed() -> None:
    assert markdown.escape("  one\n\n two\t three  ") == "one two three"


def test_a_long_item_is_cut_with_an_ellipsis() -> None:
    out = markdown.escape("w" * 500)
    assert out == "w" * 199 + "…"
    assert markdown.escape("w" * 500, limit=10) == "w" * 9 + "…"
    assert markdown.escape("w" * 10, limit=10) == "w" * 10  # exactly at the limit: not cut


def test_a_list_has_one_bullet_per_item_with_each_escaped() -> None:
    assert markdown.bullets(["Python", "C++"]) == "- Python\n- C\\+\\+"
    assert markdown.bullets([]) == ""
