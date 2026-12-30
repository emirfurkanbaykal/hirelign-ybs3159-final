"""Builds the configured :class:`ILLMProvider` from application settings.

The provider module is imported lazily, so code that only uses the interface (or
this factory) never loads a provider SDK until a provider is actually created.
"""

from app.core.config import Settings
from app.core.llm import ILLMProvider, LLMConfigurationError


def build_llm_provider(settings: Settings) -> ILLMProvider:
    """Create the LLM provider for ``settings.llm_provider``.

    Raises:
        LLMConfigurationError: If the provider is unknown or its credentials are missing.
    """
    if settings.llm_provider == "openai":
        from app.services.llm.openai_provider import OpenAIProvider

        return OpenAIProvider.from_settings(settings)
    raise LLMConfigurationError(f"Unknown LLM provider: {settings.llm_provider}")
