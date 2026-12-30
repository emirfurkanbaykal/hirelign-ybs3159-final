"""F5 (kırmızı): the pure builders of the CRM events (spec/F5-SPEC.md §4, F5-AC-6 to F5-AC-12).

No database, no network. Every name is fictional (Can Yalın, "Örnek … A.Ş.").
"""

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest

from app.schemas.job_posting import JobPosting
from app.schemas.mine import (
    AnalyzeMineResponse,
    MineExperience,
    MineJob,
    MineRequirement,
)

USER = uuid.UUID("3f2a9c1e-7b4d-4e8a-9c2f-1a2b3c4d5e6f")
EVIDENCE_LINE = "Python ile haftalık satış raporlarını otomatikleştirdim."
TITLE = "Veri Analisti Stajyeri"
MOMENT = datetime(2026, 12, 21, 10, 0, 0, 123456, tzinfo=timezone.utc)


def requirement(
    name: str,
    *,
    kind: str = "mandatory",
    type: str = "skill",
    status: str = "missing",
    closest: str | None = None,
    loss: int = 5,
) -> MineRequirement:
    return MineRequirement.model_validate(
        {
            "requirement": name,
            "kind": kind,
            "type": type,
            "status": status,
            "closest": closest,
            "similarity": 1.0 if status == "matched" else 0.7 if closest else 0.1,
            "evidence": EVIDENCE_LINE if status == "matched" else None,
            "loss": 0 if status == "matched" else loss,
        }
    )


def response(
    requirements: list[MineRequirement], title: str | None = TITLE
) -> AnalyzeMineResponse:
    return AnalyzeMineResponse(
        schema_version=2,
        posting=JobPosting(),
        score=70,
        band="yellow",
        job=MineJob(title=title),
        requirements=requirements,
        experience=MineExperience(
            required_years=None, found_years=None, verified=False, multiplier=1.0, loss=0
        ),
        evidence_version="0123456789abcdef",
        cache_hit=False,
    )


def c7_response() -> AnalyzeMineResponse:
    return response(
        [
            requirement("Power BI", status="missing", loss=20),
            requirement("PowerBI", kind="preferred", status="near_miss", closest="Tableau"),
            requirement("Python", status="matched", closest="Python"),
            requirement("English", kind="preferred", type="language", status="missing"),
            requirement("Bilgisayar Mühendisliği", type="field_of_study", status="missing"),
            requirement(
                "SQL veya NoSQL",
                kind="preferred",
                type="options",
                status="near_miss",
                closest="SQL",
            ),
        ]
    )


# === F5-AC-6, 7, 8: name, source, event id ============================================


def test_the_crm_name_is_aday_and_the_first_eight_characters_of_the_id() -> None:
    from app.services.crm.events import crm_name

    assert crm_name(USER) == "Aday-3f2a9c1e"
    assert crm_name(uuid.UUID(int=0)) == "Aday-00000000"


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("kariyer.net", "kariyer.net"),
        ("www.kariyer.net", "kariyer.net"),
        ("tr.linkedin.com", "linkedin.com"),
        ("ornek.com.tr", "ornek.com.tr"),
        ("web", "web"),
        ("unknown", None),
    ],
)
def test_the_source_is_the_main_domain_or_web_or_nothing(
    given: str, expected: str | None
) -> None:
    from app.services.crm.events import crm_source

    chosen = crm_source(given)

    assert chosen == expected
    assert chosen is None or not any(mark in chosen for mark in "/:?@")


def test_the_activity_event_id_is_the_account_and_the_usage_log() -> None:
    from app.services.crm.events import activity_event_id

    made = activity_event_id(USER, 42)

    assert made == "3f2a9c1e-7b4d-4e8a-9c2f-1a2b3c4d5e6f_42"  # CRM v6 pattern [a-zA-Z0-9_-]
    assert made == activity_event_id(USER, 42) and len(made) <= 80
    assert activity_event_id(USER, 43) != made


# === F5-AC-9, 10: the summary of an analysis (C7) =====================================


def test_the_summary_sends_standard_skill_names_once_and_near_misses_as_missing() -> None:
    from app.services.crm.events import summarize

    summary = summarize(c7_response())

    assert summary.score == 70 and summary.target_position == TITLE
    assert summary.required == ("power bi", "python", "sql veya nosql")
    assert summary.missing == ("power bi", "sql veya nosql")
    flat = json.dumps(
        [summary.score, summary.target_position, list(summary.required), list(summary.missing)],
        ensure_ascii=False,
    )
    for absent in (EVIDENCE_LINE, "Tableau", "English", "Bilgisayar"):
        assert absent not in flat


