"""``DELETE /api/v1/users/me`` over HTTP: the erasure, the 401s, and who can be erased."""

import logging
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.exceptions import DatabaseOperationError
from app.db.repositories import UserRepository
from app.main import create_app
from tests.account_helpers import count_rows, give_data
from tests.auth_helpers import PASSWORD
from tests.test_auth_api import ME, auth_settings, bearer, log_in, seed, sign_up
from tests.test_db_app import UNREACHABLE, settings_for

URL = "/api/v1/users/me"


def two_accounts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, **options: bool):  # type: ignore[no-untyped-def]
    settings = auth_settings(tmp_path, monkeypatch, **options)
    ayse, mehmet = seed(settings, "ayse"), seed(settings, "mehmet")
    give_data(settings, ayse, logs=3, secret="sk-ayse-key")
    give_data(settings, mehmet, logs=5, secret="sk-mehmet-key")
    return settings, ayse, mehmet


# === the erasure ===================================================================


def test_a_user_deletes_their_own_account_and_gets_a_204_with_nothing_in_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, ayse, _ = two_accounts(tmp_path, monkeypatch)

    with TestClient(create_app(settings)) as client:
        token = log_in(client, "ayse")
        response = client.delete(URL, headers=bearer(token))

    assert response.status_code == 204
    assert response.content == b""
    assert response.headers["cache-control"] == "no-store"
    assert count_rows(tmp_path, ayse) == {"users": 0, "api_keys": 0, "usage_logs": 0}


