"""Tests for the JSON Pointer helpers."""

import pytest

from app.services.cv.paths import (
    MAX_POINTER_CHARS,
    MAX_POINTER_DEPTH,
    PathSyntaxError,
    format_pointer,
    parse_index,
    parse_pointer,
)


@pytest.mark.parametrize(
    ("pointer", "segments"),
    [
        ("/summary", ["summary"]),
        ("/contact/email", ["contact", "email"]),
        ("/work_experience/0/bullet_points/12", ["work_experience", "0", "bullet_points", "12"]),
        ("/skills/technical_skills/-", ["skills", "technical_skills", "-"]),
        ("/a~1b/~0c", ["a/b", "~c"]),
        ("/~01", ["~1"]),  # RFC 6901: "~01" is "~1", not "/"
        ("/ü/İ", ["ü", "İ"]),
    ],
)
def test_valid_pointers_are_split_into_segments(pointer: str, segments: list[str]) -> None:
    assert parse_pointer(pointer) == segments


@pytest.mark.parametrize(
    "pointer",
    [
        "",
        "summary",
        "contact/email",
        "./summary",
        "/",
        "//",
        "/a//b",
        "/a/",
        "/~",
        "/a~",
        "/~2",
        "/a~x",
        "/" + "a" * MAX_POINTER_CHARS,
        "/" + "/".join(["a"] * (MAX_POINTER_DEPTH + 1)),
    ],
)
def test_invalid_pointers_are_rejected(pointer: str) -> None:
    with pytest.raises(PathSyntaxError):
        parse_pointer(pointer)


def test_pointer_at_the_depth_limit_is_accepted() -> None:
    assert len(parse_pointer("/" + "/".join(["a"] * MAX_POINTER_DEPTH))) == MAX_POINTER_DEPTH


def test_syntax_error_messages_do_not_echo_the_text() -> None:
    with pytest.raises(PathSyntaxError) as error:
        parse_pointer("SECRET-TEXT-NOT-A-POINTER")

    assert "SECRET" not in str(error.value)


@pytest.mark.parametrize(
    "segments",
    [
        ["summary"],
        ["work_experience", 0, "bullet_points", 3],
        ["a/b", "~c", "d~1"],
        ["ü", "İ"],
    ],
)
def test_format_is_the_inverse_of_parse(segments: list[str | int]) -> None:
    assert parse_pointer(format_pointer(segments)) == [str(part) for part in segments]


def test_format_escapes_special_characters() -> None:
    assert format_pointer(["a/b", "~c"]) == "/a~1b/~0c"


@pytest.mark.parametrize(("segment", "index"), [("0", 0), ("7", 7), ("12", 12), ("1000", 1000)])
def test_plain_non_negative_integers_are_indexes(segment: str, index: int) -> None:
    assert parse_index(segment) == index


@pytest.mark.parametrize(
    "segment", ["-", "-1", "01", "00", "1.5", "a", "", " 1", "1 ", "٣", "+1", "1e2"]
)
def test_everything_else_is_not_an_index(segment: str) -> None:
    assert parse_index(segment) is None
