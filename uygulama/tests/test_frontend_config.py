"""Settings of the web interface."""

from typing import Any

import pytest
from pydantic import ValidationError

from frontend.config import FrontendSettings, get_frontend_settings


def settings(**values: Any) -> FrontendSettings:
    return FrontendSettings(_env_file=None, **values)


def test_the_defaults_are_a_local_backend_and_five_megabytes() -> None:
    s = settings()
    assert s.backend_url == "http://localhost:8000"
    assert s.frontend_max_upload_mb == 5.0
    assert s.max_upload_bytes == 5 * 1024 * 1024
    assert s.backend_timeout_seconds == 120.0


def test_the_job_text_limits_default_to_the_backends_own() -> None:
    from app.core.config import Settings

    s = settings()
    assert (
        s.frontend_min_job_text_chars == 20 == Settings.model_fields["min_job_text_chars"].default
    )
    assert (
        s.frontend_max_job_text_chars
        == 15_000
        == Settings.model_fields["max_job_text_chars"].default
    )


@pytest.mark.parametrize(
    ("low", "high"), [(20, 20), (30, 20), (0, 100), (10_001, 20_000), (20, 200_001)]
)
def test_the_job_text_limits_must_make_sense(low: int, high: int) -> None:
    with pytest.raises(ValidationError):
        settings(frontend_min_job_text_chars=low, frontend_max_job_text_chars=high)


def test_the_values_come_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BACKEND_URL", "https://api.example.com/")
    monkeypatch.setenv("FRONTEND_MAX_UPLOAD_MB", "2.5")
    monkeypatch.setenv("BACKEND_TIMEOUT_SECONDS", "30")
    s = settings()
    assert s.backend_url == "https://api.example.com"  # no trailing slash
    assert s.max_upload_bytes == int(2.5 * 1024 * 1024)
    assert s.backend_timeout_seconds == 30


@pytest.mark.parametrize(
    "url",
    [
        "",
        "localhost:8000",
        "ftp://host",
        "http://",
        "http://user:secret@host",
        "http://host?x=1",
        "http://host#frag",
        "file:///etc/passwd",
    ],
)
def test_a_backend_address_that_is_not_plain_http_is_refused(url: str) -> None:
    with pytest.raises(ValidationError):
        settings(backend_url=url)


def test_the_refusal_does_not_repeat_the_address_typed() -> None:
    with pytest.raises(ValidationError) as caught:
        settings(backend_url="http://user:hunter2@host")
    assert "hunter2" not in str(caught.value)


@pytest.mark.parametrize("value", [0, -1, 101])
def test_the_upload_limit_must_be_sensible(value: float) -> None:
    with pytest.raises(ValidationError):
        settings(frontend_max_upload_mb=value)


@pytest.mark.parametrize("value", [0, -5, 601])
def test_the_timeout_must_be_sensible(value: float) -> None:
    with pytest.raises(ValidationError):
        settings(backend_timeout_seconds=value)


@pytest.mark.parametrize(
    ("url", "unsafe"),
    [
        ("http://localhost:8000", False),
        ("http://127.0.0.1:8000", False),
        ("http://[::1]:8000", False),
        ("https://api.example.com", False),
        ("http://api.example.com", True),
        ("http://10.0.0.5:8000", True),
    ],
)
def test_plain_http_beyond_this_machine_is_flagged(url: str, unsafe: bool) -> None:
    assert settings(backend_url=url).sends_over_plain_http_to_a_remote_host is unsafe


def test_the_settings_are_read_once() -> None:
    get_frontend_settings.cache_clear()
    assert get_frontend_settings() is get_frontend_settings()
    get_frontend_settings.cache_clear()
