"""Optimization domain contract: interfaces and errors. No LLM or provider code here."""

from app.core.optimization.base import CVGenerator, CVTailor, HallucinationGuard
from app.core.optimization.errors import (
    FabricatedItem,
    HallucinationError,
    OptimizationError,
    RuleViolationError,
    kind_counts,
)

__all__ = [
    "CVGenerator",
    "CVTailor",
    "FabricatedItem",
    "HallucinationError",
    "HallucinationGuard",
    "OptimizationError",
    "RuleViolationError",
    "kind_counts",
]
