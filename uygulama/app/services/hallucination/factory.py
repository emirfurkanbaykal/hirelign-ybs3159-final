"""Builds the hallucination validator."""

from collections.abc import Iterable

from app.core.skills import SkillNormalizer
from app.services.hallucination.validator import HallucinationValidator
from app.services.skills import HybridSkillNormalizer, SkillDictionary


def build_hallucination_validator(
    normalizer: SkillNormalizer | None = None,
    *,
    ignored_terms: Iterable[str] = (),
) -> HallucinationValidator:
    """Create the validator.

    Without ``normalizer`` it uses the bundled dictionary only: deterministic, free, and no model
    is ever called. Pass a normalizer with model fallback to recognize more synonyms.
    """
    dictionary = SkillDictionary.bundled()
    return HallucinationValidator(
        normalizer if normalizer is not None else HybridSkillNormalizer(dictionary),
        dictionary=dictionary,
        ignored_terms=ignored_terms,
    )
