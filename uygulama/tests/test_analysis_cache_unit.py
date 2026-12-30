"""F2-T3: the analysis cache and its key (M3). No model, no network."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

import app.services.match.analysis_cache as module
from app.core.config import Settings
from app.schemas.job_posting import JobPosting
from app.schemas.mine import AnalyzeMineResponse, MineExperience, MineJob
from app.services.match.analysis_cache import (
    EXCLUDED_SETTINGS,
    KEY_SETTINGS,
    AnalysisCache,
    AnalysisCacheKey,
    analysis_key,
)
from app.services.scoring.loss import LOSS_VERSION
from tests.evidence_helpers import (
    ANALYZE_MINE,
    CONSENT,
    can_cv,
    make_bank,
    make_evidence_app,
    mine_body,
)


def make_settings(**changes: object) -> Settings:
    return Settings(_env_file=None, **changes)  # type: ignore[arg-type]


def key(settings: Settings | None = None, /, **changes: str) -> str:
    args = {
        "user_id": "u1",
        "evidence_version": "0" * 16,
        "job_text": "Python ve SQL",
        "language": "tr",
    } | changes
    return analysis_key(settings=settings or make_settings(), **args)


def make_response() -> AnalyzeMineResponse:
    return AnalyzeMineResponse(
        schema_version=2,
        posting=JobPosting(),
        score=70,
        band="yellow",
        job=MineJob(title="Analist"),
        requirements=[],
        experience=MineExperience(
            required_years=None, found_years=None, verified=False, multiplier=1.0, loss=0
        ),
        evidence_version="0" * 16,
        cache_hit=False,
    )


def key_of(text: str) -> AnalysisCacheKey:
    return AnalysisCacheKey(text)


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def test_settings_defaults() -> None:
    settings = make_settings()
    assert settings.analysis_cache_entries == 256
    assert settings.analysis_cache_ttl_seconds == 3600


def test_key_ignores_spacing_but_not_words() -> None:
    assert key(job_text="Python   ve  SQL \n\n") == key()
    assert key(job_text="Python ve\nSQL") != key()  # the lines carry the headings
    assert key(job_text="Python ve R") != key()


@pytest.mark.parametrize(
    "changes",
    [{"user_id": "u2"}, {"evidence_version": "1" * 16}, {"language": "en"}],
)
def test_key_changes_with_input(changes: dict[str, str]) -> None:
    assert key(**changes) != key()


@pytest.mark.parametrize(
    "changes",
    [
        {"llm_model": "other-model"},
        {"embedding_model": "other-embedding"},
        {"semantic_match_threshold": 0.9},
        {"partial_credit_floor": 0.7},
        {"partial_credit_max": 0.4},
        {"approved_threshold": 85},
        {"match_judge_enabled": False},
        {"skill_llm_fallback_enabled": False},
    ],
)
def test_key_changes_with_settings(changes: dict[str, object]) -> None:
    assert key(make_settings(**changes)) != key()


def test_key_changes_with_versions(monkeypatch: pytest.MonkeyPatch) -> None:
    base = key()
    monkeypatch.setattr(module, "LOSS_VERSION", LOSS_VERSION + "x")
    assert key() != base
    monkeypatch.undo()
    monkeypatch.setattr(module, "_synonyms_digest", lambda: "other")
    assert key() != base


def test_hit_is_a_marked_copy() -> None:
    cache = AnalysisCache(max_entries=2, ttl_seconds=10)
    original = make_response()
    cache.put(key_of("k"), original, user_id="u1")
    first = cache.get(key_of("k"))
    assert first is not None and first.cache_hit is True
    first.requirements.append(first.requirements)  # type: ignore[arg-type]
    second = cache.get(key_of("k"))
    assert second is not None and second.requirements == []
    assert original.cache_hit is False and original.score == 70
    assert cache.get(key_of("missing")) is None


def test_ttl_and_eviction() -> None:
    clock = Clock()
    cache = AnalysisCache(max_entries=2, ttl_seconds=10, clock=clock)
    cache.put(key_of("a"), make_response(), user_id="u1")
    clock.now = 10
    assert cache.get(key_of("a")) is None
    cache.put(key_of("a"), make_response(), user_id="u1")
    cache.put(key_of("b"), make_response(), user_id="u1")
    cache.put(key_of("c"), make_response(), user_id="u1")
    assert cache.get(key_of("a")) is None and cache.get(key_of("b")) is not None and len(cache) == 2


def test_provider_off_when_zero() -> None:
    from app.services.match.analysis_cache import build_analysis_cache

    assert build_analysis_cache(make_settings(analysis_cache_entries=0)) is None
    assert build_analysis_cache(make_settings()) is not None


PREFIXES = (
    "match_", "skill_", "partial_credit_", "stuffing_", "llm_", "embedding_", "semantic_",
    "approved_", "locked_", "surface_",
)  # fmt: skip


def test_every_scoring_setting_is_in_the_key_or_left_out_on_purpose() -> None:
    fields = set(Settings.model_fields)
    named = {name for name in fields if name.startswith(PREFIXES)}
    assert named <= set(KEY_SETTINGS) | set(EXCLUDED_SETTINGS), named - set(KEY_SETTINGS)
    assert not set(KEY_SETTINGS) & set(EXCLUDED_SETTINGS)
    assert (set(KEY_SETTINGS) | set(EXCLUDED_SETTINGS)) <= fields


@pytest.mark.parametrize("name", [n for n in KEY_SETTINGS if n != "llm_provider"])
def test_each_key_setting_changes_the_key(name: str) -> None:
    base = make_settings()
    value = getattr(base, name)
    if isinstance(value, bool):
        other: object = not value
    elif isinstance(value, int):
        other = value + 1
    elif isinstance(value, float):
        other = value * 0.9 + 0.01
    elif isinstance(value, str):
        other = value + "x"
    else:
        other = 0.5
    assert key(base.model_copy(update={name: other})) != key(base)


def test_parts_are_not_glued_by_a_separator() -> None:
    assert key(user_id="a\0b", evidence_version="c") != key(user_id="a", evidence_version="b\0c")


@pytest.mark.parametrize("name", ["JUDGE_PROMPT_VERSION", "SKILL_PROMPT_VERSION"])
def test_prompt_versions_change_the_key(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    base = key()
    monkeypatch.setattr(module, name, "other")
    assert key() != base


def test_reading_prompt_version_changes_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.services.job_posting.cache as reading

    base = key()
    monkeypatch.setattr(reading, "PROMPT_VERSION", "other")
    assert key() != base


def test_put_sweeps_expired_entries() -> None:
    clock = Clock()
    cache = AnalysisCache(max_entries=10, ttl_seconds=10, clock=clock)
    cache.put(key_of("a"), make_response(), user_id="u1")
    clock.now = 11
    cache.put(key_of("b"), make_response(), user_id="u1")
    assert len(cache) == 1


def test_forget_user_removes_only_that_user() -> None:
    cache = AnalysisCache(max_entries=10, ttl_seconds=10)
    cache.put(key_of("a"), make_response(), user_id="u1")
    cache.put(key_of("b"), make_response(), user_id="u2")
    cache.put(key_of("c"), make_response(), user_id="u1")
    cache.forget_user("u1")
    assert cache.get(key_of("a")) is None and cache.get(key_of("c")) is None
    assert cache.get(key_of("b")) is not None


def test_threads_do_not_break_the_cache() -> None:
    import threading

    cache = AnalysisCache(max_entries=5, ttl_seconds=10)

    def work(n: int) -> None:
        for i in range(300):
            cache.put(key_of(f"{n}-{i % 9}"), make_response(), user_id=str(n))
            cache.get(key_of(f"{n}-{i % 7}"))
            if i % 50 == 0:
                cache.forget_user(str(n))

    threads = [threading.Thread(target=work, args=(n,)) for n in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(cache) <= 5


def test_provider_gives_one_instance() -> None:
    from types import SimpleNamespace

    from app.api.dependencies import get_analysis_cache

    request: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace()))
    settings = make_settings()
    first = get_analysis_cache(request, settings)
    assert first is not None and get_analysis_cache(request, settings) is first


@pytest.mark.parametrize("value", [float("inf"), float("nan"), 0.0, -1.0, 1e12])
def test_ttl_must_be_positive_and_finite(value: float) -> None:
    with pytest.raises(ValueError):
        make_settings(analysis_cache_ttl_seconds=value)


# --- the cache forgets a person when their data goes (F1 paths) ---


def _cached_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Any, AnalysisCache, str]:
    match = make_evidence_app(tmp_path, monkeypatch)
    cache = AnalysisCache(max_entries=10, ttl_seconds=100)
    match.app.state.analysis_cache = cache
    return match, cache, str(match.user_id)


def _fill(cache: AnalysisCache, user_id: str) -> None:
    cache.put(key_of("mine"), make_response(), user_id=user_id)
    cache.put(key_of("other"), make_response(), user_id="someone-else")


def test_withdrawing_consent_forgets_the_analyses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match, cache, user_id = _cached_app(tmp_path, monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        _fill(cache, user_id)
        assert client.delete(CONSENT, headers=match.headers).status_code == 200
    assert cache.get(key_of("mine")) is None and cache.get(key_of("other")) is not None


def test_deleting_the_saved_cv_forgets_the_analyses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match, cache, user_id = _cached_app(tmp_path, monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        _fill(cache, user_id)
        assert client.delete("/api/v1/users/me/saved-cv", headers=match.headers).status_code == 204
    assert cache.get(key_of("mine")) is None and cache.get(key_of("other")) is not None


def test_a_changed_cv_never_gets_the_old_analysis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The version of the CV is in the key: an edit asks again, the same CV does not."""
    match = make_evidence_app(tmp_path, monkeypatch)
    edited = can_cv()
    edited.skills.technical_skills.append("Power BI")
    with TestClient(match.app, raise_server_exceptions=False) as client:

        def ask() -> dict[str, object]:
            answer = client.post(ANALYZE_MINE, json=mine_body(), headers=match.headers)
            assert answer.status_code == 200, answer.text
            return dict(answer.json())

        make_bank(client, match)
        first, again = ask(), ask()
        make_bank(client, match, edited)
        after = ask()

    assert (first["cache_hit"], again["cache_hit"], after["cache_hit"]) == (False, True, False)
    assert after["evidence_version"] != first["evidence_version"]


def test_routes_work_when_the_cache_is_switched_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match = make_evidence_app(tmp_path, monkeypatch, analysis_cache_entries=0)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        make_bank(client, match)
        assert client.delete("/api/v1/users/me/saved-cv", headers=match.headers).status_code == 204
        assert client.delete(CONSENT, headers=match.headers).status_code == 200


def test_deleting_the_account_forgets_the_analyses(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    match, cache, user_id = _cached_app(tmp_path, monkeypatch)
    with TestClient(match.app, raise_server_exceptions=False) as client:
        _fill(cache, user_id)
        assert client.delete("/api/v1/users/me", headers=match.headers).status_code == 204
    assert cache.get(key_of("mine")) is None and cache.get(key_of("other")) is not None
