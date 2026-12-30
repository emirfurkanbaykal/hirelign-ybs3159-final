"""Skill normalization services. Use the build_* factories."""

from app.services.skills.dictionary import DictionaryEntry, SkillDictionary, SkillDictionaryError
from app.services.skills.factory import (
    build_normalizing_cv_parser,
    build_normalizing_job_posting_parser,
    build_skill_normalizer,
)
from app.services.skills.matching import is_safe_match, skill_key
from app.services.skills.normalizer import HybridSkillNormalizer
from app.services.skills.pipeline import (
    NormalizingCVParser,
    NormalizingJobPostingParser,
    dedupe_by_canonical,
    normalize_cv,
    normalize_job_posting,
)

__all__ = [
    "DictionaryEntry",
    "HybridSkillNormalizer",
    "NormalizingCVParser",
    "NormalizingJobPostingParser",
    "SkillDictionary",
    "SkillDictionaryError",
    "build_normalizing_cv_parser",
    "build_normalizing_job_posting_parser",
    "build_skill_normalizer",
    "dedupe_by_canonical",
    "is_safe_match",
    "normalize_cv",
    "normalize_job_posting",
    "skill_key",
]