def test_one_skill_name_has_one_form() -> None:
    from app.services.crm.events import crm_skill

    assert crm_skill("  Power   BI ") == "power bi"
    assert crm_skill("PowerBI") == crm_skill("power bi") == crm_skill("Power BI")
    assert crm_skill("Örnek Araç") == "örnek araç"


def test_the_summary_keeps_eighty_names_and_drops_a_name_longer_than_120() -> None:
    from app.services.crm.events import summarize

    long_name = "Örnek " + "a" * 115  # 121 characters
    many = [requirement(f"Örnek Araç {number:02d}") for number in range(85)]
    summary = summarize(response([requirement(long_name), *many]))

    assert len(long_name) == 121
    assert len(summary.required) == 80
    assert summary.required[0] == "örnek araç 00" and summary.required[-1] == "örnek araç 79"
    assert all(len(name) <= 120 for name in summary.required)
    assert set(summary.missing) <= set(summary.required)


def test_without_a_title_there_is_no_target_position() -> None:
    from app.services.crm.events import summarize

    assert summarize(response([requirement("Python")], title=None)).target_position is None


# === F5-AC-11: the body of an activity ================================================


def a_summary() -> Any:
    from app.services.crm.events import AnalysisSummary

    return AnalysisSummary(
        score=70, target_position=TITLE, required=("power bi", "python"), missing=("power bi",)
    )


def body(**changes: object) -> dict[str, Any]:
    from app.services.crm.events import activity_body

    values: dict[str, Any] = {
        "event_id": f"{USER}:42",
        "kind": "analysis",
        "success": True,
        "ms": 1200,
        "tokens": 900,
        "source": "kariyer.net",
        "summary": a_summary(),
        "occurred_at": MOMENT,
        "send_occurred_at": False,
    }
    values.update(changes)
    made: dict[str, Any] = activity_body(**values)
    return made


def test_a_successful_analysis_carries_the_score_and_the_skills() -> None:
    made = body()

    assert set(made) == {
        "event_id",
        "kind",
        "success",
        "trigger",
        "source",
        "ms",
        "tokens",
        "score",
        "target_position",
        "required",
        "missing",
    }
    assert made["trigger"] == "manual" and made["kind"] == "analysis" and made["success"] is True
    assert made["required"] == ["power bi", "python"] and made["missing"] == ["power bi"]
    assert made["score"] == 70 and made["target_position"] == TITLE
    assert "candidate_id" not in made
    json.dumps(made)  # it is plain JSON


def test_a_failed_analysis_carries_the_error_code_and_no_score() -> None:
    made = body(success=False, summary=None)

    # CRM v6 forbids extra fields and sets its own error mark from ``success`` (E129).
    assert set(made) == {"event_id", "kind", "success", "trigger", "source", "ms", "tokens"}
    assert made["success"] is False


def test_only_an_analysis_carries_a_score_and_every_trigger_is_manual() -> None:
    made = body(kind="cv", source="web")

    assert "score" not in made and "required" not in made and "missing" not in made
    assert made["trigger"] == "manual" and made["source"] == "web"


def test_no_source_means_no_source_field() -> None:
    assert "source" not in body(source=None)


def test_occurred_at_is_sent_in_utc_seconds_only_when_asked() -> None:
    turkey = timezone(timedelta(hours=3))
    later = datetime(2026, 12, 21, 13, 0, 0, tzinfo=turkey)

    assert "occurred_at" not in body()
    assert body(send_occurred_at=True)["occurred_at"] == "2026-12-21T10:00:00Z"
    assert body(send_occurred_at=True, occurred_at=later)["occurred_at"] == "2026-12-21T10:00:00Z"
    with pytest.raises(ValueError):
        body(send_occurred_at=True, occurred_at=datetime(2026, 12, 21, 10, 0, 0))


# === F5-AC-12: which operations are CRM kinds =========================================


def test_the_kinds_of_the_crm_are_those_of_the_plan() -> None:
    from app.services.crm.events import CRM_KINDS

    assert dict(CRM_KINDS) == {
        "match_analyze": "analysis",
        "cv_parse": "cv",
        "match_optimize": "opt",
        "interview_questions": "interview",
        "interview_feedback": "feedback",
    }
    for other in ("job_parse", "embedding", "cover_letter", "optimization", "pdf_render"):
        assert other not in CRM_KINDS


def test_the_career_body_uses_the_five_crm_v6_labels_and_none_has_no_event() -> None:
    from typing import get_args

    from app.schemas.career import CareerValue
    from app.services.crm.events import career_body
    from tests.crm_fake import CAREER_STATES

    statuses = get_args(CareerValue)
    assert {career_body(s)["state"] for s in statuses} == set(CAREER_STATES)  # type: ignore[index]
    assert career_body("seeking") == {"state": "İş arıyorum"}
    assert career_body(None) is None
