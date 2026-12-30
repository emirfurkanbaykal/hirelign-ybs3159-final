"""The CV endpoint on a real PostgreSQL, with a pool of one connection and a slow model.

Skipped unless ``TEST_POSTGRES_URL`` points to an EMPTY database made for the tests.
"""

import os
import uuid
from pathlib import Path

import anyio
import httpx2
import pytest
from alembic import command
from fastapi import FastAPI
from pydantic import SecretStr

from app.api.dependencies import get_llm_provider, get_pdf_extractor
from app.main import create_app
from app.services.pdf import build_pdf_extractor
from tests.auth_helpers import KEY
from tests.cv_upload_helpers import (
    INPUT_TOKENS,
    OUTPUT_TOKENS,
    URL,
    CountingLLM,
    cv_pdf,
    good_answer,
)
from tests.test_auth_api import seed, token_for
from tests.test_auth_postgres import alembic_config
from tests.test_db_app import settings_for

POSTGRES = os.environ.get("TEST_POSTGRES_URL")
pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not POSTGRES, reason="set TEST_POSTGRES_URL to run the PostgreSQL tests"),
]
THINKING_SECONDS = 1.5  # how long the model takes: longer than the wait for a free connection


class SlowLLM(CountingLLM):
    async def generate_structured(self, **kwargs):  # type: ignore[no-untyped-def]
        await anyio.sleep(THINKING_SECONDS)
        return await super().generate_structured(**kwargs)


@pytest.fixture
def small_pool_app(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> tuple[FastAPI, str, uuid.UUID]:
    """Migrated PostgreSQL, one account, a pool of ONE connection that waits 1 s for a free one."""
    assert POSTGRES
    config = alembic_config(monkeypatch, tmp_path)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    settings = settings_for(POSTGRES).model_copy(
        update={
            "auth_secret_key": SecretStr(KEY),
            "auth_bcrypt_rounds": 4,
            "db_pool_size": 1,
            "db_max_overflow": 0,
            "db_pool_timeout_seconds": 1.0,
        }
    )
    user_id = seed(settings, "ayse")
    llm = SlowLLM(good_answer(), good_answer(), good_answer())
    app = create_app(settings)
    extractor = build_pdf_extractor(settings)
    app.dependency_overrides[get_llm_provider] = lambda: llm
    app.dependency_overrides[get_pdf_extractor] = lambda: extractor
    return app, token_for(user_id), user_id


async def test_requests_that_wait_for_the_model_do_not_hold_the_only_connection(
    small_pool_app: tuple[FastAPI, str, uuid.UUID],
) -> None:
    app, token, _ = small_pool_app
    headers = {"Authorization": f"Bearer {token}"}
    statuses: list[int] = []

    async def upload(client: httpx2.AsyncClient) -> None:
        response = await client.post(
            URL, files={"file": ("cv.pdf", cv_pdf(), "application/pdf")}, headers=headers
        )
        statuses.append(response.status_code)

    async with app.router.lifespan_context(app):
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://test") as client:
            async with anyio.create_task_group() as group:
                for _ in range(3):
                    group.start_soon(upload, client)
            usage = (await client.get("/api/v1/usage/me", headers=headers)).json()

    # Three requests share ONE connection and each thinks for 1.5 s: it works only because the
    # connection is given back after the token check and taken again to write the usage log.
    assert statuses == [200, 200, 200]
    assert usage["tokens_used"] == 3 * (INPUT_TOKENS + OUTPUT_TOKENS)
