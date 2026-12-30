"""``python -m scripts.purge_retention``: what the job prints, what it deletes, how it ends."""

import io
import sqlite3
import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.logging_config import configure_logging
from scripts.purge_retention import main
from tests.test_auth_api import auth_settings
from tests.test_db_app import UNREACHABLE, settings_for
from tests.test_db_migrations import config_for, sqlite_url


@pytest.fixture(autouse=True)
def keep_logging_off_a_stream_that_will_close() -> Iterator[None]:
    """The script installs the log handler on the stream of the moment (stderr, captured here)."""
    yield
    configure_logging("INFO", stream=io.StringIO())


def put_logs(folder: Path, *ages: int) -> list[str]:
    """One usage log per age in days (written by the clock of the real time, aged back)."""
    owner = uuid.uuid4().hex
    now = datetime.now(timezone.utc)
    with sqlite3.connect(folder / "app.db") as connection:
        connection.execute("INSERT INTO users (id) VALUES (?)", (owner,))
        for age in ages:
            moment = (now - timedelta(days=age)).strftime("%Y-%m-%d %H:%M:%S")
            connection.execute(
                "INSERT INTO usage_logs (user_id, operation, input_tokens, created_at) "
                "VALUES (?, 'cv_parse', ?, ?)",
                (owner, age, moment),
            )
    return [owner]


def left(folder: Path) -> list[int]:
    with sqlite3.connect(folder / "app.db") as connection:
        return sorted(r[0] for r in connection.execute("SELECT input_tokens FROM usage_logs"))


def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **update: object) -> Settings:
    return auth_settings(tmp_path, monkeypatch).model_copy(update=update)


def test_old_logs_are_deleted_and_the_count_is_printed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = settings(tmp_path, monkeypatch)
    owner = put_logs(tmp_path, 400, 120, 95, 30, 2)[0]

    code = main([], settings=config)

    out = capsys.readouterr()
    assert code == 0 and "Deleted 3 usage logs older than 90 days" in out.out
    assert "retention_purge deleted=3 retention_days=90 batches=1" in out.err  # the audit line
    assert left(tmp_path) == [2, 30]
    assert owner not in out.out + out.err  # no account id is printed


def test_nothing_to_delete_is_a_normal_result_not_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = settings(tmp_path, monkeypatch)
    put_logs(tmp_path, 1, 2)

    code = main([], settings=config)

    out = capsys.readouterr()
    assert code == 0 and "Nothing to delete" in out.out
    assert "retention_purge deleted=0 retention_days=90 batches=0" in out.err  # the audit line
    assert "Traceback" not in out.err
    assert left(tmp_path) == [1, 2]


def test_an_empty_database_is_fine_and_so_is_a_second_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = settings(tmp_path, monkeypatch)

    assert main([], settings=config) == 0
    put_logs(tmp_path, 200)
    assert main([], settings=config) == 0
    assert main([], settings=config) == 0

    assert left(tmp_path) == []
    assert capsys.readouterr().out.count("Nothing to delete") == 2


def test_a_dry_run_counts_and_deletes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = settings(tmp_path, monkeypatch)
    put_logs(tmp_path, 400, 120, 5)

    code = main(["--dry-run"], settings=config)

    out = capsys.readouterr()
    assert code == 0 and "2 usage logs are older than 90 days (nothing deleted)" in out.out
    assert left(tmp_path) == [5, 120, 400]


def test_the_period_is_the_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    config = settings(tmp_path, monkeypatch, max_retention_days=365)
    put_logs(tmp_path, 400, 120)

    assert main([], settings=config) == 0

    assert left(tmp_path) == [120]
    assert "older than 365 days" in capsys.readouterr().out


def test_a_batch_size_smaller_than_the_backlog_still_deletes_all_of_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = settings(tmp_path, monkeypatch, retention_purge_batch_size=100)
    put_logs(tmp_path, *([200] * 250), 3)

    assert main([], settings=config) == 0

    assert left(tmp_path) == [3]


def test_a_database_that_is_not_migrated_is_exit_3_and_nothing_is_touched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    url = sqlite_url(tmp_path)
    config_for(url, tmp_path, monkeypatch)
    config = settings_for(url)  # a database file that does not exist yet: no schema

    code = main([], settings=config)

    err = capsys.readouterr().err
    assert code == 3 and "alembic upgrade head" in err


def test_a_database_that_cannot_be_reached_is_exit_3_with_no_address_in_the_message(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = main([], settings=settings_for(UNREACHABLE.replace("5432", "1")))

    err = capsys.readouterr().err
    assert code == 3
    assert "localhost" not in err and "password" not in err.lower()


def test_settings_that_are_not_valid_are_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DATABASE_URL", sqlite_url(tmp_path))
    monkeypatch.setenv("MAX_RETENTION_DAYS", "7")

    code = main([])

    assert code == 2 and "MAX_RETENTION_DAYS".lower() in capsys.readouterr().err.lower()
