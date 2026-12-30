"""The settings of authentication: where the key, the algorithm and the lifetime come from."""

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import (
    MIN_JWT_SECRET_BYTES,
    ConfigurationError,
    Settings,
    load_settings,
)
from tests.test_config import PRODUCTION_ENV, TEST_AUTH_KEY, _set_env

GOOD_KEY = TEST_AUTH_KEY  # 64 characters, random-looking


def make(**changes: object) -> Settings:
    values: dict[str, object] = {
        "environment": "test",
        "cors_allowed_origins": ["http://localhost:8501"],
    }
    return Settings(_env_file=None, **(values | changes))  # type: ignore[arg-type]


# === the defaults ===================================================================


def test_the_defaults_are_safe_ones() -> None:
    settings = make()

    assert settings.auth_registration_enabled is False  # the API is closed until it is opened
    assert settings.auth_jwt_algorithm == "HS256"
    assert settings.auth_access_token_expire_minutes == 30
    assert settings.auth_bcrypt_rounds == 12
    assert (settings.auth_jwt_issuer, settings.auth_jwt_audience) == (
        "cookiez-api",
        "cookiez-clients",
    )


def test_every_authentication_setting_can_come_from_the_environment(
    clean_env: pytest.MonkeyPatch,
) -> None:
    _set_env(
        clean_env,
        AUTH_SECRET_KEY=GOOD_KEY,
        AUTH_JWT_ALGORITHM="HS512",
        AUTH_ACCESS_TOKEN_EXPIRE_MINUTES="5",
        AUTH_JWT_ISSUER="issuer-x",
        AUTH_JWT_AUDIENCE="audience-x",
        AUTH_BCRYPT_ROUNDS="13",
        AUTH_REGISTRATION_ENABLED="true",
    )

    settings = load_settings(env_file=None)

    assert settings.jwt_secret.get_secret_value() == GOOD_KEY
    assert (settings.auth_jwt_algorithm, settings.auth_access_token_expire_minutes) == ("HS512", 5)
    assert (settings.auth_jwt_issuer, settings.auth_jwt_audience) == ("issuer-x", "audience-x")
    assert settings.auth_bcrypt_rounds == 13 and settings.auth_registration_enabled is True


# === the signing key ================================================================


def test_without_a_key_development_gets_a_random_one_for_the_process() -> None:
    first, second = make(), make()

    assert first.auth_secret_is_ephemeral and second.auth_secret_is_ephemeral
    assert first.jwt_secret.get_secret_value() != second.jwt_secret.get_secret_value()
    assert len(first.jwt_secret.get_secret_value().encode()) >= MIN_JWT_SECRET_BYTES["HS256"]


@pytest.mark.parametrize("algorithm", ["HS256", "HS384", "HS512"])
def test_the_key_made_for_the_process_is_long_enough_for_its_algorithm(algorithm: str) -> None:
    settings = make(auth_jwt_algorithm=algorithm)

    assert len(settings.jwt_secret.get_secret_value().encode()) >= MIN_JWT_SECRET_BYTES[algorithm]


def test_a_key_that_is_set_is_the_key_that_is_used() -> None:
    settings = make(auth_secret_key=SecretStr(GOOD_KEY))

    assert (
        settings.jwt_secret.get_secret_value() == GOOD_KEY and not settings.auth_secret_is_ephemeral
    )


def test_production_does_not_start_without_a_key(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env, ENVIRONMENT="production", LLM_ZDR_CONFIRMED="true")

    with pytest.raises(ConfigurationError, match="AUTH_SECRET_KEY"):
        load_settings(env_file=None)


def test_production_never_makes_a_key_of_its_own() -> None:
    with pytest.raises(ValidationError, match="AUTH_SECRET_KEY must be set"):
        make(environment="production", llm_zdr_confirmed=True)


def test_production_starts_with_a_good_key(clean_env: pytest.MonkeyPatch) -> None:
    _set_env(clean_env, **PRODUCTION_ENV)

    settings = load_settings(env_file=None)

    assert settings.environment == "production" and not settings.auth_secret_is_ephemeral


@pytest.mark.parametrize(("algorithm", "enough"), [("HS256", 32), ("HS384", 48), ("HS512", 64)])
def test_the_key_must_be_as_long_as_the_hash_of_its_algorithm(algorithm: str, enough: int) -> None:
    pool = "qJ2xK9mZpV4nL8wR3tY6uB1cE5hG0aSdF7jN-QwErTyUiOpAsDfGhJkLzXcVbNm-Zx8Wq3Er7Ty1Ui5Op9As2"
    assert len(pool) >= 64

    make(auth_jwt_algorithm=algorithm, auth_secret_key=SecretStr(pool[:enough]))  # exactly enough
    with pytest.raises(ValidationError, match=f"at least {enough} bytes"):
        make(auth_jwt_algorithm=algorithm, auth_secret_key=SecretStr(pool[: enough - 1]))