def test_what_is_left_in_the_database_is_exactly_the_other_account(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, ayse, mehmet = two_accounts(tmp_path, monkeypatch)
    assert count_rows(tmp_path) == {"users": 2, "api_keys": 2, "usage_logs": 8}

    with TestClient(create_app(settings)) as client:
        client.delete(URL, headers=bearer(log_in(client, "ayse")))

    assert count_rows(tmp_path) == {"users": 1, "api_keys": 1, "usage_logs": 5}
    assert count_rows(tmp_path, mehmet) == {"users": 1, "api_keys": 1, "usage_logs": 5}
    assert count_rows(tmp_path, ayse) == {"users": 0, "api_keys": 0, "usage_logs": 0}


def test_the_account_is_removed_not_switched_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, ayse, _ = two_accounts(tmp_path, monkeypatch)

    with TestClient(create_app(settings)) as client:
        client.delete(URL, headers=bearer(log_in(client, "ayse")))

    # No row, active or not: a soft delete would leave one (and its user name and hash).
    assert count_rows(tmp_path, ayse)["users"] == 0
    assert b"ayse" not in (tmp_path / "app.db").read_bytes().replace(b"mehmet", b"")


def test_the_token_stops_working_at_once_and_so_does_the_login(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, _, _ = two_accounts(tmp_path, monkeypatch)

    with TestClient(create_app(settings)) as client:
        token = log_in(client, "ayse")
        assert client.get(ME, headers=bearer(token)).status_code == 200
        client.delete(URL, headers=bearer(token))

        after_me = client.get(ME, headers=bearer(token))
        after_again = client.delete(URL, headers=bearer(token))
        after_login = client.post(
            "/api/v1/auth/login", data={"username": "ayse", "password": PASSWORD}
        )

    assert after_me.status_code == 401
    assert after_again.status_code == 401  # nothing left to delete, and nothing else is touched
    assert after_login.status_code == 401
    assert count_rows(tmp_path)["users"] == 1


def test_the_user_name_can_be_taken_again_and_the_new_account_starts_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, ayse, _ = two_accounts(tmp_path, monkeypatch, registration=True)

    with TestClient(create_app(settings)) as client:
        client.delete(URL, headers=bearer(log_in(client, "ayse")))
        again = client.post("/api/v1/auth/register", json=sign_up("ayse", PASSWORD))

    assert again.status_code == 201
    new_id = uuid.UUID(again.json()["id"])
    assert new_id != ayse
    assert count_rows(tmp_path, new_id) == {"users": 1, "api_keys": 0, "usage_logs": 0}


def test_the_log_of_an_erasure_has_counts_and_no_id_and_no_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    settings, ayse, _ = two_accounts(tmp_path, monkeypatch)

    with TestClient(create_app(settings)) as client:
        token = log_in(client, "ayse")
        caplog.clear()
        with caplog.at_level(logging.DEBUG):
            client.delete(URL, headers=bearer(token))

    erased = [r.getMessage() for r in caplog.records if r.getMessage().startswith("account_erased")]
    assert erased == ["account_erased api_keys=1 usage_logs=3"]
    everything = "\n".join(r.getMessage() for r in caplog.records)
    assert str(ayse) not in everything and "ayse" not in everything and token not in everything


# === 401: no deletion =============================================================


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer not.a.token"},
        {"Authorization": "Basic YXlzZTpwYXNz"},
        {"Authorization": "bearer "},
    ],
    ids=["no_header", "no_token", "garbage", "basic_auth", "blank"],
)
def test_without_a_good_token_the_answer_is_401_and_nothing_is_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, headers: dict[str, str]
) -> None:
    settings, _, _ = two_accounts(tmp_path, monkeypatch)

    with TestClient(create_app(settings)) as client:
        response = client.delete(URL, headers=headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json()["code"] == "not_authenticated"
    assert count_rows(tmp_path) == {"users": 2, "api_keys": 2, "usage_logs": 8}


def test_a_tampered_token_deletes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    settings, _, _ = two_accounts(tmp_path, monkeypatch)

    with TestClient(create_app(settings)) as client:
        token = log_in(client, "ayse")
        response = client.delete(URL, headers=bearer(token[:-3] + "AAA"))

    assert response.status_code == 401
    assert count_rows(tmp_path)["users"] == 2


# === the boundary: only the account of the token ====================================


def test_the_route_takes_no_id_no_query_and_no_body() -> None:
    app = create_app(settings_for(UNREACHABLE))
    operation = app.openapi()["paths"][URL]["delete"]

    assert "parameters" not in operation and "requestBody" not in operation
    assert set(operation["responses"]) == {"204", "401"}
    assert operation["summary"] == "Delete my account"


def test_another_users_id_in_any_form_cannot_choose_who_is_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, ayse, mehmet = two_accounts(tmp_path, monkeypatch)

    with TestClient(create_app(settings)) as client:
        headers = {
            **bearer(log_in(client, "ayse")),
            "X-User-Id": str(mehmet),
            "X-Forwarded-User": str(mehmet),
        }
        response = client.request(
            "DELETE",
            f"{URL}?user_id={mehmet}&id={mehmet}",
            headers=headers,
            json={"user_id": str(mehmet)},
        )

    assert response.status_code == 204
    assert count_rows(tmp_path, ayse)["users"] == 0  # the owner of the token went
    assert count_rows(tmp_path, mehmet) == {"users": 1, "api_keys": 1, "usage_logs": 5}


def test_there_is_no_route_that_deletes_by_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, ayse, mehmet = two_accounts(tmp_path, monkeypatch)

    with TestClient(create_app(settings)) as client:
        headers = bearer(log_in(client, "ayse"))
        by_id = client.delete(f"/api/v1/users/{mehmet}", headers=headers)
        collection = client.delete("/api/v1/users", headers=headers)
        wrong_method = client.post(URL, headers=headers)

    assert by_id.status_code in (404, 405) and collection.status_code in (404, 405)
    assert wrong_method.status_code == 405
    assert count_rows(tmp_path) == {"users": 2, "api_keys": 2, "usage_logs": 8}


# === all or nothing ================================================================


def test_when_the_database_fails_nothing_is_erased_and_the_user_is_told(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings, ayse, _ = two_accounts(tmp_path, monkeypatch)
    original = UserRepository.commit

    async def broken(self: UserRepository) -> None:
        raise DatabaseOperationError("The database operation failed (commit)")

    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        token = log_in(client, "ayse")
        monkeypatch.setattr(UserRepository, "commit", broken)
        failed = client.delete(URL, headers=bearer(token))
        monkeypatch.setattr(UserRepository, "commit", original)
        later = client.get(ME, headers=bearer(token))

    assert failed.status_code >= 500 and failed.status_code != 204
    assert later.status_code == 200  # the account is still there and still works
    assert count_rows(tmp_path, ayse) == {"users": 1, "api_keys": 1, "usage_logs": 3}
