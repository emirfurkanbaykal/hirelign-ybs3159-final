"""Tests for building the LLM provider from settings."""

from typing import Any

import pytest

from app.core.config import Settings
from app.core.llm import ILLMProvider, LLMConfigurationError
from app.services.llm import build_llm_provider
from app.services.llm.openai_provider import OpenAIProvider


def _settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "environment": "test",
        "cors_allowed_origins": "http://localhost:8501",
        "openai_api_key": None,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.mark.parametrize("key", [None, "", "   "])
def test_missing_or_blank_api_key_raises_configuration_error(key: str | None) -> None:
    with pytest.raises(LLMConfigurationError) as error:
        build_llm_provider(_settings(openai_api_key=key))

    assert "OPENAI_API_KEY" in str(error.value)


def test_provider_is_built_when_key_is_present() -> None:
    provider = build_llm_provider(_settings(openai_api_key="sk-test-not-a-real-key"))

    assert isinstance(provider, ILLMProvider)
    assert isinstance(provider, OpenAIProvider)


def test_api_key_never_appears_in_settings_repr() -> None:
    settings = _settings(openai_api_key="sk-test-not-a-real-key")

    assert "sk-test-not-a-real-key" not in repr(settings)
    assert "sk-test-not-a-real-key" not in str(settings)
