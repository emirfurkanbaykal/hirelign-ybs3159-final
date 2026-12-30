"""The schemas of authentication: what a user name and a password may be, and what never shows."""

import re

import pytest
from pydantic import SecretStr, ValidationError

from app.schemas.accounts import (
    BCRYPT_HASH,
    USERNAME_PATTERN,
    UserCreate,
    UserRead,
    UserUpdate,
)
from app.schemas.auth import (
    MIN_PASSWORD_CHARS,
    CurrentUser,
    PasswordChangeRequest,
    RegisterRequest,
    TokenResponse,
)

GOOD_PASSWORD = "a-good-password-xK9!"
REAL_HASH = "$2b$12$" + "a" * 53


def register(**changes: object) -> RegisterRequest:
    values: dict[str, object] = {"username": "ayse", "password": GOOD_PASSWORD}
    return RegisterRequest.model_validate(values | changes)


# === the user name ==================================================================


@pytest.mark.parametrize("username", ["ayse", "a.b-c_d", "abc", "user123", "123", "a" * 32, "x.y"])
def test_a_handle_is_accepted(username: str) -> None:
    assert register(username=username).username == username


@pytest.mark.parametrize(
    "username",
    [
        "ab", "a" * 33, "", " ", "a b", "ayse@example.com", "a@b", "@ayse", "-ayse", "_ayse",
        ".ayse", "Ayşe", "ünlü", "ayse!", "ayse/x", "ay\nse", "<script>", "日本語", "a" * 100,
    ],
)  # fmt: skip
def test_a_name_that_is_not_a_handle_is_refused(username: str) -> None:
    with pytest.raises(ValidationError):
        register(username=username)


def test_an_email_address_can_never_be_a_user_name() -> None:
    for address in ("someone@example.com", "x@y", "a.b@c.d.e", "name+tag@mail.org"):
        with pytest.raises(ValidationError):
            register(username=address)
    assert "@" not in USERNAME_PATTERN.replace("[a-z0-9._-]", "")


def test_a_user_name_is_made_lowercase_and_trimmed_so_it_is_one_name() -> None:
    assert register(username="  AyŞe".replace("Ş", "s")).username == "ayse"
    assert register(username="AYSE").username == register(username="ayse").username


# === a new password =================================================================


def test_a_password_needs_at_least_the_minimum_number_of_characters() -> None:
    assert MIN_PASSWORD_CHARS == 12
    register(password="x" * 12)
    with pytest.raises(ValidationError, match="at least 12"):
        register(password="x" * 11)


def test_a_password_may_have_at_most_72_bytes() -> None:
    register(password="x" * 72)
    with pytest.raises(ValidationError, match="72 bytes"):
        register(password="x" * 73)


def test_the_limit_counts_bytes_so_turkish_letters_count_for_two() -> None:
    register(password="ü" * 36)  # 72 bytes
    with pytest.raises(ValidationError, match="72 bytes"):
        register(password="ü" * 37)


def test_the_minimum_counts_characters_after_normalization() -> None:
    register(password="ü" * 12)  # 12 characters, 24 bytes
    register(password="u\u0308" * 12)  # typed as 24 code points, the same 12 letters


@pytest.mark.parametrize(
    "password", ["a\x00bcdefghijklm", "abc\ndefghijklm", "abc\tdefghijklm", "abcdefghijk\x7f"]
)
def test_a_password_with_a_control_character_is_refused(password: str) -> None:
    with pytest.raises(ValidationError, match="control"):
        register(password=password)


def test_a_password_of_only_spaces_is_refused() -> None:
    with pytest.raises(ValidationError):
        register(password=" " * 20)


def test_a_password_with_spaces_inside_is_fine() -> None:
    register(password="correct horse battery staple")
    register(password="  spaces around the edge  ")


def test_a_password_that_contains_the_user_name_is_refused() -> None:
    for password in ("ayse-is-my-name", "my-AYSE-password", "xxxxxAyseyyyyy"):
        with pytest.raises(ValidationError, match="user name"):
            register(username="ayse", password=password)


@pytest.mark.parametrize(
    "password",
    [
        "çok-güzel-bir-şifre",
        "İstanbul'da-yaşıyorum",
        "密码密码密码密码密码密码",
        "🔐🔑🔐🔑🔐🔑🔐🔑🔐🔑🔐🔑",
    ],
)
def test_any_script_may_be_used(password: str) -> None:
    register(password=password)


# === what never shows ===============================================================


def test_a_password_is_not_in_the_text_of_the_request() -> None:
    request = register(password="Visible-Marker-8841")

    for text in (
        repr(request),
        str(request),
        request.model_dump_json(),
        repr(request.model_dump()),
    ):
        assert "Visible-Marker-8841" not in text
    assert request.password.get_secret_value() == "Visible-Marker-8841"


@pytest.mark.parametrize("password", ["Marker-1", "Rejected-Marker-3317\x00"])
def test_a_rejected_password_is_not_in_the_text_of_the_error(password: str) -> None:
    """What is logged or printed of an error is its text: it must not repeat what was typed."""
    with pytest.raises(ValidationError) as error:
        register(password=password, username="zzzz")

    assert "Marker" not in str(error.value) + repr(error.value)
    assert "Marker" not in repr(error.value.errors(include_input=False))


