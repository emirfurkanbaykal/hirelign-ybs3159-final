"""POST /api/v1/match/analyze and /optimize: the whole chain, model and embeddings faked."""

import io
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from app.core.llm import (
    LLMConfigurationError,
    LLMError,
    LLMParsingError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from app.core.llm.errors import LLMRateLimitError
from app.core.logging_config import configure_logging
from app.schemas.cv import CV
from tests.disk_guard import forbid_disk_writes
from tests.match_helpers import (
    ANALYZE,
    COMPANY,
    FRONTEND_JOB_TEXT,
    GOOD_JOB_TEXT,
    MARKER,
    OPTIMIZE,
    YELLOW_JOB_TEXT,
    MatchApp,
    analyze_body,
    cv_json,
    failing_at,
    frontend_answer,
    make_match_app,
    model_answers,
    yellow_answer,
)
from tests.optimization_samples import answer_dict, poisoned_answer, sample_cv


@contextmanager
def watch_logs() -> Iterator[io.StringIO]:
    """The log as the application really writes it (through its PII-free handler)."""
    buffer = io.StringIO()
    configure_logging("DEBUG", stream=buffer)
    try:
        yield buffer
    finally:
        configure_logging("INFO")


def usage_rows(tmp_path: Path) -> list[dict[str, object]]:
    with sqlite3.connect(tmp_path / "app.db") as connection:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute("SELECT * FROM usage_logs ORDER BY id")]


def database_bytes(tmp_path: Path) -> bytes:
    return b"".join(path.read_bytes() for path in sorted(tmp_path.glob("app.db*")))


def call(match: MatchApp, path: str, body: dict[str, object], *, token: bool = True) -> Response:
    headers = match.headers if token else {}
    with TestClient(match.app, raise_server_exceptions=False) as client:
        answer: Response = client.post(path, json=body, headers=headers)
    return answer


def analyze(match: MatchApp, job_text: str = GOOD_JOB_TEXT) -> Response:
    return call(match, ANALYZE, analyze_body(job_text))


def optimize_body(job: dict[str, object], **more: object) -> dict[str, object]:
    return {"cv": cv_json(), "job": job, "company_name": COMPANY} | more


def whole_flow(match: MatchApp) -> tuple[Response, Response]:
    """Analyze, then optimize with the job exactly as analyze returned it (one client session)."""
    with TestClient(match.app, raise_server_exceptions=False) as client:
        first = client.post(ANALYZE, json=analyze_body(), headers=match.headers)
        job = first.json()["job"] if first.status_code == 200 else {}
        second = client.post(OPTIMIZE, json=optimize_body(job), headers=match.headers)
    return first, second


# === AC1: analyze ===================================================================


@pytest.mark.usefixtures("documented_formula")
def test_analyze_gives_the_job_the_score_with_its_gaps_and_the_traffic_light(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)

    response = call(match, ANALYZE, analyze_body())

    body = response.json()
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert set(body) == {"job", "scoring", "decision", "optimization_allowed"}
    assert body["job"]["job_title"] == "Senior Backend Developer"
    assert body["job"]["mandatory_skills"] == ["Python", "FastAPI", "PostgreSQL", "Docker"]
    assert body["scoring"]["score"] == 80 and body["decision"]["status"] == "APPROVED"
    assert [g["requirement"] for g in body["scoring"]["breakdown"]["gaps"]] == ["Kubernetes", "AWS"]
    assert body["optimization_allowed"] is True and body["decision"]["color_code"] == "GREEN"


