"""The operator's script: the first account, with a password that is never an argument."""

import asyncio
import getpass
import io
import sys
from pathlib import Path

import pytest
from pydantic import SecretStr

from app.core.config import ConfigurationError, Settings
from app.core.database import Database
from app.db.repositories import UserRepository
from app.services.auth import AuthService, build_auth_components
from scripts import create_user
from scripts.create_user import main
from tests.auth_helpers import PASSWORD
from tests.test_db_app import UNREACHABLE, settings_for

from tests.test_auth_api import auth_settings  # isort: skip


def lookup(settings: Settings, username: str) -> tuple[str | None, str | None, str, int] | None:
    """(user name, password hash, plan, quota) of an account, read straight from the database."""

    async def run() -> tuple[str | None, str | None, str, int] | None:
        database = Database(settings)
        try:
            async with database.session() as session:
                user = await UserRepository(session).get_by_username(username)
                if user is None:
                    return None
                return user.username, user.password_hash, user.plan, user.monthly_token_quota
        finally:
            await database.dispose()

    return asyncio.run(run())


def can_log_in(settings: Settings, username: str, password: str) -> bool:
    async def run() -> bool:
        database = Database(settings)
        try:
            async with database.session() as session:
                parts = build_auth_components(settings)
                service = AuthService(
                    UserRepository(session),
                    parts.hasher,
                    parts.tokens,
                    policy_version=parts.policy_version,
                )
                try:
                    await service.login(username, password)
                except Exception:
                    return False
                return True
        finally:
            await database.dispose()

    return asyncio.run(run())


# === an account is made =============================================================


def test_an_account_is_made_and_can_log_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)

    code = main(["--username", "ayse"], read_password=lambda: PASSWORD, settings=settings)

    out = capsys.readouterr()
    assert code == 0 and "Created account" in out.out and "ayse" in out.out
    assert can_log_in(settings, "ayse", PASSWORD) and not can_log_in(settings, "ayse", "wrong one")


def test_the_password_and_its_hash_are_never_printed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)

    main(["--username", "ayse"], read_password=lambda: "Marker-Script-Pass-3391", settings=settings)

    out = capsys.readouterr()
    stored = lookup(settings, "ayse")
    assert stored is not None and stored[1] is not None
    assert "Marker" not in out.out + out.err and stored[1] not in out.out + out.err
    assert "$2b$" not in out.out + out.err


def test_a_plan_and_a_quota_can_be_given(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings = auth_settings(tmp_path, monkeypatch)

    code = main(
        ["--username", "ayse", "--plan", "pro", "--quota", "2000000"],
        read_password=lambda: PASSWORD,
        settings=settings,
    )

    stored = lookup(settings, "ayse")
    assert code == 0 and stored is not None and stored[2:] == ("pro", 2_000_000)


def test_without_options_the_account_gets_the_free_plan_and_the_default_quota(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)

    main(["--username", "ayse"], read_password=lambda: PASSWORD, settings=settings)

    stored = lookup(settings, "ayse")
    assert stored is not None and stored[2:] == ("free", 100_000)


def test_the_stored_value_is_a_hash_and_never_the_password(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)

    main(["--username", "ayse"], read_password=lambda: "Marker-Stored-8821-ab", settings=settings)

    stored = lookup(settings, "ayse")
    assert stored is not None and stored[1] is not None
    assert stored[1].startswith("$2b$04$") and "Marker" not in stored[1]


# === the password: from the terminal or from a pipe, never from an argument =========


def test_the_password_can_come_from_standard_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "stdin", io.StringIO(PASSWORD + "\n"))

    code = main(["--username", "ayse", "--password-stdin"], settings=settings)

    assert code == 0 and can_log_in(settings, "ayse", PASSWORD)


@pytest.mark.parametrize("ending", ["", "\n", "\r\n"])
def test_the_line_ending_of_a_piped_password_is_not_part_of_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ending: str
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(sys, "stdin", io.StringIO(PASSWORD + ending))

    main(["--username", "ayse", "--password-stdin"], settings=settings)

    assert can_log_in(settings, "ayse", PASSWORD)


