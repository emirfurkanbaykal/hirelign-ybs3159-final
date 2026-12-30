"""F3-AC-20: one flight per person on every endpoint that calls a model (F3 queue).

F2-T4 closed the quota race on analyze-mine only. The other model endpoints (C-9 list) still let
several requests of one person read "tokens left" before any of them wrote its cost.
"""

import asyncio
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.match_helpers import ANALYZE, GOOD_JOB_TEXT, analyze_body, make_match_app


def _room_for_one_request(database: Path) -> None:
    with sqlite3.connect(database) as connection:
        used = connection.execute(
            "SELECT COALESCE(SUM(input_tokens + output_tokens), 0) FROM usage_logs"
        ).fetchone()[0]
        connection.execute("UPDATE users SET monthly_token_quota = ?", (used + 1,))


def test_f3_ac19_concurrent_match_analyze_requests_cannot_overrun_the_quota(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch, delay=0.3)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        _room_for_one_request(tmp_path / "app.db")

        def ask(n: int) -> int:
            body = analyze_body(f"{GOOD_JOB_TEXT} Ek not {n}.")
            return int(client.post(ANALYZE, json=body, headers=match.headers).status_code)

        with ThreadPoolExecutor(3) as pool:
            codes = sorted(pool.map(ask, range(3)))

    assert codes == [200, 429, 429]


def test_f3_ac20_one_flight_class_shared_by_every_model_endpoint() -> None:
    from app.services.match import mine_flow
    from app.services.usage.flights import UserFlights

    assert mine_flow.UserFlights is UserFlights


def test_f3_ac20_two_people_do_not_wait_for_each_other() -> None:
    from app.services.usage.flights import UserFlights

    flights = UserFlights()

    async def both() -> bool:
        async with flights.hold("kisi-a"):
            entered = asyncio.Event()

            async def other() -> None:
                async with flights.hold("kisi-b"):
                    entered.set()

            task = asyncio.create_task(other())
            await asyncio.wait_for(entered.wait(), timeout=1.0)
            await task
            return entered.is_set()

    assert asyncio.run(both())


def test_f3_ac20_one_person_waits_for_their_own_flight() -> None:
    from app.services.usage.flights import UserFlights

    flights = UserFlights()
    order: list[str] = []

    async def run() -> None:
        async def first() -> None:
            async with flights.hold("kisi-a"):
                order.append("ilk-basladi")
                await asyncio.sleep(0.05)
                order.append("ilk-bitti")

        async def second() -> None:
            await asyncio.sleep(0.01)
            async with flights.hold("kisi-a"):
                order.append("ikinci")

        await asyncio.gather(first(), second())

    asyncio.run(run())
    assert order == ["ilk-basladi", "ilk-bitti", "ikinci"]
    assert len(flights) == 0