def test_with_the_settings_in_use_two_missing_extras_take_the_job_out_of_the_green(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same job is 80 by the documented formula; the tailored CV stays open."""
    body = analyze(make_match_app(tmp_path, monkeypatch)).json()

    scoring = body["scoring"]
    assert scoring["score"] == 66 and scoring["breakdown"]["preferred_penalty"] == 14
    assert body["decision"]["color_code"] == "YELLOW" and body["optimization_allowed"] is True


def test_analyze_asks_the_model_once_to_read_the_posting_and_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)

    analyze(match)

    assert match.llm.calls == ["JobPostingExtraction"]  # the skills are in the dictionary
    assert len(match.embeddings.calls) == 1  # one batch of embeddings for all the requirements


def test_a_poor_match_is_red_with_its_missing_skills_and_may_still_be_optimized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch, model_answers(job=frontend_answer()))

    body = analyze(match, FRONTEND_JOB_TEXT).json()

    assert body["decision"]["status"] == "LOCKED" and body["optimization_allowed"] is True
    assert body["scoring"]["missing_critical_skills"] == ["React", "TypeScript", "CSS", "GraphQL"]


@pytest.mark.usefixtures("documented_formula")
def test_yellow_is_open_with_a_warning_even_though_the_green_flag_is_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch, model_answers(job=yellow_answer()))

    body = analyze(match, YELLOW_JOB_TEXT).json()

    assert body["decision"]["status"] == "WARNING_ACTIVE" and 65 <= body["scoring"]["score"] <= 79
    assert body["optimization_allowed"] is True
    assert body["decision"]["optimization_unlocked"] is False  # green alone: do not use it


# === AC2 and AC3: optimize ==========================================================


def test_optimize_runs_the_whole_chain_and_returns_everything_in_one_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)

    first, second = whole_flow(match)

    body = second.json()
    outcome = body["outcome"]
    assert second.status_code == 200 and second.headers["cache-control"] == "no-store"
    assert set(body) == {"decision", "outcome"} and set(outcome) >= {"cv", "tailoring", "baseline"}
    assert outcome["tailoring"]["status"] == "optimized" and outcome["tailoring"]["attempts"] == 1
    assert (
        outcome["baseline"]["score"]
        == first.json()["scoring"]["score"]
        == body["decision"]["score"]
    )
    assert outcome["uplift"]["optimized_score"] >= outcome["uplift"]["original_score"]
    assert (
        outcome["cover_letter"]["status"] == "generated"
        and COMPANY in outcome["cover_letter"]["letter"]["content"]
    )
    assert CV.model_validate(outcome["cv"])  # a CV of the S1-2 schema
    assert match.llm.calls == ["JobPostingExtraction", "OptimizedCV", "CoverLetterDraft"]


def test_the_optimized_cv_says_nothing_the_original_did_not(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)
    original = sample_cv()

    _, second = whole_flow(match)

    optimized = CV.model_validate(second.json()["outcome"]["cv"])
    assert optimized.contact == original.contact and optimized.education == original.education
    assert [job.company for job in optimized.work_experience] == [
        j.company for j in original.work_experience
    ]


@pytest.mark.usefixtures("documented_formula")
def test_optimize_works_in_the_yellow_band(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    match = make_match_app(tmp_path, monkeypatch, model_answers(job=yellow_answer()))
    with TestClient(match.app) as client:
        job = client.post(
            ANALYZE, json=analyze_body(YELLOW_JOB_TEXT), headers=match.headers
        ).json()["job"]
        answer = client.post(OPTIMIZE, json=optimize_body(job), headers=match.headers)

    assert answer.status_code == 200 and answer.json()["decision"]["status"] == "WARNING_ACTIVE"
    assert answer.json()["outcome"]["tailoring"]["status"] == "optimized"


def test_optimize_works_in_the_red_band_and_adds_no_missing_skill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch, model_answers(job=frontend_answer()))
    with TestClient(match.app) as client:
        analysis = client.post(
            ANALYZE, json=analyze_body(FRONTEND_JOB_TEXT), headers=match.headers
        ).json()
        answer = client.post(OPTIMIZE, json=optimize_body(analysis["job"]), headers=match.headers)

    assert analysis["decision"]["status"] == "LOCKED" and analysis["optimization_allowed"] is True
    assert answer.status_code == 200, answer.text
    assert answer.json()["decision"]["status"] == "LOCKED"
    skills = " ".join(answer.json()["outcome"]["cv"]["skills"]["technical_skills"]).casefold()
    for missing in analysis["scoring"]["missing_critical_skills"]:
        assert missing.casefold() not in skills, missing


@pytest.mark.parametrize(
    "forged",
    [
        {"score": 95},
        {"baseline_score": 95},
        {"decision": {"score": 95, "status": "APPROVED"}},
        {"analysis": {"scoring": {"score": 95}}},
        {"optimization_allowed": True},
    ],
)
def test_a_score_sent_by_the_client_is_not_accepted_and_cannot_open_the_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, forged: dict[str, object]
) -> None:
    match = make_match_app(tmp_path, monkeypatch, model_answers(job=frontend_answer()))
    with TestClient(match.app) as client:
        job = client.post(
            ANALYZE, json=analyze_body(FRONTEND_JOB_TEXT), headers=match.headers
        ).json()["job"]
        answer = client.post(OPTIMIZE, json=optimize_body(job, **forged), headers=match.headers)

    assert answer.status_code == 422 and answer.json()["code"] == "request_validation_error"


def test_when_the_model_cannot_give_a_clean_answer_the_reply_is_the_original_cv_not_a_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """AC3: the validator loop fails after its attempts: a safe fallback, a warning, a 200."""
    poisoned = [answer_dict(poisoned_answer(sample_cv()))]  # invents Docker and Kafka: every time
    match = make_match_app(tmp_path, monkeypatch, model_answers(tailor=poisoned))

    _, second = whole_flow(match)

    outcome = second.json()["outcome"]
    assert second.status_code == 200
    assert outcome["tailoring"]["status"] == "fallback"
    assert outcome["tailoring"]["fallback_reason"] == "hallucination"
    assert outcome["tailoring"]["warning"] and outcome["tailoring"]["attempts"] >= 2
    assert (
        CV.model_validate(outcome["cv"]) == sample_cv()
    )  # exactly what was sent, nothing rejected
    assert outcome["uplift"] is None and outcome["cover_letter"] is None
    assert match.llm.calls.count("OptimizedCV") == outcome["tailoring"]["attempts"]


# === the AI failing: one clean 503 ==================================================


FAILURES: list[tuple[str, BaseException]] = [
    ("unavailable", LLMUnavailableError("upstream said 502 Bad Gateway: SECRET-PROVIDER-TEXT")),
    ("timeout", LLMTimeoutError("upstream said 504 Gateway Timeout: SECRET-PROVIDER-TEXT")),
    ("rate limited", LLMRateLimitError("429 SECRET-PROVIDER-TEXT")),
    ("a provider error", LLMError("SECRET-PROVIDER-TEXT")),
]


@pytest.mark.parametrize(("label", "error"), FAILURES, ids=[label for label, _ in FAILURES])
@pytest.mark.parametrize("stage", ["job", "tailor", "letter"])
def test_whatever_the_ai_provider_does_the_client_gets_one_clean_503(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, label: str, error: Exception, stage: str
) -> None:
    match = make_match_app(tmp_path, monkeypatch, failing_at(stage, error))

    with watch_logs() as log:
        first, second = whole_flow(match)

    answer = first if stage == "job" else second
    assert answer.status_code == 503, label
    assert answer.json()["code"] == "llm_unavailable" and answer.headers["retry-after"] == "30"
    assert (
        answer.json()["error"]
        == "The AI service is temporarily unavailable. Please try again in a moment."
    )
    assert "SECRET-PROVIDER-TEXT" not in answer.text + log.getvalue()
    assert "Traceback" not in answer.text + log.getvalue()


def test_an_unusable_answer_is_not_an_outage_and_each_stage_handles_it_cleanly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The model answered, but not usably: reading the posting says so (502), the rest fall back."""
    bad = LLMParsingError("SECRET-PROVIDER-TEXT")
    for name in "abc":
        (tmp_path / name).mkdir()
    reading = make_match_app(tmp_path / "a", monkeypatch, failing_at("job", bad))
    tailoring = make_match_app(tmp_path / "b", monkeypatch, failing_at("tailor", bad))
    letter = make_match_app(tmp_path / "c", monkeypatch, failing_at("letter", bad))

    first, _ = whole_flow(reading)
    _, second = whole_flow(tailoring)
    _, third = whole_flow(letter)

    assert (first.status_code, first.json()["code"]) == (502, "job_posting_extraction_failed")
    assert (
        second.status_code == 200 and second.json()["outcome"]["tailoring"]["status"] == "fallback"
    )
    assert second.json()["outcome"]["tailoring"]["fallback_reason"] == "invalid_output"
    assert (
        third.status_code == 200 and third.json()["outcome"]["cover_letter"]["status"] == "fallback"
    )
    assert "SECRET-PROVIDER-TEXT" not in first.text + second.text + third.text


def test_a_failure_of_the_embedding_provider_is_the_same_clean_503(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)

    async def down(texts: object) -> object:
        raise LLMUnavailableError("embedding service said 502 SECRET-PROVIDER-TEXT")

    match.embeddings.embed = down  # type: ignore[method-assign,assignment]

    answer = analyze(match)

    assert (answer.status_code, answer.json()["code"]) == (503, "llm_unavailable")
    assert "SECRET-PROVIDER-TEXT" not in answer.text


def test_a_rejected_credential_stays_a_500_with_a_fixed_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(
        tmp_path, monkeypatch, model_answers(job=LLMConfigurationError("401 bad key SECRET-KEY"))
    )

    answer = analyze(match)

    assert (answer.status_code, answer.json()["code"]) == (500, "llm_configuration_error")
    assert "SECRET-KEY" not in answer.text and "administrator" in answer.json()["error"]


def test_a_bug_is_a_generic_500_that_repeats_nothing_of_the_cv_or_the_posting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch, model_answers(job=RuntimeError(f"boom {MARKER}")))

    with watch_logs() as log:
        answer = analyze(match)

    assert (answer.status_code, answer.json()["code"]) == (500, "internal_server_error")
    assert MARKER not in answer.text + log.getvalue() and "Traceback" not in log.getvalue()