def test_the_terminal_asks_twice_and_the_two_must_agree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    answers = iter([PASSWORD, PASSWORD + "x"])
    monkeypatch.setattr(getpass, "getpass", lambda prompt: next(answers))

    code = main(["--username", "ayse"], settings=settings)

    assert code == 2 and "not the same" in capsys.readouterr().err
    assert lookup(settings, "ayse") is None


def test_the_terminal_path_makes_the_account_when_both_answers_agree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    prompts: list[str] = []

    def fake(prompt: str) -> str:
        prompts.append(prompt)
        return PASSWORD

    monkeypatch.setattr(getpass, "getpass", fake)

    code = main(["--username", "ayse"], settings=settings)

    assert code == 0 and len(prompts) == 2 and can_log_in(settings, "ayse", PASSWORD)


@pytest.mark.parametrize("option", ["--password", "-p", "--pass"])
def test_there_is_no_way_to_give_the_password_as_an_argument(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, option: str, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)

    with pytest.raises(SystemExit) as stop:
        main(["--username", "ayse", option, "Marker-Arg-1234"], settings=settings)

    assert stop.value.code == 2 and lookup(settings, "ayse") is None


# === what is refused ================================================================


def test_a_user_name_that_is_taken_exits_with_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    main(["--username", "ayse"], read_password=lambda: PASSWORD, settings=settings)
    capsys.readouterr()

    code = main(
        ["--username", "AYSE"], read_password=lambda: "another password 123", settings=settings
    )

    assert code == 1 and "taken" in capsys.readouterr().err


@pytest.mark.parametrize("username", ["ayse@example.com", "ab", "Ayşe!", "with space", "x" * 40])
def test_a_name_that_is_not_a_handle_is_refused_and_not_repeated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    username: str,
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)

    code = main(["--username", username], read_password=lambda: PASSWORD, settings=settings)

    err = capsys.readouterr().err
    assert code == 2 and "username" in err and username not in err


def test_a_weak_password_is_refused_and_not_repeated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)

    code = main(["--username", "ayse"], read_password=lambda: "Marker-1", settings=settings)

    err = capsys.readouterr().err
    assert code == 2 and "at least 12" in err and "Marker" not in err
    assert lookup(settings, "ayse") is None


def test_a_database_that_is_not_migrated_says_how_to_migrate(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = settings_for(f"sqlite+aiosqlite:///{tmp_path / 'empty.db'}").model_copy(
        update={"auth_bcrypt_rounds": 4}
    )

    code = main(["--username", "ayse"], read_password=lambda: PASSWORD, settings=settings)

    assert code == 3 and "alembic upgrade head" in capsys.readouterr().err


def test_a_database_that_cannot_be_reached_exits_with_3_and_does_not_leak_its_address(
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = settings_for(UNREACHABLE).model_copy(update={"auth_bcrypt_rounds": 4})

    code = main(["--username", "ayse"], read_password=lambda: PASSWORD, settings=settings)

    err = capsys.readouterr().err
    assert code == 3 and "probe_user" not in err and "127.0.0.1" not in err


def test_invalid_settings_exit_with_2(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken() -> Settings:
        raise ConfigurationError("AUTH_SECRET_KEY must be set")

    monkeypatch.setattr(create_user, "load_settings", broken)

    code = main(["--username", "ayse"], read_password=lambda: PASSWORD)

    assert code == 2 and "AUTH_SECRET_KEY" in capsys.readouterr().err


def test_an_account_that_was_refused_leaves_nothing_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)

    main(["--username", "ayse"], read_password=lambda: "short", settings=settings)

    async def count() -> int:
        database = Database(settings)
        try:
            async with database.session() as session:
                return await UserRepository(session).count()
        finally:
            await database.dispose()

    assert asyncio.run(count()) == 0


def test_the_script_does_not_need_the_signing_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It hashes a password; it does not sign anything: a key must not be a condition."""
    settings = auth_settings(tmp_path, monkeypatch).model_copy(
        update={"auth_secret_key": SecretStr("x" * 40)}
    )

    assert main(["--username", "ayse"], read_password=lambda: PASSWORD, settings=settings) == 0