def test_the_current_password_is_not_in_the_error_of_a_change_either() -> None:
    with pytest.raises(ValidationError) as error:
        PasswordChangeRequest(
            current_password=SecretStr("Old-Marker-7712"), new_password=SecretStr("Marker-2")
        )

    assert "Marker" not in str(error.value) + repr(error.value)


def test_a_new_line_in_the_middle_of_a_user_name_is_refused_and_one_at_the_edge_is_trimmed() -> (
    None
):
    assert register(username="ayse\n").username == "ayse"
    with pytest.raises(ValidationError):
        register(username="ay\nse")


def test_unknown_fields_are_refused_and_the_request_cannot_be_changed() -> None:
    with pytest.raises(ValidationError, match="Extra inputs"):
        register(email="someone@example.com")
    with pytest.raises(ValidationError, match="frozen"):
        register().username = "other"  # type: ignore[misc]


# === changing a password ============================================================


def test_a_change_needs_the_current_password_and_a_new_good_one() -> None:
    change = PasswordChangeRequest(
        current_password=SecretStr("the old one"), new_password=SecretStr("a brand new password")
    )

    assert change.new_password.get_secret_value() == "a brand new password"


def test_the_new_password_must_differ_from_the_current_one() -> None:
    with pytest.raises(ValidationError, match="differ"):
        PasswordChangeRequest(
            current_password=SecretStr(GOOD_PASSWORD), new_password=SecretStr(GOOD_PASSWORD)
        )


def test_the_new_password_follows_the_same_rules_as_a_first_one() -> None:
    for bad in ("short", "x" * 73, "tab\there-and-more"):
        with pytest.raises(ValidationError):
            PasswordChangeRequest(current_password=SecretStr("old"), new_password=SecretStr(bad))


def test_the_current_password_is_not_held_to_the_rules_of_a_new_one() -> None:
    """An old password may be shorter than today's minimum: it only has to be right."""
    PasswordChangeRequest(current_password=SecretStr("old"), new_password=SecretStr(GOOD_PASSWORD))


def test_a_current_password_of_absurd_length_is_refused() -> None:
    with pytest.raises(ValidationError):
        PasswordChangeRequest(
            current_password=SecretStr("x" * 300), new_password=SecretStr(GOOD_PASSWORD)
        )


# === what a repository is given: a hash, never a password ===========================


def test_a_real_bcrypt_hash_is_what_a_repository_accepts() -> None:
    account = UserCreate(username="ayse", password_hash=REAL_HASH)

    assert account.password_hash == REAL_HASH


@pytest.mark.parametrize(
    "not_a_hash",
    [
        GOOD_PASSWORD, "hunter2hunter2", "", " ", "$2b$12$short", "$2b$12$" + "a" * 52,
        "$2b$12$" + "a" * 54, "$1$salt$" + "a" * 22, "$2b$03$" + "a" * 53, "$2b$32$" + "a" * 53,
        "$2b$12$" + "a" * 52 + "!", "2b$12$" + "a" * 53, "ünlü" * 20,
    ],
)  # fmt: skip
def test_a_plain_password_or_anything_but_a_bcrypt_hash_cannot_be_stored(not_a_hash: str) -> None:
    with pytest.raises(ValidationError):
        UserCreate(username="ayse", password_hash=not_a_hash)
    with pytest.raises(ValidationError):
        UserUpdate(password_hash=not_a_hash)


def test_spaces_around_a_hash_are_trimmed_before_it_is_stored() -> None:
    assert UserCreate(username="ayse", password_hash=f" {REAL_HASH}\n").password_hash == REAL_HASH


@pytest.mark.parametrize("variant", ["$2a$", "$2b$", "$2y$"])
def test_every_bcrypt_version_prefix_is_a_hash(variant: str) -> None:
    assert re.fullmatch(BCRYPT_HASH, variant + "10$" + "a" * 53)


def test_a_user_name_and_a_password_hash_come_together_or_not_at_all() -> None:
    UserCreate()  # an account that only uses API keys
    UserCreate(username="ayse", password_hash=REAL_HASH)
    with pytest.raises(ValidationError, match="together"):
        UserCreate(username="ayse")
    with pytest.raises(ValidationError, match="together"):
        UserCreate(password_hash=REAL_HASH)


def test_an_account_cannot_be_given_an_email_as_user_name_at_the_schema() -> None:
    with pytest.raises(ValidationError):
        UserCreate(username="a@b.com", password_hash=REAL_HASH)


def test_an_update_cannot_null_the_hash_or_the_time_of_the_change() -> None:
    for field in ("password_hash", "password_changed_at"):
        with pytest.raises(ValidationError, match="cannot be null"):
            UserUpdate.model_validate({field: None})


def test_an_account_is_never_shown_with_its_hash() -> None:
    assert "password_hash" not in UserRead.model_fields
    assert "password_hash" not in CurrentUser.model_fields and "password" not in "".join(
        CurrentUser.model_fields
    )


# === the answers ====================================================================


def test_a_token_response_follows_oauth2() -> None:
    answer = TokenResponse(access_token="abc", expires_in=1800)

    assert answer.model_dump() == {
        "access_token": "abc",
        "token_type": "bearer",
        "expires_in": 1800,
    }


def test_a_token_response_must_have_a_positive_lifetime_and_the_bearer_type() -> None:
    for bad in ({"expires_in": 0}, {"expires_in": -5}, {"token_type": "basic"}, {"scope": "admin"}):
        with pytest.raises(ValidationError):
            TokenResponse.model_validate({"access_token": "a", "expires_in": 10} | bad)