def test_the_work_has_a_deadline_and_a_slow_model_is_the_same_clean_503(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch, delay=2.0, match_timeout_seconds=0.3)

    answer = analyze(match)

    assert (answer.status_code, answer.json()["code"]) == (503, "llm_unavailable")
    [row] = usage_rows(tmp_path)
    assert row["success"] == 0 and row["error_code"] == "llm_timeout"  # the real cause is logged


# === AC4: the cost goes to the database =============================================


def test_analyze_logs_one_usage_row_with_the_tokens_the_model_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)

    analyze(match)

    [row] = usage_rows(tmp_path)
    assert row["operation"] == "match_analyze" and row["success"] == 1 and row["error_code"] is None
    assert (
        str(row["user_id"]).replace("-", "") == match.user_id.hex and row["model"] == "fake-model"
    )
    assert (row["input_tokens"], row["output_tokens"]) == (900, 150)  # reading the posting
    assert isinstance(row["duration_ms"], int)


def test_optimize_logs_the_tokens_of_every_model_call_it_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)

    whole_flow(match)

    analyze_row, optimize_row = usage_rows(tmp_path)
    assert (analyze_row["operation"], optimize_row["operation"]) == (
        "match_analyze",
        "match_optimize",
    )
    assert (optimize_row["input_tokens"], optimize_row["output_tokens"]) == (2000 + 1200, 700 + 300)
    assert optimize_row["success"] == 1


