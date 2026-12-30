"""F1-T5 fixes: a vault write re-checks consent in its own transaction; marketing is untouched
when the box is not sent; accepting the policy is one commit."""

import asyncio
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.core.exceptions import ConsentRequiredError
from app.db.models import User, VaultItem
from app.db.repositories import UserRepository, VaultRepository
from app.schemas.cv import CV
from app.services.vault import Sealer, VaultService
from tests.db_helpers import fresh_database
from tests.evidence_helpers import CONSENT, VAULT_KEY, make_evidence_app
from tests.match_helpers import cv_json
from tests.test_consent_v1 import MARKETING

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)


def bank_cv() -> CV:
    cv = CV.model_validate(cv_json())
    return cv.model_copy(
        update={"contact": type(cv.contact)(), "summary": None, "references": [], "projects": []}
    )


async def _stale_write(require_consent: bool) -> list[VaultItem]:
    async with fresh_database() as database, database.session() as session:
        uid = uuid.uuid4()
        user = User(id=uid, consent_policy_version="2026-12", consent_timestamp=NOW)
        session.add(user)
        await session.commit()
        users = UserRepository(session)
        assert (await users.get(uid)) is not None  # the context resolve_token had
        # The withdrawal commits elsewhere after that context was made: the cache is stale.
        await session.execute(
            update(User)
            .where(User.id == uid)
            .values(consent_policy_version=None, consent_timestamp=None)
        )
        await session.commit()
        vault = VaultService(
            VaultRepository(session), Sealer(VAULT_KEY), require_consent=require_consent
        )

        try:
            await vault.save_cv(uid, bank_cv())
        except ConsentRequiredError:
            pass
        else:
            return list((await session.execute(select(VaultItem))).scalars().all())
        with pytest.raises(ConsentRequiredError):
            await vault.save_cv(uid, CV.model_validate(cv_json()))
        return list((await session.execute(select(VaultItem))).scalars().all())


def test_a_write_after_withdrawal_with_a_stale_context_leaves_nothing() -> None:
    assert asyncio.run(_stale_write(True)) == []
    assert len(asyncio.run(_stale_write(False))) == 1  # without the check the data would stay


def test_marketing_is_kept_when_the_box_is_not_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        client.put(MARKETING, json={"allow": True}, headers=match.headers)
        version = client.get(CONSENT, headers=match.headers).json()["active_policy_version"]
        body = {"policy_version": version, "explicit_consent": True, "abroad_transfer": True}
        renewed = client.put(CONSENT, json=body, headers=match.headers)
        explicit_off = client.put(
            CONSENT, json=body | {"marketing_opt_in": False}, headers=match.headers
        )

    assert renewed.status_code == 200 and renewed.json()["marketing_opt_in"] is True
    assert explicit_off.json()["marketing_opt_in"] is False
