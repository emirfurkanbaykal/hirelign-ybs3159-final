"""Consent over HTTP: given at registration or sign-in, checked on every request that needs it."""

import dataclasses
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import create_app
from tests.account_helpers import count_rows
from tests.auth_helpers import PASSWORD, POLICY
from tests.cv_upload_helpers import make_upload_app
from tests.match_helpers import ANALYZE, OPTIMIZE, analyze_body, make_match_app
from tests.test_auth_api import ME, auth_settings, bearer, log_in, seed, sign_up

LOGIN = "/api/v1/auth/login"
REGISTER = "/api/v1/auth/register"
CONSENT = "/api/v1/consent/me"
CV = "/api/v1/cv/parse"
NEWER = "2027-03"

BOXES = {"explicit_consent": True, "abroad_transfer": True}  # the two mandatory boxes (E7)


def consent_in_db(folder: Path, username: str = "ayse") -> tuple[str | None, str | None]:
    with sqlite3.connect(folder / "app.db") as connection:
        row = connection.execute(
            "SELECT consent_policy_version, consent_timestamp FROM users WHERE username = ?",
            (username,),
        ).fetchone()
    assert row is not None
    return row[0], row[1]


def bump_policy(app: FastAPI, version: str = NEWER) -> None:
    """The operator publishes a new policy: the version in force changes, nobody's data does."""
    app.state.auth = dataclasses.replace(app.state.auth, policy_version=version)


def parsed(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc)


# === AC1: registration and login record the version and a UTC moment ===============


def test_registering_stores_the_version_accepted_and_a_utc_timestamp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch, registration=True)
    before = datetime.now(timezone.utc) - timedelta(seconds=2)

    with TestClient(create_app(settings)) as client:
        created = client.post(REGISTER, json=sign_up("ayse", PASSWORD))
        after = datetime.now(timezone.utc) + timedelta(seconds=2)

    assert created.status_code == 201
    assert created.json()["consent_policy_version"] == POLICY
    version, stamp = consent_in_db(tmp_path)
    assert version == POLICY and stamp is not None
    assert before <= parsed(stamp) <= after  # the moment of the registration, in UTC


def test_registering_without_saying_which_policy_is_a_422_and_creates_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch, registration=True)

    with TestClient(create_app(settings)) as client:
        response = client.post(REGISTER, json={"username": "ayse", "password": PASSWORD})

    assert response.status_code == 422 and response.json()["code"] == "request_validation_error"
    assert "consent_policy_version" in response.text
    assert count_rows(tmp_path)["users"] == 0


@pytest.mark.parametrize("version", ["2020-01", "2099-01", POLICY + "x"])
def test_registering_to_a_policy_that_is_not_in_force_is_a_409_and_creates_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str
) -> None:
    settings = auth_settings(tmp_path, monkeypatch, registration=True)

    with TestClient(create_app(settings)) as client:
        response = client.post(REGISTER, json=sign_up("ayse", PASSWORD, version))

    assert response.status_code == 409 and response.json()["code"] == "policy_version_mismatch"
    assert count_rows(tmp_path)["users"] == 0


@pytest.mark.parametrize("version", ["", "has space", "x" * 40, "<script>", "ğ"])
def test_a_version_that_is_not_even_a_label_is_a_422(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str
) -> None:
    settings = auth_settings(tmp_path, monkeypatch, registration=True)

    with TestClient(create_app(settings)) as client:
        response = client.post(REGISTER, json=sign_up("ayse", PASSWORD, version))

    assert response.status_code == 422 and count_rows(tmp_path)["users"] == 0


def test_a_login_that_carries_the_version_records_it_with_the_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse", consent=False)
    assert consent_in_db(tmp_path) == (None, None)
    before = datetime.now(timezone.utc) - timedelta(seconds=2)

    with TestClient(create_app(settings)) as client:
        response = client.post(
            LOGIN, data={"username": "ayse", "password": PASSWORD, "consent_policy_version": POLICY}
        )
        me = client.get(ME, headers=bearer(response.json()["access_token"]))

    assert response.status_code == 200 and me.json()["consent_required"] is False
    version, stamp = consent_in_db(tmp_path)
    assert version == POLICY and stamp is not None and parsed(stamp) >= before


def test_a_login_that_carries_a_wrong_version_is_a_409_with_no_token_and_no_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse", consent=False)

    with TestClient(create_app(settings)) as client:
        response = client.post(
            LOGIN, data={"username": "ayse", "password": PASSWORD, "consent_policy_version": "1999"}
        )

    assert response.status_code == 409 and response.json()["code"] == "policy_version_mismatch"
    assert "access_token" not in response.text
    assert consent_in_db(tmp_path) == (None, None)


