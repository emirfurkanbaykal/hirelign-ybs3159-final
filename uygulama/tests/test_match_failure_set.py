"""The same CV and the same posting give the same score every time (S8-1), through the whole API.

The page showed 40, 0, 27, 98 and 79 for one CV and one posting: the model read the posting a little
differently on each run. Here the fake model is made to do exactly that (a different reading each
time it is asked), and the application must answer the same on every run.
"""

import io
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from app.core.config import Settings
from app.core.logging_config import configure_logging
from app.schemas.job_posting_extraction import JobPostingExtraction
from tests.job_samples import english_posting_answer, posting_answer
from tests.match_failures import NEAR_MATCHES
from tests.match_helpers import (
    ANALYZE,
    GOOD_JOB_TEXT,
    MARKER,
    MatchApp,
    analyze_body,
    cv_json,
    make_match_app,
    model_answers,
)
from tests.optimization_samples import sample_cv

FIRST_READING = english_posting_answer()  # 4 mandatory, 2 preferred
SECOND_READING = posting_answer(  # the same posting read another way: everything is required
    title="Senior Backend Developer",
    mandatory=["Python", "FastAPI", "PostgreSQL", "Docker", "Kubernetes", "AWS"],
    soft=["Team player"],
    years=3,
)
THIRD_READING = posting_answer(  # and another one: much less
    title="Senior Backend Developer", mandatory=["Python", "Kubernetes"], years=3
)


def analyze(match: MatchApp, job_text: str = GOOD_JOB_TEXT, **changes: object) -> Response:
    with TestClient(match.app, raise_server_exceptions=False) as client:
        answer: Response = client.post(
            ANALYZE, json=analyze_body(job_text, **changes), headers=match.headers
        )
    return answer


def score_of(answer: Response) -> int:
    assert answer.status_code == 200, answer.text
    score = answer.json()["scoring"]["score"]
    assert isinstance(score, int)
    return score


def reads(match: MatchApp) -> int:
    return match.llm.calls.count("JobPostingExtraction")


def inconsistent_model() -> dict[type, list[object]]:
    answers = model_answers()
    answers[JobPostingExtraction] = [FIRST_READING, SECOND_READING, THIRD_READING]
    return answers


# === the failure, and the fix ==========================================================


def test_without_the_memory_the_same_posting_gives_different_scores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The failure as it was: what the page showed, and why the test below means something."""
    match = make_match_app(tmp_path, monkeypatch, inconsistent_model(), job_posting_cache_entries=0)

    scores = [score_of(analyze(match)) for _ in range(3)]

    assert reads(match) == 3
    assert len(set(scores)) == 3


def test_with_the_memory_the_same_posting_gives_the_same_score_on_every_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch, inconsistent_model())

    answers = [analyze(match) for _ in range(5)]

    assert reads(match) == 1  # the posting was read once
    assert len({score_of(answer) for answer in answers}) == 1
    assert len({str(answer.json()["job"]) for answer in answers}) == 1  # and read the same way


def test_the_spacing_of_the_pasted_text_does_not_start_a_new_reading(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch, inconsistent_model())

    first = analyze(match)
    second = analyze(match, GOOD_JOB_TEXT.replace("\n", "\r\n") + "\n\n")

    assert reads(match) == 1 and score_of(first) == score_of(second)


def test_another_posting_is_read_on_its_own(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch, inconsistent_model())

    first = analyze(match)
    second = analyze(match, GOOD_JOB_TEXT + "\nWe also use Terraform now.")

    assert reads(match) == 2 and score_of(first) != score_of(second)


def test_another_cv_with_the_same_posting_gets_its_own_score(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the reading of the posting is shared; the CV side is made again on every request."""
    match = make_match_app(tmp_path, monkeypatch, inconsistent_model())
    other = sample_cv(skills={"technical_skills": ["Rust"], "soft_skills": []}).model_dump(
        mode="json"
    )

    mine = score_of(analyze(match))
    theirs = score_of(analyze(match, cv=other))

    assert reads(match) == 1
    assert theirs < mine


