"""Issue #5: the session is renewed while the person works, and still ends (POST /auth/refresh).

Before, the token lived 30 minutes and could not be renewed: the person was signed out in the
middle of their work, and the CV they were editing (kept only in memory) was lost.
"""

import time
from datetime import timedelta
from pathlib import Path

import jwt
import pytest
from fastapi.testclient import TestClient

from app.core.security import InvalidTokenError
from tests.auth_helpers import PASSWORD
from tests.match_helpers import make_match_app
from tests.test_security_tokens import T0, USER, claims, forged, manager

REFRESH = "/api/v1/auth/refresh"


def payload(token: str) -> dict[str, object]:
    return jwt.decode(token, options={"verify_signature": False})


def test_a_renewed_token_belongs_to_the_same_session_and_lives_again() -> None:
    first = manager(T0).create(USER)
    later = T0 + timedelta(minutes=25)

    renewed = manager(later).renew(manager(later).decode(first.token))

    assert payload(renewed.token)["sst"] == int(T0.timestamp())
    assert renewed.expires_at == later + timedelta(minutes=30)


def test_a_session_ends_at_its_limit_however_often_it_is_renewed() -> None:
    token = manager(T0, session_max_hours=2).create(USER).token
    moment = T0
    for _ in range(10):  # every 25 minutes, for 4 hours
        moment += timedelta(minutes=25)
        tokens = manager(moment, session_max_hours=2)
        try:
            token = tokens.renew(tokens.decode(token)).token
        except InvalidTokenError as error:
            # Its last token expires when the session does; a renewal after that is refused.
            assert error.reason in {"session_ended", "expired"}
            break
    else:
        pytest.fail("the session never ended")
    assert moment >= T0 + timedelta(hours=2)
    last = payload(token)
    assert int(str(last["exp"])) <= int((T0 + timedelta(hours=2)).timestamp())


def test_a_token_from_before_renewal_counts_its_session_from_its_own_issue_time() -> None:
    old = forged(claims())  # no "sst": made by the previous version
    later = T0 + timedelta(minutes=20)

    renewed = manager(later).renew(manager(later).decode(old))

    assert payload(renewed.token)["sst"] == int(T0.timestamp())


def test_a_session_start_after_the_issue_time_is_refused() -> None:
    bad = forged(claims(sst=int((T0 + timedelta(hours=1)).timestamp())))

    with pytest.raises(InvalidTokenError, match="bad_claims"):
        manager(T0 + timedelta(minutes=1)).decode(bad)


def test_the_route_renews_a_valid_token_and_refuses_anything_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)
    with TestClient(match.app) as client:
        renewed = client.post(REFRESH, headers=match.headers)
        fresh = {"Authorization": f"Bearer {renewed.json()['access_token']}"}
        me = client.get("/api/v1/auth/me", headers=fresh)
        anonymous = client.post(REFRESH)
        forged_one = client.post(REFRESH, headers={"Authorization": "Bearer not-a-token"})

    assert renewed.status_code == 200 and renewed.json()["expires_in"] > 0
    assert me.status_code == 200
    assert anonymous.status_code == forged_one.status_code == 401


def test_a_changed_password_ends_the_session_even_for_renewal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)
    time.sleep(1.1)  # token times are whole seconds: the change must come after the token
    with TestClient(match.app) as client:
        changed = client.post(
            "/api/v1/auth/password",
            headers=match.headers,
            json={"current_password": PASSWORD, "new_password": "Another-Long-Pass-77"},
        )
        refused = client.post(REFRESH, headers=match.headers)

    assert changed.status_code == 200
    assert refused.status_code == 401
