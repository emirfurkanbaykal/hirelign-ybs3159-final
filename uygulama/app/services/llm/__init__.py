"""LLM provider adapters. Use :func:`build_llm_provider` to get the configured one."""

from app.services.llm.factory import build_llm_provider

__all__ = ["build_llm_provider"]