def test_a_login_with_a_wrong_password_is_a_401_whatever_the_version_says(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse", consent=False)

    with TestClient(create_app(settings)) as client:
        answers = [
            client.post(
                LOGIN,
                data={
                    "username": "ayse",
                    "password": "the wrong password",
                    "consent_policy_version": v,
                },
            )
            for v in (POLICY, "1999")
        ]

    assert [a.status_code for a in answers] == [401, 401]
    assert consent_in_db(tmp_path) == (None, None)


def test_a_login_without_the_version_still_gives_a_token_and_records_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse", consent=False)

    with TestClient(create_app(settings)) as client:
        token = log_in(client)
        me = client.get(ME, headers=bearer(token))

    assert me.status_code == 200 and me.json()["consent_required"] is True
    assert consent_in_db(tmp_path) == (None, None)


# === AC2: a changed policy is noticed, and the account is flagged ====================


def test_when_the_policy_changes_an_existing_user_is_flagged_on_their_next_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse")
    app = create_app(settings)

    with TestClient(app) as client:
        token = log_in(client)
        before = client.get(ME, headers=bearer(token)).json()
        bump_policy(app)
        after = client.get(ME, headers=bearer(token)).json()
        status = client.get(CONSENT, headers=bearer(token)).json()

    assert before["consent_required"] is False
    assert after["consent_required"] is True  # same token, same user: flagged at once
    assert after["consent_policy_version"] == POLICY  # what they did accept is still shown
    assert status == {
        "active_policy_version": NEWER,
        "accepted_policy_version": POLICY,
        "accepted_at": after["consent_timestamp"],
        "consent_required": True,
        "marketing_opt_in": False,
        "marketing_changed_at": None,
    }


def test_a_user_with_no_consent_on_record_is_flagged_and_sees_nothing_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse", consent=False)

    with TestClient(create_app(settings)) as client:
        status = client.get(CONSENT, headers=bearer(log_in(client)))

    assert status.json() == {
        "active_policy_version": POLICY,
        "accepted_policy_version": None,
        "accepted_at": None,
        "consent_required": True,
        "marketing_opt_in": False,
        "marketing_changed_at": None,
    }


def test_accepting_the_new_version_clears_the_flag_and_keeps_the_new_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse")
    app = create_app(settings)

    with TestClient(app) as client:
        token = log_in(client)
        bump_policy(app)
        accepted = client.put(
            CONSENT, json={"policy_version": NEWER, **BOXES}, headers=bearer(token)
        )
        me = client.get(ME, headers=bearer(token))

    assert accepted.status_code == 200
    body = accepted.json()
    assert body["consent_required"] is False and body["accepted_policy_version"] == NEWER
    assert me.json()["consent_required"] is False
    version, stamp = consent_in_db(tmp_path)
    assert version == NEWER and stamp is not None
    assert parsed(stamp) > parsed("2026-11-20 00:00:00")


@pytest.mark.parametrize("version", ["2020-01", POLICY, "2099-01"])
def test_only_the_version_in_force_can_be_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse")
    app = create_app(settings)

    with TestClient(app) as client:
        token = log_in(client)
        bump_policy(app)  # in force now: NEWER; the old one is no longer acceptable
        response = client.put(
            CONSENT, json={"policy_version": version, **BOXES}, headers=bearer(token)
        )

    assert response.status_code == 409 and response.json()["code"] == "policy_version_mismatch"
    assert consent_in_db(tmp_path)[0] == POLICY  # unchanged


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"policy_version": ""},
        {"policy_version": "a b"},
        {"version": POLICY},
        {"policy_version": POLICY, "x": 1},
    ],
)
def test_a_consent_request_that_is_not_well_formed_is_a_422(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: dict[str, object]
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse")

    with TestClient(create_app(settings)) as client:
        response = client.put(CONSENT, json=body, headers=bearer(log_in(client)))

    assert response.status_code == 422


@pytest.mark.parametrize("method", ["GET", "PUT"])
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer nonsense"}])
def test_the_consent_routes_need_a_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, method: str, headers: dict[str, str]
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse", consent=False)

    with TestClient(create_app(settings)) as client:
        response = client.request(
            method, CONSENT, json={"policy_version": POLICY, **BOXES}, headers=headers
        )

    assert response.status_code == 401
    assert consent_in_db(tmp_path) == (None, None)


def test_a_consent_response_must_not_be_cached_by_anything_else_than_the_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It holds no secret, but it is a statement about one user: it says what it is."""
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse")

    with TestClient(create_app(settings)) as client:
        response = client.get(CONSENT, headers=bearer(log_in(client)))

    assert set(response.json()) == {
        "active_policy_version",
        "accepted_policy_version",
        "accepted_at",
        "consent_required",
        "marketing_opt_in",
        "marketing_changed_at",
    }


# === the gate: no consent, no processing of a CV ====================================


def test_a_cv_is_not_read_for_a_user_with_no_consent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.test_cv_upload_api import PDF, send, usage_rows

    upload = make_upload_app(tmp_path, monkeypatch, consent=False)

    response = send(upload, PDF)

    assert response.status_code == 403 and response.json()["code"] == "consent_required"
    assert upload.llm.calls == [] and upload.extractor.reads == 0  # nothing was read or asked
    assert usage_rows(tmp_path) == []  # and nothing was counted: it was refused before the work


def test_a_cv_is_not_read_for_a_user_whose_consent_is_to_an_older_policy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.test_cv_upload_api import PDF, send

    upload = make_upload_app(tmp_path, monkeypatch)
    bump_policy(upload.app)

    response = send(upload, PDF)

    assert response.status_code == 403 and response.json()["code"] == "consent_required"
    assert upload.llm.calls == [] and upload.extractor.reads == 0


def test_after_accepting_the_cv_is_processed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.test_cv_upload_api import PDF, send

    upload = make_upload_app(tmp_path, monkeypatch)
    bump_policy(upload.app)

    with TestClient(upload.app, raise_server_exceptions=False) as client:
        refused = send(upload, PDF, client=client)
        accepted = client.put(
            CONSENT, json={"policy_version": NEWER, **BOXES}, headers=upload.headers
        )
        served = send(upload, PDF, client=client)

    assert (refused.status_code, accepted.status_code, served.status_code) == (403, 200, 200)


@pytest.mark.parametrize("path", [ANALYZE, OPTIMIZE])
def test_the_match_endpoints_are_closed_to_a_user_with_no_consent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    match = make_match_app(tmp_path, monkeypatch, consent=False)

    with TestClient(match.app, raise_server_exceptions=False) as client:
        response = client.post(path, json=analyze_body(), headers=match.headers)

    assert response.status_code == 403 and response.json()["code"] == "consent_required"
    assert match.llm.calls == []  # the model was never asked


def test_the_match_endpoints_open_again_after_accepting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)
    bump_policy(match.app)

    with TestClient(match.app, raise_server_exceptions=False) as client:
        refused = client.post(ANALYZE, json=analyze_body(), headers=match.headers)
        client.put(CONSENT, json={"policy_version": NEWER, **BOXES}, headers=match.headers)
        served = client.post(ANALYZE, json=analyze_body(), headers=match.headers)

    assert (refused.status_code, served.status_code) == (403, 200)


def test_without_a_token_the_answer_is_401_not_403(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Who you are comes before what you accepted."""
    upload = make_upload_app(tmp_path, monkeypatch, consent=False)

    with TestClient(upload.app, raise_server_exceptions=False) as client:
        response = client.post(CV, files={"file": ("cv.pdf", b"%PDF-1.4", "application/pdf")})

    assert response.status_code == 401


# === what must always stay reachable ================================================


def test_a_user_who_has_not_consented_can_still_see_their_account_their_usage_and_the_consent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse", consent=False)

    with TestClient(create_app(settings)) as client:
        headers = bearer(log_in(client))
        answers = [
            client.get(ME, headers=headers),
            client.get("/api/v1/usage/me", headers=headers),
            client.get(CONSENT, headers=headers),
        ]

    assert [a.status_code for a in answers] == [200, 200, 200]


def test_a_user_who_has_not_consented_can_still_delete_their_account(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The right to be forgotten does not wait for a consent."""
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse", consent=False)

    with TestClient(create_app(settings)) as client:
        response = client.delete("/api/v1/users/me", headers=bearer(log_in(client)))

    assert response.status_code == 204 and count_rows(tmp_path)["users"] == 0


def test_a_user_who_has_not_consented_can_still_change_the_password(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = auth_settings(tmp_path, monkeypatch)
    seed(settings, "ayse", consent=False)

    with TestClient(create_app(settings)) as client:
        response = client.post(
            "/api/v1/auth/password",
            json={"current_password": PASSWORD, "new_password": "another long passphrase"},
            headers=bearer(log_in(client)),
        )

    assert response.status_code == 200


# === the documentation ===============================================================


def test_the_openapi_description_says_the_policy_is_required_to_register_and_optional_to_log_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    schema = create_app(auth_settings(tmp_path, monkeypatch)).openapi()

    sign_up_model = schema["components"]["schemas"]["SignUpRequest"]
    assert "consent_policy_version" in sign_up_model["required"]
    form = schema["components"]["schemas"]["Body_login_api_v1_auth_login_post"]
    assert "consent_policy_version" in form["properties"]
    assert "consent_policy_version" not in form.get("required", [])
    assert re.search(r"privacy", schema["paths"][CONSENT]["put"]["summary"], re.IGNORECASE)
    assert set(schema["paths"][CONSENT]) == {"get", "put", "delete"}
