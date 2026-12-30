"""F3 (kırmızı iskelet): M4, kayıtlı ilana skor, kayıp tablosu ve kaynak alanı (F3-SPEC §2.1-2.3).

Kayıt kasada (``vault_items`` kind "jobs", mühürlü JSON): yeni tablo yok,
ilan metni ve kanıt cümlesi yok. Kurgusal veri: "Örnek Veri A.Ş.",
Kariyer.net biçiminde uydurma bağlantılar.

Every refusal test first checks that the untouched panel body is accepted, so that a 422 means the
rule and not "the engine does not know ``analysis`` yet".
"""

import copy
import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.test_jobs import FakeHttp
from tests.test_vault import vault_app

pytestmark = pytest.mark.usefixtures("documented_formula")

JOBS = "/api/v1/vault/jobs"
EXPORT = "/api/v1/users/me/export"
EXAMPLES = Path(__file__).resolve().parents[1] / "contracts" / "examples"
URL = "https://www.kariyer.net/is-ilani/ornek-veri-a-s-veri-analisti-stajyeri-1234567"
BANK_LINE = "Python ile haftalık satış raporları hazırladım."


def panel_body(**changes: Any) -> dict[str, Any]:
    """What the panel sends (the contract example), with top-level changes."""
    body = json.loads((EXAMPLES / "saved-job-write.ok.json").read_text(encoding="utf-8"))
    return dict(body) | changes


def only_entry(reply: Any) -> dict[str, Any]:
    assert reply.status_code == 200, reply.text
    jobs = reply.json()["jobs"]
    assert len(jobs) == 1
    return dict(jobs[0])


def refused_after_a_good_save(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: dict[str, Any]
) -> int:
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        good = client.put(JOBS, headers=match.headers, json=panel_body())
        assert good.status_code == 200, good.text  # the snapshot itself is accepted
        return int(client.put(JOBS, headers=match.headers, json=body).status_code)


# --- AC-1 ---------------------------------------------------------------------------------------


def test_f3_ac1_the_panel_snapshot_is_kept_with_source_id_and_a_server_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        saved = client.put(JOBS, headers=match.headers, json=panel_body())
        listed = client.get(JOBS, headers=match.headers)

    entry = only_entry(saved)
    assert saved.headers["Cache-Control"] == "no-store"
    assert entry["url"] == URL
    assert entry["source"] == "kariyer.net"
    assert re.fullmatch(r"[0-9a-f]{16}", entry["id"])
    assert entry["id"] == hashlib.sha256(URL.encode()).hexdigest()[:16]
    assert entry["status"] == "liked"  # "Kaydettim": a new entry without a status
    assert entry["score"] == 45 and entry["color_code"] == "RED"
    analysis = entry["analysis"]
    sent = panel_body()["analysis"]
    assert analysis["score"] == 45
    assert analysis["requirements"] == sent["requirements"]
    assert analysis["experience"] == sent["experience"]
    assert analysis["analyzed_at"]  # the server's clock, never the client's
    assert only_entry(listed) == entry