def test_an_optimization_in_the_red_band_is_logged_as_a_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "red").mkdir()
    red = make_match_app(tmp_path / "red", monkeypatch, model_answers(job=frontend_answer()))
    with TestClient(red.app) as client:
        job = client.post(
            ANALYZE, json=analyze_body(FRONTEND_JOB_TEXT), headers=red.headers
        ).json()["job"]
        client.post(OPTIMIZE, json=optimize_body(job), headers=red.headers)

    analyze_row, optimize_row = usage_rows(tmp_path / "red")
    assert (optimize_row["success"], optimize_row["error_code"]) == (1, None)  # no band locks it


def test_the_usage_the_account_sees_is_the_sum_of_what_the_calls_cost(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)
    with TestClient(match.app) as client:
        job = client.post(ANALYZE, json=analyze_body(), headers=match.headers).json()["job"]
        client.post(OPTIMIZE, json=optimize_body(job), headers=match.headers)
        summary = client.get("/api/v1/usage/me", headers=match.headers).json()

    assert (
        summary["input_tokens"] == 900 + 2000 + 1200 and summary["output_tokens"] == 150 + 700 + 300
    )


def test_a_request_that_was_refused_before_any_work_is_not_an_operation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)

    call(match, ANALYZE, analyze_body(), token=False)
    call(match, ANALYZE, {"cv": {}, "job_text": ""})
    call(match, OPTIMIZE, {"cv": cv_json()})

    assert usage_rows(tmp_path) == []


