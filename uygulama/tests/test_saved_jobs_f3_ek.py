"""F3-T1 Gemini incelemesi sonrası ek testler (reports/F3-T1-gemini.md bulgu 3, 4, 5).

Kurgusal veri: "Örnek Veri A.Ş.", Kariyer.net biçiminde uydurma bağlantılar.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.schemas import vault as vault_schemas
from tests.test_jobs import FakeHttp
from tests.test_saved_jobs_f3 import JOBS, panel_body
from tests.test_vault import vault_app

pytestmark = pytest.mark.usefixtures("documented_formula")

OLD_URL = "https://www.kariyer.net/is-ilani/ornek-veri-a-s-eski-ilan-1"


def test_a_blank_title_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        assert client.put(JOBS, headers=match.headers, json=panel_body()).status_code == 200
        reply = client.put(JOBS, headers=match.headers, json=panel_body(title="   "))
    assert reply.status_code == 422


def test_a_label_change_without_a_snapshot_keeps_the_old_score(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    card = {"url": OLD_URL, "title": "Veri Analisti", "company": "Örnek Veri A.Ş."}
    with TestClient(match.app, raise_server_exceptions=False) as client:
        first = client.put(JOBS, headers=match.headers, json=card | {"score": 70})
        assert first.status_code == 200, first.text
        relabel = client.put(JOBS, headers=match.headers, json=card | {"status": "applied"})
    assert relabel.status_code == 200, relabel.text
    entry = relabel.json()["jobs"][0]
    assert entry["status"] == "applied"
    assert entry["score"] == 70


def test_at_the_limit_a_new_hidden_entry_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(vault_schemas, "MAX_SAVED_JOBS", 2)
    import app.services.vault.service as service

    monkeypatch.setattr(service, "MAX_SAVED_JOBS", 2)
    match = vault_app(tmp_path, monkeypatch, FakeHttp({}))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        for n in (1, 2):
            card = {"url": f"{OLD_URL}{n}", "title": f"İlan {n}", "status": "liked"}
            assert client.put(JOBS, headers=match.headers, json=card).status_code == 200
        new = {"url": f"{OLD_URL}9", "title": "Yeni ilan", "status": "hidden"}
        reply = client.put(JOBS, headers=match.headers, json=new)
    assert reply.status_code == 200, reply.text
    urls = [job["url"] for job in reply.json()["jobs"]]
    assert f"{OLD_URL}9" in urls
    assert len(urls) == 2