# --- AC-2 ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("where", "field", "value"),
    [
        ("top", "job_text", "Aranan nitelikler: Power BI, Python, SQL ..."),
        ("top", "text", "ilanın tamamı"),
        ("top", "snippet", "ilanın özeti"),
        ("analysis", "band", "red"),
        ("analysis", "cache_hit", False),
        ("analysis", "evidence_version", "3f9a0c1d2e4b5a6f"),
        ("analysis", "analyzed_at", "2026-12-01T10:00:00Z"),
        ("requirement", "evidence", BANK_LINE),
        ("requirement", "similarity", 1.0),
    ],
)
def test_f3_ac2_no_posting_text_or_bank_line_is_accepted(
    where: str, field: str, value: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = panel_body()
    if where == "top":
        body[field] = value
    elif where == "analysis":
        body["analysis"][field] = value
    else:
        body["analysis"]["requirements"][3][field] = value
    assert refused_after_a_good_save(tmp_path, monkeypatch, body) == 422


def test_f3_ac2_the_copy_of_my_data_holds_no_bank_line_in_the_saved_jobs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        assert client.put(JOBS, headers=match.headers, json=panel_body()).status_code == 200
        exported = client.get(EXPORT, headers=match.headers).json()

    saved = json.dumps(exported["saved_jobs"], ensure_ascii=False)
    assert BANK_LINE not in saved
    assert "evidence" not in saved and "similarity" not in saved
    assert exported["saved_jobs"][0]["analysis"]["score"] == 45  # AC-12: the copy has it


# --- AC-3 ---------------------------------------------------------------------------------------


def _mutated(change: str) -> dict[str, Any]:
    body = panel_body()
    rows = body["analysis"]["requirements"]
    if change == "near_miss_without_closest":
        rows[2]["closest"] = None
    elif change == "matched_with_loss":
        rows[3]["loss"] = 5
    elif change == "level_unknown_on_a_skill":
        rows[1]["type"] = "skill"
    elif change == "loss_above_the_room_left":
        rows[0]["loss"] = 56  # score 45: at most 55 can be won back
    elif change == "score_above_100":
        body["analysis"]["score"] = 101
    elif change == "too_many_rows":
        body["analysis"]["requirements"] = [copy.deepcopy(rows[4]) for _ in range(61)]
    elif change == "long_requirement":
        rows[0]["requirement"] = "P" * 201
    elif change == "unknown_status":
        rows[0]["status"] = "uncertain"
    elif change == "unknown_version":
        body["analysis"]["analysis_version"] = 2
    return body


@pytest.mark.parametrize(
    "change",
    [
        "near_miss_without_closest",
        "matched_with_loss",
        "level_unknown_on_a_skill",
        "loss_above_the_room_left",
        "score_above_100",
        "too_many_rows",
        "long_requirement",
        "unknown_status",
        "unknown_version",
    ],
)
def test_f3_ac3_an_inconsistent_snapshot_is_refused(
    change: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert refused_after_a_good_save(tmp_path, monkeypatch, _mutated(change)) == 422


# --- AC-4 / AC-5 --------------------------------------------------------------------------------


def _card(status: str, **changes: Any) -> dict[str, Any]:
    """What the web list sends to change a label: the card, no snapshot."""
    return {
        "url": URL,
        "title": "Veri Analisti Stajyeri",
        "company": "Örnek Veri A.Ş.",
        "place": None,
        "status": status,
    } | changes


def test_f3_ac4_saving_again_from_the_panel_keeps_my_label_and_the_applied_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    newer = panel_body()
    newer["analysis"]["score"] = 50
    newer["analysis"]["requirements"][0]["loss"] = 32
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        first = only_entry(client.put(JOBS, headers=match.headers, json=panel_body()))
        applied = only_entry(client.put(JOBS, headers=match.headers, json=_card("applied")))
        again = only_entry(client.put(JOBS, headers=match.headers, json=newer))

    assert applied["status"] == "applied" and applied["applied_at"]
    assert applied["analysis"] == first["analysis"]  # a label change keeps the snapshot
    assert again["status"] == "applied"
    assert again["applied_at"] == applied["applied_at"]
    assert again["analysis"]["score"] == 50 and again["score"] == 50
    assert again["analysis"]["analyzed_at"] >= first["analysis"]["analyzed_at"]


def test_f3_ac5_a_label_change_keeps_the_snapshot_and_the_score_comes_from_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        first = only_entry(client.put(JOBS, headers=match.headers, json=panel_body()))
        hidden = only_entry(
            client.put(
                JOBS,
                headers=match.headers,
                json=_card("hidden", score=99, color_code="GREEN"),
            )
        )

    assert hidden["status"] == "hidden"
    assert hidden["analysis"] == first["analysis"]
    assert hidden["score"] == 45 and hidden["color_code"] == "RED"


# --- AC-6 / AC-7 --------------------------------------------------------------------------------


def test_f3_ac6_tracking_parameters_and_the_fragment_are_dropped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tracked = URL + "?utm_source=x&trk=y&refId=z&trackingId=t#bolum"
    indeed = "https://tr.indeed.com/viewjob?jk=abc123&utm_medium=e"
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        h = match.headers
        first = only_entry(client.put(JOBS, headers=h, json=panel_body(url=tracked)))
        both = client.put(JOBS, headers=h, json=panel_body(url=indeed)).json()["jobs"]
        same = client.put(JOBS, headers=h, json=panel_body(url=URL + "#baska")).json()["jobs"]
        plain = client.put(JOBS, headers=h, json=panel_body(url="http://www.kariyer.net/is-ilani/1"))

    assert first["url"] == URL
    assert {job["url"] for job in both} == {URL, "https://tr.indeed.com/viewjob?jk=abc123"}
    assert len(same) == 2  # the two forms of one posting are one entry
    assert plain.status_code == 422


@pytest.mark.parametrize(
    ("url", "source"),
    [
        ("https://tr.linkedin.com/jobs/view/123", "linkedin.com"),
        ("https://www.isyeri.com.tr/ilan/1", "isyeri.com.tr"),
        ("https://10.0.0.1/ilan", "unknown"),
    ],
)
def test_f3_ac7_the_source_is_the_main_domain_of_the_link(
    url: str, source: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        entry = only_entry(client.put(JOBS, headers=match.headers, json=panel_body(url=url)))
    assert entry["source"] == source


# --- AC-8 ---------------------------------------------------------------------------------------


def test_f3_ac8_an_entry_is_removed_by_its_id_and_never_by_someone_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.test_auth_api import seed, token_for

    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    other = {"Authorization": f"Bearer {token_for(seed(match.settings, 'can_yalin_b'))}"}
    with TestClient(match.app, raise_server_exceptions=False) as client:
        h = match.headers
        entry = only_entry(client.put(JOBS, headers=h, json=panel_body()))
        job_id = entry["id"]
        theirs = client.get(JOBS, headers=other).json()["jobs"]
        their_delete = client.delete(f"{JOBS}/{job_id}", headers=other)
        still_mine = client.get(JOBS, headers=h).json()["jobs"]
        malformed = client.delete(f"{JOBS}/xyz", headers=h)
        unknown = client.delete(f"{JOBS}/{'0' * 16}", headers=h)
        mine_delete = client.delete(f"{JOBS}/{job_id}", headers=h)

    assert theirs == []
    assert their_delete.status_code == 200 and their_delete.json()["jobs"] == []
    assert [job["id"] for job in still_mine] == [job_id]
    assert malformed.status_code == 422
    assert unknown.status_code == 200 and len(unknown.json()["jobs"]) == 1
    assert mine_delete.status_code == 200 and mine_delete.json()["jobs"] == []
    assert mine_delete.headers["Cache-Control"] == "no-store"


def test_f3_ac8_the_new_route_takes_an_id_never_a_link_in_its_path() -> None:
    from app.api.routes.vault import router

    paths = [getattr(route, "path", "") for route in router.routes]
    by_id = [path for path in paths if path.startswith("/api/v1/vault/jobs/")]
    assert set(by_id) == {"/api/v1/vault/jobs/{job_id}"}


# --- AC-9 ---------------------------------------------------------------------------------------


def test_f3_ac9_a_list_saved_before_f3_still_opens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from app.core.database import Database
    from app.db.repositories import VaultRepository
    from app.schemas.accounts import VaultItemWrite
    from app.services.vault.sealer import Sealer
    from tests.test_vault import VAULT_KEY

    old = {
        "jobs": [
            {
                "url": URL,
                "title": "Veri Analisti Stajyeri",
                "company": "Örnek Veri A.Ş.",
                "place": "İstanbul",
                "score": 80,
                "color_code": "GREEN",
                "status": "liked",
                "saved_at": "2026-12-10T09:00:00Z",
                "applied_at": None,
            }
        ]
    }
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))

    async def plant() -> None:
        database = Database(match.settings)
        try:
            async with database.session() as session:
                items = VaultRepository(session)
                sealed = Sealer(VAULT_KEY).seal(json.dumps(old).encode())
                await items.put(VaultItemWrite(user_id=match.user_id, kind="jobs", sealed=sealed))
                await items.commit()
        finally:
            await database.dispose()

    asyncio.run(plant())
    with TestClient(match.app, raise_server_exceptions=False) as client:
        entry = only_entry(client.get(JOBS, headers=match.headers))

    assert entry["analysis"] is None
    assert entry["source"] == "kariyer.net"
    assert entry["id"] == hashlib.sha256(URL.encode()).hexdigest()[:16]


# --- AC-11 --------------------------------------------------------------------------------------


def test_f3_ac11_the_logs_hold_no_link_source_title_or_requirement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with caplog.at_level(logging.DEBUG), TestClient(match.app) as client:
        h = match.headers
        entry = only_entry(client.put(JOBS, headers=h, json=panel_body()))
        client.get(JOBS, headers=h)
        client.put(JOBS, headers=h, json=_card("applied"))
        client.delete(f"{JOBS}/{entry['id']}", headers=h)

    text = caplog.text
    for secret in (
        "kariyer.net",
        "is-ilani",
        "Veri Analisti Stajyeri",
        "Örnek Veri",
        "Power BI",
        "Power Query",
        "İngilizce",
    ):
        assert secret not in text, secret


# --- AC-12 --------------------------------------------------------------------------------------


def test_f3_ac12_withdrawing_consent_takes_the_saved_snapshots_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        saved = client.put(JOBS, headers=match.headers, json=panel_body())
        withdrawn = client.delete("/api/v1/consent/me", headers=match.headers)
        exported = client.get(EXPORT, headers=match.headers).json()

    assert saved.status_code == 200, saved.text
    assert withdrawn.status_code in (200, 204)
    assert exported["saved_jobs"] == []
