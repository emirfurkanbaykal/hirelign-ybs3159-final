"""The database settings: asynchronous drivers only, and the URL stays a secret."""

from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from app.core.config import (
    DEFAULT_DATABASE_URL,
    SUPPORTED_DATABASE_DRIVERS,
    ConfigurationError,
    DatabaseSettings,
    Settings,
    load_database_settings,
    load_settings,
)

PASSWORD = "hunter2-SECRET-password"
POSTGRES = f"postgresql+asyncpg://cookiez:{PASSWORD}@db.internal:5432/cookiez"
REQUIRED = {"ENVIRONMENT": "test", "CORS_ALLOWED_ORIGINS": "http://localhost:8501"}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (
        "DATABASE_URL",
        "DB_POOL_SIZE",
        "DB_MAX_OVERFLOW",
        "DB_POOL_TIMEOUT_SECONDS",
        "DB_POOL_RECYCLE_SECONDS",
    ):
        monkeypatch.delenv(name, raising=False)
    for name, value in REQUIRED.items():
        monkeypatch.setenv(name, value)


def test_without_a_url_the_application_uses_a_local_sqlite_file() -> None:
    settings = load_database_settings(env_file=None)

    assert settings.database_url.get_secret_value() == DEFAULT_DATABASE_URL
    assert (
        DEFAULT_DATABASE_URL.startswith("sqlite+aiosqlite:///")
        and "local_data" in DEFAULT_DATABASE_URL
    )


def test_the_url_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", POSTGRES)

    assert load_settings(env_file=None).database_url.get_secret_value() == POSTGRES


def test_the_url_is_read_from_a_dotenv_file(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(f"DATABASE_URL={POSTGRES}\n", encoding="utf-8")

    assert load_database_settings(env_file=str(env)).database_url.get_secret_value() == POSTGRES


def test_the_database_settings_do_not_need_the_rest_of_the_configuration(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ENVIRONMENT")
    monkeypatch.delenv("CORS_ALLOWED_ORIGINS")
    monkeypatch.setenv("DATABASE_URL", POSTGRES)

    assert load_database_settings(env_file=None).database_url.get_secret_value() == POSTGRES
    with pytest.raises(ConfigurationError):
        load_settings(env_file=None)  # the application itself still needs them


def test_the_application_settings_carry_the_database_settings() -> None:
    assert issubclass(Settings, DatabaseSettings)
    assert {"database_url", "db_pool_size", "db_max_overflow"} <= set(Settings.model_fields)


@pytest.mark.parametrize("driver", SUPPORTED_DATABASE_DRIVERS)
def test_both_asynchronous_drivers_are_accepted(driver: str) -> None:
    url = f"{driver}://u:p@h/db" if driver.startswith("postgresql") else f"{driver}:///x.db"

    assert (
        DatabaseSettings(
            _env_file=None, database_url=SecretStr(url)
        ).database_url.get_secret_value()
        == url
    )


def test_the_supported_drivers_are_exactly_the_asynchronous_ones() -> None:
    assert SUPPORTED_DATABASE_DRIVERS == ("postgresql+asyncpg", "sqlite+aiosqlite")


@pytest.mark.parametrize(
    "url",
    [
        f"postgresql://u:{PASSWORD}@h/db",
        f"postgres://u:{PASSWORD}@h/db",
        f"postgresql+psycopg2://u:{PASSWORD}@h/db",
        f"postgresql+psycopg://u:{PASSWORD}@h/db",
        f"mysql+aiomysql://u:{PASSWORD}@h/db",
        "sqlite:///x.db",
        "sqlite+pysqlite:///x.db",
        f"u:{PASSWORD}@h/db",
        PASSWORD,
        "",
        "   ",
    ],
)
def test_a_synchronous_or_unknown_driver_is_refused_and_the_error_never_shows_the_url(
    url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_URL", url)

    with pytest.raises(ConfigurationError) as error:
        load_settings(env_file=None)

    message = str(error.value)
    assert "DATABASE_URL" in message and "asynchronous" in message or "driver://" in message
    assert PASSWORD not in message and "db.internal" not in message
    assert error.value.__cause__ is None and error.value.__suppress_context__


@pytest.mark.parametrize(
    "url", ["postgresql+asyncpg://u:p@h:notaport/db", "postgresql+asyncpg://u:p@[::1/db"]
)
def test_an_unparseable_url_is_refused_without_a_piece_of_it(url: str) -> None:
    with pytest.raises(ValidationError) as error:
        DatabaseSettings(_env_file=None, database_url=SecretStr(url))

    assert "could not be parsed" in str(error.value)
    assert (
        "notaport" not in str(error.value)
        and "::1" not in str(error.value)
        and "u:p" not in str(error.value)
    )


def test_a_url_from_the_environment_is_not_repeated_in_the_validation_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """From the environment the value is a plain string, which pydantic would print in full."""
    monkeypatch.setenv("DATABASE_URL", f"postgresql://u:{PASSWORD}@db.internal/db")

    with pytest.raises(ValidationError) as error:
        DatabaseSettings(_env_file=None)

    assert PASSWORD not in str(error.value) and "db.internal" not in str(error.value)
    assert PASSWORD not in repr(error.value) and "input_value" not in str(error.value)


def test_the_same_holds_for_the_whole_applications_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", f"postgresql://u:{PASSWORD}@db.internal/db")

    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None)

    assert PASSWORD not in str(error.value) and "input_value" not in str(error.value)


def test_a_validation_error_never_repeats_the_rejected_value() -> None:
    with pytest.raises(ValidationError) as error:
        DatabaseSettings(_env_file=None, database_url=SecretStr(f"mysql://u:{PASSWORD}@h/db"))

    assert PASSWORD not in str(error.value) and PASSWORD not in repr(error.value)
    assert all("input" not in item for item in error.value.errors(include_input=False))


def test_the_secret_does_not_appear_in_any_representation_of_the_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", POSTGRES)

    settings = load_settings(env_file=None)

    for text in (
        repr(settings),
        str(settings),
        settings.model_dump_json(),
        repr(settings.database_url),
        str(settings.database_url),
    ):
        assert PASSWORD not in text and "db.internal" not in text
    assert str(settings.database_url) == "**********"


@pytest.mark.parametrize(
    ("name", "bad"),
    [
        ("DB_POOL_SIZE", "0"),
        ("DB_POOL_SIZE", "51"),
        ("DB_MAX_OVERFLOW", "-1"),
        ("DB_MAX_OVERFLOW", "101"),
        ("DB_POOL_TIMEOUT_SECONDS", "0"),
        ("DB_POOL_TIMEOUT_SECONDS", "301"),
        ("DB_POOL_RECYCLE_SECONDS", "59"),
        ("DB_POOL_RECYCLE_SECONDS", "many"),
    ],
)
def test_the_pool_limits_are_checked(name: str, bad: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(name, bad)

    with pytest.raises(ConfigurationError, match=name):
        load_database_settings(env_file=None)


def test_the_pool_defaults() -> None:
    settings = load_database_settings(env_file=None)

    assert (settings.db_pool_size, settings.db_max_overflow) == (5, 10)
    assert (settings.db_pool_timeout_seconds, settings.db_pool_recycle_seconds) == (30.0, 1800)