def test_the_length_of_the_key_is_counted_in_bytes() -> None:
    letters = "ğüşıöçĞÜŞİÖÇabcdefgh"  # 20 characters, 32 bytes

    assert len(letters) < 32 <= len(letters.encode())
    make(auth_secret_key=SecretStr(letters))


@pytest.mark.parametrize("key", ["a" * 64, "ab" * 40, "12345678" * 8, "abcabc" * 12])
def test_a_key_that_is_repetitive_is_refused(key: str) -> None:
    with pytest.raises(ValidationError, match="repetitive"):
        make(auth_secret_key=SecretStr(key))


def test_a_refused_key_is_not_echoed_in_the_error() -> None:
    short = "Short-Key-Marker-8842"

    with pytest.raises(ValidationError) as error:
        make(auth_secret_key=SecretStr(short))

    assert short not in str(error.value) and short not in repr(error.value)


def test_a_refused_key_from_the_environment_is_not_echoed_either(
    clean_env: pytest.MonkeyPatch,
) -> None:
    _set_env(clean_env, AUTH_SECRET_KEY="Env-Key-Marker-9931")

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    assert "Env-Key-Marker-9931" not in str(error.value)


def test_the_key_is_not_in_the_text_of_the_settings() -> None:
    settings = make(auth_secret_key=SecretStr(GOOD_KEY))
    ephemeral = make()
    secret = ephemeral.jwt_secret.get_secret_value()

    for text in (
        repr(settings),
        str(settings),
        settings.model_dump_json(),
        repr(settings.model_dump()),
    ):
        assert GOOD_KEY not in text
    for text in (repr(ephemeral), str(ephemeral), ephemeral.model_dump_json()):
        assert secret not in text


# === the algorithm ==================================================================


@pytest.mark.parametrize(
    "algorithm", ["none", "None", "RS256", "ES256", "PS256", "HS1", "hs256", ""]
)
def test_only_the_three_hmac_algorithms_are_allowed(algorithm: str) -> None:
    with pytest.raises(ValidationError):
        make(auth_jwt_algorithm=algorithm)


# === the lifetime, the work, the names ==============================================


@pytest.mark.parametrize("minutes", [0, -1, 1441, 10**6])
def test_a_token_lasts_from_one_minute_to_a_day(minutes: int) -> None:
    with pytest.raises(ValidationError):
        make(auth_access_token_expire_minutes=minutes)


@pytest.mark.parametrize("minutes", [1, 30, 1440])
def test_the_lifetimes_inside_the_range_are_accepted(minutes: int) -> None:
    assert (
        make(auth_access_token_expire_minutes=minutes).auth_access_token_expire_minutes == minutes
    )


@pytest.mark.parametrize("rounds", [3, 0, 17, 100])
def test_the_work_of_a_hash_stays_in_the_range_bcrypt_allows(rounds: int) -> None:
    with pytest.raises(ValidationError):
        make(auth_bcrypt_rounds=rounds)


def test_testing_may_use_the_cheapest_hash_but_production_may_not() -> None:
    assert make(auth_bcrypt_rounds=4).auth_bcrypt_rounds == 4
    with pytest.raises(ValidationError, match="AUTH_BCRYPT_ROUNDS must be at least 12"):
        make(
            environment="production",
            llm_zdr_confirmed=True,
            auth_secret_key=SecretStr(GOOD_KEY),
            auth_bcrypt_rounds=11,
            data_controller_name="Hirelign",
            data_controller_contact="kvkk@example.com",
        )
    make(
        environment="production",
        llm_zdr_confirmed=True,
        auth_secret_key=SecretStr(GOOD_KEY),
        auth_bcrypt_rounds=12,
        data_controller_name="Hirelign",
        data_controller_contact="kvkk@example.com",
    )


@pytest.mark.parametrize("field", ["auth_jwt_issuer", "auth_jwt_audience"])
@pytest.mark.parametrize("value", ["", "x" * 65])
def test_the_issuer_and_the_audience_are_short_non_empty_names(field: str, value: str) -> None:
    with pytest.raises(ValidationError):
        make(**{field: value})


# === the start-up warning ===========================================================


def test_an_app_without_a_key_says_so_at_start_up(caplog: pytest.LogCaptureFixture) -> None:
    from app.main import create_app

    with caplog.at_level("WARNING"):
        create_app(make())

    assert "auth_secret_ephemeral" in caplog.text
    assert make().jwt_secret.get_secret_value() not in caplog.text


def test_an_app_with_a_key_does_not_warn(caplog: pytest.LogCaptureFixture) -> None:
    from app.main import create_app

    with caplog.at_level("WARNING"):
        create_app(make(auth_secret_key=SecretStr(GOOD_KEY)))

    assert "auth_secret_ephemeral" not in caplog.text