# === who may ask, and what may be sent ==============================================


@pytest.mark.parametrize("path", [ANALYZE, OPTIMIZE])
def test_both_endpoints_need_a_token_and_judge_it_before_the_shape_of_the_body(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    match = make_match_app(tmp_path, monkeypatch)

    good_shape = call(
        match, path, analyze_body() if path == ANALYZE else optimize_body({}), token=False
    )
    bad_shape = call(match, path, {"nonsense": True}, token=False)

    for answer in (good_shape, bad_shape):
        assert (answer.status_code, answer.json()["code"]) == (401, "not_authenticated")
        assert answer.headers["www-authenticate"] == "Bearer"
    assert match.llm.calls == [] and match.embeddings.calls == []


@pytest.mark.parametrize(
    "body",
    [
        {"job_text": GOOD_JOB_TEXT},  # no CV
        {"cv": {"work_experience": "not a list"}, "job_text": GOOD_JOB_TEXT},
        {"cv": cv_json(), "job_text": ""},
        {"cv": cv_json()},
        analyze_body() | {"language": "de"},
        analyze_body() | {"extra": 1},
        analyze_body() | {"job_text": 5},
    ],
)
def test_a_body_that_is_not_an_analyze_request_is_a_422_that_repeats_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: dict[str, object]
) -> None:
    match = make_match_app(tmp_path, monkeypatch)

    answer = call(match, ANALYZE, body)

    assert (answer.status_code, answer.json()["code"]) == (422, "request_validation_error")
    assert match.llm.calls == [] and "work_experience" not in answer.text.replace(
        "cv.work_experience", ""
    )


@pytest.mark.parametrize(
    ("job_text", "job_answer", "code"),
    [
        ("Hi", None, "job_posting_text_too_short"),
        (
            "Ayşe likes long walks on the beach and baking bread on sundays. " * 4,
            {"is_job_posting": False},
            "job_posting_not_a_job_posting",
        ),
    ],
)
def test_a_text_that_is_not_a_job_posting_is_a_422_with_its_own_code(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    job_text: str,
    job_answer: dict[str, object] | None,
    code: str,
) -> None:
    match = make_match_app(
        tmp_path, monkeypatch, model_answers(job=job_answer) if job_answer else model_answers()
    )

    answer = analyze(match, job_text)

    assert (answer.status_code, answer.json()["code"]) == (422, code)


def test_the_job_of_optimize_is_checked_against_its_schema(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)

    answer = call(match, OPTIMIZE, optimize_body({"job_title": "x", "mandatory_skills": "Python"}))

    assert answer.status_code == 422 and match.llm.calls == []


# === zero disk, zero retention ======================================================


def test_nothing_is_written_to_disk_and_nothing_of_the_cv_reaches_the_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)
    body = analyze_body() | {"cv": cv_json(summary=f"Backend developer. {MARKER}")}

    with TestClient(match.app) as client, forbid_disk_writes():
        first = client.post(ANALYZE, json=body, headers=match.headers)
        second = client.post(
            OPTIMIZE,
            json={"cv": body["cv"], "job": first.json()["job"], "company_name": COMPANY},
            headers=match.headers,
        )

    assert (first.status_code, second.status_code) == (200, 200)
    stored = database_bytes(tmp_path)
    for secret in (MARKER, "Backend developer", "Globex", COMPANY, "Initech", "FastAPI", "Python"):
        assert secret.encode() not in stored, secret