def test_each_application_has_its_own_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "second").mkdir()
    match = make_match_app(tmp_path, monkeypatch, inconsistent_model())
    other = make_match_app(tmp_path / "second", monkeypatch, inconsistent_model())

    analyze(match)
    analyze(other)

    assert reads(match) == 1 and reads(other) == 1
    assert match.app.state.posting_cache is not other.app.state.posting_cache


# === what the memory holds =============================================================


def test_the_memory_holds_the_reading_and_nothing_of_the_cv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch, inconsistent_model())
    body = analyze_body(GOOD_JOB_TEXT, cv=cv_json(summary=f"{MARKER} backend developer"))
    with TestClient(match.app, raise_server_exceptions=False) as client:
        assert client.post(ANALYZE, json=body, headers=match.headers).status_code == 200

    cache = match.app.state.posting_cache
    kept = repr(vars(cache))

    assert len(cache) == 1
    assert MARKER not in kept and "Globex" not in kept  # no word of the CV
    assert (
        GOOD_JOB_TEXT[:40] not in kept
    )  # no word of the posting text either: a hash and a reading


def test_the_log_says_the_reading_was_reused_and_holds_no_skill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    match = make_match_app(tmp_path, monkeypatch, inconsistent_model())
    buffer = io.StringIO()
    configure_logging("DEBUG", stream=buffer)
    try:
        with caplog.at_level(logging.INFO):
            analyze(match)
            analyze(match)
    finally:
        configure_logging("INFO")

    log = buffer.getvalue()
    assert "job_posting_parsed" in log and "job_posting_reused" in log
    for word in ("FastAPI", "PostgreSQL", "Kubernetes", MARKER):
        assert word not in log


# === a reading that looks wrong is an error ===========================================


def test_a_reading_that_stays_doubtful_is_an_error_and_never_a_score(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    long_text = GOOD_JOB_TEXT + ("\nWe value people who learn and share what they learn. " * 60)
    thin = posting_answer(mandatory=["Python"])  # one requirement from a very long posting
    answers = model_answers()
    answers[JobPostingExtraction] = [thin]
    match = make_match_app(tmp_path, monkeypatch, answers)

    answer = analyze(match, long_text)

    assert answer.status_code == 502
    assert answer.json()["code"] == "job_posting_extraction_failed"
    assert "scoring" not in answer.json()
    assert reads(match) == 3  # asked again, twice, with the reason


def test_a_reading_that_gets_better_when_asked_again_gives_a_score(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    long_text = GOOD_JOB_TEXT + ("\nWe value people who learn and share what they learn. " * 60)
    answers = model_answers()
    answers[JobPostingExtraction] = [posting_answer(mandatory=["Python"]), FIRST_READING]
    match = make_match_app(tmp_path, monkeypatch, answers)

    answer = analyze(match, long_text)

    readings = [prompt for kind, prompt in match.llm.prompts if kind == "JobPostingExtraction"]
    assert score_of(answer) > 0 and len(readings) == 2
    assert "only 1 requirement(s)" in readings[1] and "only 1" not in readings[0]


# === the settings ======================================================================


def test_the_defaults_of_the_memory() -> None:
    settings = Settings(_env_file=None)

    assert settings.job_posting_cache_entries == 128
    assert settings.job_posting_cache_ttl_seconds == 3600.0


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("JOB_POSTING_CACHE_ENTRIES", "-1"),
        ("JOB_POSTING_CACHE_ENTRIES", "10001"),
        ("JOB_POSTING_CACHE_TTL_SECONDS", "0"),
        ("JOB_POSTING_CACHE_TTL_SECONDS", "-3"),
    ],
)
def test_a_value_out_of_range_is_refused(
    name: str, value: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(name, value)

    with pytest.raises(ValueError):
        Settings(_env_file=None)


def test_zero_entries_switch_the_memory_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_match_app(tmp_path, monkeypatch, job_posting_cache_entries=0)

    analyze(match)

    assert getattr(match.app.state, "posting_cache", None) is None


# === the failure set is data ===========================================================


def test_the_near_matches_of_the_failure_set_are_well_formed() -> None:
    assert len(NEAR_MATCHES) >= 2
    for case in NEAR_MATCHES:
        assert case.cv_skill.strip() and case.requirement.strip() and case.why.strip()
        assert case.cv_skill != case.requirement
