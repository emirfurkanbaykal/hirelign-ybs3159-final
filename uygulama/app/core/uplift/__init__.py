"""Uplift domain contract: the pipeline interface. No scoring or LLM code here."""

from app.core.uplift.base import OptimizationRunner

__all__ = ["OptimizationRunner"]
