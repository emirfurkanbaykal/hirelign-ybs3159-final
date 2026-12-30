"""Skill normalization domain contract: interfaces only. No dictionary or LLM code here."""

from app.core.skills.base import NormalizedCVParser, NormalizedJobPostingParser, SkillNormalizer

__all__ = ["NormalizedCVParser", "NormalizedJobPostingParser", "SkillNormalizer"]