def test_a_second_request_is_not_helped_by_the_memory_of_the_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each request builds its own caches: nothing a CV contributed stays in the process."""
    match = make_match_app(tmp_path, monkeypatch)

    with TestClient(match.app) as client:
        client.post(ANALYZE, json=analyze_body(), headers=match.headers)
        client.post(ANALYZE, json=analyze_body(), headers=match.headers)

    assert (
        len(match.embeddings.calls) == 2 and match.embeddings.calls[0] == match.embeddings.calls[1]
    )


def test_no_text_of_the_cv_or_the_posting_is_in_the_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)
    body = analyze_body() | {"cv": cv_json(summary=f"Backend developer. {MARKER}")}

    with watch_logs() as log, TestClient(match.app) as client:
        first = client.post(ANALYZE, json=body, headers=match.headers)
        client.post(
            OPTIMIZE,
            json={"cv": body["cv"], "job": first.json()["job"], "company_name": COMPANY},
            headers=match.headers,
        )

    text = log.getvalue()
    assert (
        MARKER not in text
        and "Globex" not in text
        and "example.com" not in text
        and "Initech Labs" not in text
    )
    assert "Authorization" not in text and match.token not in text


# === the documentation ==============================================================


def test_both_endpoints_are_documented_with_their_models_security_and_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)

    with TestClient(match.app) as client:
        schema = client.get("/openapi.json").json()
        page = client.get("/docs")

    assert page.status_code == 200
    for path, request, reply in (
        (ANALYZE, "AnalyzeRequest", "AnalyzeResponse"),
        (OPTIMIZE, "OptimizeRequest", "OptimizeResponse"),
    ):
        operation = schema["paths"][path]["post"]
        assert operation["tags"] == ["match"] and operation["security"] and operation["summary"]
        assert operation["requestBody"]["content"]["application/json"]["schema"] == {
            "$ref": f"#/components/schemas/{request}"
        }
        assert operation["responses"]["200"]["content"]["application/json"]["schema"] == {
            "$ref": f"#/components/schemas/{reply}"
        }
        assert set(operation["responses"]) >= {"200", "401", "413", "422", "500", "503"}
    assert "optimization_locked" not in page.text + str(schema)


# === small things that are easy to get wrong ==============================================


@pytest.mark.parametrize("blank", ["", "   ", "\n\t"])
def test_a_blank_company_name_is_exactly_no_company_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, blank: str
) -> None:
    asked: dict[str, list[str]] = {}
    for name, company in (("blank", blank), ("none", None)):
        (tmp_path / name).mkdir()
        match = make_match_app(tmp_path / name, monkeypatch)
        with TestClient(match.app) as client:
            job = client.post(ANALYZE, json=analyze_body(), headers=match.headers).json()["job"]
            answer = client.post(
                OPTIMIZE, json=optimize_body(job, company_name=company), headers=match.headers
            )
        assert answer.status_code == 200
        asked[name] = [said for what, said in match.llm.prompts if what == "CoverLetterDraft"]

    assert asked["blank"] == asked["none"]  # the model was told the same thing


def test_the_gate_and_the_pipeline_share_one_embedding_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The score is worked out before the pipeline and again inside it: the second time is free."""
    match = make_match_app(tmp_path, monkeypatch)
    with TestClient(match.app) as client:
        job = client.post(ANALYZE, json=analyze_body(), headers=match.headers).json()["job"]
        asked_by_analyze = len(match.embeddings.calls)
        client.post(OPTIMIZE, json=optimize_body(job), headers=match.headers)

    assert len(match.embeddings.calls) - asked_by_analyze == 1  # one request, one batch


def test_the_company_name_and_the_language_reach_the_cover_letter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch)
    with TestClient(match.app) as client:
        job = client.post(ANALYZE, json=analyze_body(), headers=match.headers).json()["job"]
        answer = client.post(
            OPTIMIZE, json=optimize_body(job, language="en"), headers=match.headers
        ).json()

    letter = answer["outcome"]["cover_letter"]
    assert letter["status"] == "generated" and COMPANY in letter["letter"]["content"]
    assert answer["decision"]["user_message"] != ""


