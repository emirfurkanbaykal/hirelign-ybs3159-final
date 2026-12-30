"""Shared pieces of the saved-CV tests (F1, F2): a fictional CV, and an app that has a vault.

Every name, company and link is fictional: the candidate is Can Yalin, the companies are
"Ornek ... A.S." and the addresses end in ornek.com.
"""

import sqlite3
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.schemas.cv import CV
from app.schemas.cv_extraction import CVExtraction
from tests.cv_samples import extraction_answer
from tests.match_helpers import MatchApp, make_match_app, model_answers

VAULT_KEY = "_BHXQVih13E0qlcbjtfAwYUBUw8OYUll9kK5kEwuM9s="
SAVED_CV = "/api/v1/vault/cv"
CONSENT = "/api/v1/consent/me"
ANALYZE_MINE = "/api/v1/match/analyze-mine"

CAN_EMAIL = "can.yalin@ornek.com"
CAN_PHONE = "+90 555 000 00 00"
CAN_LINKEDIN = "https://www.linkedin.com/in/can-yalin-ornek"
CAN_PROJECT_URL = "https://github.com/can-yalin-ornek/tahmin"
CAN_SUMMARY = "Veri analizi ve raporlama alanında iki yıllık deneyime sahip analist."
REFERENCE_NAME = "Elif Örnek"
REFERENCE_EMAIL = "elif.ornek@ornek.com"

CAN_TEXT = f"""\
Can Yalın
Veri Analisti | İstanbul, Türkiye
{CAN_EMAIL} | {CAN_PHONE}
{CAN_LINKEDIN}

ÖZET
{CAN_SUMMARY}

DENEYİM
Veri Analisti Stajyeri - Örnek Veri A.Ş. (2023-06 - 2023-09)
• Python ile haftalık satış raporlarını otomatikleştirdi.
• SQL sorgularıyla müşteri kaybı analizini hazırladı.

Veri Analisti - Örnek Analitik A.Ş. (2024-01 - Devam ediyor)
• Docker ile veri hattı servislerini paketledi.
• Yönetim panosu için aylık göstergeleri hazırladı.

PROJELER
Satış Tahmin Panosu
Örnek bir perakende veri kümesiyle haftalık satış tahmini yaptı.
{CAN_PROJECT_URL}
• Pandas ile veri temizleme adımlarını yazdı.

EĞİTİM
Örnek Üniversitesi - Endüstri Mühendisliği, Lisans (2019 - 2023)
• Bölüm üçüncüsü olarak mezun oldu.

YETENEKLER
Python, SQL, Pandas, Docker
Takım çalışması

DİLLER
Türkçe (Anadil), English (B2)

REFERANSLAR
{REFERENCE_NAME} - Örnek Veri A.Ş. - {REFERENCE_EMAIL}
"""

BULLET_SQL = "SQL sorgularıyla müşteri kaybı analizini hazırladı."
BULLET_PANEL = "Yönetim panosu için aylık göstergeleri hazırladı."
BULLET_DEGREE = "Bölüm üçüncüsü olarak mezun oldu."


def can_payload() -> dict[str, Any]:
    """What a perfect reading of ``CAN_TEXT`` looks like (the scripted answer of the model)."""
    return {
        "contact": {
            "full_name": "Can Yalın",
            "email": CAN_EMAIL,
            "phone": CAN_PHONE,
            "location": "İstanbul, Türkiye",
            "linkedin_url": CAN_LINKEDIN,
        },
        "summary": CAN_SUMMARY,
        "education": [
            {
                "institution": "Örnek Üniversitesi",
                "degree": "Lisans",
                "field_of_study": "Endüstri Mühendisliği",
                "start_date": "2019",
                "end_date": "2023",
                "highlights": [BULLET_DEGREE],
            }
        ],
        "work_experience": [
            {
                "company": "Örnek Veri A.Ş.",
                "job_title": "Veri Analisti Stajyeri",
                "start_date": "2023-06",
                "end_date": "2023-09",
                "bullet_points": [
                    "Python ile haftalık satış raporlarını otomatikleştirdi.",
                    BULLET_SQL,
                ],
            },
            {
                "company": "Örnek Analitik A.Ş.",
                "job_title": "Veri Analisti",
                "start_date": "2024-01",
                "end_date": "Present",
                "bullet_points": ["Docker ile veri hattı servislerini paketledi.", BULLET_PANEL],
            },
        ],
        "skills": {
            "technical_skills": ["Python", "SQL", "Pandas", "Docker"],
            "soft_skills": ["Takım çalışması"],
        },
        "projects": [
            {
                "name": "Satış Tahmin Panosu",
                "description": "Örnek bir perakende veri kümesiyle haftalık satış tahmini yaptı.",
                "url": CAN_PROJECT_URL,
                "bullet_points": ["Pandas ile veri temizleme adımlarını yazdı."],
            }
        ],
        "languages": [
            {"name": "Türkçe", "proficiency": "Anadil"},
            {"name": "English", "proficiency": "B2"},
        ],
        "references": [
            {
                "name": REFERENCE_NAME,
                "organization": "Örnek Veri A.Ş.",
                "email": REFERENCE_EMAIL,
            }
        ],
    }


def can_cv() -> CV:
    return CV.model_validate(can_payload())


def make_evidence_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    consent: bool = True,
    vault_key: bool = True,
    job: dict[str, Any] | None = None,
    **settings_update: object,
) -> MatchApp:
    """The real application; the model reads Can Yalin's CV (and the posting in ``job``)."""
    answers = model_answers(job=job)
    answers[CVExtraction] = [extraction_answer(can_payload())]
    return make_match_app(
        tmp_path,
        monkeypatch,
        answers,
        consent=consent,
        vault_key=SecretStr(VAULT_KEY) if vault_key else None,
        **settings_update,  # type: ignore[arg-type]
    )


def make_bank(client: TestClient, match: MatchApp, cv: CV | None = None) -> dict[str, Any]:
    """Save the whole CV (Can Yalin's) in the account. Returns the version analyze-mine names."""
    from app.services.evidence.approval import bank_version

    kept = cv or can_cv()
    response = client.put(SAVED_CV, json=kept.model_dump(mode="json"), headers=match.headers)
    assert response.status_code == 200, response.text
    return {"version": bank_version(kept)}


def vault_kinds(folder: Path, user_id: uuid.UUID | None = None) -> list[str]:
    """The kinds of the vault rows on disk (read by a separate connection), sorted."""
    with sqlite3.connect(folder / "app.db") as connection:
        if user_id is None:
            rows = connection.execute("SELECT kind FROM vault_items").fetchall()
        else:
            rows = connection.execute(
                "SELECT kind FROM vault_items WHERE user_id = ?", (user_id.hex,)
            ).fetchall()
    return sorted(row[0] for row in rows)


def usage_operations(folder: Path) -> list[str]:
    with sqlite3.connect(folder / "app.db") as connection:
        rows = connection.execute("SELECT operation FROM usage_logs ORDER BY id").fetchall()
    return [row[0] for row in rows]


def mine_body(job_text: str | None = None, **changes: Any) -> dict[str, Any]:
    """The body of ``POST /match/analyze-mine``: the posting text, its main domain, the language."""
    from tests.match_helpers import GOOD_JOB_TEXT

    body: dict[str, Any] = {
        "job_text": GOOD_JOB_TEXT if job_text is None else job_text,
        "source_domain": "kariyer.net",
        "language": "en",
    }
    return body | changes


def model_calls(match: MatchApp) -> int:
    """How many times the scripted model has been asked so far (all kinds of questions)."""
    return len(match.llm.calls)
