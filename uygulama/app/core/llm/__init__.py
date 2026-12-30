"""LLM domain contract: interface, result type and errors. No provider code here."""

from app.core.llm.base import ILLMProvider, LLMResult
from app.core.llm.errors import (
    LLMConfigurationError,
    LLMError,
    LLMParsingError,
    LLMRateLimitError,
    LLMTimeoutError,
    LLMUnavailableError,
)

__all__ = [
    "ILLMProvider",
    "LLMConfigurationError",
    "LLMError",
    "LLMParsingError",
    "LLMRateLimitError",
    "LLMResult",
    "LLMTimeoutError",
    "LLMUnavailableError",
]
