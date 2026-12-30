"""Dependency injection: session, repositories, service, route: one chain per request."""

import uuid
from pathlib import Path
from typing import Annotated

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import (
    get_api_key_repository,
    get_usage_log_repository,
    get_usage_service,
    get_user_repository,
)
from app.db.repositories import ApiKeyRepository, UsageLogRepository, UserRepository
from app.main import create_app
from app.schemas.accounts import UsageLogCreate, UsageLogRead, UsageSummary, UserCreate, UserRead
from app.services.usage import UsageService
from tests.test_db_app import UNREACHABLE, migrated, settings_for


def application(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, seen: list[tuple[object, ...]] | None = None
) -> FastAPI:
    app = create_app(migrated(tmp_path, monkeypatch))
    seen = [] if seen is None else seen

    @app.post("/probe/accounts")
    async def create_account(
        users: Annotated[UserRepository, Depends(get_user_repository)], fail: bool = False
    ) -> UserRead:
        user = await users.create(UserCreate(monthly_token_quota=1000))
        if fail:
            raise RuntimeError("the request failed after the repository wrote")
        return UserRead.model_validate(user)

    @app.post("/probe/usage")
    async def record(
        entry: UsageLogCreate, service: Annotated[UsageService, Depends(get_usage_service)]
    ) -> UsageLogRead:
        return await service.record(entry)

    @app.get("/probe/usage/{user_id}")
    async def summary(
        user_id: uuid.UUID, service: Annotated[UsageService, Depends(get_usage_service)]
    ) -> UsageSummary:
        return await service.month_to_date(user_id)

    @app.get("/probe/accounts/count")
    async def count(
        users: Annotated[UserRepository, Depends(get_user_repository)],
    ) -> dict[str, int]:
        return {"accounts": await users.count()}

    @app.get("/probe/sessions")
    async def sessions(
        users: Annotated[UserRepository, Depends(get_user_repository)],
        keys: Annotated[ApiKeyRepository, Depends(get_api_key_repository)],
        usage: Annotated[UsageLogRepository, Depends(get_usage_log_repository)],
        service: Annotated[UsageService, Depends(get_usage_service)],
    ) -> dict[str, bool]:
        # Keep the sessions alive: the ``id()`` of a freed object is reused by the next one.
        seen.append((users._session, keys._session, usage._session, service._users._session))
        first = seen[-1][0]
        return {"one_session": all(session is first for session in seen[-1])}

    return app


def test_a_service_is_built_from_repositories_that_are_built_from_the_session_of_the_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(application(tmp_path, monkeypatch)) as client:
        account = client.post("/probe/accounts").json()
        recorded = client.post(
            "/probe/usage",
            json={
                "user_id": account["id"],
                "operation": "optimization",
                "input_tokens": 300,
                "output_tokens": 50,
            },
        )
        summary = client.get(f"/probe/usage/{account['id']}").json()

    assert recorded.status_code == 200 and recorded.json()["input_tokens"] == 300
    assert (summary["tokens_used"], summary["tokens_remaining"], summary["over_quota"]) == (
        350,
        650,
        False,
    )


def test_every_repository_and_the_service_of_a_request_share_one_session(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[object, ...]] = []
    with TestClient(application(tmp_path, monkeypatch, seen)) as client:
        first, second = client.get("/probe/sessions").json(), client.get("/probe/sessions").json()

    assert first == second == {"one_session": True}  # one unit of work per request
    assert seen[0][0] is not seen[1][0]  # and a new one for the next request


def test_what_a_request_wrote_is_committed_when_it_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(application(tmp_path, monkeypatch)) as client:
        client.post("/probe/accounts")
        client.post("/probe/accounts")

        assert client.get("/probe/accounts/count").json() == {"accounts": 2}


def test_what_a_request_wrote_is_rolled_back_when_it_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(application(tmp_path, monkeypatch), raise_server_exceptions=False) as client:
        client.post("/probe/accounts")
        failed = client.post("/probe/accounts", params={"fail": "true"})

        assert failed.status_code == 500
        assert client.get("/probe/accounts/count").json() == {"accounts": 1}


def test_a_database_conflict_reaches_the_client_as_a_clean_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ghost = str(uuid.uuid4())

    with TestClient(application(tmp_path, monkeypatch)) as client:
        response = client.post("/probe/usage", json={"user_id": ghost, "operation": "cv_parse"})

    assert response.status_code == 409 and response.json()["code"] == "database_conflict"
    assert (
        ghost not in response.text
        and "FOREIGN" not in response.text
        and "INSERT" not in response.text
    )


def test_an_account_that_does_not_exist_is_a_404(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with TestClient(application(tmp_path, monkeypatch)) as client:
        response = client.get(f"/probe/usage/{uuid.uuid4()}")

    assert response.status_code == 404 and response.json()["code"] == "not_found"


def test_a_route_can_be_tested_with_a_fake_service_and_no_database_at_all() -> None:
    app = create_app(settings_for(UNREACHABLE))  # no lifespan: there is no database

    class FakeService:
        async def month_to_date(self, user_id: uuid.UUID) -> dict[str, str]:
            return {"from": "the fake", "user": str(user_id)}

    @app.get("/probe/fake/{user_id}")
    async def fake(
        user_id: uuid.UUID, service: Annotated[UsageService, Depends(get_usage_service)]
    ) -> object:
        return await service.month_to_date(user_id)

    app.dependency_overrides[get_usage_service] = lambda: FakeService()
    wanted = uuid.uuid4()

    response = TestClient(app).get(f"/probe/fake/{wanted}")

    assert response.status_code == 200 and response.json() == {
        "from": "the fake",
        "user": str(wanted),
    }


def test_without_a_database_a_route_that_needs_a_repository_is_unavailable() -> None:
    app = create_app(settings_for(UNREACHABLE))

    @app.get("/probe/count")
    async def count(users: Annotated[UserRepository, Depends(get_user_repository)]) -> int:
        return await users.count()

    response = TestClient(app).get("/probe/count")

    assert response.status_code == 503 and response.json()["code"] == "database_unavailable"
