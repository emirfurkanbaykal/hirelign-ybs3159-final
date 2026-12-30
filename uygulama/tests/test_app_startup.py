"""Tests for startup behaviour around LLM data-protection settings."""

import logging

import pytest

from app.core.config import Settings
from app.main import create_app


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "environment": "development",
        "cors_allowed_origins": "http://localhost:8501",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)  # type: ignore[arg-type]


def test_startup_warns_when_zdr_is_not_confirmed(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        create_app(_settings())

    assert "LLM_ZDR_CONFIRMED" in caplog.text


def test_startup_does_not_warn_when_zdr_is_confirmed(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        create_app(_settings(llm_zdr_confirmed=True))

    assert "LLM_ZDR_CONFIRMED" not in caplog.text


def test_app_starts_without_an_api_key() -> None:
    application = create_app(_settings(openai_api_key=None))

    assert application.title == "CookiEZ.ai"