def test_the_language_chooses_the_language_of_the_messages_in_both_endpoints(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    messages: dict[str, dict[str, str]] = {}
    for language in ("tr", "en"):
        (tmp_path / language).mkdir()
        match = make_match_app(tmp_path / language, monkeypatch)
        with TestClient(match.app) as client:
            analysis = client.post(
                ANALYZE, json=analyze_body(language=language), headers=match.headers
            ).json()
            outcome = client.post(
                OPTIMIZE,
                json=optimize_body(analysis["job"], language=language),
                headers=match.headers,
            ).json()
        messages[language] = {
            "analyze decision": analysis["decision"]["user_message"],
            "analyze rationale": analysis["scoring"]["rationale"],
            "optimize decision": outcome["decision"]["user_message"],
            "optimize rationale": outcome["outcome"]["baseline"]["rationale"],
        }

    for what in messages["tr"]:
        assert messages["tr"][what] != messages["en"][what], what
    assert messages["en"]["analyze decision"] == messages["en"]["optimize decision"]


def test_the_company_name_is_given_to_the_model_that_writes_the_letter_and_only_when_it_is_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: dict[str, list[str]] = {}
    for name, company in (("with", "Initech Holdings"), ("without", None)):
        (tmp_path / name).mkdir()
        match = make_match_app(tmp_path / name, monkeypatch)
        with TestClient(match.app) as client:
            job = client.post(ANALYZE, json=analyze_body(), headers=match.headers).json()["job"]
            client.post(
                OPTIMIZE, json=optimize_body(job, company_name=company), headers=match.headers
            )
        asked[name] = [said for what, said in match.llm.prompts if what == "CoverLetterDraft"]

    assert asked["with"] and all("Initech Holdings" in said for said in asked["with"])
    assert asked["without"] and not any("Initech Holdings" in said for said in asked["without"])


# === the judge, through the whole chain (S6-3) =========================================

BROAD_JOB_TEXT = (
    "Computer Vision Engineer\n\nRequirements\n- Python\n- Image-based AI systems\n\n"
    "We build inspection software for factories and we need someone who knows the field well "
    "enough to own a system from the first prototype to the production line."
)


def broad_answer() -> dict[str, object]:
    from tests.job_samples import posting_answer

    return posting_answer(
        title="Computer Vision Engineer", mandatory=["Python", "Image-based AI systems"]
    )


def test_a_specific_cv_skill_meets_a_broad_requirement_through_the_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.schemas.requirement_judgment import RequirementVerdictBatch

    answers = model_answers(job=broad_answer())
    answers[RequirementVerdictBatch] = [
        {"verdicts": [{"requirement": "Image-based AI systems", "skill": "FastAPI"}]}
    ]
    app = make_match_app(tmp_path, monkeypatch, answers)

    with TestClient(app.app) as client:
        response = client.post(ANALYZE, json=analyze_body(BROAD_JOB_TEXT), headers=app.headers)

    assert response.status_code == 200, response.text
    scoring = response.json()["scoring"]
    assert scoring["missing_critical_skills"] == []
    assert scoring["breakdown"]["judge_matched"] == 1
    assert scoring["score"] == 100 and response.json()["decision"]["color_code"] == "GREEN"
    assert "RequirementVerdictBatch" in app.llm.calls


def test_a_model_that_declines_leaves_the_requirement_missing_through_the_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = make_match_app(tmp_path, monkeypatch, model_answers(job=broad_answer()))

    with TestClient(app.app) as client:
        response = client.post(ANALYZE, json=analyze_body(BROAD_JOB_TEXT), headers=app.headers)

    scoring = response.json()["scoring"]
    assert scoring["missing_critical_skills"] == ["Image-based AI systems"]
    assert scoring["breakdown"]["judge_matched"] == 0


def test_the_judge_can_be_switched_off(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = make_match_app(
        tmp_path, monkeypatch, model_answers(job=broad_answer()), match_judge_enabled=False
    )

    with TestClient(app.app) as client:
        client.post(ANALYZE, json=analyze_body(BROAD_JOB_TEXT), headers=app.headers)

    assert "RequirementVerdictBatch" not in app.llm.calls
